#!/usr/bin/env bash
# Tests for bin/kit: validation, conf, install / uninstall into throwaway git repos and a throwaway home.
# Never touches your real home, your personal layer or dist/. Usage: tests/kit.test.sh
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"; trap 'chmod -R u+w "$TMP" 2>/dev/null; rm -rf "$TMP"' EXIT
# python3 with PyYAML runs bin/kit directly; else uv, keeping its real cache (the throwaway HOME would hide it).
# Both by absolute path: the doctor section puts fake python3 and uv first in PATH.
if python3 -c 'import yaml' 2>/dev/null; then KIT=("$(python3 -c 'import sys; print(sys.executable)')" "$ROOT/bin/kit")
elif command -v uv >/dev/null 2>&1; then
  UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir 2>/dev/null)}"; export UV_CACHE_DIR
  KIT=("$(command -v uv)" run --quiet --script "$ROOT/bin/kit")
else echo "needs python3 with PyYAML, or uv" >&2; exit 1; fi
export HOME="$TMP/home" ADORNO_HOME="$TMP/home/.adorno" ADORNO_LOCAL="$TMP/local"
mkdir -p "$HOME"
git config --global user.email t@t 2>/dev/null; git config --global user.name t 2>/dev/null

pass=0 fail=0
ok() { pass=$((pass + 1)); printf '  ok   %s\n' "$1"; }
ko() { fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; [ -z "${2:-}" ] || printf '       %s\n' "$2"; }
expect_exit() {
  local code="$1" name="$2"; shift 3
  out="$("$@" 2>"$TMP/err" </dev/null)"; got=$?
  if [ "$got" = "$code" ]; then ok "$name"; else ko "$name" "exit $got, want $code: $(tail -c 400 "$TMP/err")"; fi
}
expect_jq() { if jq -e "$2" >/dev/null 2>&1 <<<"$out"; then ok "$1"; else ko "$1" "$2 on: $(head -c 300 <<<"$out")"; fi; }
check() { if eval "$2"; then ok "$1"; else ko "$1" "$2"; fi; }

# a personal layer: the template, with a workspace pointing at our throwaway code folder
cp -r "$ROOT/local.example" "$ADORNO_LOCAL"
mkdir -p "$TMP/code/acme"
sed -i.bak "s#~/code/acme#$TMP/code/acme#" "$ADORNO_LOCAL/adorno.yaml" && rm -f "$ADORNO_LOCAL/adorno.yaml.bak"
mkrepo() {  # mkrepo DIR owner/repo
  git init -q -b main "$1"; git -C "$1" remote add origin "git@github.com:$2.git"
  git -C "$1" commit -q --allow-empty -m init
}
mkrepo "$TMP/code/acme/app" acme/app
mkrepo "$TMP/code/acme/web" acme/web
mkrepo "$TMP/code/acme/both" acme/both
mkrepo "$TMP/code/acme/own" acme/own

echo "check and conf"
expect_exit 0 "public check" -- env ADORNO_LOCAL="$TMP/none" "${KIT[@]}" check
expect_exit 0 "check with the template layer" -- "${KIT[@]}" check
expect_exit 0 "conf of a repo" -- "${KIT[@]}" conf acme/app
expect_jq "rules_dir from the repo" '.rules_dir == ".agents/rules"'
expect_jq "workspace and exact entry resolved, deny lists accumulated" \
  '(.scopes | index("workspace:acme")) != null and (.scopes | index("repos:acme/app")) != null and (.permissions.claude.deny | index("Bash(gh pr merge:*)")) != null'
expect_jq "commit_skill and pr_skill: repo override over the public defaults" \
  '.commit_skill == "/acme-commit" and .pr_skill == "/acme-pr"'
expect_exit 0 "conf, case-insensitive" -- "${KIT[@]}" conf ACME/App
expect_exit 0 "a repo found under a workspace path is declared" -- "${KIT[@]}" conf acme/web
expect_jq "rules_dir from public defaults" '.rules_dir == ".claude/rules"'
expect_jq "no override: the public defaults adorno-commit and adorno-pr-open" \
  '.commit_skill == "adorno-commit" and .pr_skill == "adorno-pr-open"'
expect_exit 1 "an undeclared repo" -- "${KIT[@]}" conf nobody/repo
"${KIT[@]}" list 2>"$TMP/err" | head -n 1 >/dev/null
check "kit list | head: no traceback" '! grep -q Traceback "$TMP/err"'
check "no workflow puts the request in input-refs' command line" '! grep -rn --exclude=input-refs "input-refs [\"'\''\$]" "$ROOT/src"'
check "the challenge gate's grid lives in one file under src/" '[ "$(grep -rl "No admissible default" "$ROOT/src" | wc -l)" -eq 1 ]'
check "source instructions use the configured rules folder" '! grep -rhF ".claude/rules" "$ROOT/src" | grep -v rules_dir'
for f in workflows/pr/ship.md workflows/pr/review.md skills/adorno-run-plan/SKILL.md; do
  check "$f starts runner runs through review-run" 'grep -q "scripts/review-run" "$ROOT/src/$f"'
done
for f in ci/red feature/build feature/refactor issue/fix review/received review/requested pr/review pr/ship; do
  check "workflows/$f.md: --review-panel names the runners" 'grep -q "^\`--review-panel.*runners of \`models.runners\`" "$ROOT/src/workflows/$f.md"'
done

bad() {  # bad NAME YAML-APPENDED — the layer with YAML appended must fail check with a message
  mkdir -p "$TMP/bad"
  printf 'owner: {name: T, github: t, language: fr}\nrepos:\n%s\n' "$2" >"$TMP/bad/adorno.yaml"
  out="$(ADORNO_LOCAL="$TMP/bad" "${KIT[@]}" check 2>&1)"; got=$?
  rm -rf "$TMP/bad"
  if [ "$got" != 0 ] && grep -q "$3" <<<"$out"; then ok "$1"; else ko "$1" "exit $got: $(tail -c 300 <<<"$out")"; fi
}
echo "personal memory"
layer="$TMP/memory-layer"; vault="$TMP/test vault"; mh="$TMP/memory-home"
mkdir -p "$TMP/project-memory" "$mh" "$layer/src/instructions" "$vault/profile" "$vault/private" "$vault/repos/app" "$vault/repos/team"
vault="$(cd "$vault" && pwd -P)"
memkit=(env HOME="$mh" ADORNO_LOCAL="$layer" ADORNO_HOME="$mh/.adorno" "${KIT[@]}")
printf 'owner: {memory: "../test vault", memory_push: false}\nrepos:\n  acme/app: {}\n  acme/docs: {memory_dir: team}\n' >"$layer/adorno.yaml"
printf 'OWNER_FIXTURE\n' >"$vault/profile/owner.md"
printf 'EXTRA_INSTRUCTION\n' >"$layer/src/instructions/30-extra.md"
for name in engineering-types engineering-scale personality process people voice; do
  printf -- '- **Memory rule** for %s.\n' "$name" >"$vault/profile/$name.md"
done
printf 'NEVER_INSTALL\n' >"$vault/private/hidden.md"
cp "$vault/private/hidden.md" "$vault/profile/product.md"
expect_exit 0 "install a memory profile in a project" -- "${memkit[@]}" install "$TMP/project-memory" --targets claude
check "project profile" 'cmp "$vault/profile/people.md" "$TMP/project-memory/.claude/skills/adorno-profile/references/people.md"'
legacy="$TMP/legacy-layer/src"
mkdir -p "$legacy/skills/adorno-profile/references" "$legacy/skills/adorno-voice/references" "$TMP/project-legacy"
cp -r "$layer/src/instructions" "$legacy/"
cp "$vault/profile/owner.md" "$legacy/instructions/20-owner.md"
cp "$vault/profile/process.md" "$vault/profile/product.md" "$legacy/skills/adorno-profile/references/"
cp "$vault/profile/voice.md" "$legacy/skills/adorno-voice/references/"
printf 'owner:\n' >"$TMP/legacy-layer/adorno.yaml"
expect_exit 0 "empty YAML owner keeps a legacy layer valid" -- env ADORNO_LOCAL="$TMP/legacy-layer" "${KIT[@]}" check
expect_exit 0 "memory lookup with an empty YAML owner" -- env ADORNO_LOCAL="$TMP/legacy-layer" "${KIT[@]}" conf --memory
expect_jq "no configured memory for an empty YAML owner" '. == null'
expect_exit 0 "install an equivalent local profile" -- env ADORNO_LOCAL="$TMP/legacy-layer" "${KIT[@]}" install "$TMP/project-legacy" --targets claude
check "same summary and instruction bytes" 'cmp "$TMP/project-legacy/AGENTS.md" "$TMP/project-memory/AGENTS.md"'
check "legacy product reference preserved" 'cmp "$vault/profile/product.md" "$TMP/project-legacy/.claude/skills/adorno-profile/references/product.md"'
expect_exit 0 "install a memory profile globally" -- "${memkit[@]}" install --global --targets claude,codex
expect_exit 0 "reinstall the same profile" -- "${memkit[@]}" install --global --targets claude,codex
check "summary installed once before other local instructions" \
  '[ "$(grep -E "OWNER_FIXTURE|EXTRA_INSTRUCTION" "$mh/.claude/CLAUDE.md")" = "$(printf "OWNER_FIXTURE\nEXTRA_INSTRUCTION")" ]'
for skills in "$mh/.claude/skills" "$mh/.agents/skills"; do
  refs="$skills/adorno-profile/references"
  for name in engineering-types engineering-scale personality process people; do
    check "memory: $name" 'cmp "$vault/profile/$name.md" "$refs/$name.md"'
  done
  check "voice goes to its own skill" 'cmp "$vault/profile/voice.md" "$skills/adorno-voice/references/voice.md"'
  check "only the five profile references" '[ "$(find "$refs" -type f | wc -l)" -eq 5 ]'
done
expect_exit 0 "rules from installed references" -- "$skills/adorno-learn/scripts/learn-rules" --dir "$refs"
expect_jq "rule ids come from the installed profile" 'length == 5 and any(.[]; .id == "people#memory-rule")'
check "neither private notes nor other files are installed" '! grep -rFq NEVER_INSTALL "$mh" "$TMP/project-memory"'
check "the fallback registry has no private paths" '! grep -Fq "$vault" "$skills/adorno-github/repos.json"'
expect_exit 0 "conf of a repo with memory" -- "${memkit[@]}" conf acme/app
expect_jq "default branch and repo directory" ".owner.memory_branch == \"memory\" and .memory == \"$vault/repos/app\""
expect_jq "the push opt-out survives resolution" '.owner.memory_push == false'
check "installed registry keeps the opt-out" 'jq -e ".defaults.owner.memory_push == false" "$mh/.adorno/registry.json" >/dev/null'
expect_exit 0 "conf with an override" -- "${memkit[@]}" conf acme/docs
expect_jq "memory_dir selects the folder" ".memory == \"$vault/repos/team\""
for path in /absolute ../x nested/x . .. '""' null; do
  bad "invalid memory_dir $path" $'  ghost/repo:\n    memory_dir: '"$path" "memory_dir"
done
cp "$mh/.adorno/registry.json" "$TMP/registry-before"
reject_memory() {
  local reason="$1" diagnostic="$2" dest
  dest="$(mktemp -d "$TMP/rejected.XXXXXX")"
  expect_exit 1 "check rejects $reason" -- "${memkit[@]}" check
  grep -Fq "$diagnostic" "$TMP/err" || ko "check names $diagnostic" "$(cat "$TMP/err")"
  expect_exit 1 "install rejects $reason" -- "${memkit[@]}" install "$dest" --targets claude
  grep -Fq "$diagnostic" "$TMP/err" || ko "install names $diagnostic" "$(cat "$TMP/err")"
  if [ -z "$(ls -A "$dest")" ] && cmp "$TMP/registry-before" "$mh/.adorno/registry.json"; then
    ok "$reason leaves destination and registry untouched"
  else ko "$reason modified the destination or registry"; fi
}
for target in instructions/20-owner.md skills/adorno-profile/references/process.md skills/adorno-voice/references/voice.md; do
  mkdir -p "$layer/src/$(dirname "$target")"; touch "$layer/src/$target"
  reject_memory "conflicting profile: $target" "remove one"
  rm "$layer/src/$target"
done
for link in "$vault/private/hidden.md" "$layer/adorno.yaml" "$TMP/dangling"; do
  ln -sf "$link" "$vault/profile/voice.md"
  reject_memory "a linked reference" "$vault/profile/voice.md"
done
rm "$vault/profile/voice.md"; mkfifo "$vault/profile/voice.md"
reject_memory "a special file" "$vault/profile/voice.md"
mv "$vault/profile" "$vault/saved"; ln -s private "$vault/profile"
reject_memory "a linked profile" "$vault/profile"
rm "$vault/profile"
reject_memory "a missing profile" "$vault/profile"
printf 'owner: {memory: missing}\n' >"$layer/adorno.yaml"
reject_memory "a missing root" "/missing"
mkdir "$TMP/public"
expect_exit 0 "public-only bypasses broken private configuration" -- "${memkit[@]}" install "$TMP/public" --public-only --targets claude
check "no public profile" '[ ! -e "$TMP/public/.claude/skills/adorno-profile/references" ]'
for branch in HEAD '@{-1}' 'a..b' '-option' ''; do
  printf 'owner: {memory_branch: "%s"}\n' "$branch" >"$layer/adorno.yaml"
  reject_memory "invalid memory branch: $branch" "owner.memory_branch"
done
for value in '"false"' null 0; do
  printf 'owner: {memory_push: %s}\n' "$value" >"$layer/adorno.yaml"
  reject_memory "non-boolean memory_push: $value" "owner.memory_push"
done
printf 'owner: {memory_branch: notes/team, memory_push: true}\n' >"$layer/adorno.yaml"
expect_exit 0 "valid memory branch" -- "${memkit[@]}" check

echo "validation"
bad "unknown preset" $'  ghost/repo:\n    use: [nope]' "unknown preset 'nope'"
bad "bad level" $'  ghost/repo:\n    max_level: L9' "max_level must be one of"
bad "bad ponytail level" $'  ghost/repo:\n    ponytail: max' "ponytail must be one of"
bad "bad qa_depth" $'  ghost/repo:\n    qa_depth: max' "qa_depth must be one of"
for path in /absolute ../x nested/../rules '""' '[]' null; do
  bad "invalid rules_dir $path" $'  ghost/repo:\n    rules_dir: '"$path" "rules_dir must be a relative path"
done
OKP="$TMP/okp"; mkdir -p "$OKP"
for level in lite ultra; do
  printf 'owner: {name: T, github: t, language: fr}\nrepos:\n  ghost/repo:\n    ponytail: %s\n' "$level" >"$OKP/adorno.yaml"
  expect_exit 0 "ponytail: $level is accepted" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" check
done
bad "a commit_skill that is not a name" $'  ghost/repo:\n    commit_skill: [a, b]' "commit_skill must be a skill or command name"
bad "a pr_skill with a shell command" $'  ghost/repo:\n    pr_skill: "gh pr create"' "pr_skill must be a skill or command name"
bad "unknown notion_spec step" $'  ghost/repo:\n    notion_spec: {merged: {Lifecycle: Done}}' "unknown step 'merged'"
bad "non-scalar notion_spec value" $'  ghost/repo:\n    notion_spec: {start: {Lifecycle: [a, b]}}' "must be a string, a number, a boolean or null"
bad "unknown notion_spec placeholder" $'  ghost/repo:\n    notion_spec: {pr_opened: {PR: "{{pr-url}}"}}' "unknown placeholder"
bad "pr_url before the PR" $'  ghost/repo:\n    notion_spec: {start: {PR: "{{pr_url}}"}}' "only exists once the PR is open"
bad "after_pr that is not a list" $'  ghost/repo:\n    after_pr: {skill: /x}' "after_pr must be a list"
bad "an after_pr skill with a shell command" $'  ghost/repo:\n    after_pr: [{skill: "npm publish", workflows: [workflow:issue:fix]}]' "after_pr\[0\].skill must be a skill or command name"
bad "an after_pr entry without workflows" $'  ghost/repo:\n    after_pr: [{skill: /x}]' "workflows must be a non-empty list of workflow ids"
bad "an after_pr workflow that is not an id" $'  ghost/repo:\n    after_pr: [{skill: /x, workflows: [issue-fix]}]' "workflows must be a non-empty list of workflow ids"
bad "an unknown after_pr need" $'  ghost/repo:\n    after_pr: [{skill: /x, workflows: [workflow:issue:fix], needs: slack}]' "needs must be one of notion"
bad "an unknown after_pr key" $'  ghost/repo:\n    after_pr: [{skill: /x, workflows: [workflow:issue:fix], when: always}]' "unknown key 'when'"
bad "an after_pr workflow that does not exist" $'  ghost/repo:\n    after_pr: [{skill: /x, workflows: [workflow:issue:fixx]}]' "unknown workflow 'workflow:issue:fixx'"
bad "the same after_pr skill twice" $'  ghost/repo:\n    after_pr: [{skill: /x, workflows: [workflow:issue:fix]}, {skill: /x, workflows: [workflow:feature:build]}]' "list several workflows in one entry"
bad "an after_pr entry that is not a mapping" $'  ghost/repo:\n    after_pr: [x]' "after_pr\[0\] must be a mapping"
bad "an after_pr entry with no workflow" $'  ghost/repo:\n    after_pr: [{skill: /x, workflows: []}]' "workflows must be a non-empty list of workflow ids"
bad "an after_pr entry without skill" $'  ghost/repo:\n    after_pr: [{workflows: [workflow:issue:fix]}]' "after_pr\[0\].skill must be a skill or command name"
bad "a commit_skill with a trailing newline" $'  ghost/repo:\n    commit_skill: "adorno-commit\\n"' "commit_skill must be a skill or command name"
bad "an empty setup_skill" $'  ghost/repo:\n    setup_skill: ""' "setup_skill must be a skill or command name"
bad "a pr_skill with a path" $'  ghost/repo:\n    pr_skill: "../x"' "pr_skill must be a skill or command name"
bad "unknown denied action" $'  ghost/repo:\n    permissions: {deny: [merge]}' "unknown action 'merge'"
bad "max_usd that is not a mapping" $'  ghost/repo:\n    max_usd: 10' "max_usd must be off or a mapping"
bad "max_usd for an unknown workflow" $'  ghost/repo:\n    max_usd: {workflow:pr:nope: 5}' "max_usd: unknown workflow 'workflow:pr:nope'"
bad "a negative max_usd" $'  ghost/repo:\n    max_usd: {workflow:pr:review: -1}' "max_usd.workflow:pr:review must be a number > 0 or off"
bad "a boolean max_usd" $'  ghost/repo:\n    max_usd: {workflow:pr:review: true}' "max_usd.workflow:pr:review must be a number > 0 or off"
bad "a string max_usd" $'  ghost/repo:\n    max_usd: {workflow:pr:review: "10"}' "max_usd.workflow:pr:review must be a number > 0 or off"
bad "max_usd: on" $'  ghost/repo:\n    max_usd: on' "max_usd must be off or a mapping"
bad "off written as a key" $'  ghost/repo:\n    max_usd: {off: true}' "max_usd: \`off\` is a value, not a key"
printf 'owner: {name: T, github: t, language: fr}\nrepos:\n  ghost/repo:\n    max_usd: {workflow:pr:review: 2.5}\n' >"$OKP/adorno.yaml"
expect_exit 0 "max_usd: a decimal cap is accepted" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" check
printf 'owner: {name: T, github: t, language: fr}\nrepos:\n  ghost/repo:\n    max_usd: off\n  ghost/half:\n    max_usd: {workflow:pr:review: off}\n' >"$OKP/adorno.yaml"
expect_exit 0 "max_usd: off, for a repo or for one workflow, is accepted" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" check
expect_exit 0 "conf of a repo whose cap is off" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" conf ghost/repo
expect_jq "... no cap left, repos.yaml's defaults included" '.max_usd == false'
expect_exit 0 "conf of a repo with one workflow off" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" conf ghost/half
expect_jq "... that workflow off, the other defaults kept" \
  '.max_usd["workflow:pr:review"] == false and .max_usd["workflow:review:requested"] == 30'
expect_exit 0 "conf of a repo, with the public cost caps" -- "${KIT[@]}" conf acme/app
expect_jq "... max_usd merged from repos.yaml's defaults" \
  '.max_usd["workflow:review:requested"] == 30 and .max_usd["workflow:pr:review"] == 10'
expect_exit 0 "conf of a repo with its own cap" -- "${KIT[@]}" conf acme/docs
expect_jq "... its cap over the default, the other workflows kept" \
  '.max_usd["workflow:pr:review"] == 5 and .max_usd["workflow:review:requested"] == 30'
