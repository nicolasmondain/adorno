# shellcheck shell=bash
# shellcheck disable=SC2034  # REPO, OWNER, NAME, NUM and E_* are read by the scripts that source this file
# Shared helpers for adorno-github scripts. Sourced, never executed.
# Compatible with macOS bash 3.2: no associative arrays, no mapfile, no ${var,,}.

set -euo pipefail

ADORNO_GITHUB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SELF="$(basename "$0")"
# Everything adorno keeps lives under ~/.adorno. No environment variable moves it: the registry and the runs decide what
# a script may write, so they are read from one place only (tests run with a throwaway HOME).
kit_home() { printf '%s' "$HOME/.adorno"; }
# The registry: the one `bin/kit install` writes outside every repo (~/.adorno/registry.json, read-only), else the
# public defaults shipped with this skill.
if [ -f "$(kit_home)/registry.json" ]; then
  REGISTRY="$(kit_home)/registry.json"
else
  REGISTRY="$ADORNO_GITHUB_DIR/../repos.json"
fi
# A registry older than your personal layer: an install was forgotten, a new repo or a tightened right is not known yet.
if [ "$REGISTRY" = "$(kit_home)/registry.json" ]; then
  _layer="$(jq -r '._layer.file // empty' "$REGISTRY" 2>/dev/null || true)"
  _newer=""
  if [ -n "$_layer" ] && [ -f "$_layer" ]; then
    _newer="$(find -L "$_layer" "$(dirname "$_layer")/vision.md" "$(dirname "$_layer")/src" -type f -newer "$REGISTRY" -print -quit 2>/dev/null || true)"
  fi
  if [ -n "$_newer" ]; then
    _kit="$(jq -r '._layer.kit // empty' "$REGISTRY" 2>/dev/null || true)"
    [ -z "$_kit" ] || _kit="$(printf '%q' "$_kit")"
    if [ -z "$_kit" ]; then
      _install="bin/kit install"
    elif [ -f "$(kit_home)/installed.json" ]; then
      _install="$_kit/bin/kit install --global"
    else
      _install="$_kit/bin/kit install <repo path>"
    fi
    printf '%s: %s changed since the last bin/kit install: the installed copy may be stale (run %s)\n' \
      "$SELF" "$_newer" "$_install" >&2
  fi
fi

# Exit codes shared by every script (documented in SKILL.md).
E_USAGE=2 E_UNREGISTERED=3 E_POLICY=4 E_LEVEL=5 E_BUDGET=7

# A Conventional Commit header: the title of a PR, which a squash merge turns into the commit on the base branch.
CC_TITLE_RE='^(feat|fix|perf|refactor|test|docs|style|build|ci|chore|revert)(\([a-z0-9._/-]+\))?!?: .+'

die()  { printf '%s: %s\n' "$SELF" "$1" >&2; exit "${2:-1}"; }
log()  { printf '%s: %s\n' "$SELF" "$*" >&2; }
need() { command -v "$1" >/dev/null 2>&1 || die "missing dependency: $1"; }

need gh
need jq
[ -f "$REGISTRY" ] || die "registry not found: $REGISTRY (run bin/kit install)"

# ── runs: what the current workflow was granted ───────────────────────────────────────────────────────────────────
# A workflow starts with `run-begin` (mode, level, denied actions, dry run, repos) and ends with `run-end`. The grant
# lives in a file, not in an environment variable (agents' shells do not keep them). A run applies only to the repos
# it names, and only in the session that opened it. No run applies to a repo → L0: every write is refused (fail
# closed). Several runs apply (one session, two workflows) → the strictest wins, and require_level says so.
runs_dir() { printf '%s/runs/active' "$(kit_home)"; }

