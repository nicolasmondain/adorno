# shellcheck shell=bash
# shellcheck disable=SC2034,SC2154  # review-run and _run-agent supply the options and read meta, cost, why and tmp
# Shared by review-run (configured provider) and _run-agent (native Claude).
if [ -n "$base" ]; then
  # a commit, never an option: `--base --output=x` would make git diff write x
  [[ "$base" != -* ]] && commit="$(git -C "$dir" rev-parse --verify --quiet "$base^{commit}")" \
    || die "--base: not a commit '$base'" "$E_USAGE"
  # a fork's workspace carries pr-workspace's marker: untrusted even when the session forgets --untrusted
  [ ! -f "$(git -C "$dir" rev-parse --absolute-git-dir 2>/dev/null)/adorno-untrusted" ] || untrusted=1
fi

# the agent's rendered body: an agent file next to the skills (.claude/agents, the plugin's agents/), else its role
# skill (Codex)
root="$(cd "$ADORNO_GITHUB_DIR/../../.." && pwd)"
slug="adorno-${agent//:/-}"
[ "$agent" != agent:adorno ] || slug=adorno
body=""
for f in "$root/agents/$slug.md" "$ADORNO_GITHUB_DIR/../../$slug/SKILL.md"; do
  [ -f "$f" ] && { body="$f"; break; }
done
[ -n "$body" ] || die "unknown agent $agent: neither $root/agents/$slug.md nor the skill $slug" "$E_USAGE"

tmp="$(mktemp -d "$(work_dir)/headless.XXXXXXXX")"
trap '_journal_exit $? "$tmp"' EXIT
if [ -n "$base" ]; then
  git -C "$dir" diff --no-ext-diff --no-textconv "$commit...HEAD" -- >"$tmp/diff" 2>"$tmp/stderr" \
    || die "--dir/--base: git diff $base...HEAD failed in $dir: $(head -n 1 "$tmp/stderr")" "$E_USAGE"
fi