bad "review that is not a mapping" $'  ghost/repo:\n    review: [deep]' "review must be a mapping"
bad "an unknown key under review" $'  ghost/repo:\n    review: {models: [deep]}' "review: unknown key 'models'"
bad "a review panel that is not a list" $'  ghost/repo:\n    review: {panel: deep}' "review.panel must be a list of tiers"
bad "an unknown tier in a review panel" $'  ghost/repo:\n    review: {panel: [deep, huge]}' "review.panel: 'huge' is not a tier (tiers are fast, balanced, deep, frontier)"
bad "inherit in a review panel" $'  ghost/repo:\n    review: {panel: [inherit]}' "review.panel: 'inherit' is not a tier"
bad "review agents that are not a list" $'  ghost/repo:\n    review: {agents: agent:review:code}' "review.agents must be a list of review agents"
bad "an unknown review agent" $'  ghost/repo:\n    review: {agents: [agent:review:nope]}' "review.agents names unknown agent 'agent:review:nope'"
bad "a review agent outside the review family" $'  ghost/repo:\n    review: {agents: [agent:feat:back]}' "review.agents: 'agent:feat:back' is not a review agent"
bad "agent:review:impact in review agents" $'  ghost/repo:\n    review: {agents: [agent:review:impact]}' "review.agents: 'agent:review:impact' is not a review agent"
bad "review workflows that are not a mapping" $'  ghost/repo:\n    review: {workflows: [workflow:pr:ship]}' "review.workflows must be a mapping of workflow ids"
bad "an unknown workflow under review" $'  ghost/repo:\n    review: {workflows: {workflow:pr:nope: {panel: [deep]}}}' "review.workflows: unknown workflow 'workflow:pr:nope'"
bad "an unknown key under a review workflow" $'  ghost/repo:\n    review: {workflows: {workflow:pr:ship: {agents: []}}}' "review.workflows.workflow:pr:ship: unknown key 'agents' (known: panel)"
bad "a review workflow entry that is not a mapping" $'  ghost/repo:\n    review: {workflows: {workflow:pr:ship: [deep]}}' "review.workflows.workflow:pr:ship must be a mapping"
bad "an unknown tier in a workflow's review panel" $'  ghost/repo:\n    review: {workflows: {workflow:pr:ship: {panel: [inherit]}}}' "review.workflows.workflow:pr:ship.panel: 'inherit' is not a tier"
printf 'owner: {name: T, github: t, language: fr}\ndefaults:\n  review:\n    panel: [deep, balanced]\n    workflows: {workflow:feature:build: {panel: [deep, balanced, frontier]}, workflow:pr:review: {panel: [fast]}}\npresets:\n  rv: {review: {agents: [agent:review:code]}}\nrepos:\n  ghost/repo:\n    use: [rv]\n    review: {workflows: {workflow:pr:review: {panel: []}}}\n' >"$OKP/adorno.yaml"
expect_exit 0 "review in defaults, a preset and a repo is accepted" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" check
expect_exit 0 "conf of a repo with a review panel" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" conf ghost/repo
expect_jq "... review resolved: panel and agents kept, the repo's workflow list replaces the default one" \
  '.review.panel == ["deep","balanced"] and .review.agents == ["agent:review:code"]
   and .review.workflows["workflow:feature:build"].panel == ["deep","balanced","frontier"]
   and .review.workflows["workflow:pr:review"].panel == []'
bad "a runner with an unknown cli" $'  ghost/repo:\n    models: {runners: {gem: {cli: gemini, model: m}}}' "runners.gem.cli must be one of claude, codex"
bad "a runner without model" $'  ghost/repo:\n    models: {runners: {astra: {cli: codex}}}' "runners.astra needs .model."
bad "a runner on plain http" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, base_url: "http://llm.example"}}}' "runners.ds.base_url must be https://host"
bad "a runner token_env that is not a model key" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, token_env: GH_TOKEN}}}' "runners.ds.token_env must name a model key variable"
bad "a literal key in a runner" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, api_key: sk-x}}}' "runners.ds.api_key: never put a key here"
bad "a literal token in a runner" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, auth_token: x}}}' "runners.ds.auth_token: never put a key here"
bad "an unknown runner key" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, effort: high}}}' "runners.ds: unknown key 'effort'"
bad "a runner named after a tier" $'  ghost/repo:\n    models: {runners: {deep: {cli: codex, model: m}}}' "runners.deep: 'deep' is a tier"
bad "a runner name with an uppercase letter" $'  ghost/repo:\n    models: {runners: {Astra: {cli: codex, model: m}}}' "runners.Astra: a runner name is lowercase"
bad "a runner base_url without token_env" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, base_url: "https://llm.example"}}}' "runners.ds: .base_url. and .token_env. go together, .token_env. is missing"
bad "a runner token_env without base_url" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, token_env: OPENROUTER_API_KEY}}}' "runners.ds: .base_url. and .token_env. go together, .base_url. is missing"
bad "base_url on a codex runner" $'  ghost/repo:\n    models: {runners: {astra: {cli: codex, model: m, base_url: "https://x.example"}}}' "runners.astra.base_url: only a claude runner takes it"
bad "a panel entry declared nowhere" $'  ghost/repo:\n    review: {panel: [deep, ghost]}' "review.panel: 'ghost' is not a tier (tiers are fast, balanced, deep, frontier) nor a runner of models.runners"
printf 'owner: {name: T, github: t, language: fr}\ndefaults:\n  models:\n    runners:\n      astra: {cli: codex, model: gpt-6.2-astra}\n      deepseek: {cli: claude, model: "@preset/ds", base_url: "https://host.example/api", token_env: OPENROUTER_API_KEY}\nrepos:\n  ghost/repo:\n    review: {panel: [astra, frontier, deepseek]}\n' >"$OKP/adorno.yaml"
expect_exit 0 "runners in defaults, a panel mixing them with a tier, is accepted" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" check
expect_exit 0 "conf of a repo whose panel names runners" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" conf ghost/repo
expect_jq "... runners resolved, the panel kept in its order" \
  '.models.runners.astra.cli == "codex" and .models.runners.deepseek.token_env == "OPENROUTER_API_KEY"
   and .review.panel == ["astra","frontier","deepseek"]'
printf 'owner: {name: T, github: t, language: fr}\nrepos:\n  ghost/other:\n    models: {runners: {astra: {cli: codex, model: m}}}\n  ghost/repo:\n    review: {panel: [astra]}\n' >"$OKP/adorno.yaml"
expect_exit 0 "a panel naming a runner of another repo's scope is accepted" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" check
check "... with a warning" 'grep -q "runner .astra. is not declared in a scope this one sees" "$TMP/err"'
echo "memory_providers"
expect_exit 0 "conf of a repo with no memory_providers override" -- "${KIT[@]}" conf acme/web
expect_jq "... the public default list" '.models.memory_providers == ["anthropic","openai","deepseek"]'
printf 'owner: {name: T, github: t, language: fr}\nrepos:\n  ghost/repo:\n    models: {memory_providers: [openai]}\n  ghost/none:\n    models: {memory_providers: []}\n' >"$OKP/adorno.yaml"
expect_exit 0 "a repo's own memory_providers list is accepted" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" check
expect_exit 0 "conf of a repo with its own memory_providers" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" conf ghost/repo
expect_jq "... the repo's list replaces the public default" '.models.memory_providers == ["openai"]'
expect_exit 0 "conf of a repo with memory_providers: []" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" conf ghost/none
expect_jq "... an empty list replaces the default too" '.models.memory_providers == []'
bad "memory_providers that is not a list" $'  ghost/repo:\n    models: {memory_providers: deepseek}' "memory_providers must be a list of lowercase provider names"
bad "an uppercase name in memory_providers" $'  ghost/repo:\n    models: {memory_providers: [DeepSeek]}' "memory_providers must be a list of lowercase provider names"
bad "a runner provider that is not a lowercase name" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, provider: DeepSeek}}}' "runners.ds.provider must be a lowercase provider name"
bad "a provider on a codex runner" $'  ghost/repo:\n    models: {runners: {astra: {cli: codex, model: m, provider: openai}}}' "runners.astra.provider: only a claude runner takes it"
bad "a provider that contradicts api.anthropic.com" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, base_url: "https://api.anthropic.com", token_env: ANTHROPIC_API_KEY, provider: deepseek}}}' "contradicts base_url api.anthropic.com"
bad "a provider that contradicts api.openai.com" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, base_url: "https://api.openai.com/v1", token_env: OPENAI_API_KEY, provider: anthropic}}}' "contradicts base_url api.openai.com"
bad "a provider that contradicts api.deepseek.com" $'  ghost/repo:\n    models: {runners: {ds: {cli: claude, model: m, base_url: "https://api.deepseek.com/anthropic", token_env: DEEPSEEK_API_KEY, provider: openai}}}' "contradicts base_url api.deepseek.com"
printf 'owner: {name: T, github: t, language: fr}\nrepos:\n  ghost/repo:\n    models:\n      runners:\n        ds: {cli: claude, model: m, base_url: "https://api.deepseek.com/anthropic", token_env: DEEPSEEK_API_KEY, provider: deepseek}\n        gw: {cli: claude, model: m, base_url: "https://openrouter.ai/api", token_env: OPENROUTER_API_KEY, provider: deepseek}\n' >"$OKP/adorno.yaml"
expect_exit 0 "a provider matching its official host, and one on a gateway, are accepted" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" check
expect_exit 0 "conf of a repo with runner providers" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" conf ghost/repo
expect_jq "... provider resolved next to base_url and token_env" \
  '.models.runners.gw.provider == "deepseek" and .models.runners.ds.base_url == "https://api.deepseek.com/anthropic"'
bad "a negative price" $'  ghost/repo: {}\nprices:\n  claude-x: {input: -1}' "prices.claude-x: numbers >= 0"
bad "an incomplete price" $'  ghost/repo: {}\nprices:\n  claude-x: {input: 1, output: 5}' "prices.claude-x: numbers >= 0"
bad "an unknown tier" $'  ghost/repo:\n    models: {tiers: {claude: {huge: x}}}' "tiers are inherit, fast, balanced, deep, frontier"
mkdir -p "$TMP/bad/src/agents/feat"
printf -- '---\ndescription: x\neffort: extreme\n---\nx\n' >"$TMP/bad/src/agents/feat/odd.md"
bad "an unknown effort" '' "effort 'extreme' must be one of"
bad "secret in claude_env" $'  ghost/repo:\n    models: {claude_env: {ANTHROPIC_AUTH_TOKEN: x}}' "secrets stay in your shell profile"
bad "subagent model override" $'  ghost/repo:\n    models: {claude_env: {CLAUDE_CODE_SUBAGENT_MODEL: x}}' "would override every agent"
bad "plain http route" $'  ghost/repo:\n    models: {routes: {r: {base_url: "http://llm.example/v1", model: m}}}' "plain http for localhost only"
bad "user info in a route" $'  ghost/repo:\n    models: {routes: {r: {base_url: "http://127.0.0.1@evil.example/v1", model: m}}}' "must be https"
bad "a key in a route" $'  ghost/repo:\n    models: {routes: {r: {base_url: "https://x.example/v1", model: m, api_key: k}}}' "never put a key here"
bad "a non-model key variable" $'  ghost/repo:\n    models: {routes: {r: {base_url: "https://x.example/v1", model: m, api_key_env: GH_TOKEN}}}' "must name a model key variable"
bad "a non-delegable agent on a route" $'  ghost/repo:\n    models: {routes: {r: {base_url: "https://x.example/v1", model: m}}, agents: {agent:adorno: {route: r}}}' "not .delegable."
bad "slack trusted_authors that is not a list" $'  ghost/repo: {}\nslack:\n  user_id: U0\n  watches:\n    w: {channels: ["#x"], includes: [a], action: {trusted_authors: U1}}' "trusted_authors must be a list of non-empty strings"
bad "slack post_channels given by name" $'  ghost/repo: {}\nslack:\n  post_channels: ["#deploys"]' "post_channels must be a list of channel ids"
bad "slack dm_allow given by channel id" $'  ghost/repo: {}\nslack:\n  dm_allow: ["C0123WXYZ"]' "dm_allow must be a list of Slack user ids"
bad "slack workspace over plain http" $'  ghost/repo: {}\nslack:\n  workspace: http://example.slack.com' "slack.workspace must be https://<host> without a path"
bad "slack workspace with a path" $'  ghost/repo: {}\nslack:\n  workspace: https://example.slack.com/archives/C0123WXYZ' "slack.workspace must be https://<host> without a path"
bad "slack workspace with a query string" $'  ghost/repo: {}\nslack:\n  workspace: https://example.slack.com?x=1' "slack.workspace must be https://<host> without a path"
bad "slack workspace with a fragment" $'  ghost/repo: {}\nslack:\n  workspace: https://example.slack.com#x' "slack.workspace must be https://<host> without a path"
bad "slack workspace that is not a string" $'  ghost/repo: {}\nslack:\n  workspace: [https://example.slack.com]' "slack.workspace must be https://<host> without a path"
bad "slack trusted_authors with an empty id" $'  ghost/repo: {}\nslack:\n  user_id: U0\n  watches:\n    w: {channels: ["#x"], includes: [a], action: {agent: agent:adorno, trusted_authors: ["U1", ""]}}' "trusted_authors must be a list of non-empty strings"
bad "notion trusted_authors that is not a list" $'  ghost/repo: {}\nnotion:\n  assigned: {trusted_authors: N1}' "trusted_authors must be a list of non-empty strings"
bad "notion trusted_authors with an empty id" $'  ghost/repo: {}\nnotion:\n  assigned: {trusted_authors: ["N1", ""]}' "trusted_authors must be a list of non-empty strings"
bad "notion trusted_authors with a number" $'  ghost/repo: {}\nnotion:\n  assigned: {trusted_authors: [1]}' "trusted_authors must be a list of non-empty strings"
printf 'owner: {name: T, github: t, language: fr}\nrepos:\n  ghost/repo: {}\nslack:\n  post_channels: [C0123WXYZ]\n  dm_allow: [U0PEER, W0GRID]\n  workspace: https://example.slack.com\n  watches:\n    w: {channels: ["#x"], includes: [a], action: {agent: agent:adorno, trusted_authors: [U1]}}\nnotion:\n  assigned: {trusted_authors: [N1, N2]}\n' >"$OKP/adorno.yaml"
expect_exit 0 "trusted_authors, post_channels ids and a workspace URL are accepted" -- env ADORNO_LOCAL="$OKP" "${KIT[@]}" check

echo "install into a repo"
A="$TMP/code/acme/app"
printf '# team rules\n' >"$A/CLAUDE.md"; git -C "$A" add CLAUDE.md; git -C "$A" commit -qm "team rules"
mkdir -p "$A/.claude"; printf '{"permissions":{"allow":["Bash(make:*)"]},"model":"x"}\n' >"$A/.claude/settings.local.json"
expect_exit 0 "install" -- "${KIT[@]}" install "$A" --targets claude,codex
check "nothing to commit: every installed file is excluded from git" '[ -z "$(git -C "$A" status --porcelain)" ]'
check "the tracked CLAUDE.md is untouched" '[ "$(cat "$A/CLAUDE.md")" = "# team rules" ]'
check "Claude gets the instructions as a rule file" '[ -f "$A/.claude/rules/adorno.md" ]'
check "the registry lives in the kit home, read-only" '[ "$(ls -l "$ADORNO_HOME/registry.json" | cut -c1-10)" = "-r--------" ]'
check "the registry carries the public prices" 'jq -e ".prices[\"claude-opus-5-5\"].input == 4" "$ADORNO_HOME/registry.json" >/dev/null'
check "... with the layer's prices merged in alongside" 'jq -e ".prices[\"claude-sonnet-5\"].input == 2 and .prices[\"claude-opus-5-5\"].output == 20" "$ADORNO_HOME/registry.json" >/dev/null'
check "a personal registry has no implicit scope" 'jq -e "has(\"implicit\") | not" "$ADORNO_HOME/registry.json" >/dev/null'
check "no personal registry inside the repo" '! grep -rq "janedoe" "$A/.claude/skills/adorno-github/repos.json"'
check "... nor an implicit scope in its fallback registry" 'jq -e "has(\"implicit\") | not" "$A/.claude/skills/adorno-github/repos.json" >/dev/null'
# the tier maps of adapters/targets.yaml, read with the kit's own python (review-panel turns a tier into a model with it)
if [ "${KIT[0]##*/}" = uv ]; then YPY=("${KIT[0]}" run --quiet --with pyyaml python3); else YPY=("${KIT[0]}"); fi
# shellcheck disable=SC2034  # TIERS_WANT is read by check's eval in the next checks
TIERS_WANT="$("${YPY[@]}" -c 'import json, sys, yaml
a = yaml.safe_load(open(sys.argv[1]))
t = a["targets"] | a["hosts"]
print(json.dumps({k: v["models"] for k, v in t.items() if v.get("models")}))' "$ROOT/adapters/targets.yaml")"
check "the registry carries the tier map of every tool that has one" \
  'jq -e --argjson w "$TIERS_WANT" ".tiers == \$w and (.tiers.claude.deep | type) == \"string\"" "$ADORNO_HOME/registry.json" >/dev/null'
check "... so does the repo's fallback registry" 'jq -e --argjson w "$TIERS_WANT" ".tiers == \$w" "$A/.claude/skills/adorno-github/repos.json" >/dev/null'
check "... and the built plugin's" 'jq -e --argjson w "$TIERS_WANT" ".tiers == \$w" "$ROOT/dist/claude-plugin/skills/adorno-github/repos.json" >/dev/null'
for registry in "$ADORNO_HOME/registry.json" "$A/.claude/skills/adorno-github/repos.json" "$ROOT/dist/claude-plugin/skills/adorno-github/repos.json"; do
  jq -e '.declared_models["workflow:feature:build"] and .declared_models["agent:review:code"]' "$registry" >/dev/null \
    && ok "agent and workflow declarations in $registry" || ko "missing declarations in $registry"
done
check "SCHEMA.md is neither an item nor shipped" '[ -f "$ROOT/src/agents/review/SCHEMA.md" ] && [ -z "$(find "$A/.claude" "$A/.codex" -iname "schema.md" 2>/dev/null)" ]'
check "your own rules and keys are kept" 'jq -e ".model == \"x\" and (.permissions.allow | index(\"Bash(make:*)\")) != null" "$A/.claude/settings.local.json" >/dev/null'
check "the repo's and the default rules are added" 'jq -e "(.permissions.allow | index(\"Bash(npm test:*)\")) != null and (.permissions.deny | index(\"Bash(gh pr merge:*)\")) != null" "$A/.claude/settings.local.json" >/dev/null'
check "the guard hook refuses direct writes in this repo" 'jq -e "[.hooks.PreToolUse[].hooks[].command | select(contains(\"guard_bash.py\") and contains(\" deny --format=claude\"))] | length == 1" "$A/.claude/settings.local.json" >/dev/null'
check "the Claude guard also sees questions and the Slack and Notion connectors" 'jq -e "[.hooks.PreToolUse[] | select(.matcher == \"Bash|AskUserQuestion|mcp__.*__(slack_|notion-).*\")] | length == 1" "$A/.claude/settings.local.json" >/dev/null'
check "Codex gets the same hook" 'jq -e "[.hooks.PreToolUse[] | select(.matcher == \"^Bash$\") | .hooks[].command | select(contains(\"--format=codex\"))] | length == 1" "$A/.codex/hooks.json" >/dev/null'
HOOK="$(jq -r '.hooks.PreToolUse[0].hooks[0].command' "$A/.claude/settings.local.json")"
got="$(printf '%s' '{"tool_name":"Bash","tool_input":{"command":"git -C x push"}}' | sh -c "$HOOK" | jq -r .hookSpecificOutput.permissionDecision)"
check "the installed hook runs and refuses" '[ "$got" = deny ]'
got="$(printf '%s' '{"tool_name":"AskUserQuestion","permission_mode":"bypassPermissions","tool_input":{}}' | sh -c "$HOOK" | jq -r .hookSpecificOutput.permissionDecision)"
check "the installed hook refuses a question in an unattended run" '[ "$got" = deny ]'
printf '%s' '{"tool_name":"Bash","tool_input":{"command":"ls"}}' | PATH=/nonexistent /bin/sh -c "$HOOK" 2>/dev/null; got=$?
check "without python3 the hook blocks (exit 2), it does not let commands through" '[ "$got" = 2 ]'
# shellcheck disable=SC2034  # err is read by check's eval on the next line
err="$(printf '%s' '{"tool_name":"AskUserQuestion","permission_mode":"default","tool_input":{}}' | PATH=/nonexistent /bin/sh -c "$HOOK" 2>&1 >/dev/null)"; got=$?
check "without python3 the hook also blocks questions (exit 2), and says so" '[ "$got" = 2 ] && printf "%s" "$err" | grep -q "questions"'
# shellcheck disable=SC2034  # IMATCHER is read by check's eval in the plugin checks below
IMATCHER="$(jq -r '.hooks.PreToolUse[] | select(any(.hooks[]; .command | contains("guard_bash.py"))) | .matcher' "$A/.claude/settings.local.json")"
# shellcheck disable=SC2034  # JQ_J is read by check's eval on the next lines
JQ_J='[.hooks | to_entries[] | .key as $e | .value[] | .hooks[] | select(.command | contains("adorno-journal/scripts/journal.py")) | {event: $e, async: (.async // false), timeout}]'
check "the journal's hooks are next to the guard, one per event it records" 'jq -e "$JQ_J | map(.event) | sort == [\"PermissionDenied\", \"PermissionRequest\", \"PostCompact\", \"PostToolUse\", \"PostToolUseFailure\", \"SessionEnd\", \"SessionStart\", \"Stop\", \"SubagentStart\", \"SubagentStop\", \"UserPromptSubmit\"]" "$A/.claude/settings.local.json" >/dev/null'
check "a tool call is never waited for; the end of a session is" 'jq -e "$JQ_J | (map(select(.async) | .event) | sort) == [\"PermissionDenied\", \"PostToolUse\", \"PostToolUseFailure\"] and all(.[]; .timeout == 5)" "$A/.claude/settings.local.json" >/dev/null'
check "Codex and Gemini get no journal hook" '! grep -q journal.py "$A/.codex/hooks.json"'
JHOOK="$(jq -r '.hooks.PostToolUse[] | .hooks[] | select(.command | contains("journal.py")) | .command' "$A/.claude/settings.local.json")"
PAYLOAD='{"hook_event_name":"PostToolUse","session_id":"sess-k","tool_name":"Bash","tool_input":{"command":"ls"},"tool_response":{"stdout":"a.txt"},"duration_ms":12}'
printf '%s' "$PAYLOAD" | sh -c "$JHOOK"; got=$?
check "without an open run the journal hook does nothing and lets the session go on" '[ "$got" = 0 ] && [ -z "$(find "$ADORNO_HOME/runs" -name events.jsonl 2>/dev/null)" ]'
mkdir -p "$ADORNO_HOME/runs/active"
jq -n --arg j "$ADORNO_HOME/runs/test-20260101T000000-1-1" --argjson exp "$(( $(date +%s) + 600 ))" \
  '{id: "20260101T000000-1-1", session: "sess-k", workflow: "workflow:test:run", expires: $exp, journal: $j}' >"$ADORNO_HOME/runs/active/20260101T000000-1-1.json"