# active_runs -> JSON array of the non-expired runs. An expired run file is removed; a file that does not parse is
# skipped (run-begin may be writing it) and removed only once it is an hour old.
active_runs() {
  local d f now out="[]"
  d="$(runs_dir)"; now="$(date +%s)"
  [ -d "$d" ] || { echo "[]"; return; }
  for f in "$d"/*.json; do
    [ -e "$f" ] || continue
    if ! jq -e 'type == "object" and (.expires | type) == "number"' "$f" >/dev/null 2>&1; then
      [ -z "$(find "$f" -mmin +60 2>/dev/null)" ] || rm -f "$f"
    elif jq -e --argjson now "$now" '.expires > $now' "$f" >/dev/null 2>&1; then
      out="$(jq --slurpfile r "$f" '. + $r' <<<"$out")"
    else
      rm -f "$f"
    fi
  done
  printf '%s\n' "$out"
}

. "$(dirname "${BASH_SOURCE[0]}")/_session.sh"  # session_id

# grant [owner/repo] -> {level, deny, dry_run, runs, workflows, ids} for that repo: this session's active runs that name it,
# lowered (never raised) by ADORNO_LEVEL. Without a repo: those that name any repo (used for dry_run only).
grant() {
  active_runs | jq --arg env "${ADORNO_LEVEL:-}" --arg dry "${ADORNO_DRY_RUN:-0}" --arg repo "${1:-}" \
    --arg session "$(session_id)" '
    def n: {"L0":0,"L1":1,"L2":2,"L3":3,"L4":4}[.] // 0;
    [ .[] | select((.session // "") == $session) | select(((.repos // []) | length) > 0)
          | select($repo == "" or ((.repos | map(ascii_downcase) | index($repo | ascii_downcase)) != null)) ]
    | (if length == 0 then "L0" else (map(.level) | min_by(n)) end) as $runs
    | {level: (if $env != "" and ($env | n) < ($runs | n) then $env else $runs end),
       deny: ([.[].deny // [] | .[]] | unique),
       dry_run: ($dry == "1" or any(.[]; .dry_run == true)),
       runs: length, workflows: map(.workflow), ids: map("\(.id) (\(.workflow), \(.mode))")}'
}

# dry_run — true when every write must only be printed (a report run applies, or ADORNO_DRY_RUN=1); uses $REPO when
# the script has parsed one
dry_run() {
  JOURNAL_DRY=false
  [ "$(grant "${REPO:-}" | jq -r .dry_run)" = "true" ] || return 1
  JOURNAL_DRY=true
}

# ── journal: what this script did, in the journal of the run it is part of (adorno-journal) ────────────────────────
# Recording never breaks nor slows a script: nothing happens without an open run, without python3 or without the
# adorno-journal skill, and the writer itself always exits 0. ADORNO_JOURNAL=0 turns it off (the guard's own probes).
JOURNAL_PY="$ADORNO_GITHUB_DIR/../../adorno-journal/scripts/journal.py"
JOURNAL_ARGS=("$@") JOURNAL_LEVEL="" JOURNAL_ACTION="" JOURNAL_DRY=""

journal_on() {
  [ "${ADORNO_JOURNAL:-1}" != 0 ] && ls "$(runs_dir)"/*.json >/dev/null 2>&1 \
    && [ -f "$JOURNAL_PY" ] && command -v python3 >/dev/null 2>&1
}

# journal_event TYPE JSON [--run ID] — appends the event (the type's own fields) to this session's open runs
journal_event() {
  ! journal_on || python3 "$JOURNAL_PY" event "$@" || true
}

# journal_github ACTION TARGET [URL] — a write that reached GitHub (never called in a dry run)
journal_github() {
  journal_event github "$(jq -n --arg a "$1" --arg t "$2" --arg u "${3:-}" \
    '{action: $a, target: $t} + (if $u == "" then {} else {url: $u} end)')"
}

# The script's own event, written as it exits (whatever its exit code, a refusal included): its name, its arguments,
# what require_level was asked and whether the run made it a dry run. A script with something to remove on exit
# sets `trap '_journal_exit $? PATH' EXIT` instead of a trap of its own.
_journal_exit() {
  local rc="$1"
  set +e
  [ -z "${2:-}" ] || rm -rf "$2"
  if journal_on; then
    python3 "$JOURNAL_PY" event script.call "$(jq -n --arg s "$SELF" --argjson rc "$rc" \
      --argjson dur "$((SECONDS * 1000))" --arg l "$JOURNAL_LEVEL" --arg act "$JOURNAL_ACTION" --arg dry "$JOURNAL_DRY" \
      '{script: $s, args: $ARGS.positional, exit: $rc, dur: $dur}
       + (if $l == "" then {} else {level: $l} end) + (if $act == "" then {} else {action: $act} end)
       + (if $dry == "" then {} else {dry_run: ($dry == "true")} end)' \
      --args -- ${JOURNAL_ARGS[@]+"${JOURNAL_ARGS[@]}"})"  # `--`: a script's own flags are not jq's
  fi
  exit "$rc"
}
trap '_journal_exit $?' EXIT

# split_repo owner/repo -> sets OWNER NAME REPO
split_repo() {
  [[ "${1:-}" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die "expected owner/repo, got '${1:-}'" "$E_USAGE"
  REPO="$1"; OWNER="${1%%/*}"; NAME="${1##*/}"
}

# repo_of_url URL -> owner/repo of a GitHub remote URL (dies on anything else)
repo_of_url() {
  local url="${1%.git}"; url="${url%/}"
  case "$url" in
    git@github.com:*) printf '%s' "${url#git@github.com:}" ;;
    ssh://git@github.com/*|ssh://git@github.com:*/*) printf '%s' "${url#ssh://git@github.com*/}" ;;
    https://github.com/*|http://github.com/*|https://*@github.com/*) printf '%s' "${url#*github.com/}" ;;
    *) die "origin is not a GitHub remote ($url); pass owner/repo" "$E_USAGE" ;;
  esac
}