# Reviewers judge without the owner's memory: agent:review:memory and agent:adorno alone get it. The isolation is on
# the files, not on the brief: the vault, the run's folder, earlier runs, the profile and the voice cannot be read.
unsafe="" vault="" hidden=()
skills="$(cd "$root/skills" 2>/dev/null && pwd -P)" || skills=""
# hide PATH — nothing to do outside the worktree and the skills folder, the only roots a reviewer can read.
hide() {
  local path="$1"
  [ -e "$path" ] || return 0
  if [ -d "$path" ]; then path="$(cd "$path" && pwd -P)"
  else path="$(cd "$(dirname "$path")" && pwd -P)/$(basename "$path")"; fi
  [ "$path" != "$dir" ] || { unsafe=1; return 0; }
  case "$path/" in "$dir"/*|"${skills:-/dev/null}"/*) hidden+=("$path") ;; esac
}
if [ -n "$runner" ] || [[ "$agent" = agent:review:* && "$agent" != agent:review:memory ]]; then
  conf="${conf:-$(repo_conf "$REPO")}"
  dir="$(cd "$(git -C "$dir" rev-parse --show-toplevel)" && pwd -P)"
  vault="$(jq -r '.memory // empty | split("/")[:-2] | join("/")' <<<"$conf")"
  for path in "$dir/.agent-run" "${run_dir:-${folder:-}}" "$brief" "$spec" "${out:-}" "$vault" \
              "$skills/adorno-profile" "$skills/adorno-voice"; do
    [ -z "$path" ] || hide "$path"
  done
  # These names go into permission patterns.
  # shellcheck disable=SC1003  # a backslash, not an escaped quote
  for path in "$dir" "$skills" ${hidden[@]+"${hidden[@]}"}; do
    case "$path" in *'*'*|*'?'*|*'['*|*']'*|*'('*|*')'*|*'"'*|*'\'*) unsafe=1 ;; esac
  done
fi
# shortcut: the whole diff goes in the prompt, uncut; a diff past the runner's context comes back as `tokens` (after
# its retry): cut or split it when that happens on real PRs.
# With a vault or a private handoff, the session's brief and spec may quote notes: they go only to a runner whose
# provider the repo's models.memory_providers allows (the vault, the run's folder, .agent-run/, the profile and the
# voice stay denied to its CLI). Any other gets the acceptance criteria alone, and not even those when they name one.
private=""
if [ -n "$runner" ] && { has_memory "$conf" || memory_handoff; }; then
  model_provider "$runner" "$conf"
  [ "$MP_ALLOWED" = true ] || private=1
fi
criteria() {
  [ -n "$spec" ] || return 0
  awk '/^## / { on = ($0 ~ /^## Acceptance criteria[[:space:]]*$/); next } on' "$spec" >"$tmp/criteria"
  if grep -qE '/(rules|decisions)#' "$tmp/criteria" || { [ -n "$vault" ] && grep -qF "$vault" "$tmp/criteria"; }; then
    log "$runner: the acceptance criteria name a private note, not sent"
  elif grep -q '[^[:space:]]' "$tmp/criteria"; then
    printf '\n# Acceptance criteria\n\n'; cat "$tmp/criteria"
  fi
}
{
  printf '# Role: %s\n\n' "$agent"
  # the plugin's variable becomes its folder, so the runner finds the skills the body names (the token is split: the
  # Codex and Gemini copies of this script carry no plugin variable, tests/kit.test.sh)
  R="$root" T='${CLAUDE_''PLUGIN_ROOT}' awk 'NR == 1 && $0 == "---" { fm = 1; next } fm { if ($0 == "---") fm = 0; next }
    { while ((i = index($0, ENVIRON["T"])) > 0) $0 = substr($0, 1, i - 1) ENVIRON["R"] substr($0, i + length(ENVIRON["T"])) } 1' "$body"
  if [ -n "$private" ]; then criteria
  else
    printf '\n# Brief\n\n'; cat "$brief"
    [ -z "$spec" ] || { printf '\n# Spec\n\n'; cat "$spec"; }
  fi
  if [ -n "$base" ]; then
    printf '\n# Diff (`git diff %s...HEAD` in the worktree)\n\n```diff\n' "$base"; cat "$tmp/diff"; printf '```\n\n'
  fi
  if [ "$format" = review ]; then
    cat "$ADORNO_GITHUB_DIR/../references/review-prompt.md"
  else
    printf '\nReturn only the requested document in your response. Do not write files or publish anything.\n'
  fi
} >"$tmp/prompt"

if [ "$cli" = codex ]; then
  # A permission profile of our own, never -s read-only, which lets a command read every file of the user: only the
  # worktree, the skills, the system's tools and codex itself can be read, nothing written, no network.
  # approval_policy never: a refused command fails back to the model, never a prompt; --ignore-user-config: none of
  # the user's MCP servers, plugins or trusted projects (whose MCP commands run outside the sandbox); --ignore-rules:
  # no execpolicy rule widens a command.
  codex="$(command -v codex || true)"
  codex_dirs=()
  if [ -n "$codex" ]; then
    real="$(python3 -c 'import os, sys; print(os.path.dirname(os.path.realpath(sys.argv[1])))' "$codex")"
    if [ -f "$real/../codex-package.json" ] || [ -f "$real/../package.json" ]; then real="$(cd "$real/.." && pwd -P)"; fi
    codex_dirs=("$(dirname "$codex")" "$real")
  fi
  files="$(jq -nr --arg skills "$skills" --argjson codex "$(jq -nc '$ARGS.positional' --args -- ${codex_dirs[@]+"${codex_dirs[@]}"})" '
    ({":root": "deny", ":tmpdir": "deny", ":slash_tmp": "deny", ":minimal": "read"}
     + ([$codex[], $skills | select(. != "")] | map({(.): "read"}) | add)
     + ($ARGS.positional | map({(.): "deny"}) | add // {})
     | to_entries | map("\(.key | tojson)=\(.value | tojson)")) + ["\":workspace_roots\"={\".\"=\"read\"}"]
    | "permissions.adorno-review.filesystem={\(join(","))}"' --args -- ${hidden[@]+"${hidden[@]}"})"
  profile=(-c 'default_permissions="adorno-review"' -c "$files" -c 'permissions.adorno-review.network.enabled=false')
  argv=(codex exec "${profile[@]}" -c 'approval_policy="never"' --ignore-user-config --ignore-rules --ephemeral
        -C "$dir" -m "$model" -o "$tmp/last" -)
else
  # every claude runner, a fork's or not: --restricted loads no user, project or local setting file (a PR's hooks run
  # outside any sandbox, with the token in their environment) and keeps the file tools inside the worktree and
  # --add-dir, the skills the body names (rewritten to $root above); --tools: Read, Grep, Glob and nothing else, no
  # Bash (the diff may ask it to read ~/.aws or ~/.config/gh, and the answer goes to the runner's host); dontAsk
  # refuses what the allow list does not name, never a prompt; the deny rules hide the private paths from all three.
  settings="$(jq -nc '{autoMemoryEnabled: false} + if $ARGS.positional == [] then {} else
    {permissions: {deny: [$ARGS.positional[] | "Read(/\(.))", "Read(/\(.)/**)"]}} end' --args -- ${hidden[@]+"${hidden[@]}"})"
  # shellcheck disable=SC2054  # Read,Grep,Glob is one argument
  argv=(claude -p --output-format json --no-session-persistence --restricted --add-dir "${skills:-$root/skills}"
        --settings "$settings" --strict-mcp-config --permission-mode dontAsk --model "$model"
        --tools Read,Grep,Glob --allowedTools Read,Grep,Glob)
  [ -z "$effort" ] || argv+=(--effort "$effort")
fi
if [ "${ADORNO_DRY_RUN:-0}" = 1 ]; then
  jq -n --arg r "$runner" --arg c "$cli" --argjson b "$(wc -c <"$tmp/prompt" | tr -d ' ')" \
    '{dryRun: true, runner: $r, cli: $c, argv: $ARGS.positional, prompt_bytes: $b}' --args -- "${argv[@]}"
  exit 0
fi

# claude_env — in the CLI's subshell only: the worktree, the endpoint and its token (never an argument: env(1) would
# put it in argv); the caller's own Anthropic credentials never go to another host
claude_env() {
  # the token read before the unset: token_env may name ANTHROPIC_API_KEY itself
  local t=""; [ -z "$token_env" ] || t="${!token_env}"
  cd "$dir" || exit 1
  if [ -n "$base_url" ]; then unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN; export ANTHROPIC_BASE_URL="$base_url"; fi
  [ -z "$token_env" ] || export ANTHROPIC_AUTH_TOKEN="$t"
}
# codex_env — a home with the login only: the user's own would add their global AGENTS.md, so their profile, to the prompt.
login="${CODEX_HOME:-$HOME/.codex}/auth.json"
codex_env() {
  mkdir -p "$tmp/codex"
  [ ! -f "$login" ] || ln -sf "$login" "$tmp/codex/auth.json"
}
# codex_isolated — ask the sandbox itself before anything is sent: the worktree is readable, a witness file outside it
# and every hidden path are not. A codex without permission profiles fails here.
codex_isolated() {
  local rc=0
  echo witness >"$tmp/witness"
  # shellcheck disable=SC2016  # expanded by the sandboxed shell
  CODEX_HOME="$tmp/codex" codex sandbox "${profile[@]}" -P adorno-review -C "$dir" /bin/sh -c '
    ls . >/dev/null 2>&1 || exit 41
    for path; do if ls "$path" >/dev/null 2>&1 && head -c 1 "$path" >/dev/null 2>&1; then exit 40; fi
      if [ -d "$path" ] && ls "$path" >/dev/null 2>&1; then exit 40; fi; done
    exit 42' sh "$tmp/witness" "$brief" ${vault:+"$vault"} ${hidden[@]+"${hidden[@]}"} >/dev/null 2>&1 </dev/null || rc=$?
  [ "$rc" = 42 ]
}
# tree PID -> the PIDs below it, deepest first
tree() { local c; for c in $(pgrep -P "$1" 2>/dev/null); do tree "$c"; echo "$c"; done; }
# run_cli — the CLI in its own process group, the prompt on stdin; past --timeout (no timeout(1) on macOS) its group
# and every process below it are killed. Sets rc, and timed_out=1 when it was killed.
run_cli() {
  local pid start pids
  rc=0 timed_out=""
  set -m
  (
    # Neither a Claude session grant nor a sessionless terminal grant may follow the child CLI.
    unset CLAUDE_CODE_SESSION_ID
    export ADORNO_LEVEL=L0
    if [ "$cli" = codex ]; then export CODEX_HOME="$tmp/codex"; else claude_env; fi
    exec "${argv[@]}"
  ) <"$tmp/prompt" >"$tmp/stdout" 2>"$tmp/stderr" & pid=$!
  set +m
  start=$SECONDS
  # stderr off for the watchdog only: bash's own job notice ("Terminated: 15") of a killed CLI
  {
    while kill -0 "$pid" 2>/dev/null; do
      if [ $((SECONDS - start)) -ge "$timeout" ]; then
        timed_out=1
        pids="$(tree "$pid")"
        # shellcheck disable=SC2086  # one PID per word
        kill -TERM -- "-$pid" "$pid" $pids 2>/dev/null || true
        sleep 1
        # shellcheck disable=SC2086
        kill -KILL -- "-$pid" "$pid" $pids 2>/dev/null || true
        break
      fi
      sleep 0.2
    done
    wait "$pid" || rc=$?
  } 2>/dev/null
  # A refreshed login written over the link would leave the user's own one revoked.
  if [ "$cli" = codex ] && [ -f "$tmp/codex/auth.json" ] && [ ! -L "$tmp/codex/auth.json" ]; then
    (umask 077; cp "$tmp/codex/auth.json" "$login")
  fi
}
# Native diagnostics may echo credentials. Only the review-run contract includes a first line.
reason() {
  local text line
  text="$(cat "$tmp/stderr" "$tmp/stdout")"
  if grep -qiE 'rate.?limit|too many requests|(^|[^0-9])429([^0-9]|$)' <<<"$text"; then echo "rate limit"
  elif grep -qiE 'context.?(length|window)|too many tokens|maximum context|token limit' <<<"$text"; then echo tokens
  elif [ -z "$runner" ]; then echo "error: exit $rc"
  else
    line="$(grep -v '^[[:space:]]*$' <<<"$text" | head -n 1 | tr -d '\000-\037' | cut -c 1-200 || true)"
    echo "error: ${line:-exit $rc}"
  fi
}
# answer FILE -> a JSON string for documents, or {verdict, findings} for reviews (the entire message or its last
# fenced json block). Empty documents and invalid reviews are retried.
SHAPE='if length == 1 and (.[0] | type) == "object" then .[0] else error end
  | if (.verdict | IN("pass", "fix", "block")) and (.findings | type) == "array"
       and all(.findings[]; (.severity | IN("blocker", "major", "minor", "question")) and (.title | type) == "string")
    then {verdict, findings} else error end'
answer() {
  [ -s "$1" ] || return 1
  if [ "$format" != review ]; then
    if [ "$format" = plan ]; then
      # The parser may quote model output. Keep that out of logs and the failed marker.
      "$ADORNO_GITHUB_DIR/../../adorno-run-plan/scripts/plan-next" --check - <"$1" >/dev/null 2>&1 || return 1
    fi
    jq -Rse 'select(test("\\S"))' "$1"
    return
  fi
  jq -cs "$SHAPE" "$1" 2>/dev/null && return
  awk '/^```json[[:space:]]*$/ { b = ""; inb = 1; next } inb && /^```[[:space:]]*$/ { last = b; inb = 0; next }
       inb { b = b $0 "\n" } END { printf "%s", last }' "$1" | jq -cs "$SHAPE" 2>/dev/null
}

# unwrap — claude's envelope on stdout: its answer to LAST, its cost and usage to $meta; an is_error envelope becomes
# a failed run, its text where reason() reads it. Not an envelope: left as is (a CLI error, or invalid json).
unwrap() {
  jq -se 'length == 1 and (.[0] | type == "object" and (.result | type == "string"))' "$tmp/stdout" >/dev/null 2>&1 || return 0
  meta="$(jq -c '
    ((.modelUsage | objects) // {} | with_entries(select(.value | type == "object"))) as $u
    | def sum(k): [$u[] | .[k] | numbers] | add // 0;
    (if $u == {} then {} else {usage: {model: ($u | to_entries | max_by(.value.outputTokens // 0) | .key),
       input: sum("inputTokens"), output: sum("outputTokens"),
       cache_read: sum("cacheReadInputTokens"), cache_write: sum("cacheCreationInputTokens")}} end)
    + (if (.total_cost_usd | type == "number" and . >= 0 and isfinite)
       then {cost_usd: .total_cost_usd} else {} end)' "$tmp/stdout")"
  jq '.cost_usd // empty' <<<"$meta" >>"$tmp/costs"
  if [ "$(jq -r '.is_error == true' "$tmp/stdout")" = true ]; then
    jq -r '"\(.result // .subtype // "") \(.api_error_status // "")"' "$tmp/stdout" >"$tmp/stderr"
    : >"$tmp/stdout"; [ "$rc" != 0 ] || rc=1
    return 0
  fi
  jq -j '.result' "$tmp/stdout" >"$tmp/last"
}

why="" meta="{}" attempt=0
: >"$tmp/answer"
: >"$tmp/costs"
# A retry belongs to the same delegation. The journal gets identities and outcome, never the prompt or raw stderr.
agent_id="headless-$$-$RANDOM"
about="$(jq -cn --arg id "$agent_id" --arg a "$slug" --arg c "$cli" --arg m "$model" \
  '{agent:{id:$id,type:$a},tool:$c,model:$m}')"
scope=()
[ -z "$run_id" ] || scope=(--run "$run_id")
journal_event agent.spawn "$about" ${scope[@]+"${scope[@]}"}
headless_exit() {
  local failed=false
  if [ "$1" != 0 ] || [ -n "$why" ]; then failed=true; fi
  journal_event agent.return "$(jq --argjson failed "$failed" '. + {error:$failed}' <<<"$about")" \
    --actor "agent:$agent_id" ${scope[@]+"${scope[@]}"}
  _journal_exit "$1" "$tmp"
}
trap 'headless_exit $?' EXIT
if [ -n "$untrusted" ] && [ "$cli" = codex ]; then
  why=untrusted
elif [ -n "$runner" ] && [ -n "$unsafe" ]; then
  why="isolation unavailable"
  log "$agent: a private folder is the worktree itself, or a path has a character of a permission pattern"
elif ! command -v "$cli" >/dev/null 2>&1; then
  why="missing cli"
elif [ "$cli" = codex ] && { codex_env; ! codex_isolated; }; then
  why="isolation unavailable"
  log "$runner: this codex cannot keep its commands inside the worktree"
elif [ -n "$token_env" ] && [ -z "${!token_env:-}" ]; then
  why="token_env not set"
  log "$runner: \$$token_env is not set in this environment"
else
  for attempt in 1 2; do
    rm -f "$tmp/last"; meta="{}"
    run_cli
    [ "$cli" = codex ] || unwrap
    if [ -n "$timed_out" ]; then why=timeout
    elif [ "$rc" != 0 ]; then why="$(reason)"
    elif answer "$tmp/last" >"$tmp/answer"; then why=""; break
    elif [ "$format" = plan ]; then why="invalid plan"
    else why="invalid json"; fi
    log "${runner:-$agent}, attempt $attempt: $why"
  done
fi
cost="$(jq -s 'if length > 0 then {cost_usd: add} else {} end' "$tmp/costs")"