printf '%s' "$PAYLOAD" | sh -c "$JHOOK"; got=$?
check "inside a run the installed hook records the tool call" '[ "$got" = 0 ] && jq -e ".type == \"tool.call\" and .tool == \"Bash\" and .input == \"ls\" and .dur == 12 and .session == \"sess-k\"" "$ADORNO_HOME/runs/test-20260101T000000-1-1/events.jsonl" >/dev/null'
printf '%s' "$PAYLOAD" | PATH=/nonexistent /bin/sh -c "$JHOOK" 2>/dev/null; got=$?
check "without python3 the journal hook lets the session go on (exit 0): it records, it does not guard" '[ "$got" = 0 ]'
rm -rf "$ADORNO_HOME/runs"
check "n8n Werk is a host, never an install target" '{ "${KIT[@]}" install "$A" --targets werk 2>&1 || true; } | grep "unknown target .werk." >/dev/null'
check "the registry carries Werk's default effort and the declared ones" 'jq -e ".efforts.werk == \"medium\" and .declared_efforts[\"agent:core:router\"] == \"low\"" "$ADORNO_HOME/registry.json" >/dev/null'
check "a workflow shipped as a skill opens on the Werk rule, with its own id" 'grep -q "agent-model owner/repo workflow:pr:review --host werk" "$A/.agents/skills/adorno-pr-review/SKILL.md"'
check "... a Claude command does not" '[ -f "$A/.claude/commands/adorno-pr-review.md" ] && ! grep -q "In n8n Werk" "$A/.claude/commands/adorno-pr-review.md"'
check "tiers become Claude models" 'grep -q "^model: opus" "$A/.claude/agents/adorno-agent-review-back.md"'
# the public defaults: dist/claude-plugin (committed) is built without the personal layer, whose models.agents would
# mask a lowered tier
fm_model() { awk 'NR == 1 && /^---$/ { f = 1; next } f && /^---$/ { exit } f && /^model:/ { print $2 }' "$1"; }
# the agents that judge (verdict, block, publish in the owner's name) stay on deep or above: a lower tier
# needs a bench measure first (docs/models.md), as review:api and review:tests got before moving to balanced
for agent in adorno adorno-agent-review-code adorno-agent-review-security; do
  check "$agent judges: deep or above (opus, fable); a lower tier needs a bench measure first (docs/models.md)" \
    'case "$(fm_model "$ROOT/dist/claude-plugin/agents/$agent.md")" in opus | fable) ;; *) false ;; esac'
done
for agent in adorno-agent-review-api adorno-agent-review-tests; do
  check "$agent runs on balanced (sonnet), the tier the bench measured" '[ "$(fm_model "$ROOT/dist/claude-plugin/agents/$agent.md")" = sonnet ]'
done
check "frontier becomes fable" 'grep -q "^model: fable" "$A/.claude/agents/adorno-agent-core-planner.md"'
check "an agent's effort reaches Claude" 'grep -q "^effort: low" "$A/.claude/agents/adorno-agent-core-triage.md"'
check "a workflow's tier and effort reach its command" 'grep -q "^model: haiku" "$A/.claude/commands/adorno-pr-status.md" && grep -q "^effort: low" "$A/.claude/commands/adorno-pr-status.md"'
check "feature:build asks for Sonnet in the plugin and installed command" \
  '[ "$(fm_model "$ROOT/dist/claude-plugin/commands/adorno-feature-build.md")" = sonnet ] && [ "$(fm_model "$A/.claude/commands/adorno-feature-build.md")" = sonnet ]'
check "the vision is in every agent" 'grep -q "owner.s vision" "$A/.claude/agents/adorno-agent-fix-patch.md"'
check "the private profile is installed" '[ -f "$A/.claude/skills/adorno-profile/references/product.md" ] || [ -d "$A/.claude/skills/adorno-profile" ]'
expect_exit 0 "reinstall" -- "${KIT[@]}" install "$A" --targets claude,codex
check "a reinstall writes nothing" 'grep -q "installed 0 file" <<<"$out"'
printf 'mine\n' >>"$A/.claude/agents/adorno-agent-fix-patch.md"
"${KIT[@]}" install "$A" --targets claude,codex >/dev/null 2>"$TMP/err"
check "a file you modified is kept, with a warning" 'grep -q "you modified it" "$TMP/err" && tail -n 1 "$A/.claude/agents/adorno-agent-fix-patch.md" | grep -q mine'

echo "install is safe"
B="$TMP/code/acme/web"
mkdir -p "$B/.claude"; printf '{ broken' >"$B/.claude/settings.local.json"
expect_exit 1 "invalid settings: refused" -- "${KIT[@]}" install "$B" --targets claude
check "... before writing anything" '[ ! -e "$B/.adorno" ] && [ ! -e "$B/.claude/agents" ]'
rm "$B/.claude/settings.local.json"
mkdir -p "$B/.claude/skills/adorno-commit"
cp "$ROOT/dist/claude-plugin/skills/adorno-commit/SKILL.md" "$B/.claude/skills/adorno-commit/SKILL.md"
expect_exit 0 "install next to an identical file of yours" -- "${KIT[@]}" install "$B" --targets claude
expect_exit 0 "uninstall" -- "${KIT[@]}" uninstall "$B"
check "your identical file survives uninstall" '[ -f "$B/.claude/skills/adorno-commit/SKILL.md" ]'

echo "per-repo models"
# a layer with no defaults: only the repo's own models.agents can move review:mongodb off its family tier (deep)
ML="$TMP/models-layer"; mkdir -p "$ML"
printf 'owner: {name: T, github: t, language: fr}\nrepos:\n  acme/models:\n    models: {agents: {agent:review:mongodb: balanced}, workflows: {workflow:feature:build: deep}}\n' >"$ML/adorno.yaml"
mkdir -p "$ML/src/agents/review"
printf -- '---\ndescription: A private reviewer.\ntools: [read]\nmodel: fast\neffort: high\n---\n\nReview.\n' >"$ML/src/agents/review/secret.md"
M="$TMP/code/acme/models"; mkrepo "$M" acme/models
expect_exit 0 "install with a repo-level models override" -- env ADORNO_LOCAL="$ML" "${KIT[@]}" install "$M" --targets claude
check "a repo's models.agents tier reaches the installed agent" \
  'grep -q "^model: sonnet" "$M/.claude/agents/adorno-agent-review-mongodb.md" && grep -q "^model: opus" "$M/.claude/agents/adorno-agent-review-back.md"'
check "the repo's workflow override reaches the installed command" '[ "$(fm_model "$M/.claude/commands/adorno-feature-build.md")" = opus ]'
check "a private agent's model and effort reach the owner's registry" \
  'jq -e ".declared_models[\"agent:review:secret\"] == \"fast\" and .declared_efforts[\"agent:review:secret\"] == \"high\"" "$ADORNO_HOME/registry.json" >/dev/null'
check "... never the fallback registry in the repo" \
  'jq -e "[.declared_models, .declared_efforts] | all(.[]; has(\"agent:core:router\") and (has(\"agent:review:secret\") | not))" "$M/.claude/skills/adorno-github/repos.json" >/dev/null'
ADORNO_LOCAL="$ML" "${KIT[@]}" uninstall "$M" --force >/dev/null
rm -rf "$ML" "$M"

echo "tracked and untracked instruction files"
D="$TMP/code/acme/both"
printf '# team\n' >"$D/CLAUDE.md"; printf '# team agents\n' >"$D/AGENTS.md"
git -C "$D" add CLAUDE.md AGENTS.md; git -C "$D" commit -qm "team files"
expect_exit 0 "a repo tracking CLAUDE.md and AGENTS.md" -- "${KIT[@]}" install "$D" --targets claude,codex,gemini
check "both tracked files untouched" '[ "$(cat "$D/CLAUDE.md")" = "# team" ] && [ "$(cat "$D/AGENTS.md")" = "# team agents" ]'
check "Claude gets the rule file" '[ -f "$D/.claude/rules/adorno.md" ]'
check "Gemini gets the full text, not a shim to the repo's AGENTS.md" 'grep -q "owner.s vision\|vision" "$D/GEMINI.md" && ! grep -qx "@AGENTS.md" "$D/GEMINI.md"'
check "Gemini gets the guard hook" 'jq -e ".hooks.BeforeTool[0].matcher == \"run_shell_command\" and (.hooks.BeforeTool[0].hooks[0].command | contains(\"--format=gemini\"))" "$D/.gemini/settings.json" >/dev/null'
check "Codex is warned it gets nothing" 'grep -q "codex get no adorno instructions" "$TMP/err"'
check "nothing to commit" '[ -z "$(git -C "$D" status --porcelain)" ]'
"${KIT[@]}" uninstall "$D" --force >/dev/null
O="$TMP/code/acme/own"
printf '# my notes\n' >"$O/AGENTS.md"
expect_exit 0 "an untracked AGENTS.md of yours" -- "${KIT[@]}" install "$O" --targets codex
check "... gets the block and is excluded from git" 'grep -q "adorno:begin\|<!-- adorno" "$O/AGENTS.md" && [ -z "$(git -C "$O" status --porcelain)" ]'
"${KIT[@]}" uninstall "$O" --force >/dev/null
check "... and gets back to what it was" '[ "$(cat "$O/AGENTS.md")" = "# my notes" ]'

echo "the registry follows the personal layer"
cp "$ADORNO_LOCAL/adorno.yaml" "$TMP/layer.bak"
awk '{ print } /^repos:/ { print "  newco/svc: {max_level: L1}" }' "$TMP/layer.bak" >"$ADORNO_LOCAL/adorno.yaml"
mkrepo "$TMP/newco/svc" newco/svc
expect_exit 0 "install for a repo added to the layer" -- "${KIT[@]}" install "$TMP/newco/svc" --targets claude
check "the registry knows it at once" 'jq -e "[.. | objects | has(\"newco/svc\")] | any" "$ADORNO_HOME/registry.json" >/dev/null'
check "the run journal's settings are in it, where the writer reads them" 'jq -e ".journal == {reasoning: false, retention_days: 30, max_mb: 2048}" "$ADORNO_HOME/registry.json" >/dev/null'
"${KIT[@]}" uninstall "$TMP/newco/svc" --force >/dev/null
sed 's/^  retention_days: 30 .*/  retention_days: soon/; s/^  reasoning: false .*/  reasoning: sometimes/' "$TMP/layer.bak" >"$ADORNO_LOCAL/adorno.yaml"
printf '  keep_forever: true\n' >>"$ADORNO_LOCAL/adorno.yaml"
expect_exit 1 "invalid journal settings are refused" -- "${KIT[@]}" check
check "... each one named" 'grep -q "journal.retention_days must be a positive integer" "$TMP/err" && grep -q "journal.reasoning must be true or false" "$TMP/err" && grep -q "journal.keep_forever: unknown setting" "$TMP/err"'
cp "$TMP/layer.bak" "$ADORNO_LOCAL/adorno.yaml"

# an install made before the journal recorded one hook per settings file: the next one takes it over
jq '.hook |= with_entries(.value |= .[0])' "$A/.adorno/installed.json" >"$TMP/state.json" && mv "$TMP/state.json" "$A/.adorno/installed.json"
expect_exit 0 "reinstall over an older install's state" -- "${KIT[@]}" install "$A" --targets claude,codex
check "... the guard is still there once, the journal hooks once each" 'jq -e "([.hooks.PreToolUse[].hooks[] | select(.command | contains(\"guard_bash.py\"))] | length == 1) and ([.hooks.Stop[].hooks[] | select(.command | contains(\"journal.py\"))] | length == 1)" "$A/.claude/settings.local.json" >/dev/null'

echo "uninstall"
expect_exit 0 "uninstall the repo" -- "${KIT[@]}" uninstall "$A" --force
check "agents gone" '[ ! -e "$A/.claude/agents" ]'
check "exclude block gone" '! grep -q "adorno:begin" "$(git -C "$A" rev-parse --git-path info/exclude)"'
check "the Codex hook file is gone" '[ ! -e "$A/.codex/hooks.json" ]'
check "the hook is gone" '! jq -e ".hooks" "$A/.claude/settings.local.json" >/dev/null'
check "your settings are back as they were" 'jq -e ".model == \"x\" and .permissions.allow == [\"Bash(make:*)\"] and (.permissions.deny == null)" "$A/.claude/settings.local.json" >/dev/null'

echo "which skills stay in the model's list, from what the session reads"
P="$TMP/code/acme/probe"; mkrepo "$P" acme/probe
mkdir -p "$ADORNO_LOCAL/src/skills/lonely-own"
printf -- '---\nname: lonely-own\ndescription: A private skill nothing cites.\n---\n\nNothing.\n' >"$ADORNO_LOCAL/src/skills/lonely-own/SKILL.md"
printf 'Use `test-driven-development`.\n' >"$ADORNO_LOCAL/src/instructions/99-probe.md"
expect_exit 0 "install with a private skill and a private instruction naming an imported skill" -- "${KIT[@]}" install "$P" --targets claude
check "a private skill nothing cites stays listed" \
  '[ -f "$P/.claude/skills/lonely-own/SKILL.md" ] && ! grep -q "disable-model-invocation" "$P/.claude/skills/lonely-own/SKILL.md"'
check "an imported skill a private instruction names stays listed (hidden in the public build)" \
  '[ -f "$P/.claude/skills/test-driven-development/SKILL.md" ] && ! grep -q "disable-model-invocation" "$P/.claude/skills/test-driven-development/SKILL.md"'
"${KIT[@]}" uninstall "$P" --force >/dev/null
rm -rf "$P" "$ADORNO_LOCAL/src/skills/lonely-own" "$ADORNO_LOCAL/src/instructions/99-probe.md"

echo "global install"
expect_exit 0 "install --global" -- "${KIT[@]}" install --global --targets claude,codex,gemini
check "Codex asks before direct writes (its own rules)" 'grep -q "prefix_rule(pattern=\[\"git\", \"push\"\], decision=\"prompt\"" "$HOME/.codex/rules/adorno.rules"'
check "Gemini asks too (its policy engine)" 'grep -q "decision = \"ask_user\"" "$HOME/.gemini/policies/adorno.toml" && grep -q "\"gh pr comment\"" "$HOME/.gemini/policies/adorno.toml"'
check "in your user settings, direct shell writes ask (they apply to every project)" 'jq -e "(.permissions.ask | index(\"Bash(gh pr comment:*)\")) != null and ((.permissions.deny // []) | index(\"Bash(gh pr comment:*)\")) == null" "$HOME/.claude/settings.json" >/dev/null'
check "the global install records runs too" 'jq -e "[.hooks.Stop[].hooks[].command | select(contains(\"adorno-journal/scripts/journal.py\"))] | length == 1" "$HOME/.claude/settings.json" >/dev/null'
check "the global guard hook asks, on the Slack and Notion connectors too" 'jq -e "[.hooks.PreToolUse[] | select(.matcher == \"Bash|AskUserQuestion|mcp__.*__(slack_|notion-).*\") | .hooks[].command | select(contains(\"guard_bash.py\") and contains(\" ask --format=claude\"))] | length == 1" "$HOME/.claude/settings.json" >/dev/null'
check "... and edits of adorno's files stay denied" 'jq -e "(.permissions.deny | index(\"Edit(~/.adorno/registry.json)\")) != null" "$HOME/.claude/settings.json" >/dev/null'
expect_exit 0 "dry run of --global" -- "${KIT[@]}" install --global --targets claude --dry-run
check "... names your user settings" 'grep -q "~/.claude/settings.json" <<<"$out"'
expect_exit 0 "a project next to a global install" -- "${KIT[@]}" install "$A" --targets claude
check "takes its instructions from the global one" '[ ! -e "$A/.claude/rules/adorno.md" ] && [ ! -e "$A/AGENTS.md" ]'
check "... and leaves the recording to it (no event written twice), keeping its own guard" '! grep -q journal.py "$A/.claude/settings.local.json" && grep -q guard_bash.py "$A/.claude/settings.local.json"'
"${KIT[@]}" uninstall "$A" --force >/dev/null
expect_exit 0 "uninstall --global" -- "${KIT[@]}" uninstall --global
check "the hooks are removed from your user settings" '[ ! -e "$HOME/.claude/settings.json" ] || ! jq -e ".hooks" "$HOME/.claude/settings.json" >/dev/null'
check "rules removed from your user settings" '[ ! -e "$HOME/.claude/settings.json" ] || ! jq -e ".permissions.deny // .permissions.ask" "$HOME/.claude/settings.json" >/dev/null'
check "the Codex and Gemini rules are removed" '[ ! -e "$HOME/.codex/rules/adorno.rules" ] && [ ! -e "$HOME/.gemini/policies/adorno.toml" ]'
check "the registry is removed" '[ ! -e "$ADORNO_HOME/registry.json" ]'

echo "workspace install"
expect_exit 0 "install --workspace" -- "${KIT[@]}" install --workspace acme --targets claude
check "every repo of the workspace" '[ -f "$TMP/code/acme/app/.claude/agents/adorno.md" ] && [ -f "$TMP/code/acme/web/.claude/agents/adorno.md" ]'
expect_exit 0 "uninstall --workspace" -- "${KIT[@]}" uninstall --workspace acme --force