# current_repo -> owner/repo of the git repository in the current directory (its `origin` remote on GitHub)
current_repo() {
  local url
  url="$(git config --get remote.origin.url 2>/dev/null)" || die "not in a git repository with an origin remote; pass owner/repo" "$E_USAGE"
  repo_of_url "$url"
}

# push_repo DIR -> owner/repo that `git push origin` goes to: its pushurl when one is set, else its url (as written,
# before any insteadOf rewrite, like current_repo)
push_repo() {
  local url
  url="$(git -C "$1" config --get remote.origin.pushurl 2>/dev/null || git -C "$1" config --get remote.origin.url 2>/dev/null)" \
    || die "$1 has no origin remote" "$E_USAGE"
  repo_of_url "$url"
}

# parse_ref owner/repo#123 | owner/repo 123 -> sets OWNER NAME REPO NUM
parse_ref() {
  local ref="${1:-}" num="${2:-}"
  if [[ "$ref" == *#* ]]; then num="${ref##*#}"; ref="${ref%%#*}"; fi
  split_repo "$ref"
  [[ "$num" =~ ^[0-9]+$ ]] || die "expected a PR or issue number for $ref" "$E_USAGE"
  NUM="$num"
}

# repo_conf owner/repo -> the repo's resolved settings (resolve.jq: defaults, workspaces, presets, repo globs, exact
# entry); exit 3 if no scope of the registry declares it, 1 if the registry itself is broken.
repo_conf() {
  local out err
  err="$(work_dir)/resolve-err"
  out="$(jq --arg r "$1" -f "$ADORNO_GITHUB_DIR/resolve.jq" "$REGISTRY" 2>"$err")" \
    || die "cannot resolve $1: $(head -c 300 "$err")"
  [ -n "$out" ] || die "$1 is not declared in your local config (adorno.yaml: repos, workspaces) — add it before running workflows on it" "$E_UNREGISTERED"
  printf '%s\n' "$out"
}

# resolve.jq computes a location. Only an existing, unlinked repository folder enables memory.
has_memory() {
  local memory
  memory="$(jq -r '.memory // empty' <<<"$1")"
  [ -n "$memory" ] && [ -d "$memory" ] && [ ! -L "$memory" ] && [ ! -L "${memory%/*}" ] && [ ! -L "${memory%/*/*}" ]
}

# registered_map -> {"owner/repo": true|false} for the owner/repo names read on stdin (one per line)
registered_map() {
  local r out="{}" ok
  while IFS= read -r r; do
    [ -n "$r" ] || continue
    ok=false
    [ -z "$(jq --arg r "$r" -f "$ADORNO_GITHUB_DIR/resolve.jq" "$REGISTRY" 2>/dev/null)" ] || ok=true
    out="$(jq --arg r "$r" --argjson ok "$ok" '.[$r] = $ok' <<<"$out")"
  done
  printf '%s\n' "$out"
}

# Where dedicated clones and PR workspaces live (outside every working copy of the user).
workspace_dir() { printf '%s/workspaces/%s__%s/pr-%s' "$(kit_home)" "$OWNER" "$NAME" "$NUM"; }
cache_dir() { printf '%s/cache/%s__%s.git' "$(kit_home)" "$OWNER" "$NAME"; }
# Your own PR: the path of its branch worktree, written by pr-workspace and read by pr-push.
workspace_link() { printf '%s/workspaces/%s__%s/pr-%s.link' "$(kit_home)" "$OWNER" "$NAME" "$NUM"; }
# The PRs workflow:pr:review analyzed (alone or for workflow:review:requested), at which head: {"seen": {KEY: "<ISO
# time>"}, "failed": {KEY: <failed builds and posts at that head>}} (no `failed` in files written before it).
# Read by pr-review-requested (analyzedHead), written by review-analysis only; nothing creates it on a read.
analyzed_file() { printf '%s/state/review-analyzed.json' "$(kit_home)"; }
# analyzed_check FILE — dies unless FILE has that shape: a corrupt file stops the reader and the writer, never read as
# empty (that would re-analyze every PR at every tick)
analyzed_check() {
  jq -e 'type == "object" and (.seen | type) == "object" and ((.failed // {}) | type) == "object"' "$1" >/dev/null 2>&1 \
    || die "$1 is not {\"seen\": {…}}: fix or delete it"
}
# KEY, the only place its format is written: a jq function for the reader and the writer, analyzed_key(owner/repo; N;
# head sha) -> "<owner/repo lowercase>#<N>@<sha>"
# shellcheck disable=SC2016  # jq's own $variables
ANALYZED_KEY_JQ='def analyzed_key($repo; $n; $sha): "\($repo | ascii_downcase)#\($n)@\($sha)";'

# local_clone owner/repo -> the git common dir of the repository in the current directory when its origin is
# owner/repo (fetch URL and push URL); nothing otherwise
local_clone() {
  local url want
  url="$(git config --get remote.origin.url 2>/dev/null)" || return 0
  want="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')"
  [ "$( (repo_of_url "$url") 2>/dev/null | tr '[:upper:]' '[:lower:]')" = "$want" ] || return 0
  [ "$( (push_repo .) 2>/dev/null | tr '[:upper:]' '[:lower:]')" = "$want" ] || return 0
  git rev-parse --path-format=absolute --git-common-dir
}

# branch_worktree GIT_DIR BRANCH -> the worktree where BRANCH is checked out, or nothing
branch_worktree() {
  git -C "$1" worktree list --porcelain \
    | awk -v b="branch refs/heads/$2" '/^worktree /{p=substr($0,10)} $0 == b {print p; exit}'
}

# exclude_agent_run DIR — run artefacts live in the workspace but are never part of the PR
exclude_agent_run() {
  local common
  common="$(git -C "$1" rev-parse --path-format=absolute --git-common-dir)"
  mkdir -p "$common/info"
  grep -qx '.agent-run/' "$common/info/exclude" 2>/dev/null || echo '.agent-run/' >>"$common/info/exclude"
}

conf_get() { repo_conf "$1" | jq -r --arg k "$2" '.[$k] // empty | if type == "array" then join(",") else tostring end'; }

level_num() { case "$1" in L0) echo 0;; L1) echo 1;; L2) echo 2;; L3) echo 3;; L4) echo 4;; *) echo -1;; esac; }

# ── one model for a whole run: which model a name designates ───────────────────────────────────────────────────────
# model_lookup NAME CONF — the model NAME designates, read from the repo's resolved config CONF (never from a second
# variable a session could set): first match, a runner of models.runners, a tier of the tier map (the repo's
# models.tiers.claude over the registry's tiers.claude, `inherit` excluded), else a native model id (letters, digits,
# `.`, `_`, `:`, `-`, not starting with a `-`). Sets, for its caller (run-model, and review-panel, _headless.sh,
# run-begin and the provider rule once ADORNO_FORCE_MODEL is set):
#   ML_KIND      runner | tier | native | none (NAME matched none of the three)
#   ML_MODEL     the model the CLI runs on: a tier's Claude model, a runner's `model`, a native id as typed
#   ML_ENDPOINT  the endpoint: a runner's `base_url`, empty for the native one (a tier, a native id, none declared)
#   ML_CLI       the CLI to start: a runner's `cli`; claude for a tier or a native id
#   ML_TOKEN_ENV the variable holding the runner's key, empty without a runner
# It never dies: the caller decides what an unknown NAME means (run-model refuses it, listing model_choices).
model_lookup() {
  local map entry
  ML_KIND=none ML_MODEL="" ML_ENDPOINT="" ML_CLI="" ML_TOKEN_ENV=""
  entry="$(jq -c --arg n "$1" '.models.runners[$n] // empty' <<<"$2")"
  if [ -n "$entry" ]; then
    ML_KIND=runner ML_MODEL="$(jq -r .model <<<"$entry")" ML_CLI="$(jq -r .cli <<<"$entry")"
    ML_ENDPOINT="$(jq -r '.base_url // empty' <<<"$entry")"
    ML_TOKEN_ENV="$(jq -r '.token_env // empty' <<<"$entry")"
    return 0
  fi
  map="$(jq -c --argjson conf "$2" '(.tiers.claude // {}) + ($conf.models.tiers.claude // {}) | del(.inherit)' "$REGISTRY")"
  ML_MODEL="$(jq -r --arg n "$1" '.[$n] // empty' <<<"$map")"
  if [ -n "$ML_MODEL" ]; then ML_KIND=tier ML_CLI=claude; return 0; fi
  ML_MODEL=""
  if [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._:-]*$ ]]; then ML_KIND=native ML_MODEL="$1" ML_CLI=claude; fi
}

# model_choices CONF — what model_lookup takes, for a refusal message: "tiers: fast, …; runners: astra, …"
model_choices() {
  local tiers runners
  tiers="$(jq -r --argjson conf "$1" '(.tiers.claude // {}) + ($conf.models.tiers.claude // {}) | del(.inherit)
    | keys_unsorted | join(", ")' "$REGISTRY")"
  runners="$(jq -r '(.models.runners // {}) | keys_unsorted | join(", ")' <<<"$1")"
  printf 'tiers: %s; runners: %s' "${tiers:-none}" "${runners:-none}"
}