echo "areas, entry and orphans"
bad "an area role naming an unknown agent" $'  ghost/repo:\n    areas: {back: {build: "agent:feat:nope"}}' "areas.back.build names unknown agent 'agent:feat:nope'"
bad "a role outside its families" $'  ghost/repo:\n    areas: {back: {build: "agent:review:code"}}' "not a feat/test/docs/chore agent"
bad "an unknown skill in an area" $'  ghost/repo:\n    areas: {back: {skills: [no-such-skill]}}' "unknown skill 'no-such-skill'"
bad "a non-string skill in an area" $'  ghost/repo:\n    areas: {back: {skills: [3]}}' "areas.back.skills names unknown skill '3'"
for entry in "/" "/a b" "/a/b" "/../x" "-/a b" "/a:b:c" "/:a" "/a:" "/:"; do
  bad "a repo skill shaped '$entry' fails" "  ghost/repo:
    areas: {back: {skills: [\"$entry\"]}}" "areas.back.skills names an invalid repo skill '${entry#-}'"
done
OKR="$TMP/okr"; mkdir -p "$OKR"
printf '%s\n' 'owner: {name: T, github: t, language: fr}' 'repos:' '  ghost/repo:' \
  '    areas: {back: {skills: [/acme-design, "-/acme-old", "/acme-plugin:acme-review"], sub: {q: {skills: [/acme-design]}}}, always: {skills: [/acme-design]}}' \
  '    fallbacks: {perf: {agent: "agent:fix:patch", skills: ["/acme-perf"]}}' >"$OKR/adorno.yaml"
expect_exit 0 "a repo skill /name (and -/name) in an area, a sub-area, always and fallbacks.perf" -- env ADORNO_LOCAL="$OKR" "${KIT[@]}" check
bad "an unknown area key" $'  ghost/repo:\n    areas: {back: {reviewers: []}}' "areas.back.reviewers: unknown key"
bad "a nested sub-area" $'  ghost/repo:\n    areas: {back: {sub: {q: {sub: {x: {}}}}}}' "areas.back.sub.q.sub: unknown key"
bad "a role in always other than review and skills" $'  ghost/repo:\n    areas: {always: {build: "agent:feat:back"}}' "areas.always.build: unknown key"
bad "non-string content_paths" $'  ghost/repo:\n    areas: {back: {content_paths: [3]}}' "areas.back.content_paths must be a list of strings"
bad "an invalid content regex" $'  ghost/repo:\n    areas: {back: {content: "(unclosed"}}' "areas.back.content is an invalid regex"
# (?i) is Oniguruma-only: BWK awk (macOS) rejects it, gawk / mawk (Linux CI) accept it. kit check runs the awk that
# pr-areas will run on the same machine, so the case only applies where that awk rejects it.
if ! AREA_RE='(?i)token' awk 'BEGIN { if ("" ~ ENVIRON["AREA_RE"]) {} }' 2>/dev/null; then
  bad "a content regex awk cannot run" $'  ghost/repo:\n    areas: {back: {content: "(?i)token"}}' "areas.back.content is an invalid regex"
fi
bad "an unknown fallback" $'  ghost/repo:\n    fallbacks: {lint: "agent:fix:patch"}' "fallbacks.lint: unknown key"
bad "a fallback from the wrong family" $'  ghost/repo:\n    fallbacks: {perf: {agent: "agent:test:unit"}}' "fallbacks.perf.agent: 'agent:test:unit' is not a perf/fix agent"
bad "a test fallback from another family" $'  ghost/repo:\n    fallbacks: {test: "agent:fix:patch"}' "fallbacks.test: 'agent:fix:patch' is not a test agent"
bad "a nit fallback from another family" $'  ghost/repo:\n    fallbacks: {nit: "agent:perf:nodejs"}' "fallbacks.nit: 'agent:perf:nodejs' is not a fix/test/refactor/ci/docs/chore agent"
bad "a qa fallback from another family" $'  ghost/repo:\n    fallbacks: {qa: "agent:fix:patch"}' "fallbacks.qa: 'agent:fix:patch' is not a test agent"
bad "an area e2e that is not a string" $'  ghost/repo:\n    areas: {front: {e2e: 3}}' "areas.front.e2e must be a string"
printf '%s\n' 'owner: {name: T, github: t, language: fr}' 'repos:' '  ghost/repo:' '    qa_depth: deep' '    areas: {front: {e2e: "e2e/checkout*"}}' >"$OKR/adorno.yaml"
expect_exit 0 "qa_depth: deep and a string areas.front.e2e are accepted" -- env ADORNO_LOCAL="$OKR" "${KIT[@]}" check
bad "area_reviewers is refused with the migration hint" $'  ghost/repo:\n    area_reviewers: {docs: ["agent:review:security"]}' "bin/kit migrate areas"
OKL="$TMP/okl"; mkdir -p "$OKL"
printf 'owner: {name: T, github: t, language: fr}\nrepos:\n  ghost/repo:\n    areas: {back: {review: ["-agent:review:tests"]}}\n' >"$OKL/adorno.yaml"
expect_exit 0 "a removal entry (-x) is accepted" -- env ADORNO_LOCAL="$OKL" "${KIT[@]}" check
# public stack presets: a repo calls them, a local preset may build on one but not take its name
printf 'owner: {name: T, github: t, language: fr}\npresets:\n  ours: {use: [rails], context: ["Postgres 16"]}\nrepos:\n  ghost/repo: {use: [ours, sql]}\n' >"$OKL/adorno.yaml"
expect_exit 0 "a local preset using a public one is accepted" -- env ADORNO_LOCAL="$OKL" "${KIT[@]}" check
expect_exit 0 "conf of a repo on public presets" -- env ADORNO_LOCAL="$OKL" "${KIT[@]}" conf ghost/repo
expect_jq "the public presets reach the repo through the local one" \
  '(.areas.back.sub | has("rails") and has("activerecord") and has("sql") and has("migration")) and (.areas.back.sub.migration.review | index("agent:review:sql")) and .context == ["Postgres 16"]'
printf 'owner: {name: T, github: t, language: fr}\npresets:\n  sql: {context: ["mine"]}\n' >"$OKL/adorno.yaml"
out="$(ADORNO_LOCAL="$OKL" "${KIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "presets.sql reuses the name of a public preset" <<<"$out"; then ok "a local preset named like a public one fails"; else ko "a local preset named like a public one fails" "exit $got: $(tail -c 300 <<<"$out")"; fi
printf 'owner: {name: T, github: t, language: fr}\nimplicit: {max_level: L4}\n' >"$OKL/adorno.yaml"
out="$(ADORNO_LOCAL="$OKL" "${KIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "local/adorno.yaml: implicit" <<<"$out"; then ok "an implicit block in the personal layer fails"; else ko "an implicit block in the personal layer fails" "exit $got: $(tail -c 300 <<<"$out")"; fi

# a throwaway copy of the kit to break the public sources
SB="$TMP/sandbox"; mkdir -p "$SB"
cp -r "$ROOT/bin" "$ROOT/src" "$ROOT/adapters" "$ROOT/vendor" "$ROOT/kit.yaml" "$ROOT/kit.lock" "$ROOT/repos.yaml" "$ROOT/LICENSE" "$SB/"
SBKIT=("${KIT[@]}"); SBKIT[${#SBKIT[@]}-1]="$SB/bin/kit"
sed -i.bak '/^implicit:/,/^$/s/, ci_rerun\]/]/' "$SB/repos.yaml"; rm -f "$SB/repos.yaml.bak"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "implicit.permissions.deny must list every action but review: missing ci_rerun" <<<"$out"; then ok "an implicit scope that lets a known action through fails"; else ko "an implicit scope that lets a known action through fails" "exit $got: $(tail -c 300 <<<"$out")"; fi
cp "$ROOT/repos.yaml" "$SB/repos.yaml"
for example in agents/core/router.md workflows/feature/refactor.md workflows/issue/fix.md; do
  # A second fenced plan must also be checked, with the line in the original document.
  printf '\n   ```yaml\n   {inputs: {steps: [unrelated]}}\n   ```\n' >>"$SB/src/$example"
  if [ "$example" = agents/core/router.md ]; then
    printf '\n   ```yaml\n   {steps: [{id: test, needs: [missing]}]}\n   ```\n' >>"$SB/src/$example"
  else
    printf '\n   ```yaml\n   steps:\n     - {id: test, needs: [missing]}\n   ```\n' >>"$SB/src/$example"
  fi
  line="$(grep -n 'needs: \[missing\]' "$SB/src/$example" | cut -d: -f1)"
  expect_exit 1 "check run plan in $example" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check
  if grep -q "$example.*line $line: unknown id missing" "$TMP/err"; then ok "names the file, line and id"
  else ko "missing run plan diagnostic" "$(cat "$TMP/err")"; fi
  cp "$ROOT/src/$example" "$SB/src/$example"
done
example=agents/core/router.md
for invalid in 'workflow: workflow:feature:build\n   steps: []' '{workflow: workflow:feature:build,\n   steps: bad}'; do
  printf '\n   ```yaml\n   %b\n   ```\n' "$invalid" >>"$SB/src/$example"
  line="$(grep -n '^   steps:' "$SB/src/$example" | tail -1 | cut -d: -f1)"
  expect_exit 1 "reject invalid steps in $example" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check
  if grep -q "$example.*line $line: expected a nonempty steps list" "$TMP/err"; then ok "names the file and steps line"
  else ko "wrong steps location" "$(cat "$TMP/err")"; fi
  cp "$ROOT/src/$example" "$SB/src/$example"
done
printf -- '---\ndescription: A lonely agent no role names.\ntools: [read]\nmodel: fast\n---\n\nNothing.\n' >"$SB/src/agents/feat/lonely.md"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "orphan agent 'agent:feat:lonely': no area role, fallback or entry names it" <<<"$out"; then ok "an orphan agent fails the public check"; else ko "an orphan agent fails the public check" "exit $got: $(tail -c 300 <<<"$out")"; fi
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" list --orphans 2>&1)"
check "list --orphans names it" '[ "$out" = "agent:feat:lonely" ]'
sed -i.bak 's/^model: fast/model: fast\nentry: [workflow:spec:new]/' "$SB/src/agents/feat/lonely.md"; rm -f "$SB/src/agents/feat/lonely.md.bak"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "entry 'workflow:spec:new' does not list agent:feat:lonely in its uses.agents" <<<"$out"; then ok "an entry whose workflow does not list the agent fails"; else ko "an entry whose workflow does not list the agent fails" "exit $got: $(tail -c 300 <<<"$out")"; fi
sed -i.bak 's/workflow:spec:new/workflow:spec:ghost/' "$SB/src/agents/feat/lonely.md"; rm -f "$SB/src/agents/feat/lonely.md.bak"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "entry names unknown workflow 'workflow:spec:ghost'" <<<"$out"; then ok "an entry naming no workflow fails"; else ko "an entry naming no workflow fails" "exit $got: $(tail -c 300 <<<"$out")"; fi
out="$(ADORNO_LOCAL="$TMP/none" "${KIT[@]}" list --orphans 2>&1)"; got=$?
# perf:nodejs, perf:mongodb, review:mongodb and review:sql are named only by public presets
check "list --orphans is empty on the real registry" '[ "$got" = 0 ] && [ -z "$out" ]'
rm -f "$SB/src/agents/feat/lonely.md"
sed -i.bak 's/agent:fix:security, //' "$SB/src/workflows/pr/ship.md"; rm -f "$SB/src/workflows/pr/ship.md.bak"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "workflow:pr:ship dispatches role 'fix' but uses.agents lacks 'agent:fix:security'" <<<"$out"; then ok "a dispatcher missing an agent of its roles fails"; else ko "a dispatcher missing an agent of its roles fails" "exit $got: $(tail -c 300 <<<"$out")"; fi
cp "$ROOT/src/workflows/pr/ship.md" "$SB/src/workflows/pr/ship.md"
sed -i.bak 's/^roles: \[.*\]/roles: [fix, deploy]/' "$SB/src/workflows/pr/ship.md"; rm -f "$SB/src/workflows/pr/ship.md.bak"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "roles: unknown role 'deploy'" <<<"$out"; then ok "an unknown role value fails"; else ko "an unknown role value fails" "exit $got: $(tail -c 300 <<<"$out")"; fi
cp "$ROOT/src/workflows/pr/ship.md" "$SB/src/workflows/pr/ship.md"
# a sandbox import of its own (the last one in kit.yaml), so the real `uncited` lists stay out of the way
printf '  - name: fixture\n    source: ./fixture\n' >>"$SB/kit.yaml"
mkdir -p "$SB/vendor/fixture/skills/lonely"
printf -- '---\nname: lonely\ndescription: An imported skill no item cites.\n---\n\nNothing.\n' >"$SB/vendor/fixture/skills/lonely/SKILL.md"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "orphan skill 'lonely' (import fixture): no item cites it" <<<"$out"; then ok "an imported skill no item cites fails the public check"; else ko "an imported skill no item cites fails the public check" "exit $got: $(tail -c 300 <<<"$out")"; fi
if grep -q 'import fixture: missing `license`' <<<"$out"; then ok "an import without a license key fails the check"; else ko "an import without a license key fails the check" "$(tail -c 300 <<<"$out")"; fi
if grep -q "vendor/fixture: no LICENSE, COPYING or NOTICE file" <<<"$out"; then ok "an import without a license file fails the check"; else ko "an import without a license file fails the check" "$(tail -c 300 <<<"$out")"; fi
printf '    license: MIT\n' >>"$SB/kit.yaml"
echo "MIT License" >"$SB/vendor/fixture/skills/lonely/LICENSE.txt"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
check "a license key and a license file inside a skill clear both" '[ "$got" != 0 ] && grep -q "orphan skill .lonely." <<<"$out" && ! grep -q -e "missing \`license\`" -e "vendor/fixture: no LICENSE" <<<"$out"'
printf 'Use `lonely-helper` for this.\n' >"$SB/src/instructions/99-probe.md"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "orphan skill 'lonely' (import fixture)" <<<"$out"; then ok "a longer name containing the skill's is not a citation"; else ko "a longer name containing the skill's is not a citation" "exit $got: $(tail -c 300 <<<"$out")"; fi
mkdir -p "$SB/vendor/fixture/skills/other"
printf -- '---\nname: other\ndescription: An imported skill that cites another.\n---\n\nSee `lonely`.\n' >"$SB/vendor/fixture/skills/other/SKILL.md"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "orphan skill 'lonely' (import fixture)" <<<"$out"; then ok "an imported skill citing it is not a citation"; else ko "an imported skill citing it is not a citation" "exit $got: $(tail -c 300 <<<"$out")"; fi
rm -rf "$SB/vendor/fixture/skills/other"
printf 'Use `lonely` for this.\n' >"$SB/src/instructions/99-probe.md"
expect_exit 0 "an instruction citing the exact name clears the orphan" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check
rm -f "$SB/src/instructions/99-probe.md"
printf '    uncited: [lonely]\n' >>"$SB/kit.yaml"
expect_exit 0 "listed in its import's uncited, it passes" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check
sed -i.bak 's/uncited: \[lonely\]/uncited: [lonely, ghost]/' "$SB/kit.yaml"; rm -f "$SB/kit.yaml.bak"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "import fixture: uncited 'ghost' is not one of its skills" <<<"$out"; then ok "an uncited entry naming no imported skill fails"; else ko "an uncited entry naming no imported skill fails" "exit $got: $(tail -c 300 <<<"$out")"; fi
rm -rf "$SB/vendor/fixture"; cp "$ROOT/kit.yaml" "$SB/kit.yaml"
cp "$ROOT/.gitignore" "$SB/"; git init -q "$SB"
# the full build (every target), with the template layer present: CI never runs `kit build`, so $ROOT/dist only
# holds the committed part there
expect_exit 0 "build into the sandbox, the template layer present" -- "${SBKIT[@]}" build
check "the sandbox build renders every target" '[ -d "$SB/dist/claude" ] && [ -d "$SB/dist/codex" ] && [ -d "$SB/dist/gemini" ]'
check "entry never reaches a rendered agent, on any target" '! grep -rq "^entry:" "$SB/dist" --include=*.md --include=*.toml'
check "the public build has no template identity, the layer present" '! grep -rq "janedoe" "$SB/dist"'
check "hidden is a Claude setting: no other target gets it" \
  '[ -d "$SB/dist/codex" ] && [ -f "$SB/dist/gemini/.gemini/commands/adorno-agent-review-code.toml" ] && ! grep -rq "disable-model-invocation" "$SB/dist/codex" "$SB/dist/gemini"'
PL="$SB/dist/claude-plugin"
check "the plugin ships our LICENSE and each import's license and notice files" \
  'cmp -s "$PL/LICENSE" "$ROOT/LICENSE" && cmp -s "$PL/licenses/addy/LICENSE" "$ROOT/vendor/addy/LICENSE" && [ -f "$PL/licenses/impeccable/NOTICE.md" ]'
check "the notices have one section per import, with its pinned commit and license" \
  '[ "$(grep -c "^## " "$PL/THIRD_PARTY_NOTICES.md")" = "$(( $(grep -c "^  - name: " "$ROOT/kit.yaml") + 1 ))" ] && grep -q "$(awk "/^addy:/{f=1} f&&/commit:/{print \$2; exit}" "$ROOT/kit.lock")" "$PL/THIRD_PARTY_NOTICES.md" && grep -q "^- License: Apache-2.0, in \`licenses/playwright/LICENSE\`" "$PL/THIRD_PARTY_NOTICES.md"'
check "an import without a root license points to the one in its skill" \
  'grep -q "^- License: Apache-2.0, in \`skills/webapp-testing/LICENSE.txt\`" "$PL/THIRD_PARTY_NOTICES.md" && [ -f "$PL/skills/webapp-testing/LICENSE.txt" ]'
check "plugin.json and the marketplace entry carry the license" \
  '[ "$(jq -r .license "$PL/.claude-plugin/plugin.json")" = MIT ] && [ "$(jq -r ".plugins[0].license" "$SB/.claude-plugin/marketplace.json")" = MIT ]'
check "the marketplace carries the description of kit.yaml" \
  'd="$(sed -n "s/^description: \"\(.*\)\"$/\1/p" "$ROOT/kit.yaml")" && [ -n "$d" ] && [ "$(jq -r .description "$SB/.claude-plugin/marketplace.json")" = "$d" ]'
check "the plugin has its own README at its root, the copy of src/extras/claude-plugin/README.md" \
  '[ -s "$ROOT/src/extras/claude-plugin/README.md" ] && cmp -s "$PL/README.md" "$ROOT/src/extras/claude-plugin/README.md"'
flat() { [ -f "$1" ] && tr -s "\n " "  " <"$1"; }  # flat FILE: one line, so a sentence wrapped in the Markdown still matches
read_screen_announced() {  # read_screen_announced FILE: names the screen and the option to pick
  local t
  t="$(flat "$1")" && grep -qF 'Read outside the working directories' <<<"$t" \
    && grep -qF 'Yes, and keep allowing any reads outside the working directories' <<<"$t"
}
check "the README quickstart announces the Read outside the working directories screen and the option to pick" \
  'read_screen_announced "$ROOT/README.md"'
check "the built plugin README announces the Read outside the working directories screen and the option to pick" \
  'read_screen_announced "$PL/README.md"'
check "the README says the plugin ships barriers 2 and 3, never barrier 2 only" \
  't="$(flat "$ROOT/README.md")" && ! grep -qF "barrier 2 only" <<<"$t" && grep -qE "The plugin ships barrier 2 \([^)]*\) and barrier 3 " <<<"$t"'
check "no <owner> placeholder is left in the README or the setup guide" \
  '! grep -n "<owner>" "$ROOT/README.md" "$ROOT/docs/setup.md"'
dead_links() {  # every relative link of the README and the docs is a tracked file or folder (anchor stripped)
  local f link p seen=0 bad=0
  for f in "$ROOT"/README.md "$ROOT"/docs/*.md "$ROOT"/docs/decisions/*.md; do
    [ -f "$f" ] || { echo "  missing: ${f#"$ROOT"/}"; return 1; }
    while IFS= read -r link; do
      case "$link" in http://*|https://*|mailto:*|\#*) continue ;; esac
      p="${link%%#*}"
      p="$(cd "$(dirname "$f")" && cd "$(dirname "$p")" 2>/dev/null && pwd -P)/$(basename "$p")"
      p="${p#"$ROOT"/}"
      seen=$((seen + 1))
      [ -n "$(git -C "$ROOT" ls-files -- "$p")" ] || { echo "  dead link in ${f#"$ROOT"/}: $link"; bad=1; }
    done < <(grep -o '\]([^) ]*)' "$f" | sed 's/^](//; s/)$//')
  done
  [ "$bad" = 0 ] && [ "$seen" -gt 0 ]
}
check "every relative link of the README and the docs points to a tracked file" dead_links
check "plugin.json has an author with a name, and the marketplace owner is that author" \
  'jq -e ".author.name | type == \"string\" and length > 0" "$PL/.claude-plugin/plugin.json" >/dev/null && [ "$(jq -cS .author "$PL/.claude-plugin/plugin.json")" = "$(jq -cS .owner "$SB/.claude-plugin/marketplace.json")" ]'
PHOOKS="$PL/hooks/hooks.json"
PHOOK="$(jq -r '.hooks.PreToolUse[0].hooks[0].command' "$PHOOKS" 2>/dev/null)"
plugin_hook_shape() {
  jq -e 'has("hooks") and (.hooks | keys == ["PreToolUse"]) and (.hooks.PreToolUse | length == 1)
    and (.hooks.PreToolUse[0].hooks | length == 1) and .hooks.PreToolUse[0].hooks[0].type == "command"' "$PHOOKS" >/dev/null
}
plugin_hook_target() {
  # shellcheck disable=SC2016  # the plugin variable stays literal in the command
  case "$PHOOK" in *'"${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/guard_bash.py" ask --format=claude'*) ;; *) return 1 ;; esac
  jq -e '.hooks.PreToolUse[0].hooks[0].timeout == 10' "$PHOOKS" >/dev/null \
    && [ -f "$PL/skills/adorno-github/scripts/guard_bash.py" ] && ! grep -qF -e "$SB" -e "$ROOT" -e "$HOME" "$PHOOKS"
}
plugin_hook_says() {  # plugin_hook_says DECISION COMMAND
  [ "$(jq -n --arg c "$2" '{tool_name: "Bash", tool_input: {command: $c}}' | CLAUDE_PLUGIN_ROOT="$PL" sh -c "$PHOOK" \
    | jq -r .hookSpecificOutput.permissionDecision)" = "$1" ]
}
plugin_hook_silent() {
  local o
  [ -n "$PHOOK" ] && o="$(printf '%s' '{"tool_name":"Bash","tool_input":{"command":"ls"}}' | CLAUDE_PLUGIN_ROOT="$PL" sh -c "$PHOOK")" && [ -z "$o" ]
}
plugin_hook_no_python() {
  local e rc
  e="$(printf '%s' '{"tool_name":"Bash","tool_input":{"command":"ls"}}' | CLAUDE_PLUGIN_ROOT="$PL" PATH=/nonexistent /bin/sh -c "$PHOOK" 2>&1 >/dev/null)"; rc=$?
  [ "$rc" = 2 ] && grep -q "disable the adorno plugin" <<<"$e" && ! grep -q "bin/kit uninstall" <<<"$e" \
    && grep -q "bin/kit uninstall" <<<"$HOOK"
}
check "the plugin ships its guard hook: hooks wrapper, one PreToolUse entry, one command" plugin_hook_shape
check "... the guard under the plugin root, ask, timeout 10, shipped, no build-machine path" plugin_hook_target
check "... with the matcher bin/kit install writes" '[ -n "$IMATCHER" ] && [ "$(jq -r ".hooks.PreToolUse[0].matcher" "$PHOOKS")" = "$IMATCHER" ]'
check "the plugin's hook asks on gh pr comment" 'plugin_hook_says ask "gh pr comment 1 -b x"'
check "the plugin's hook asks on git push" 'plugin_hook_says ask "git push"'
check "the plugin's hook says nothing on ls" plugin_hook_silent
check "without python3 the plugin's hook blocks and says to disable the plugin; the install's text is unchanged" plugin_hook_no_python
# shellcheck disable=SC2016  # the plugin variable stays literal in these patterns
PROOT='${CLAUDE_PLUGIN_ROOT}/skills/'
plugin_scripts_rooted() {  # every script reference of the plugin's commands and agents carries the root, once
  local refs
  refs="$(grep -rhoE '(\$\{CLAUDE_PLUGIN_ROOT\}/skills/)?adorno-[a-z-]+/scripts/' "$PL/commands" "$PL/agents")"
  [ -n "$refs" ] && ! grep -v "^$PROOT" <<<"$refs" | grep -q . \
    && ! grep -rqF "skills/$PROOT" "$PL/commands" "$PL/agents"
}
plugin_scripts_shipped() {  # each one names a file the plugin ships (the name stops before a sentence's dot)
  local refs r
  refs="$(grep -rhoE '\$\{CLAUDE_PLUGIN_ROOT\}/skills/adorno-[a-z-]+/scripts/[A-Za-z0-9_-]+(\.[A-Za-z0-9]+)?' "$PL/commands" "$PL/agents" | sort -u)"
  [ -n "$refs" ] || return 1
  for r in $refs; do [ -f "$PL/skills/${r#"$PROOT"}" ] || { echo "  not shipped: $r"; return 1; }; done
}
check "the plugin's commands and agents call every script by its plugin path, prefixed once" plugin_scripts_rooted
check "... and each path names a script the plugin ships" plugin_scripts_shipped
check "the other targets keep their relative script paths" \
  '! grep -rq CLAUDE_PLUGIN_ROOT "$SB/dist/claude/.claude/commands" "$SB/dist/claude/.claude/agents" "$SB/dist/codex" "$SB/dist/gemini" "$SB/dist/AGENTS.md"'
PINS="$PL/skills/adorno-instructions/SKILL.md"
plugin_instructions_skill() {  # its body (after the front matter and its blank line) is dist/AGENTS.md; plugin only
  awk '/^---$/{n++; if (n == 2) exit; next} n == 1' "$PINS" | grep -qx 'name: adorno-instructions' \
    && awk '/^---$/{n++; if (n == 2) exit; next} n == 1' "$PINS" | grep -q '^description: .' \
    && awk '/^---$/ && n < 2 {n++; next} n == 2' "$PINS" | tail -n +2 | cmp -s - "$SB/dist/AGENTS.md" \
    && [ -z "$(find "$SB/dist/claude" "$SB/dist/codex" "$SB/dist/gemini" -path '*adorno-instructions*')" ]
}
plugin_read_first() {  # the first body line of every command and agent: one line, the same everywhere
  local f firsts
  for f in "$PL"/commands/*.md "$PL"/agents/*.md; do
    awk '/^---$/ && n < 2 {n++; next} n == 2 {if (s++) {print; exit} else if ($0 != "") exit 1}' "$f" || return 1
  done >"$TMP/firsts"
  firsts="$(sort -u "$TMP/firsts")"
  [ "$(wc -l <"$TMP/firsts")" -gt 1 ] && [ "$(grep -c . <<<"$firsts")" = 1 ] \
    && grep -qF "Read \`${PROOT}adorno-instructions/SKILL.md\` first" <<<"$firsts"
}
check "the plugin ships the instructions as a skill, the text of dist/AGENTS.md, in no other target" plugin_instructions_skill
check "every plugin command and agent opens on the same line: read that skill first" plugin_read_first
check "the implicit repo paragraph is in dist/AGENTS.md and in the plugin's instructions skill, once each" \
  '[ "$(grep -c "^\*\*Implicit repo\.\*\*" "$SB/dist/AGENTS.md")" = 1 ] && [ "$(grep -c "^\*\*Implicit repo\.\*\*" "$PINS")" = 1 ]'
check "no shipped text says an undeclared repo is never handled without its condition, the personal layer" \
  '! grep -rh "never handled" "$SB/dist/AGENTS.md" "$PL" | grep -qv "personal layer"'
check "no skill of the plugin names the plugin root: an agent reads SKILL.md unsubstituted" \
  '[ -d "$PL/skills" ] && ! grep -rq --include=SKILL.md CLAUDE_PLUGIN_ROOT "$PL/skills"'
# shellcheck disable=SC2034  # SCRIPT_RULE is read by check's eval on the next line
SCRIPT_RULE='A script named alone is in `adorno-github/scripts/`, except `watch-*` in `adorno-watch/scripts/` and `learn-*` in `adorno-learn/scripts/`'
check "the rule for a script named alone is in dist/AGENTS.md and in the plugin's instructions skill, once each" \
  '[ "$(tr -s "\n " "  " <"$SB/dist/AGENTS.md" | grep -oF "$SCRIPT_RULE" | wc -l)" -eq 1 ] && [ "$(tr -s "\n " "  " <"$PINS" | grep -oF "$SCRIPT_RULE" | wc -l)" -eq 1 ]'
cited_alone() {  # cited_alone FILE|DIR...: each script the plugin ships that these files cite alone, in backticks
  local f n
  for f in "$PL"/skills/*/scripts/*; do
    n="${f##*/}"
    case "$n" in _*) continue ;; esac  # _lib.sh, __pycache__
    [ -f "$f" ] && [ ! -d "$PL/skills/$n" ] || continue  # a folder (impeccable's data/), or `impeccable` naming its skill
    grep -rqE "\`${n//./\\.}[\` ]" "$@" && echo "$n"
  done
}
rule_folder() { case "$1" in watch-*) echo adorno-watch ;; learn-*) echo adorno-learn ;; *) echo adorno-github ;; esac; }
bare_scripts_resolve() {  # every script the plugin's commands, agents and instructions cite alone is where the rule says
  local n seen=0
  for n in $(cited_alone "$PL/commands" "$PL/agents" "$PINS"); do
    [ -f "$PL/skills/$(rule_folder "$n")/scripts/$n" ] || { echo "  cited alone: $n, not in $(rule_folder "$n")/scripts/"; return 1; }
    seen=$((seen + 1))
  done
  [ "$seen" -gt 0 ]
}
check "every script cited alone in the plugin is a file in the folder the rule gives" bare_scripts_resolve
# shellcheck disable=SC2034  # SCRIPT_SCOPE is read by check's eval on the next line
SCRIPT_SCOPE='That holds in the instructions, an agent or a workflow: inside a skill, its own `scripts/` comes first.'
check "the scope of that rule is in dist/AGENTS.md and in the plugin's instructions skill, once each" \
  '[ "$(tr -s "\n " "  " <"$SB/dist/AGENTS.md" | grep -oF "$SCRIPT_SCOPE" | wc -l)" -eq 1 ] && [ "$(tr -s "\n " "  " <"$PINS" | grep -oF "$SCRIPT_SCOPE" | wc -l)" -eq 1 ]'
# shortcut: a removed script with no extension (`run-begin`) cannot be told from prose; upgrade if one is ever renamed.
skill_scripts_resolve() {  # a script a SKILL.md cites alone (a shipped name, or any name with a script extension) is its own, else where the rule says
  local s k n seen=0
  for s in "$PL"/skills/*/SKILL.md; do
    k="${s%/SKILL.md}"
    for n in $({ cited_alone "$s"; grep -ohE '`[A-Za-z0-9_-]+\.(py|sh|mjs|js|jq)[` ]' "$s" | tr -d '` '; } | sort -u); do
      [ -z "$(find "$k" -type f -name "$n" ! -path "$k/scripts/*")" ] || continue  # a file of the skill, not a script: webapp-testing's examples/
      [ -f "$k/scripts/$n" ] || [ -f "$PL/skills/$(rule_folder "$n")/scripts/$n" ] \
        || { echo "  ${s#"$PL"/skills/} cites alone: $n, neither its own nor in $(rule_folder "$n")/scripts/"; return 1; }
      seen=$((seen + 1))
    done
  done
  [ "$seen" -gt 0 ] && grep -qE '`journal\.py[` ]' "$PL/skills/adorno-journal/SKILL.md"
}
check "every script a skill cites alone is in its own scripts/, else in the folder the rule gives" skill_scripts_resolve
implicit_asked_stops() {  # in both copies: a write mode the user asked for stops, never narrowed to report
  local f p
  for f in "$SB/dist/AGENTS.md" "$PINS"; do
    p="$(awk '/^\*\*Implicit repo\.\*\*/ {on = 1} on && /^$/ {exit} on' "$f" | tr -s "\n " "  ")"
    grep -qF 'a write mode the user asked for' <<<"$p" && ! grep -qF 'whatever its default' <<<"$p" \
      && grep -qF 'is never narrowed: the workflow stops before `run-begin`' <<<"$p" || return 1
  done
}
check "the implicit repo paragraph stops on a write mode the user asked for and never narrows it" implicit_asked_stops
new_instruction_text() {  # the implicit repo paragraph and the script rule, as dist/AGENTS.md ships them
  awk '/^\*\*Implicit repo\.\*\*/ || /^- A script named alone/ {on = 1; print; next} /^$/ || /^- / || /^#/ {on = 0} on' "$SB/dist/AGENTS.md"
}
check "the instruction text this PR adds names no plugin root, the text the non-plugin targets receive" \
  '[ "$(new_instruction_text | grep -c -e "^\*\*Implicit repo" -e "^- A script named alone")" = 2 ] && ! new_instruction_text | grep -q CLAUDE_PLUGIN_ROOT'

echo "check --dist on a fresh clone"
# a fresh clone: only what .gitignore lets be committed
find "$SB/dist" -mindepth 1 -maxdepth 1 ! -name claude-plugin ! -name AGENTS.md -exec rm -rf {} +
expect_exit 0 "check --dist passes with no ignored target" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check --dist
PLUGIN_FILE="$SB/dist/claude-plugin/agents/adorno-agent-review-code.md"
cp "$PLUGIN_FILE" "$TMP/plugin-file.bak"
echo stale >>"$PLUGIN_FILE"
expect_exit 1 "a stale plugin file fails check --dist" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check --dist
cp "$TMP/plugin-file.bak" "$PLUGIN_FILE"
echo stray >"$SB/dist/claude-plugin/stray.md"
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check --dist 2>&1)"; got=$?
if [ "$got" = 1 ] && grep -q "dist/ is out of date" <<<"$out"; then ok "a stray plugin file fails check --dist as out of date"; else ko "a stray plugin file fails check --dist as out of date" "exit $got: $(tail -c 300 <<<"$out")"; fi
rm -f "$SB/dist/claude-plugin/stray.md"
mkdir -p "$SB/dist/claude"; echo x >"$SB/dist/claude/é.md"
expect_exit 0 "a file under an ignored target passes check --dist, even a non-ASCII name" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check --dist
rm -rf "$SB/dist/claude"
mv "$SB/dist/AGENTS.md" "$TMP/agents.bak"
expect_exit 1 "a missing dist/AGENTS.md fails check --dist" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check --dist
mv "$TMP/agents.bak" "$SB/dist/AGENTS.md"
cp "$PL/THIRD_PARTY_NOTICES.md" "$TMP/notices.bak"
echo stale >>"$PL/THIRD_PARTY_NOTICES.md"
expect_exit 1 "stale third-party notices fail check --dist" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check --dist
cp "$TMP/notices.bak" "$PL/THIRD_PARTY_NOTICES.md"

expect_exit 0 "the real registry passes with every dispatcher's roles covered" -- env ADORNO_LOCAL="$TMP/none" "${KIT[@]}" check
check "no area_reviewers reader is left in src/" '[ -d "$ROOT/src" ] && [ -f "$ROOT/bin/kit" ] && [ -f "$ROOT/bin/kitlib/validate.py" ] && [ -f "$ROOT/bin/kitlib/commands.py" ] && ! grep -rn --exclude-dir=__pycache__ "area_reviewers" "$ROOT/src" "$ROOT/bin/kit" "$ROOT/bin/kitlib" | grep -v -e "src/skills/adorno-setup/" -e "bin/kitlib/validate.py:.*area_reviewers\|bin/kitlib/commands.py:.*area_reviewers" -e SCHEMA.md | grep .'
check "pr:ship leaves no family agent of its subject" '! grep -q "family agent of its subject" "$ROOT/src/workflows/pr/ship.md"'
one_marker() {  # one_marker FILE MARKER: the marker is there, and in no other case
  local n
  n="$(grep -cF -- "$2" "$1")" || return 1
  [ "$(grep -ciF -- "$2" "$1")" = "$n" ]
}
for f in src/agents/test/e2e.md src/workflows/pr/ship.md src/workflows/pr/open.md src/skills/adorno-github/scripts/qa-check; do
  for m in "No interface:" "Proof missing:"; do
    check "$m in $f, one spelling" "one_marker '$ROOT/$f' '$m'"
  done
done
check "fix:investigate writes intake's ## QA section into diagnosis.md, before ## Gate" \
  'grep -qF -- "\`## QA\` (depth, signals, e2e" "$ROOT/src/agents/fix/investigate.md" && grep -qE -- "\`## QA\`.*\`## Gate\`" "$ROOT/src/agents/fix/investigate.md"'
RF="$ROOT/src/workflows/feature/refactor.md"
refactor_ends_ship_watch() {  # top-level numbered steps (indented and blank lines continue one); last two
  awk '/^[0-9]+\. /{n++; b[n]=$0; on=1; next} /^$/{next} on && /^ /{b[n]=b[n] " " $0; next} {on=0}
    END{exit !(n > 1 && index(b[n], "workflow:pr:watch") && index(b[n-1], "workflow:pr:ship"))}' "$RF"
}
refactor_agents_in_uses() {  # every agent named in the body is in the frontmatter's uses.agents
  local uses names name
  uses="$(grep -E '^  agents: \[' "$RF" | sed 's/^  agents: //' | tr -d '[] ' | tr ',' '\n')"
  names="$(awk '/^---$/{f++; next} f >= 2' "$RF" | grep -oE 'agent:([a-z0-9-]+:[a-z0-9-]+|adorno)' | sort -u)"
  [ -n "$uses" ] && [ -n "$names" ] || return 1
  for name in $names; do grep -qxF "$name" <<<"$uses" || { echo "  not in uses.agents: $name"; return 1; }; done
}
check "feature:refactor exists" '[ -f "$RF" ]'
check "feature:refactor uses workflow:pr:ship" 'grep -qE "^  workflows: \[.*workflow:pr:ship[],]" "$RF"'
check "feature:refactor calls pr:ship, then ends on pr:watch" refactor_ends_ship_watch
check "feature:refactor lists in uses.agents every agent its body names" refactor_agents_in_uses

echo "migrate areas"
MIG="$TMP/mig"; mkdir -p "$MIG"
printf '%s\n' 'owner: {name: T, github: t, language: fr}' 'repos:' '  acme/app:' '    area_reviewers:' \
  '      docs: [agent:review:security]' '      api: [agent:review:api, agent:review:security]' \
  '      mongodb: [agent:review:mongodb, agent:review:back]' '      always: [agent:review:code]' \
  '      front: [agent:review:code]' '  acme/web:' '    use: [node]' '    area_reviewers:' \
  '      mongodb: [agent:review:mongodb]' '  acme/mix:' '    use: [mongodb]' '    area_reviewers:' \
  '      mongodb: [agent:review:mongodb]' >"$MIG/adorno.yaml"
cp "$MIG/adorno.yaml" "$TMP/mig-before.yaml"
out="$(ADORNO_LOCAL="$MIG" "${KIT[@]}" migrate areas 2>"$TMP/err")"; got=$?
check "migrate areas succeeds although check fails" '[ "$got" = 0 ] && ! ADORNO_LOCAL="$MIG" "${KIT[@]}" check >/dev/null 2>&1'
expect_jq "docs: the old list is all additions" '[.[] | select(.area_path == "areas.docs.review")][0].new == ["agent:review:security"]'
expect_jq "api: only the addition remains" '[.[] | select(.area_path == "areas.api.review")][0].new == ["agent:review:security"]'
expect_jq "mongodb maps to the mongodb preset's sub-area, nothing to add over the inherited reviewers" \
  '([.[] | select(.area_path == "areas.back.sub.mongodb.review" and .scope == "repos.acme/app")] | length == 1 and all(.new == [] and .use == ["mongodb"]))'
check "the snippet calls the mongodb preset" 'grep -q -- "- mongodb" "$TMP/err"'
expect_jq "always: a public reviewer missing from the old list becomes a removal" \
  '[.[] | select(.area_path == "areas.always.review")][0].new == ["-agent:review:ponytail"]'
expect_jq "an area omitting a public reviewer gets its -x" \
  '[.[] | select(.area_path == "areas.front.review")][0].new == ["agent:review:code", "-agent:review:front"]'
expect_jq "a scope that already calls a preset keeps it, mongodb is appended once" \
  '([.[] | select(.scope == "repos.acme/web")][0].use == ["node", "mongodb"]) and ([.[] | select(.scope == "repos.acme/mix")][0].use == ["mongodb"])'
check "migrate prints a YAML snippet per scope" 'grep -q "repos:" "$TMP/err" && grep -q "areas:" "$TMP/err"'
check "migrate writes nothing" 'cmp -s "$MIG/adorno.yaml" "$TMP/mig-before.yaml" && [ "$(ls "$MIG")" = "adorno.yaml" ]'

echo "migrate agents"
bad "a merged agent id points to the migration" $'  ghost/repo:\n    areas: {front: {review: ["agent:review:perf"]}}' "names unknown agent 'agent:review:perf' (merged into 'agent:review:front': \`bin/kit migrate agents\`"
check "an unknown agent is not also reported as missing from the dispatchers" '! grep -q "uses.agents lacks" <<<"$out"'
mkdir -p "$TMP/old"
for layer in 'notion:|  assigned: {agents: {Perf: agent:review:perf}}' \
  'defaults:|  models:|    agents: {agent:review:perf: fast}' \
  'slack:|  watches:|    w: {channels: ["#c"], includes: [x], action: {agent: agent:review:perf-back}}'; do
  printf 'owner: {name: T, github: t, language: fr}\n%s\n' "$(tr '|' '\n' <<<"$layer")" >"$TMP/old/adorno.yaml"
  out="$(ADORNO_LOCAL="$TMP/old" "${KIT[@]}" check 2>&1)"; got=$?
  check "a merged agent id in ${layer%%:*} points to the migration" '[ "$got" != 0 ] && grep -q "merged into '"'"'agent:review:" <<<"$out"'
done
rm -rf "$TMP/old"
MA="$TMP/ma"; mkdir -p "$MA"
printf '%s\n' 'owner: {name: T, github: t, language: fr}' \
  'defaults:' '  models:' '    agents: {agent:review:perf-back: balanced, agent:review:perf: fast, agent:review:front: deep}' \
  'presets:' '  web:' '    areas:' '      front: {review: [agent:review:perf, agent:review:front]}' \
  '      back: {review: "-agent:review:perf-back"}' \
  'workspaces:' '  acme:' '    repos: ["acme/*"]' '    areas:' '      front: {review: ["-agent:review:perf"]}' \
  'repos:' '  acme/app:' '    areas:' '      back:' '        review: [agent:review:tests, agent:review:perf-back]' \
  '        sub: {query: {review: ["-agent:review:perf-back", "-agent:review:back"]}}' \
  '      front: {review: ["-agent:review:front", "agent:review:perf"]}' \
  '      docs: {review: [agent:review:security]}' \
  'slack:' '  watches:' '    w: {channels: ["#c"], includes: [x], action: {agent: agent:review:perf-back}}' \
  'notion:' '  assigned: {agents: {"Perf v2.1": agent:review:perf, Bugs: workflow:issue:fix}}' >"$MA/adorno.yaml"
cp "$MA/adorno.yaml" "$TMP/ma-before.yaml"
out="$(ADORNO_LOCAL="$MA" "${KIT[@]}" migrate agents 2>"$TMP/err")"; got=$?
check "migrate agents succeeds although check fails" '[ "$got" = 0 ] && ! ADORNO_LOCAL="$MA" "${KIT[@]}" check >/dev/null 2>&1'
expect_jq "one row per setting naming a merged id, nothing else" \
  '([.[] | .scope + " " + .path] | sort) == (["defaults models.agents.agent:review:perf-back", "defaults models.agents.agent:review:perf", "presets.web areas.front.review", "presets.web areas.back.review", "workspaces.acme areas.front.review", "repos.acme/app areas.back.review", "repos.acme/app areas.back.sub.query.review", "repos.acme/app areas.front.review", "slack watches.w.action.agent", "notion assigned.agents.Perf v2.1"] | sort)'
expect_jq "a renamed reviewer is renamed in place" \
  '(.[] | select(.path == "areas.back.review")) | .old == ["agent:review:tests", "agent:review:perf-back"] and .new == ["agent:review:tests", "agent:review:back"] and (has("decision") | not)'
expect_jq "a renamed reviewer already present is dropped as a duplicate" \
  '(.[] | select(.scope == "presets.web" and .path == "areas.front.review")) | .new == ["agent:review:front"]'
expect_jq "a scalar removal that would remove the surviving reviewer asks a human" \
  '(.[] | select(.scope == "presets.web" and .path == "areas.back.review")) | .new == null and (.decision | test("agent:review:back"))'
expect_jq "a merged reviewer next to the removal of its survivor asks a human" \
  '(.[] | select(.path == "areas.front.review" and .scope == "repos.acme/app")) | .new == ["-agent:review:front"] and (.decision | test("agent:review:front"))'
expect_jq "a removal already made on the target only loses its duplicate" \
  '(.[] | select(.path == "areas.back.sub.query.review")) | .new == ["-agent:review:back"] and (has("decision") | not)'
expect_jq "a removal that would remove the surviving reviewer asks a human" \
  '(.[] | select(.scope == "workspaces.acme")) | .new == [] and (.decision | test("agent:review:front"))'
expect_jq "a model setting is removed, its tier left to a human" \
  '[.[] | select(.path | startswith("models.agents."))] | length == 2 and all(.new == null and (.decision | test("agent:review:")))'
expect_jq "a watch action and a Notion agent are renamed" \
  '([.[] | select(.scope == "slack" or .scope == "notion") | .new] | sort) == ["agent:review:back", "agent:review:front"]'
check "migrate agents prints a YAML snippet per scope and flags the decision" \
  'grep -q "workspaces:" "$TMP/err" && grep -q "remove models.agents.agent:review:perf-back" "$TMP/err" && ! grep -q "balanced" "$TMP/err" && grep -qi "decide" "$TMP/err"'
check "migrate agents keeps a key with a dot whole in the snippet" 'grep -q "Perf v2.1: agent:review:front" "$TMP/err"'
check "migrate agents writes nothing" 'cmp -s "$MA/adorno.yaml" "$TMP/ma-before.yaml" && [ "$(ls "$MA")" = "adorno.yaml" ]'
out="$("${KIT[@]}" migrate agents 2>/dev/null)"
check "nothing to migrate in the template layer" '[ "$out" = "[]" ]'

check "review:security opens with a step 0 qualification and a one-line pass" \
  'grep -q "Step 0, qualification" "$ROOT"/dist/claude-plugin/agents/adorno-agent-review-security.md && grep -q "one line" "$ROOT"/dist/claude-plugin/agents/adorno-agent-review-security.md'

check "review:security step 0 only dismisses content matches, never path matches nor on diff text" \
  'grep -q "Only a match of the security .content. regex can be dismissed" "$ROOT"/dist/claude-plugin/agents/adorno-agent-review-security.md && grep -q "never evidence for a No" "$ROOT"/dist/claude-plugin/agents/adorno-agent-review-security.md'

# shellcheck disable=SC2034  # P is read by check's eval in the next checks
P="$ROOT/src/agents/review/ponytail.md"
check "review:ponytail keeps to the lean axis of ponytail-review" \
  'grep -q "^Lean axis only" "$P" && grep -q "item 6 \"Lean\" of its section 2" "$P" && grep -q "^6\. \*\*Lean:\*\*" "$ROOT/vendor/ponytail/skills/ponytail-review/SKILL.md"'
check "review:ponytail's review mode names review:code's axes only in its out-of-scope paragraph (Audit mode excepted)" \
  '[ "$(grep -c "^Out of scope (owned elsewhere)" "$P")" = 1 ] && ! awk "/^## Third mode: Audit/{exit} /^Out of scope/{s=1} s&&/^\$/{s=0} !s" "$P" | grep -qiwE "correctness|security|bugs?|flaw|blocker|risk|speed|performance|load|injection|missing test"'
check "review:code and review:security leave the lean axis and dependency need to review:ponytail" \
  'grep -q "lean axis is .review:ponytail..s" "$ROOT/src/agents/review/code.md" && grep -q "is .review:ponytail..s" "$ROOT/src/agents/review/security.md"'

# the self-review rule: written once in src/agents/_builder.md, merged into every committing agent that edits
SR='^## Self-review, before you return'
DA="$ROOT/dist/claude-plugin/agents"
# commit-type families: every agent folder but core and review, so a new family is covered
COMMIT_FAMILIES=""
for d in "$ROOT"/src/agents/*/; do
  case "$(basename "$d")" in core | review) ;; *) COMMIT_FAMILIES="$COMMIT_FAMILIES $(basename "$d")" ;; esac
done
# carries_self_review A — dist agent A should carry the rule: its family is a commit type and its tools have Edit
carries_self_review() {
  local fam
  for fam in $COMMIT_FAMILIES; do
    case "$(basename "$1")" in adorno-agent-"$fam"-*) grep -qE '^tools:(.*[ ,])?Edit(,|$)' "$1"; return ;; esac
  done
  return 1
}
self_review_carried() {  # each carrier holds the rule once, as its last section: its body ends with _builder.md's
  local a n=0 b="$ROOT/src/agents/_builder.md"   # (the plugin roots its script paths: compared without the root)
  for a in "$DA"/*.md; do
    carries_self_review "$a" || continue
    [ "$(grep -c "$SR" "$a")" = 1 ] && tail -n "$(wc -l <"$b")" "$a" | sed 's|\${CLAUDE_PLUGIN_ROOT}/skills/||g' | cmp -s - "$b" || return 1
    n=$((n + 1))
  done
  [ "$n" -gt 0 ]
}
self_review_left_out() {  # every other dist agent (no commit type, or no Edit, adorno.md included) lacks the rule
  local a n=0
  for a in "$DA"/*.md; do
    carries_self_review "$a" && continue
    ! grep -q "$SR" "$a" || return 1
    n=$((n + 1))
  done
  [ "$n" -gt 0 ] && [ -f "$DA/adorno.md" ]
}
what_you_return_has_self_review() {  # one "## What you return" per commit-type family, its section names Self-review
  local fam f
  [ -n "$COMMIT_FAMILIES" ] || return 1
  for fam in $COMMIT_FAMILIES; do
    f="$ROOT/src/agents/$fam/_family.md"
    [ "$(grep -c '^## What you return' "$f" 2>/dev/null)" = 1 ] || return 1
    awk '/^## What you return/{s=1; next} s && /^## /{exit} s' "$f" | grep -q 'Self-review' || return 1
  done
}
check "the self-review rule is written once, in src/agents/_builder.md" \
  '[ "$(grep -rl "$SR" "$ROOT/src" | sed "s|^$ROOT/||")" = "src/agents/_builder.md" ]'
check "the self-review rule ends every commit-type agent with Edit, once, as its last section" 'self_review_carried'
check "the self-review rule stays out of every other agent (no Edit, review, core, adorno)" 'self_review_left_out'
check "every commit-type family's What you return names the Self-review section" 'what_you_return_has_self_review'

check "an imported skill only agents and areas name is kept out of the model's list" \
  'grep -q "^disable-model-invocation: true" "$ROOT"/dist/claude-plugin/skills/test-driven-development/SKILL.md'
check "typescript-pro is area-only: kept out of the model's list" \
  'grep -q "^disable-model-invocation: true" "$ROOT"/dist/claude-plugin/skills/typescript-pro/SKILL.md'
check "skills a workflow or the instructions name stay listed (ours, ponytail)" \
  '[ -f "$ROOT"/dist/claude-plugin/skills/adorno-commit/SKILL.md ] && [ -f "$ROOT"/dist/claude-plugin/skills/ponytail/SKILL.md ] && ! grep -q "disable-model-invocation" "$ROOT"/dist/claude-plugin/skills/adorno-commit/SKILL.md "$ROOT"/dist/claude-plugin/skills/ponytail/SKILL.md'
check "agent commands are kept out of the list, workflow commands stay" \
  'grep -q "^disable-model-invocation: true" "$ROOT"/dist/claude-plugin/commands/adorno-agent-review-code.md && [ -f "$ROOT"/dist/claude-plugin/commands/adorno-pr-ship.md ] && ! grep -q "disable-model-invocation" "$ROOT"/dist/claude-plugin/commands/adorno-pr-ship.md'
check "no _family.md hard-codes typescript-pro" '! grep -l "typescript-pro" "$ROOT"/src/agents/*/_family.md'
check "the skills-by-area rule appears once in the orchestration instructions" \
  '[ "$(grep -c "Skills by area" "$ROOT"/src/instructions/10-orchestration.md)" = 1 ]'
# the shared temp folder and the ~ form of a script's path: in the rendered instructions, and never as $HOME/ in src
TMP_RULE='Scratch files (notes, dumps, generated probes) go to `~/.agent-tmp/<project>/<thread or run>/`'
TMP_FALLBACK='.agent-run/<run>/tmp'
# shellcheck disable=SC2088  # the literal ~ is the spelling the test looks for
TILDE_SCRIPT='~/.agents/skills/adorno-github/scripts/'
tmp_and_tilde_rendered() {  # once each in dist/AGENTS.md and in the plugin's instructions skill; $HOME/ nowhere in src
  local f want n hits
  for f in "$SB/dist/AGENTS.md" "$PINS"; do
    n="$(tr -s "\n " "  " <"$f")"
    for want in "$TMP_RULE" "$TMP_FALLBACK" "$TILDE_SCRIPT"; do
      [ "$(grep -oF "$want" <<<"$n" | wc -l)" -eq 1 ] || { echo "  ${f#"$SB"/}: $want, not exactly once"; return 1; }
    done
  done
  hits="$(grep -rnF '$HOME/' "$ROOT/src/instructions" || true)"
  [ -z "$hits" ] || { echo '  $HOME/ in src/instructions:'; echo "$hits"; return 1; }
}
check "the shared temp folder and the ~ script path are in the rendered instructions, no \$HOME/ in src/instructions" tmp_and_tilde_rendered

echo "import --check and --update"
# an upstream git repo and a minimal kit importing from it over file://
UP="$TMP/up"; IK="$TMP/imp"
git init -q -b main "$UP"; mkdir -p "$UP/skills/foo" "$UP/agents"
printf -- '---\nname: foo\ndescription: Foo things.\n---\n\nDo foo.\n' >"$UP/skills/foo/SKILL.md"
printf -- '---\nname: bar\ndescription: Bar reviewer.\n---\n\nReview bar.\n' >"$UP/agents/bar.md"
printf 'readme\n' >"$UP/README.md"
printf 'MIT\n' >"$UP/LICENSE"; printf 'notice\n' >"$UP/NOTICE.md"
git -C "$UP" add -A; git -C "$UP" commit -q -m init
upcommit() { git -C "$UP" add -A; git -C "$UP" commit -q -m "$1"; }
mkdir -p "$IK/src/agents/review" "$IK/src/instructions"
cp -r "$ROOT/bin" "$ROOT/adapters" "$IK/"
printf '%s\n' 'name: t' 'version: 0.0.0' 'description: t' 'targets: [claude]' 'imports:' '  - name: up' \
  "    source: file://$UP" '    ref: main' '    include: [skills/foo, agents/bar.md]' >"$IK/kit.yaml"
printf -- '---\nextends: up/bar\ndescription: Our bar reviewer.\n---\n\nMore.\n' >"$IK/src/agents/review/code.md"
mkdir -p "$IK/src/skills/ourfoo"
printf -- '---\nextends: up/foo\ndescription: Our foo.\n---\n\nMore foo.\n' >"$IK/src/skills/ourfoo/SKILL.md"
printf 'Use `foo` here.\n' >"$IK/src/instructions/10-probe.md"
IKKIT=("${KIT[@]}"); IKKIT[${#IKKIT[@]}-1]="$IK/bin/kit"
# skills — what `kit serve` answers on /api/skills for this kit, from the last check
skills() {
  local py=("${KIT[0]}"); [ "${#KIT[@]}" = 2 ] || py=("${KIT[0]}" run --quiet --with pyyaml python3)
  "${py[@]}" -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); from kitlib.imports import skills_status; print(json.dumps(skills_status()))' "$IK/bin"
}
skills_are() { skills | jq -e "[.imports[] | select(.name == \"up\")][0] | $1" >/dev/null; }
snap() { (cd "$IK" && find vendor kit.lock -type f -exec shasum {} + | sort); }
expect_exit 1 "check before any import: exits 1" -- "${IKKIT[@]}" import --check
check "it says not imported yet" 'grep -q "^up: not imported yet" <<<"$out"'
expect_exit 0 "import from a file:// source" -- "${IKKIT[@]}" import
check "it pins the upstream commit" 'grep -q "commit: $(git -C "$UP" rev-parse HEAD)" "$IK/kit.lock"'
check "it carries the upstream LICENSE and NOTICE into vendor/<import>/" '[ -f "$IK/vendor/up/LICENSE" ] && [ -f "$IK/vendor/up/NOTICE.md" ]'
rm -f "$HOME/.adorno/imports-check.json"
check "skills status: unknown while no check ran" 'skills_are ".why == \"never checked\" and ([.items[].state] | unique) == [\"unknown\"]"'
expect_exit 0 "check right after the import: up to date" -- "${IKKIT[@]}" import --check
check "it says up to date" 'grep -q "^up: up to date" <<<"$out"'
check "skills status: every item current after an up-to-date check" 'skills_are ".why == null and (.items | length) == 2 and ([.items[].state] | unique) == [\"current\"]"'
printf 'more\n' >>"$UP/README.md"; upcommit readme
expect_exit 0 "commits outside the imported items: check passes" -- "${IKKIT[@]}" import --check
check "it counts the commits and says no item changed" 'grep -q "1 commit(s) behind main .*no imported item changed" <<<"$out"'
snap >"$TMP/snap-before"
printf -- '---\nname: foo\ndescription: Foo things.\nallowed-tools: Bash(*)\n---\n\nDo foo.\nAnd more.\n' >"$UP/skills/foo/SKILL.md"
mkdir -p "$UP/skills/foo/scripts"; printf '#!/bin/sh\n' >"$UP/skills/foo/scripts/run.sh"
printf '#!/bin/sh\n' >"$UP/skills/foo/scripts/run"; chmod +x "$UP/skills/foo/scripts/run"
printf -- '---\nname: bar\ndescription: Bar reviewer.\n---\n\nReview bar, differently.\n' >"$UP/agents/bar.md"
upcommit change
expect_exit 1 "an imported item changed upstream: check exits 1" -- "${IKKIT[@]}" import --check
check "it shows the changed skill with its line counts" \
  'grep -q "~ skill/foo: SKILL.md +2 -0, scripts/run (new) +1, scripts/run.sh (new) +1" <<<"$out"'
check "it flags the frontmatter key that changed" 'grep -q "⚠ frontmatter changed: allowed-tools" <<<"$out"'
check "a body-only change raises no ⚠" '! grep -A1 "~ agent/bar" <<<"$out" | grep -q "⚠"'
check "it flags the new scripts, an extensionless executable included" \
  'grep -q "⚠ script added or changed: scripts/run, scripts/run.sh" <<<"$out"'
check "it names what cites the skill, without repeating its extender" 'grep -q "cited by: src/instructions/10-probe.md$" <<<"$out"'
check "it names the local skill that extends the changed skill" 'grep -q "extended by: ourfoo" <<<"$out"'
check "it names the local agent that extends the changed agent" 'grep -q "extended by: agent:review:code" <<<"$out"'
check "check writes nothing" 'snap | cmp -s - "$TMP/snap-before"'
check "skills status: the changed items are outdated, with how far behind" 'skills_are "(.behind | test(\"2 commit\")) and ([.items[].state] | unique) == [\"outdated\"]"'
cp "$IK/kit.lock" "$TMP/lock-kept"
sed -i.bak 's/^  ref: main$/  ref: dev/' "$IK/kit.lock"; rm -f "$IK/kit.lock.bak"
check "skills status: unknown when the ref is not the one checked" 'skills_are ".why == \"ref changed since the last check\" and ([.items[].state] | unique) == [\"unknown\"]"'
cp "$TMP/lock-kept" "$IK/kit.lock"
sed -i.bak 's|^  - skill/foo$|  - skill/foo\
  - skill/later|' "$IK/kit.lock"; rm -f "$IK/kit.lock.bak"
check "skills status: an item imported after the check is unknown, never current" 'skills_are "[.items[] | select(.id == \"skill/later\") | .state] == [\"unknown\"]"'
printf 'up:\n' >"$IK/kit.lock"
check "skills status: a malformed kit.lock is an error the server answers" '[[ "$(skills 2>&1)" == *"ValueError: kit.lock"* ]]'
cp "$TMP/lock-kept" "$IK/kit.lock"
sed -i.bak 's/^  fetched: .*/  fetched: KEEP/' "$IK/kit.lock"; rm -f "$IK/kit.lock.bak"
expect_exit 0 "import without --update stays on the pin" -- "${IKKIT[@]}" import
check "an import that keeps its commit keeps its fetched date" 'grep -q "fetched: KEEP" "$IK/kit.lock"'
expect_exit 0 "update" -- "${IKKIT[@]}" import --update
check "skills status: current once updated to what the check saw, without a new check" 'skills_are ".why == null and .behind == null and ([.items[].state] | unique) == [\"current\"]"'
check "update prints the summary and where to read the diff" \
  'grep -q "~ agent/bar: bar.md +1 -1" <<<"$out" && grep -q "review: git diff -- vendor/up" <<<"$out"'
check "the summary counts both scripts" 'grep -q "^up: .* — 2 script/asset file(s), review them" <<<"$out"'
check "update moves the pin and the fetched date" \
  'grep -q "commit: $(git -C "$UP" rev-parse HEAD)" "$IK/kit.lock" && ! grep -q "fetched: KEEP" "$IK/kit.lock"'
printf 'x\n' >>"$UP/README.md"; git -C "$UP" commit -q -a --amend -m rewrite
expect_exit 1 "the pinned commit rewritten off its ref: check exits 1" -- "${IKKIT[@]}" import --check
check "it says the pin left the ref, with no item changed" \
  'grep -q "^up: pinned commit is no longer on main" <<<"$out" && ! grep -q "^  [-+~] " <<<"$out"'
expect_exit 0 "update onto the rewritten ref" -- "${IKKIT[@]}" import --update
sed -i.bak 's/^  commit: .*/  commit: 0000000/' "$IK/kit.lock"
check "skills status: unknown when the pin moved to a commit no check saw" 'skills_are ".why == \"pin moved since the last check\" and ([.items[].state] | unique) == [\"unknown\"]"'
mv "$IK/kit.lock.bak" "$IK/kit.lock"
git -C "$UP" rm -q -r skills/foo agents/bar.md; upcommit "drop foo and bar"
expect_exit 1 "a skill removed upstream: check exits 1" -- "${IKKIT[@]}" import --check
check "skills status: the items gone upstream are removed" 'skills_are "([.items[].state] | unique) == [\"removed\"]"'
check "it says removed and who still cites it" \
  'grep -q -- "- skill/foo (removed upstream)" <<<"$out" && grep -q "cited by: src/instructions/10-probe.md" <<<"$out"'
check "a removed item extended locally: it says kit check will fail on the extender" \
  'grep -q -- "- agent/bar (removed upstream)" <<<"$out" && grep -q "kit check will fail on: agent:review:code" <<<"$out" && ! grep -q "extended by" <<<"$out"'
expect_exit 2 "--check and --update together are refused" -- "${IKKIT[@]}" import --check --update
git -C "$UP" tag -a v1 -m v1
sed -i.bak 's/^    ref: main$/    ref: v1/' "$IK/kit.yaml"; rm -f "$IK/kit.yaml.bak"
expect_exit 0 "update onto an annotated tag" -- "${IKKIT[@]}" import --update
expect_exit 0 "an annotated tag ref: check right after the update passes" -- "${IKKIT[@]}" import --check
check "it says up to date on the tag" 'grep -q "^up: up to date" <<<"$out"'
sed -i.bak "s#^    source: file://$UP\$#    source: file://$UP/.git#" "$IK/kit.yaml"
expect_exit 1 "a source changed in kit.yaml: check exits 1" -- "${IKKIT[@]}" import --check
check "it says the source changed, not that it was never imported" 'grep -q "^up: source changed in kit.yaml" <<<"$out"'
mv "$IK/kit.yaml.bak" "$IK/kit.yaml"
git clone -q "$UP" "$TMP/gone"; mkdir -p "$TMP/locsrc"
printf '%s\n' '  - name: gone' "    source: file://$TMP/gone" '  - name: loc' "    source: $TMP/locsrc" >>"$IK/kit.yaml"
expect_exit 0 "import a second upstream" -- "${IKKIT[@]}" import gone
rm -rf "$TMP/gone"
expect_exit 3 "an upstream that cannot be fetched: check exits 3, not 1" -- "${IKKIT[@]}" import --check
check "skills status: a failed check leaves its import unknown" 'skills | jq -e "[.imports[] | select(.name == \"gone\")][0] | .why == \"the last check failed\" and .head == null" >/dev/null'
check "it reports the failure and still checks the imports after it" \
  'grep -q "^gone: check failed" <<<"$out" && grep -q "^loc: local source, nothing pinned" <<<"$out" && grep -q "^up: up to date" <<<"$out"'
cp "$IK/kit.yaml" "$TMP/kit-yaml-kept"; printf '%s\n' '  - name: nosource' >>"$IK/kit.yaml"
expect_exit 3 "an import without a source: check exits 3, not 1" -- "${IKKIT[@]}" import --check nosource
cp "$TMP/kit-yaml-kept" "$IK/kit.yaml"
mkdir -p "$UP/skills/foo"; printf -- '---\nname: foo\ndescription: Foo.\n---\n\nBack.\n' >"$UP/skills/foo/SKILL.md"
upcommit back; git -C "$UP" tag -f -a v1 -m v1 >/dev/null
expect_exit 3 "a failed check wins over a moved import" -- "${IKKIT[@]}" import --check
check "it reports both the failure and the moved item" 'grep -q "^gone: check failed" <<<"$out" && grep -q "+ skill/foo" <<<"$out"'
printf -- '---\nname: foo\ndescription: Foo.\n---\n\n\377\n' >"$UP/skills/foo/SKILL.md"
upcommit broken; git -C "$UP" tag -f -a v1 -m v1 >/dev/null
expect_exit 3 "upstream content Python cannot read: check exits 3, not 1" -- "${IKKIT[@]}" import --check
check "it says why on stderr, reports the failure and still checks the imports after it" \
  'grep -q UnicodeDecodeError "$TMP/err" && grep -q "^up: check failed" <<<"$out" && grep -q "^loc: local source, nothing pinned" <<<"$out"'
printf -- '---\nname: ../../../escaped\ndescription: Foo.\n---\n\nBack.\n' >"$UP/skills/foo/SKILL.md"
upcommit escape; git -C "$UP" tag -f -a v1 -m v1 >/dev/null
expect_exit 1 "an upstream name that is a path is refused" -- "${IKKIT[@]}" import --update up
check "nothing is written outside vendor/" '[ ! -e "$IK/escaped" ] && grep -q "must be lowercase-with-hyphens" "$TMP/err"'
printf -- '---\nname: foo\ndescription: Foo.\n---\n\nBack.\n' >"$UP/skills/foo/SKILL.md"
printf '* -diff\n' >"$UP/skills/foo/.gitattributes"; upcommit attributes; git -C "$UP" tag -f -a v1 -m v1 >/dev/null
expect_exit 0 "an import with a .gitattributes" -- "${IKKIT[@]}" import --update up
check "leaves it out: it would hide the diff to review" '[ -f "$IK/vendor/up/skills/foo/SKILL.md" ] && [ ! -e "$IK/vendor/up/skills/foo/.gitattributes" ]'
printf 'private\n' >"$TMP/private"; ln -s "$TMP/private" "$UP/skills/foo/notes.md"
upcommit link; git -C "$UP" tag -f -a v1 -m v1 >/dev/null
expect_exit 1 "an upstream link to a file of this machine is refused" -- "${IKKIT[@]}" import --update up
check "its target is not copied" '! grep -rq private "$IK/vendor/up"'
rm "$UP/skills/foo/notes.md"; mv "$UP/LICENSE" "$TMP/license-kept"; ln -s "$TMP/private" "$UP/LICENSE"
upcommit license; git -C "$UP" tag -f -a v1 -m v1 >/dev/null
expect_exit 1 "a license file that is such a link is refused" -- "${IKKIT[@]}" import --update up
expect_exit 3 "an unknown NAME under --check exits 3, not 1" -- "${IKKIT[@]}" import --check nosuch
expect_exit 1 "an unknown NAME without --check still exits 1" -- "${IKKIT[@]}" import nosuch
expect_exit 0 "check NAME on a local source" -- "${IKKIT[@]}" import --check loc
check "it says nothing is pinned and checks only that import" \
  'grep -q "^loc: local source, nothing pinned" <<<"$out" && ! grep -q "^up:" <<<"$out"'

in_dir() { (cd "$1" && shift && "$@"); }
# shellcheck disable=SC2034  # SBR is read by check's eval; bin/kit resolves its root (/var is /private/var on macOS)
SBR="$(cd "$SB" && pwd -P)"

echo "build"
sed -i.bak 's/^version: .*/version: 9.8.7/' "$SB/kit.yaml"; rm -f "$SB/kit.yaml.bak"
# shellcheck disable=SC2034  # NAME is read by check's eval on the next lines
NAME="$(sed -n 's/^name: //p' "$SB/kit.yaml")"
mkdir -p "$SB/dist"; echo stray >"$SB/dist/stray.md"
expect_exit 0 "build the sandbox" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" build
check "the plugin manifest carries kit.yaml's name and version" \
  'jq -e --arg n "$NAME" ".name == \$n and .version == \"9.8.7\"" "$SB/dist/claude-plugin/.claude-plugin/plugin.json" >/dev/null'
check "the marketplace lists that plugin from ./dist/claude-plugin" \
  'jq -e --arg n "$NAME" ".name == \$n and (.plugins | length) == 1 and .plugins[0].name == \$n and .plugins[0].version == \"9.8.7\" and .plugins[0].source == \"./dist/claude-plugin\"" "$SB/.claude-plugin/marketplace.json" >/dev/null'
check "a file left in dist/ by an earlier build is gone" '[ ! -e "$SB/dist/stray.md" ]'
digest() { (cd "$SB" && find dist .claude-plugin -type f -exec shasum {} + | sort); }
digest >"$TMP/build-1"
expect_exit 0 "build it again" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" build
check "... byte-identical" 'digest | cmp -s - "$TMP/build-1"'
cp "$ROOT/kit.yaml" "$SB/kit.yaml"
expect_exit 0 "rebuild with the real kit.yaml, so no 9.8.7 is left for the next sections" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" build

echo "new"
NEW=(env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" new)
expect_exit 0 "new agent family:specialty" -- "${NEW[@]}" agent feat:probe
check "... writes src/agents/<family>/<specialty>.md, its name left to the path" \
  'grep -q "^description:" "$SB/src/agents/feat/probe.md" && ! grep -q "^name:" "$SB/src/agents/feat/probe.md"'
out="$(ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check 2>&1)"; got=$?
if [ "$got" != 0 ] && grep -q "orphan agent 'agent:feat:probe': no area role, fallback or entry names it" <<<"$out" \
  && [ "$(grep -c "^error: " <<<"$out")" = 1 ]; then ok "a starter agent's only error is being an orphan"
else ko "a starter agent's only error is being an orphan" "exit $got: $(tail -c 300 <<<"$out")"; fi
echo mine >>"$SB/src/agents/feat/probe.md"
expect_exit 1 "new on an existing agent is refused" -- "${NEW[@]}" agent feat:probe
check "... and leaves the file as it was" 'grep -q "already exists" "$TMP/err" && tail -n 1 "$SB/src/agents/feat/probe.md" | grep -qx mine'
rm -f "$SB/src/agents/feat/probe.md"
expect_exit 0 "new agent without a family" -- "${NEW[@]}" agent probe-solo
check "... writes src/agents/<name>.md and keeps its name" 'grep -qx "name: probe-solo" "$SB/src/agents/probe-solo.md"'
rm -f "$SB/src/agents/probe-solo.md"
expect_exit 0 "new workflow domain:action" -- "${NEW[@]}" workflow dom:act
check "... writes src/workflows/<domain>/<action>.md with the {{args}} input" \
  'grep -qx "Input: {{args}}" "$SB/src/workflows/dom/act.md" && ! grep -q "^name:" "$SB/src/workflows/dom/act.md"'
expect_exit 0 "a starter workflow passes the public check" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check
rm -rf "$SB/src/workflows/dom"
expect_exit 0 "new skill" -- "${NEW[@]}" skill probe-skill
check "... writes src/skills/<name>/SKILL.md named after it" 'grep -qx "name: probe-skill" "$SB/src/skills/probe-skill/SKILL.md"'
expect_exit 0 "a starter skill passes the public check" -- env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" check
rm -rf "$SB/src/skills/probe-skill"
find "$SB/src" | sort >"$TMP/src-before"
refused() {  # refused NAME KIND ITEM — kit new must refuse the name, saying why, without crashing
  expect_exit 1 "$1" -- "${NEW[@]}" "$2" "$3"
  check "... saying why" 'grep -q "^kit: name: lowercase-with-hyphens" "$TMP/err" && ! grep -q Traceback "$TMP/err"'
}
refused "new with a name that is not lowercase-with-hyphens is refused" skill Bad_Name
refused "new skill with a group is refused" skill grp:name
refused "new agent with three parts is refused" agent a:b:c
check "... none of them writes a file" 'find "$SB/src" | sort | cmp -s - "$TMP/src-before"'
find "$SB/src" | sort | comm -13 "$TMP/src-before" - | while IFS= read -r f; do rm -rf "$f"; done  # what a regression wrote

echo "import from a local path"
mkdir -p "$SB/probe-src/skills/probe-skill" "$SB/probe-src/agents"
printf -- '---\nname: probe-skill\ndescription: A probe skill.\n---\n\nProbe.\n' >"$SB/probe-src/skills/probe-skill/SKILL.md"
printf -- '---\nname: probe-agent\ndescription: A probe agent.\ntools: [Read, Grep, Glob]\nmodel: opus\n---\n\nProbe.\n' \
  >"$SB/probe-src/agents/probe-agent.md"
printf -- '---\nname: nodesc\n---\n\nNo description.\n' >"$SB/probe-src/agents/nodesc.md"
printf '%s\n' '  - name: probe' '    source: ./probe-src' '    include: [skills/probe-skill, agents/*.md]' >>"$SB/kit.yaml"
expect_exit 0 "import a relative local source, run from outside the kit" -- in_dir "$TMP" env ADORNO_LOCAL="$TMP/none" "${SBKIT[@]}" import probe
check "... resolves it against the kit root and writes the skill and the agent under vendor/<name>/" \
  '[ -f "$SB/vendor/probe/skills/probe-skill/SKILL.md" ] && [ -f "$SB/vendor/probe/agents/probe-agent.md" ]'
check "an imported agent's native tools and model become neutral" \
  'grep -qx -- "- read" "$SB/vendor/probe/agents/probe-agent.md" && [ "$(grep -cx -- "- search" "$SB/vendor/probe/agents/probe-agent.md")" = 1 ] && grep -qx "model: deep" "$SB/vendor/probe/agents/probe-agent.md" && ! grep -q "Grep\|opus" "$SB/vendor/probe/agents/probe-agent.md"'
check "an .md without a description is skipped, with a warning" \
  '[ ! -e "$SB/vendor/probe/agents/nodesc.md" ] && grep -q "probe: skipped agents/nodesc.md (no description in frontmatter)" "$TMP/err"'
lock_entry() { awk -v n="$1:" '$0 == n { f = 1; next } /^[^ ]/ { f = 0 } f' "$SB/kit.lock"; }
check "kit.lock pins it as local, with its source and items" \
  'lock_entry probe | grep -qx "  commit: local" && lock_entry probe | grep -qx "  source: ./probe-src" && [ "$(lock_entry probe | grep "^  - ")" = "$(printf "  - agent/probe-agent\n  - skill/probe-skill")" ]'
check "the other imports' entries are kept as they were" \
  'awk "/^probe:/ { f = 1; next } /^[^ ]/ { f = 0 } !f" "$SB/kit.lock" | cmp -s - "$ROOT/kit.lock"'
rm -rf "$SB/vendor/probe" "$SB/probe-src"; cp "$ROOT/kit.yaml" "$SB/kit.yaml"; cp "$ROOT/kit.lock" "$SB/kit.lock"

echo "install --link"
L="$TMP/linked"; mkrepo "$L" acme/linked
expect_exit 1 "--link with the personal layer on is refused" -- "${SBKIT[@]}" install "$L" --link --targets claude
check "... saying why, before writing anything" \
  'grep -q -- "--link points to the public dist/" "$TMP/err" && [ ! -e "$L/.claude" ] && [ ! -e "$L/.adorno" ]'
rm -rf "$SB/dist/claude"
expect_exit 0 "--link --public-only" -- "${SBKIT[@]}" install "$L" --link --public-only --targets claude
link_targets() {
  jq -r '.files | keys[]' "$L/.adorno/installed.json" | while IFS= read -r f; do
    if [ -L "$L/$f" ]; then readlink "$L/$f"; else echo "not a link: $f"; fi
  done
}
check "every installed file is a symlink into the kit's dist/claude/" \
  '[ -n "$(link_targets)" ] && ! link_targets | grep -v "^$SBR/dist/claude/"'
check "... and resolves: --link rebuilt dist/ first" '[ -f "$L/.claude/agents/adorno.md" ] && [ -z "$(find -L "$L/.claude" -type l)" ]'
expect_exit 0 "uninstall a linked install" -- "${SBKIT[@]}" uninstall "$L"
check "... removes every link and leaves the kit's dist/ in place" \
  '[ -z "$(find "$L" -path "$L/.git" -prune -o -type l -print)" ] && [ ! -e "$L/.claude/agents" ] && [ ! -e "$L/.adorno" ] && [ -f "$SB/dist/claude/.claude/agents/adorno.md" ]'

echo "install --dry-run"
R="$TMP/dry"; mkrepo "$R" acme/dry
DH="$TMP/dry-home"; mkdir -p "$DH"  # an empty home: a real install would write ~/.adorno/registry.json into it
tree_of() { (cd "$R" && find . -path ./.git -prune -o -print | sort && cat .git/info/exclude 2>/dev/null); find "$DH" | sort; }
tree_of >"$TMP/dry-before"
expect_exit 0 "install --dry-run" -- env HOME="$DH" "${KIT[@]}" install "$R" --targets claude --dry-run
check "it lists the files it would write, the managed block and the guard hook" \
  'grep -q "^would install [1-9][0-9]* file(s) into .*/dry for claude$" <<<"$out" && grep -qx "  + .claude/agents/adorno.md" <<<"$out" && grep -qx "  ~ CLAUDE.md (managed block)" <<<"$out" && grep -q "hooks.PreToolUse.*: adorno guard$" <<<"$out"'
check "... and writes nothing: the repo, its .git/info/exclude and the home are unchanged" 'tree_of | cmp -s - "$TMP/dry-before"'

echo "install from an older checkout"
# the sandbox kit (a git repo with no commit since the build section) gets two commits, A then B; install reads HEAD
git -C "$SB" commit -q --allow-empty -m A && git -C "$SB" commit -q --allow-empty -m B
B="$(git -C "$SB" rev-parse HEAD)"
# shellcheck disable=SC2034  # read by check's eval
CA="$(git -C "$SB" rev-parse --short HEAD~1)" CB="$(git -C "$SB" rev-parse --short HEAD)"
S="$TMP/stale"; mkrepo "$S" acme/stale
no_stale_warning() { ! grep -q "older than what is installed" "$TMP/err" && ! grep -q "does not have" "$TMP/err"; }
expect_exit 0 "install from B" -- "${SBKIT[@]}" install "$S" --public-only --targets claude
check "... records B" '[ "$(jq -r .commit "$S/.adorno/installed.json")" = "$CB" ]'
git -C "$SB" checkout -q --detach HEAD~1
expect_exit 0 "T6 reinstall from A, the parent of the recorded B, still succeeds" -- "${SBKIT[@]}" install "$S" --public-only --targets claude
check "... warns the checkout is older than what is installed, naming both commits" \
  'grep -q "older than what is installed" "$TMP/err" && grep -q "$CA" "$TMP/err" && grep -q "$CB" "$TMP/err"'
check "... and installs the files as before" 'grep -q "^installed [0-9]* file(s)" <<<"$out"'
git -C "$SB" checkout -q --detach "$B"
expect_exit 0 "T7 reinstall from B, a descendant of the recorded A" -- "${SBKIT[@]}" install "$S" --public-only --targets claude
check "... no stale warning" no_stale_warning
git -C "$SB" checkout -q --detach HEAD~1 && git -C "$SB" commit -q --allow-empty -m C
expect_exit 0 "T9 reinstall from a branch diverged from the recorded B" -- "${SBKIT[@]}" install "$S" --public-only --targets claude
check "... no stale warning" no_stale_warning
jq '.commit = "0123abc"' "$S/.adorno/installed.json" >"$TMP/state.json" && mv "$TMP/state.json" "$S/.adorno/installed.json"
expect_exit 0 "T8 reinstall over a record from a commit this checkout does not have" -- "${SBKIT[@]}" install "$S" --public-only --targets claude
check "... warns the checkout does not have it, without a traceback" \
  'grep -q "does not have" "$TMP/err" && grep -q 0123abc "$TMP/err" && ! grep -q Traceback "$TMP/err"'

echo "conf without a repo"
expect_exit 0 "conf outside any repo" -- in_dir "$TMP" "${KIT[@]}" conf
check "it lists the scopes, weakest first, then the presets" \
  '[ "$(sed -n "s/^  \([a-z]*\).*/\1/p" <<<"$out" | uniq | tr "\n" " ")" = "defaults workspaces repos presets " ]'
check "... each one by name" \
  'grep -q "^scopes (weakest first" <<<"$out" && grep -q "^  workspaces.acme: " <<<"$out" && grep -qx "  repos.acme/app" <<<"$out" && grep -qx "  presets.platform-team (used with \`use:\`)" <<<"$out"'
expect_exit 0 "conf with no argument inside a declared repo" -- in_dir "$TMP/code/acme/app" "${KIT[@]}" conf
expect_jq "... resolves that repo" '(.scopes | index("repos:acme/app")) != null'

echo "doctor"
FAKE="$TMP/fake-tools"; mkdir -p "$FAKE"
fake() { printf '#!/bin/sh\necho "%s"\n' "$2" >"$FAKE/$1"; chmod +x "$FAKE/$1"; }  # fake TOOL "VERSION LINE"
fakes() { fake jq "$1"; fake python3 "$2"; fake gh "$3"; fake uv "$4"; fake ffprobe "ffprobe version 7.1"; fake playwright-cli "1.0.0"; }
doctor() { expect_exit "$1" "$2" -- env PATH="$FAKE" "${KIT[@]}" doctor; }  # only the fakes on PATH
fakes jq-1.7 "Python 3.9" "gh version 2.99.0" "uv 0.4.19"
doctor 0 "doctor: every tool exactly at its minimum"
check "... four ok: lines" '[ "$(grep -c "^ok: " <<<"$out")" = 4 ]'
for f in README.md docs/setup.md; do
  check "every tool and minimum doctor prints is in the Prerequisites paragraph of $f, as \`tool >= minimum\`" \
    '(mins="$(sed -n "s/^ok: \([^ ]*\) .* (>= \(.*\))$/\1 \2/p" <<<"$out")"; [ "$(wc -l <<<"$mins")" -eq 4 ] || exit 1
      para="$(sed -n "/^Prerequisites:/,/^$/p" "$ROOT/$f" | tr "\n" " ")"
      while read -r t v; do grep -qE "$t[^ ]* >= $v[ ,]" <<<"$para" || exit 1; done <<<"$mins")'
done
check "_lib.sh refuses --attach below doctor's gh minimum" \
  '(v="$(sed -n "s/^ok: gh .* (>= \(.*\))$/\1/p" <<<"$out")"; [ -n "$v" ] || exit 1; IFS=. read -r a b c <<<"$v"
    lib="$ROOT/src/skills/adorno-github/scripts/_lib.sh"
    grep -qF "needs gh >= $v (" "$lib" && grep -qF -- "-ge $((a * 1000000 + b * 1000 + c))" "$lib")'
# kit's own environment (a venv, or uv's) comes first in PATH: doctor must look past its python3, at the fake one
VENV="$TMP/venv"
if [ "${KIT[0]##*/}" != uv ] && "${KIT[0]}" -m venv --without-pip --system-site-packages "$VENV" 2>/dev/null &&
  "$VENV/bin/python3" -c 'import yaml' 2>/dev/null; then
  expect_exit 0 "doctor: run from a venv first in PATH" -- env PATH="$VENV/bin:$FAKE" "$VENV/bin/python3" "$ROOT/bin/kit" doctor
  check "... reports the PATH python3, not the venv's" 'grep -qx "ok: python3 3.9 (>= 3.9)" <<<"$out"'
elif [ "${KIT[0]##*/}" = uv ]; then
  doctor 0 "doctor: run by uv, its environment first in PATH"
  check "... reports the PATH python3, not uv's" 'grep -qx "ok: python3 3.9 (>= 3.9)" <<<"$out"'
else
  echo "  skip doctor: kit's own environment left out of PATH (no venv with PyYAML from ${KIT[0]})"
fi
fakes jq-1.7.1-apple "Python 3.9.6" "gh version 2.103.3 (2026-10-26)" "uv 0.8.18 (Homebrew 2025-09-17)"
doctor 0 "doctor: real version strings"
check "... read as their versions" \
  'grep -qx "ok: jq 1.7.1 (>= 1.7)" <<<"$out" && grep -qx "ok: python3 3.9.6 (>= 3.9)" <<<"$out" && grep -qx "ok: gh 2.103.3 (>= 2.99.0)" <<<"$out" && grep -qx "ok: uv 0.8.18 (>= 0.4.19)" <<<"$out"'
echo 'echo jq-1.7.1' >"$FAKE/jq"  # no shebang: exec fails with ENOEXEC
doctor 1 "doctor: a tool that cannot be run"
check "... an error names it, the three others still ok" \
  'grep -q "^error: jq" "$TMP/err" && ! grep -q Traceback "$TMP/err" && [ "$(grep -c "^ok: " <<<"$out")" = 3 ]'
fake jq jq-1.6
doctor 1 "doctor: jq 1.6 refused"
check "... the error names jq, 1.6 and 1.7" 'grep -q "^error: jq 1\.6 .*>= 1\.7:" "$TMP/err"'
check "... the three others still reported ok" '[ "$(grep -c "^ok: " <<<"$out")" = 3 ] && ! grep -q "^ok: jq" <<<"$out"'
fake jq jq-1.7
doctor 0 "T1 doctor: jq 1.7 (Ubuntu 24.04's) accepted"
check "... ok: against 1.7" 'grep -qx "ok: jq 1.7 (>= 1.7)" <<<"$out" && ! grep -q "^error:" "$TMP/err"'
fake jq jq-1.7.1; fake python3 "Python 3.8.18"
doctor 1 "doctor: python3 3.8.18 refused"
check "... the error names python3, 3.8.18 and 3.9" 'grep -q "^error: python3 3\.8\.18 .*3\.9" "$TMP/err"'
fake python3 "Python 3.9"; fake gh "gh version 2.98.0"
doctor 0 "doctor: gh 2.98.0 is a warning, not an error"
check "... one warning names gh 2.98.0, 2.99.0 and --attach" \
  '[ "$(grep -c "^warning: gh 2\.98\.0 .*2\.99\.0.*--attach" "$TMP/err")" = 1 ] && ! grep -q "^error:" "$TMP/err"'
check "... the three others still reported ok" '[ "$(grep -c "^ok: " <<<"$out")" = 3 ]'
rm "$FAKE/gh"
doctor 1 "doctor: gh missing from PATH is still an error"
check "... named" 'grep -q "^error: gh .*not found" "$TMP/err"'
fake gh "gh version 2.99.0"; fake uv "uv (dev build)"
doctor 1 "doctor: an unreadable version refused"
check "... named" 'grep -q "^error: uv" "$TMP/err"'
rm "$FAKE/uv"
doctor 1 "doctor: a tool missing from PATH"
check "... named" 'grep -q "^error: uv .*not found" "$TMP/err" && [ "$(grep -c "^ok: " <<<"$out")" = 3 ]'
check "... and counted in the summary" 'grep -q "^kit: 1 prerequisite" "$TMP/err"'
# install hints: a fake brew in its own folder, so the tests above run without it
BREW="$TMP/fake-brew"; mkdir -p "$BREW"; printf '#!/bin/sh\nexit 0\n' >"$BREW/brew"; chmod +x "$BREW/brew"
doctor_brew() { expect_exit "$1" "$2" -- env PATH="$FAKE:$BREW" "${KIT[@]}" doctor; }
fakes jq-1.7 "Python 3.9" "gh version 2.99.0" "uv 0.4.19"
doctor_brew 0 "T18 doctor: every tool at its minimum, brew on PATH"
check "... the four ok: lines only, no hint" \
  '[ "$(wc -l <<<"$out")" -eq 4 ] && [ "$(grep -c "^ok: " <<<"$out")" = 4 ] && ! grep -q "^hint:" "$TMP/err"'
rm "$FAKE/jq"
doctor_brew 1 "T17 doctor: jq missing, brew on PATH"
check "... hints brew install jq" 'grep -qx "hint: brew install jq" "$TMP/err"'
doctor 1 "T17 doctor: jq missing, no brew"
check "... hints jq's install page, no brew" 'grep -qx "hint: see https://jqlang.org/download/" "$TMP/err" && ! grep -q brew "$TMP/err"'
fake jq jq-1.6
doctor_brew 1 "doctor: jq 1.6, brew on PATH"
check "... hints brew upgrade jq, not install" 'grep -qx "hint: brew upgrade jq" "$TMP/err" && ! grep -q "brew install" "$TMP/err"'
fake jq jq-1.7.1; fake gh "gh version 2.98.0"
doctor_brew 0 "doctor: gh 2.98.0, brew on PATH"
check "... the warning, then brew upgrade gh, no error" \
  '[ "$(grep -A1 "^warning: gh 2\.98\.0" "$TMP/err" | tail -n 1)" = "hint: brew upgrade gh" ] && ! grep -q "^error:" "$TMP/err"'
fake_gh_auth() {  # a gh whose `auth status` exits $1, logging its calls
  printf '#!/bin/sh\necho "$*" >>"%s"\n[ "$1" != auth ] || exit %s\necho "gh version 2.99.0"\n' "$TMP/gh.log" "$1" >"$FAKE/gh"
  chmod +x "$FAKE/gh"; : >"$TMP/gh.log"
}
fake_gh_auth 1
doctor 0 "T3 doctor: gh not authenticated is a warning, not an error"
check "... one warning names gh auth login, the four ok: lines unchanged" \
  '[ "$(grep -c "^warning: .*gh auth login" "$TMP/err")" = 1 ] && ! grep -q "^error:" "$TMP/err" && [ "$(grep -c "^ok: " <<<"$out")" = 4 ] && grep -qx "ok: gh 2.99.0 (>= 2.99.0)" <<<"$out"'
fake_gh_auth 0
doctor 0 "T4 doctor: gh authenticated"
check "... asked once, nothing more than the four ok: lines" \
  '[ "$(grep -cx "auth status --hostname github.com" "$TMP/gh.log")" = 1 ] && [ "$(wc -l <<<"$out")" -eq 4 ] && [ "$(grep -c "^ok: " <<<"$out")" = 4 ] && [ ! -s "$TMP/err" ]'
rm "$FAKE/ffprobe" "$FAKE/playwright-cli"
doctor 0 "doctor: the optional ffprobe and playwright missing are warnings, not errors"
check "... two warnings: ffprobe names qa-check and the draft, playwright names webapp-testing" \
  '[ "$(grep -c "^warning: " "$TMP/err")" = 2 ] && grep -q "^warning: ffprobe .*qa-check.*goes draft" "$TMP/err" && grep -q "^warning: playwright.*webapp-testing" "$TMP/err"'
check "... the four ok: lines, no error, no hint" \
  '[ "$(grep -c "^ok: " <<<"$out")" = 4 ] && ! grep -q "^error:" "$TMP/err" && ! grep -q "^hint:" "$TMP/err"'
fake ffprobe "ffprobe version 7.1"; fake playwright "Version 1.50.0"
doctor 0 "doctor: playwright on PATH instead of playwright-cli"
check "... nothing more to say" '[ ! -s "$TMP/err" ]'
rm "$FAKE/playwright"; fake playwright-cli "1.0.0"
NOUV="$TMP/no-uv"; mkdir -p "$NOUV"  # bin/kit run as a program, as the docs say, on a PATH with no uv
# shellcheck disable=SC2034  # UV_PAGE is read by check's eval; bin/kit's sh block copies INSTALL_PAGES['uv']
UV_PAGE="$(sed -n 's/^ *"uv": "\(.*\)",$/\1/p' "$ROOT/bin/kitlib/commands.py")"
expect_exit 1 "T2 bin/kit without uv, no brew" -- env PATH="$NOUV" "$ROOT/bin/kit" doctor
check "... names uv, what it runs and its install page; no env: error" \
  'grep -q "uv.*bin/kit" "$TMP/err" && [ -n "$UV_PAGE" ] && grep -qF "$UV_PAGE" "$TMP/err" && ! grep -q "env:" "$TMP/err" && [ -z "$out" ]'
expect_exit 1 "T2 bin/kit without uv, brew on PATH" -- env PATH="$NOUV:$BREW" "$ROOT/bin/kit" doctor
check "... says brew install uv" 'grep -qF "brew install uv" "$TMP/err" && ! grep -q "docs.astral.sh" "$TMP/err"'

echo "init"
# a kit copy with its template and an empty home: init writes the copy's local/ and the home's .adorno/
IN="$TMP/init-kit"; IH="$TMP/init-home"; mkdir -p "$IN" "$IH"
cp -r "$ROOT/bin" "$ROOT/src" "$ROOT/adapters" "$ROOT/vendor" "$ROOT/kit.yaml" "$ROOT/kit.lock" "$ROOT/repos.yaml" "$ROOT/LICENSE" "$ROOT/local.example" "$IN/"
INKIT=("${KIT[@]}"); INKIT[${#INKIT[@]}-1]="$IN/bin/kit"
init() { expect_exit "$1" "$2" -- env -u ADORNO_LOCAL HOME="$IH" PATH="$3" "${INKIT[@]}" init; }  # init CODE NAME PATH
fakes jq-1.6 "Python 3.9" "gh version 2.99.0" "uv 0.4.19"
init 1 "init: a too-old jq stops it" "$FAKE"
check "... on doctor's jq refusal" 'grep -q "^error: jq 1\.6 is too old" "$TMP/err"'
check "... before any write: no layer, no ~/.adorno" '[ ! -e "$IN/local" ] && [ ! -e "$IH/.adorno" ]'
fake jq jq-1.7; rm "$FAKE/ffprobe" "$FAKE/playwright-cli"
# only the fakes on PATH: what follows the layer (check, install) may fail; the case is that doctor lets init write
env -u ADORNO_LOCAL HOME="$IH" PATH="$FAKE" "${INKIT[@]}" init >/dev/null 2>"$TMP/err" </dev/null
check "init: the optional tools missing do not stop it: it writes the layer after doctor's two warnings" \
  '[ -d "$IN/local" ] && [ "$(grep -c "^warning: .* (optional): " "$TMP/err")" = 2 ] && ! grep -q "prerequisite" "$TMP/err"'
rm -rf "$IN/local" "$IH/.adorno"; fakes jq-1.6 "Python 3.9" "gh version 2.99.0" "uv 0.4.19"
rm "$FAKE/jq"  # the real jq: the install validates the layer's regexes with it
init 0 "init: a fresh home and no layer" "$FAKE:$PATH"
check "... copies the template as the layer" 'diff -r "$ROOT/local.example" "$IN/local"'
check "... installs globally: installed.json and registry.json in ~/.adorno" '[ -f "$IH/.adorno/installed.json" ] && [ -f "$IH/.adorno/registry.json" ]'
check "... says the layer was created" 'grep -q "^created .*local" <<<"$out"'
check "... ends with the next step, then the code 3 scope line" \
  'tail -n 2 <<<"$out" | head -n 1 | grep -q adorno-setup && tail -n 1 <<<"$out" | grep -F "(code 3)" | grep -q adorno-setup'
printf '\nedited by the owner\n' >>"$IN/local/vision.md"
cp -r "$IN/local" "$TMP/init-layer"
init 0 "init: an existing layer" "$FAKE:$PATH"
check "... leaves every file of the layer as it was" 'diff -r "$TMP/init-layer" "$IN/local"'
check "... says it was kept, not created" 'grep -q "^kept .*local" <<<"$out" && ! grep -q "^created " <<<"$out"'
init 0 "init: a rerun on the unchanged layer" "$FAKE:$PATH"
check "... the unchanged rerun reinstalls nothing" 'grep -q "installed 0 file(s)" <<<"$out"'

echo "update"
# a kit origin, its clone (the kit that updates) and an empty home; commits run under the suite's HOME
UO="$TMP/kit-origin"; UC="$TMP/kit-clone"; UH="$TMP/update-home"; mkdir -p "$UO" "$UH"
cp -r "$ROOT/bin" "$ROOT/src" "$ROOT/adapters" "$ROOT/vendor" "$ROOT/kit.yaml" "$ROOT/kit.lock" "$ROOT/repos.yaml" "$ROOT/LICENSE" "$UO/"
echo "__pycache__/" >"$UO/.gitignore"
git init -q -b main "$UO"; git -C "$UO" add -A; git -C "$UO" commit -q -m kit
git clone -q "$UO" "$UC"
UPKIT=("${KIT[@]}"); UPKIT[${#UPKIT[@]}-1]="$UC/bin/kit"
kit_in_home() { env LC_ALL=C HOME="$UH" ADORNO_HOME="$UH/.adorno" ADORNO_LOCAL="$TMP/none" "${UPKIT[@]}" "$@"; }
expect_exit 0 "update: no global install" -- kit_in_home update
check "... names bin/kit install --global" 'grep -qF "bin/kit install --global" <<<"$out"'
check "... installs nothing" '[ ! -e "$UH/.adorno/installed.json" ]'
expect_exit 0 "update: setup, a global install from the clone" -- kit_in_home install --global --targets claude
printf '\nupdate-marker\n' >>"$UO/src/skills/adorno-commit/SKILL.md"
printf '\nprint("update-probe")\n' >>"$UO/bin/kitlib/install.py"
git -C "$UO" commit -q -am "a skill and the installer change"
expect_exit 0 "update: the origin one commit ahead" -- kit_in_home update
check "... moves the clone's HEAD to the origin's" '[ "$(git -C "$UC" rev-parse HEAD)" = "$(git -C "$UO" rev-parse HEAD)" ]'
check "... the global record's commit is the new HEAD" \
  '[ "$(git -C "$UO" rev-parse "$(jq -r .commit "$UH/.adorno/installed.json")")" = "$(git -C "$UO" rev-parse HEAD)" ]'
check "... the changed skill is installed in its new version" 'grep -qx update-marker "$UH/.claude/skills/adorno-commit/SKILL.md"'
check "... reinstalls through a new process running the pulled code" 'grep -qx update-probe <<<"$out"'
git -C "$UC" commit -q --allow-empty -m local; git -C "$UO" commit -q --allow-empty -m upstream
cp "$UH/.adorno/installed.json" "$TMP/update-record"
expect_exit 1 "update: a clone diverged from its origin" -- kit_in_home update
check "... stops on git's fast-forward refusal" 'grep -q "fast-forward" "$TMP/err"'
check "... says nothing was reinstalled" 'grep -q "nothing was reinstalled" "$TMP/err"'
check "... leaves the global record untouched" 'cmp -s "$TMP/update-record" "$UH/.adorno/installed.json"'
git -C "$UC" reset -q --hard "@{upstream}"
printf '\nraise SystemExit(2)\n' >>"$UO/bin/kitlib/install.py"
git -C "$UO" commit -q -am "an installer that cannot load"
cp "$UH/.adorno/installed.json" "$TMP/update-record"
expect_exit 1 "update: the reinstall fails after the pull" -- kit_in_home update
check "... says the reinstall failed" 'grep -q "the reinstall failed" "$TMP/err"'
check "... names the command to rerun" 'grep -qF "install --global --targets claude" "$TMP/err"'
check "... the clone's HEAD has still moved to the origin's" '[ "$(git -C "$UC" rev-parse HEAD)" = "$(git -C "$UO" rev-parse HEAD)" ]'
check "... leaves the global record as it was" 'cmp -s "$TMP/update-record" "$UH/.adorno/installed.json"'
git -C "$UO" revert --no-edit HEAD >/dev/null; git -C "$UC" pull -q --ff-only
# checkout B: another clone of the origin, which then moves one commit ahead of it; the global install is the clone's
UB="$TMP/kit-other"; git clone -q "$UO" "$UB"; git -C "$UO" commit -q --allow-empty -m "ahead of B"
UBKIT=("${KIT[@]}"); UBKIT[${#UBKIT[@]}-1]="$UB/bin/kit"
# shellcheck disable=SC2034  # read by check's eval
UBHEAD="$(git -C "$UB" rev-parse HEAD)"
cp "$UH/.adorno/installed.json" "$TMP/update-record"
expect_exit 1 "update: from a checkout other than the global install's source" -- \
  env LC_ALL=C HOME="$UH" ADORNO_HOME="$UH/.adorno" ADORNO_LOCAL="$TMP/none" "${UBKIT[@]}" update
check "... names the recorded source" 'grep -qF "$(jq -r .source "$TMP/update-record")" "$TMP/err" && ! grep -q Traceback "$TMP/err"'
check "... pulls nothing" '[ "$(git -C "$UB" rev-parse HEAD)" = "$UBHEAD" ]'
check "... reinstalls nothing" 'cmp -s "$TMP/update-record" "$UH/.adorno/installed.json"'
# shellcheck disable=SC2034  # read by check's eval
UCR="$(cd "$UC" && pwd -P)"; ln -s "$UC" "$TMP/kit-link"
jq --arg s "$TMP/kit-link" '.source = $s' "$TMP/update-record" >"$UH/.adorno/installed.json"
expect_exit 0 "update: a recorded source that is a symlink to this checkout" -- kit_in_home update
check "... reinstalls from this checkout" '[ "$(jq -r .source "$UH/.adorno/installed.json")" = "$UCR" ]'
git -C "$UO" commit -q --allow-empty -m "after the symlink"
jq 'del(.source)' "$UH/.adorno/installed.json" >"$TMP/update-record"; cp "$TMP/update-record" "$UH/.adorno/installed.json"
expect_exit 0 "update: a global record with no source" -- kit_in_home update
check "... reinstalls without a traceback" \
  '! grep -q Traceback "$TMP/err" && [ "$(git -C "$UO" rev-parse "$(jq -r .commit "$UH/.adorno/installed.json")")" = "$(git -C "$UO" rev-parse HEAD)" ]'

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