# model_provider NAME CONF — who serves the model NAME designates (a runner of models.runners, a tier, a native
# model id: model_lookup) and whether the repo's `models.memory_providers` lets it read the repo's memory. One rule,
# the twin of memory_lib.py › model_provider; both are tested on tests/fixtures/memory-providers.json:
#   a tier, a native id, a `claude` runner without `base_url` → anthropic (its own endpoint: a `provider:` there is
#     ignored, there is nothing else to call)
#   a `codex` runner → openai
#   a runner calling api.anthropic.com, api.openai.com or api.deepseek.com → that provider
#   a runner declaring a `provider:` → that name (a declaration, never a check: a gateway sees what it relays)
#   anything else (a gateway without `provider:`, a local host, a name that is none of the three) → unknown, no memory
# `models.external: false` wins: nothing leaves, whatever the list. No list at all (a registry older than the
# setting) allows nobody. Sets, for its caller (review-panel, review-run, _headless.sh, memory-sync, repo-recall):
#   MP_PROVIDER  the provider, empty when unknown
#   MP_ALLOWED   true | false
#   MP_REASON    why not, for a refusal or an empty recall; empty when allowed
# It never dies: an unknown NAME is an unknown provider, not an error.
model_provider() {
  local host
  model_lookup "$1" "$2"
  MP_PROVIDER="" MP_ALLOWED=false MP_REASON=""
  case "$ML_KIND" in
    tier|native) MP_PROVIDER=anthropic ;;
    runner)
      if [ "$ML_CLI" = codex ]; then
        MP_PROVIDER=openai
      elif [ -z "$ML_ENDPOINT" ]; then
        if [ "$ML_CLI" = claude ]; then MP_PROVIDER=anthropic; fi
      else
        host="$(printf '%s' "${ML_ENDPOINT#*://}" | cut -d/ -f1 | cut -d: -f1 | tr '[:upper:]' '[:lower:]')"
        case "$host" in
          api.anthropic.com) MP_PROVIDER=anthropic ;;
          api.openai.com)    MP_PROVIDER=openai ;;
          api.deepseek.com)  MP_PROVIDER=deepseek ;;
          *) MP_PROVIDER="$(jq -r --arg n "$1" '.models.runners[$n].provider // empty' <<<"$2")" ;;
        esac
      fi ;;
  esac
  if [ "$(jq -r '.models.external != false' <<<"$2")" != true ]; then
    MP_REASON="models.external is false"
  elif [ -z "$MP_PROVIDER" ]; then
    MP_REASON="the provider of $1 is unknown"
  elif ! jq -e --arg p "$MP_PROVIDER" '(.models.memory_providers // []) | index([$p])' >/dev/null <<<"$2"; then
    MP_REASON="provider $MP_PROVIDER is not in models.memory_providers"
  else
    MP_ALLOWED=true
  fi
}

# require_level owner/repo L3 [action] — every one of these must allow it: the repo's max_level, the level granted to
# the active run (run-begin; none → L0), the repo's `permissions.deny`, the run's denied actions, and the run's repos
# when it named some. Actions: push, reply, comment, resolve, rerequest, review, submit, open_pr, ci_rerun.
require_level() {
  local need_n max conf g granted
  JOURNAL_LEVEL="$2" JOURNAL_ACTION="${3:-}"
  need_n="$(level_num "$2")"
  conf="$(repo_conf "$1")"
  max="$(jq -r '.max_level // "L0"' <<<"$conf")"
  if [ "$(level_num "$max")" -lt "$need_n" ]; then
    die "$1 allows up to $max, this action needs $2" "$E_LEVEL"
  fi
  g="$(grant "$1")"
  granted="$(jq -r .level <<<"$g")"
  if [ "$(jq -r .runs <<<"$g")" -gt 1 ]; then
    log "several runs of this session cover $1, the strictest applies: $(jq -r '.ids | join("; ")' <<<"$g") (run-end the stale ones)"
  fi
  if [ "$(level_num "$granted")" -lt "$need_n" ]; then
    if [ "$(jq -r .runs <<<"$g")" = 0 ]; then
      die "no active run covers $1 for $2: start the workflow with run-begin (writes are refused outside a run)" "$E_LEVEL"
    fi
    die "this run was granted $granted, this action needs $2" "$E_LEVEL"
  fi
  if [ -n "${3:-}" ]; then
    if jq -e --arg a "$3" '(.permissions.deny // []) | index([$a])' >/dev/null <<<"$conf"; then
      if [ "$(jq -r '.implicit // false' <<<"$conf")" = true ]; then
        die "$1 denies '$3': it is declared nowhere, so it has the implicit scope (reports and pending reviews only); run the adorno-setup skill to declare it" "$E_POLICY"
      fi
      die "$1 denies '$3' (permissions.deny in your local config)" "$E_POLICY"
    fi
    if jq -e --arg a "$3" '.deny | index([$a])' >/dev/null <<<"$g"; then
      die "the active run's mode does not allow '$3'" "$E_POLICY"
    fi
  fi
}

# with_lock NAME CMD… — runs CMD (in a subshell, with set -e: any failing step fails the whole command) while
# holding a lock shared by every adorno process on this machine (a file created with noclobber, O_EXCL: mkdir is not
# exclusive with uutils coreutils). The lock holds its holder's pid: a lock whose holder is gone is taken over at
# once; one older than 10 minutes is stale. Waits up to 12 minutes.
with_lock() {
  local lock tries=0 name="$1" pid rc=0; shift
  lock="$(kit_home)/locks/$name.lock"
  mkdir -p "$(kit_home)/locks"
  until ( set -C; echo "$$" >"$lock" ) 2>/dev/null; do
    pid="$(cat "$lock" 2>/dev/null || cat "$lock/pid" 2>/dev/null || true)"  # or a directory lock of a previous version
    if { [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; } || [ -n "$(find "$lock" -maxdepth 0 -mmin +10 2>/dev/null)" ]; then
      rm -rf "$lock"; continue
    fi
    tries=$((tries + 1))
    [ "$tries" -lt 3600 ] || die "timed out waiting for lock $name" 6
    sleep 0.2
  done
  trap 'rm -rf "$lock"' INT TERM
  trap '_journal_exit $? "$lock"' EXIT
  # not `( … ) || rc=$?`: set -e is ignored in the left side of || (and in callers' conditions, so the commands
  # given to with_lock also check their own steps)
  set +e; ( set -e; "$@" ); rc=$?; set -e
  rm -rf "$lock"; trap - INT TERM; trap '_journal_exit $?' EXIT
  return "$rc"
}

viewer_login() { gh api user --jq .login; }

# require_own_open_pr owner/repo N [field,…] — dies unless PR N is yours, from this repository (not a fork) and open;
# prints its JSON (author, isCrossRepository, state and the extra fields). The one rule pr-edit, pr-ready and
# run-check --pr (what the guard trusts) share.
require_own_open_pr() {
  local info
  info="$(gh pr view "$2" -R "$1" --json "author,isCrossRepository,state${3:+,$3}")"
  [ "$(jq -r .author.login <<<"$info")" = "$(viewer_login)" ] || die "$1#$2 is not your PR" "$E_POLICY"
  [ "$(jq -r .isCrossRepository <<<"$info")" = "false" ] || die "$1#$2 comes from a fork" "$E_POLICY"
  [ "$(jq -r .state <<<"$info")" = "OPEN" ] || die "$1#$2 is not open" "$E_POLICY"
  printf '%s\n' "$info"
}

# require_cc_title "title" — dies unless it is a Conventional Commit header (pr-open, pr-edit)
require_cc_title() {
  [[ "$1" =~ $CC_TITLE_RE ]] || die "title is not a Conventional Commit header: $1" "$E_USAGE"
}

# require_work_branch owner/repo BRANCH — dies on the base or a shared branch: nothing is committed nor pushed there
# by an agent (git-push, run-check --work-branch)
require_work_branch() {
  local base
  base="$(conf_get "$1" base)"
  [ -n "$base" ] || base="$(gh repo view "$1" --json defaultBranchRef --jq .defaultBranchRef.name)"
  case "$2" in
    ""|"$base"|main|master|develop|production|staging) die "refusing ${2:-a detached HEAD}: a base or shared branch" "$E_POLICY" ;;
  esac
}

# thread_of owner/repo N THREAD_ID — dies unless the review thread belongs to that PR (a thread id is global: without
# this, a write gated on repo A could land on a thread of repo B)
thread_of() {
  local got
  [[ "$3" =~ ^[A-Za-z0-9_=-]+$ ]] || die "invalid thread id '$3'" "$E_USAGE"
  got="$(gh api graphql -f query='query($id:ID!){ node(id:$id){ ... on PullRequestReviewThread {
      pullRequest { number repository { nameWithOwner } } } } }' -F id="$3" \
    --jq '.data.node.pullRequest | "\(.repository.nameWithOwner)#\(.number)"' 2>/dev/null || true)"
  [ "$(printf '%s' "$got" | tr '[:upper:]' '[:lower:]')" = "$(printf '%s#%s' "$1" "$2" | tr '[:upper:]' '[:lower:]')" ] \
    || die "thread $3 does not belong to $1#$2 (it is on ${got:-an unknown PR})" "$E_POLICY"
}

# parse_attach [--attach FILE[#alt]]… — fills ATTACH (the values, for a dry run) and ATTACH_ARGS (gh's flags) from
# the trailing options of pr-comment, pr-open and pr-edit; dies on anything else, a missing file, a file that is a symlink (a symlinked folder on the way is the guard's job:
# it resolves the real path), a second
# `#`, a type gh cannot upload (images and videos only) or more than gh's 50 — checked before anything is sent, since
# gh publishes the uploads that succeeded even when another one fails. Empty arrays: expand with
# ${ATTACH_ARGS[@]+"${ATTACH_ARGS[@]}"} (bash 3.2 and set -u).
ATTACH=() ATTACH_ARGS=()
parse_attach() {
  local f
  while [ $# -gt 0 ]; do
    [ "$1" = "--attach" ] || die "unexpected argument '$1' (expected --attach FILE[#alt])" "$E_USAGE"
    [ -n "${2:-}" ] || die "--attach needs a file" "$E_USAGE"
    f="${2%%#*}"
    [ "${2#*#}" = "${2##*#}" ] || die "one '#' at most (FILE#alt): $2" "$E_USAGE"
    [ ! -L "$f" ] || die "attachment is a symlink: $f" "$E_USAGE"
    [ -f "$f" ] || die "attachment not found: $f" "$E_USAGE"
    case "$(printf '%s' "${f##*.}" | tr '[:upper:]' '[:lower:]')" in
      png|jpg|jpeg|gif|webp|svg|mp4|mov|webm) ;;
      *) die "gh only attaches images and videos (png jpg gif webp svg mp4 mov webm): $f" "$E_USAGE" ;;
    esac
    ATTACH+=("$2"); ATTACH_ARGS+=(--attach "$2"); shift 2
  done
  [ "${#ATTACH[@]}" -le 50 ] || die "gh attaches at most 50 files per command" "$E_USAGE"
  # not dry_run(): called this early it would mark the journal's script.call of a call that dies before its own check
  [ "${#ATTACH[@]}" -gt 0 ] && [ "$(grant "${REPO:-}" | jq -r .dry_run)" != "true" ] || return 0
  local v a b c
  v="$(gh --version 2>/dev/null | sed -n '1s/^gh version \([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\).*/\1/p' || true)"
  [ -n "$v" ] || return 0  # an unreadable version: gh answers for itself
  IFS=. read -r a b c <<<"$v"
  [ $((10#$a * 1000000 + 10#$b * 1000 + 10#$c)) -ge 2099000 ] \
    || die "--attach needs gh >= 2.99.0 (found $v): upgrade gh, or publish without the attachment"
}

# attach_json — the attachments as a JSON array (dry runs)
attach_json() {  # through stdin: a path starting with `-` is not taken for a jq option
  if [ "${#ATTACH[@]}" -eq 0 ]; then echo '[]'; else printf '%s\n' "${ATTACH[@]}" | jq -R . | jq -cs .; fi
}

# require_sources BODY_FILE REFS_FILE [WITHHELD_URL…] — dies unless the body links every Notion page, doc URL and Slack
# thread of the request (REFS_FILE: the run's refs.json, written by adorno-inputs/scripts/input-refs), each URL verbatim
# as a markdown link target `(url)`. A WITHHELD_URL (--withhold) is a doc link (kind url) of REFS_FILE not to publish:
# not required, and refused if the body still contains it; a Notion page, a Slack thread or a URL outside REFS_FILE is
# refused. GitHub issues go through `Fixes #N`, local files do not resolve on GitHub: neither is required.
require_sources() {
  local body="$1" refs="$2" urls u w skip missing=""
  shift 2
  [ -f "$refs" ] || die "--refs: file not found: $refs" "$E_USAGE"
  jq -e '(.refs | type) == "array" and all(.refs[]; (.kind != "notion" and .kind != "url" and .kind != "slack")
    or ((.url | type) == "string"))' "$refs" >/dev/null 2>&1 || die "--refs: not a refs.json from input-refs: $refs" "$E_USAGE"
  for w in "$@"; do
    jq -e --arg w "$w" 'any(.refs[]; .kind == "url" and .url == $w)' "$refs" >/dev/null \
      || die "--withhold: not a doc link (kind url) of $refs: $w" "$E_USAGE"
    ! grep -qF -- "$w" "$body" || die "--withhold: the body still contains a withheld link: $w" "$E_USAGE"
  done
  urls="$(jq -r '.refs[] | select(.kind == "notion" or .kind == "url" or .kind == "slack") | .url' "$refs")"
  while IFS= read -r u; do
    [ -n "$u" ] || continue
    skip=""
    for w in "$@"; do [ "$u" != "$w" ] || skip=1; done
    [ -n "$skip" ] || grep -qF -- "($u)" "$body" || missing="$missing $u"
  done <<<"$urls"
  [ -z "$missing" ] \
    || die "PR body misses the sources of the request, each as a markdown link [title](url) under ## Sources:$missing" \
      "$E_USAGE"
}

# require_reviews BODY_FILE — dies when the run folder BODY_FILE is in holds reviews and the body does not carry their
# up to date report (reviews.md, written by review-report): models, findings and outcomes go out with every PR.
require_reviews() {
  local body="$1" dir f found="" report
  dir="$(dirname "$body")"; report="$dir/reviews.md"
  for f in "$dir"/reviews/*.json "$dir"/review-log/*.json "$dir"/review-*/review-log/*.json; do
    [ -f "$f" ] || continue
    found=1
    [ -s "$report" ] || break
    case "$f" in */review-log/*) [ ! "$f" -nt "$report" ] || die "$report is older than the last review: run review-report again" "$E_USAGE" ;; esac
  done
  [ -n "$found" ] || return 0
  [ -s "$report" ] || die "this run has reviews but no $report: run review-report, then put it under ## Reviews" "$E_USAGE"
  [[ "$(cat "$body")" == *"$(cat "$report")"* ]] \
    || die "PR body misses the reviews of the run: copy $report as is under ## Reviews" "$E_USAGE"
}

# with_footer owner/repo FILE -> path of FILE, or of a copy with the repo's `reply_footer` appended
with_footer() {
  local footer out
  footer="$(conf_get "$1" reply_footer)"
  if [ -z "$footer" ]; then printf '%s' "$2"; return; fi
  out="$(work_dir)/footer-$$-$RANDOM.md"
  { cat "$2"; printf '\n\n%s\n' "$footer"; } >"$out"
  printf '%s' "$out"
}

# fetch_logged GIT_DIR REFSPEC… — fetch from origin, keeping in each ref's reflog the value it had before (a bare clone
# and refs/adorno keep none by default): after a rewrite, never_on_github needs it
fetch_logged() {
  local dir="$1"; shift
  git -C "$dir" -c core.logAllRefUpdates=always fetch --quiet origin "$@" >&2 \
    || { log "fetch failed: the workspace was not refreshed"; return 1; }
}

# never_on_github DIR REF [REF_PREFIX…] -> how many commits of DIR's HEAD are neither in REF (the branch as fetched from
# GitHub) nor in a value REF had before (its reflog: the branch was rewritten there), nor in a ref under REF_PREFIX.
# An expired or missing reflog only makes it count more.
never_on_github() {
  local dir="$1" ref="$2" log n; shift 2
  log="$(git -C "$dir" reflog show --format=%H "$ref" 2>/dev/null || true)"
  n="$(printf '%s' "$log" | grep -c . || true)"
  {
    printf 'HEAD\n^%s\n' "$ref"
    [ -z "$log" ] || printf '%s\n' "$log" | sed 's/^/^/'
    # the value before the oldest entry: the only trace of what a fresh clone held
    git -C "$dir" rev-parse --quiet --verify "$ref@{$n}^{commit}" 2>/dev/null | sed 's/^/^/' || true
    [ $# -eq 0 ] || git -C "$dir" for-each-ref --format='^%(objectname)' "$@"
  } | git -C "$dir" rev-list --count --ignore-missing --stdin
}

# workspace_clean_state DIR REF [REF_PREFIX…] -> dies if DIR has an operation in progress (rebase, merge…), uncommitted
# changes or commits that were never on GitHub (never_on_github), or if git cannot tell
workspace_clean_state() {
  local ahead gitdir op changes hint="push them (pr-push) or drop them first"
  gitdir="$(git -C "$1" rev-parse --absolute-git-dir)" && git -C "$1" cat-file -e 'HEAD^{commit}' \
    && changes="$(git -C "$1" status --porcelain --untracked-files=normal)" \
    || die "cannot read the state of workspace $1: nothing moved" "$E_POLICY"
  for op in rebase-merge rebase-apply sequencer MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD BISECT_LOG; do
    [ ! -e "$gitdir/$op" ] || die "workspace $1 has a git operation in progress ($op): finish or abort it first" "$E_POLICY"
  done
  [ -z "$changes" ] \
    || die "workspace $1 has uncommitted changes: commit or stash them first" "$E_POLICY"
  ahead="$(never_on_github "$@")"
  git -C "$1" merge-base --is-ancestor "$2" HEAD \
    || hint="the branch moved there too: rebase them onto $2, then pr-push, or drop them first"
  [ "$ahead" = "0" ] || die "workspace $1 has $ahead commit(s) not on GitHub: $hint" "$E_POLICY"
}

# work_dir -> a scratch folder private to this process (parallel runs never share files) and to you (mode 700):
# ~/.adorno/tmp/<pid>. It holds diffs, CI logs and payloads that the agent reads after the script exits, so it is not
# removed on exit; folders older than a day are.
work_dir() {
  local base d
  base="$(kit_home)/tmp"; d="$base/$$"
  if [ ! -d "$d" ]; then
    (umask 077; mkdir -p "$d")
    find "$base" -mindepth 1 -maxdepth 1 -type d -mtime +0 -exec rm -rf {} + 2>/dev/null || true
  fi
  printf '%s' "$d"
}
