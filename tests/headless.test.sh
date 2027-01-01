#!/usr/bin/env bash
# Shared read-only launcher with a synthetic session, repo and Claude CLI. No model or network.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home" PATH="$TMP/bin:$PATH" CLAUDE_CODE_SESSION_ID=synthetic
mkdir -p "$HOME/.adorno" "$TMP/bin" "$TMP/kit/skills" "$TMP/work" "$TMP/run"
cp -R "$ROOT/src/skills/adorno-github" "$ROOT/src/skills/adorno-journal" "$ROOT/src/skills/adorno-run-plan" \
  "$ROOT/src/skills/adorno-recall" "$TMP/kit/skills/"
ln -s "$ROOT/dist/claude-plugin/agents" "$TMP/kit/agents"
ln -s "$ROOT/tests/fake-gh" "$TMP/bin/gh"
ln -s "$ROOT/tests/fake-claude" "$TMP/bin/claude"
jq '.defaults.models.runners.fixture = {cli:"claude",model:"standard"}' \
  "$ROOT/tests/fixtures/repos.json" >"$HOME/.adorno/registry.json"
S="$TMP/kit/skills/adorno-github/scripts"
export FAKE_CLAUDE_DIR="$TMP" FAKE_CLAUDE_LOG="$TMP/log" FAKE_CLAUDE_ENVELOPE="$ROOT/tests/fixtures/bench/claude-result.json"
cd "$(cd "$TMP/work" && pwd -P)"
git init -q
git -c user.email=t@t -c user.name=t commit -qm base --allow-empty
run="$("$S/run-begin" --dir "$TMP/run" --workflow workflow:feature:build --mode auto --level L1 --repo acme/docs)"
id="$(jq -r .id <<<"$run")"
events="$(jq -r .journal <<<"$run")/events.jsonl"
brief="$TMP/run/brief.md"
echo private-brief >"$brief"

reject() {
  local got=0
  "$S/_run-agent" "$@" >/dev/null 2>"$TMP/err" || got=$?
  [ "$got" = 2 ] || { cat "$TMP/err" >&2; echo "expected 2, got $got" >&2; exit 1; }
}
echo "native launches require an allowed role, an active run of this session and its own brief"
reject agent:feat:back opus "$brief" --run "$id"
reject agent:core:planner --tools "$brief" --run "$id"
reject agent:core:planner opus "$brief" --run "$id" --effort extreme
reject agent:review:code opus "$brief" --run "$id" --base --output=x
cp "$brief" "$TMP/other"
ln -s "$TMP/other" "$TMP/run/link"
reject agent:core:planner opus "$TMP/other" --run "$id"
reject agent:core:planner opus "$TMP/run/link" --run "$id"
CLAUDE_CODE_SESSION_ID=another reject agent:core:planner opus "$brief" --run "$id"
ADORNO_DRY_RUN=1 "$S/_run-agent" agent:core:planner opus "$brief" --run "$id" | jq -e '.dryRun'
[ ! -e "$FAKE_CLAUDE_LOG" ]

echo "native text, restricted tools, usage and secret-free arguments"
echo '# Plan' >"$TMP/planner.message"
"$S/_run-agent" agent:core:planner opus "$brief" --run "$id" --effort high |
  jq -e '.result == "# Plan" and .model == "opus" and .cost_usd == 0.01 and .usage.output == 1902'
jq -e 'index("--restricted") and index(["--tools","Read,Grep,Glob"]) and index(["--allowedTools","Read,Grep,Glob"])
  and index(["--effort","high"]) and index(["--permission-mode","dontAsk"])
  and all(.[]; test("private-brief|--agent|--plugin-dir|Bash|Edit|Write") | not)' "$TMP/log"
echo '# Notes' >"$TMP/adorno.message"
FAKE_CLAUDE_COST=null "$S/_run-agent" agent:adorno opus "$brief" --run "$id" --base HEAD |
  jq -e '.result == "# Notes" and (has("cost_usd") | not)'
echo "specialists return only validated review data"
echo '{"model":"wrong","verdict":"pass","findings":[]}' >"$TMP/code.message"
"$S/_run-agent" agent:review:code opus "$brief" --run "$id" --base HEAD |
  jq -e '.result == {verdict:"pass",findings:[]} and .model == "opus"'
echo '{"verdict":"unknown","findings":[]}' >"$TMP/code.message"
"$S/_run-agent" agent:review:code opus "$brief" --run "$id" --base HEAD |
  jq -e '.failed == "invalid json" and .cost_usd == 0.02'
jq -se 'length == 5' "$TMP/log"
echo "one pair per logical agent, including failures, with distinct identities"
jq -se '[.[] | select(.type == "agent.spawn" or .type == "agent.return")] as $events
  | ($events | length == 8) and ($events | group_by(.agent.id) | length == 4)
    and all($events | group_by(.agent.id)[]; .[0].actor == "session" and .[1].actor == ("agent:" + .[0].agent.id))
    and $events[-1].error and $events[-1].agent.type == "adorno-agent-review-code"
    and (tostring | contains("private-brief") | not)' "$events"

echo "a configured runner counts both attempts, even with malformed optional usage"
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_BASE_URL
mkdir "$TMP/runner"
ln -s "$ROOT/tests/fake-claude-runner" "$TMP/runner/claude"
echo '{"result":"invalid","total_cost_usd":0.01}' >"$TMP/1.envelope"
echo '{"result":"{\"verdict\":\"pass\",\"findings\":[]}","modelUsage":{"unknown":"invalid"},"total_cost_usd":0.03}' >"$TMP/envelope"
PATH="$TMP/runner:$PATH" "$S/review-run" fixture agent:review:tests "$TMP/run/review.json" "$brief" \
  --repo acme/docs --dir "$PWD" --base HEAD | jq -e '.cost_usd == 0.04'
jq -e '.verdict == "pass" and .cost_usd == 0.03 and (has("usage") | not)' "$TMP/run/review.json"
jq -se '[.[] | select(.agent.type == "adorno-agent-review-tests")] |
  map(.type) == ["agent.spawn","agent.return"] and .[1].error == false' "$events"

echo "runner events go only to the active run selected by this session for this repository"
other="$("$S/run-begin" --workflow workflow:feature:build --mode auto --level L1 --repo acme/strict)"
other_id="$(jq -r .id <<<"$other")"
other_events="$(jq -r .journal <<<"$other")/events.jsonl"
review=("$S/review-run" fixture agent:review:code "$TMP/run/scoped.json" "$brief" --repo acme/docs --dir "$PWD" --base HEAD)
export PATH="$TMP/runner:$PATH"
for wrong in "$other_id" "missing" ""; do
  got=0
  "${review[@]}" --run "$wrong" >/dev/null 2>"$TMP/err" || got=$?
  [ "$got" = 2 ]
done
got=0
CLAUDE_CODE_SESSION_ID=another "${review[@]}" --run "$id" >/dev/null 2>"$TMP/err" || got=$?
[ "$got" = 2 ] && [ ! -e "$TMP/run/scoped.json" ] || exit 1
"${review[@]}" --run "$id" | jq -e '.file'
jq -se '[.[] | select(.model == "standard" and .agent.type == "adorno-agent-review-code")] |
  map(.type) == ["agent.spawn","agent.return"] and .[1].error == false' "$events"
jq -se 'all(.[]; .type != "agent.spawn" and .type != "agent.return")' "$other_events"
"$S/run-end" "$other_id" "done" >/dev/null

echo "a fresh run without repository memory keeps its brief, spec and file tools"
mkdir -p "$TMP/vault/repos" .agent-run
echo 'PLAIN_SPEC' >.agent-run/spec.md
echo 'PLAIN_BRIEF' >.agent-run/brief.md
echo 'DIFF_ONLY' >invoice.ts
git add invoice.ts
git -c user.email=t@t -c user.name=t commit -qm change
jq --arg vault "$TMP/vault" '.defaults.owner.memory = $vault
  | .defaults.models.memory_providers = ["anthropic"]
  | .defaults.models.runners.second = {cli:"codex",model:"other"}
  | .defaults.models.runners.gateway = {cli:"claude",model:"gateway-model",base_url:"https://openrouter.ai/api",
      token_env:"OPENROUTER_API_KEY"}' \
  "$ROOT/tests/fixtures/repos.json" | jq '.defaults.models.runners.fixture = {cli:"claude",model:"standard"}' >"$HOME/.adorno/registry.json"
opts=(agent:review:code "$TMP/run/mixed.json" .agent-run/brief.md --repo acme/docs --dir "$PWD" --base HEAD^
  --spec .agent-run/spec.md --run "$id")
for folder in missing linked; do
  if [ "$folder" = linked ]; then ln -s "$TMP/run" "$TMP/vault/repos/docs"; fi
  "$S/review-run" fixture "${opts[@]}" | jq -e '.file'
  grep -q 'PLAIN_SPEC' "$TMP/stdin"
  grep -q 'PLAIN_BRIEF' "$TMP/stdin"
  jq -e --arg dir "$PWD" '.pwd == $dir' "$TMP/env"
  tail -n 1 "$FAKE_CLAUDE_LOG" | jq -e 'index(["--tools","Read,Grep,Glob"])'
done
tail -n 1 "$FAKE_CLAUDE_LOG" | jq -e --arg dir "$PWD" '(.[index("--settings") + 1] | fromjson).permissions.deny
  | index("Read(/\($dir)/.agent-run/**)") and index("Read(/\($dir)/.agent-run/brief.md)")'
unlink "$TMP/vault/repos/docs"
echo "a linked brief or spec cannot bypass private handoff checks"
mkdir "$TMP/earlier"
echo '[{"run":"PRIVATE_HISTORY"}]' >"$TMP/earlier/past-runs.json"
for input in brief spec; do
  mv ".agent-run/$input.md" "$TMP/plain"
  echo PRIVATE_LINK >"$TMP/earlier/$input.md"
  for kind in symbolic hard; do
    echo "reject $kind link for $input"
    if [ "$kind" = symbolic ]; then
      ln -s "$TMP/earlier/$input.md" ".agent-run/$input.md"
    else
      ln "$TMP/earlier/$input.md" ".agent-run/$input.md"
    fi
    : >"$FAKE_CLAUDE_LOG"
    got=0
    "$S/review-run" fixture agent:review:code "$TMP/run/linked.json" .agent-run/brief.md \
      --repo acme/docs --dir "$PWD" --base HEAD^ --spec .agent-run/spec.md 2>"$TMP/err" || got=$?
    [ "$got" = 2 ] && [ ! -e "$TMP/run/linked.json" ] && [ ! -s "$FAKE_CLAUDE_LOG" ] || exit 1
    unlink ".agent-run/$input.md"
  done
  mv "$TMP/plain" ".agent-run/$input.md"
done
mkdir "$TMP/vault/repos/docs"
echo "providers keep the code and lose the notes with missing and linked vaults, per-PR handoffs and retries"
mkdir -p "$TMP/kit/skills/adorno-profile/references" "$TMP/kit/skills/adorno-voice"
export OPENROUTER_API_KEY=rr-gateway-token  # gateway's token_env
printf '%s\n' '# PRIVATE_SPEC' '' '## Acceptance criteria' '' '1. The PUBLIC_CRITERION holds.' '' '## Assumptions' 'PRIVATE_ASSUMPTION' >.agent-run/spec.md
echo 'PRIVATE_BRIEF' >.agent-run/brief.md
ln -s "$ROOT/tests/fake-codex" "$TMP/runner/codex"
mkdir "$TMP/codex"
export FAKE_CODEX_DIR="$TMP/codex" FAKE_CODEX_LOG="$TMP/codex.log"
echo '{"verdict":"pass","findings":[]}' >"$TMP/codex/answer"
for folder in present missing linked history stale standalone standalone_history earlier earlier_pr; do
  case "$folder" in
    missing)
      rmdir "$TMP/vault/repos/docs"
      echo '{}' >"$TMP/run/memory-sync.json" ;;
    linked)
      mv "$TMP/run/memory-sync.json" "$TMP/past"
      mkdir "$TMP/run/pr-42"
      echo 'PRIVATE_RECALL' >"$TMP/run/pr-42/memory-adorno.json"
      ln -s "$TMP/run" "$TMP/vault/repos/docs" ;;
    history)
      mv "$TMP/run/pr-42/memory-adorno.json" "$TMP/past"
      echo '[{"run":"PRIVATE_HISTORY"}]' >"$TMP/run/pr-42/past-runs.json" ;;
    stale)
      mv "$TMP/run/pr-42/past-runs.json" "$TMP/run/past-runs.json"
      echo '[]' >"$TMP/run/past-runs.json" ;;
    standalone)
      mv "$TMP/run/past-runs.json" "$TMP/stale"
      mv "$TMP/past" .agent-run/memory-adorno.json
      opts=(agent:review:code "$TMP/run/mixed.json" .agent-run/brief.md --repo acme/docs --dir "$PWD" --base HEAD^
        --spec .agent-run/spec.md) ;;
    standalone_history)
      mv .agent-run/memory-adorno.json "$TMP/past"
      mv "$TMP/stale" .agent-run/past-runs.json ;;
    earlier)
      mkdir -p .agent-run/earlier/pr-42
      mv .agent-run/past-runs.json "$TMP/stale"
      mv "$TMP/earlier/past-runs.json" .agent-run/earlier/
      opts+=(--run "$id") ;;
    earlier_pr)
      mv .agent-run/earlier/past-runs.json .agent-run/earlier/pr-42/ ;;
  esac
  : >"$FAKE_CLAUDE_LOG"
  echo 0 >"$TMP/calls"
  # gateway is a claude runner on an OpenRouter gateway, declaring no provider: its provider is unknown
  "$S/review-run" gateway "${opts[@]}" | jq -e '.cost_usd == 0.04'
  jq -se --arg skills "$(cd "$TMP/kit/skills" && pwd -P)" --arg dir "$PWD" 'length == 2 and all(.[];
    index(["--tools","Read,Grep,Glob"]) and index("--restricted") and index(["--add-dir",$skills])
    and ((.[index("--settings") + 1] | fromjson).permissions.deny
      | index("Read(/\($dir)/.agent-run/**)") and index("Read(/\($skills)/adorno-profile/**)")))' "$FAKE_CLAUDE_LOG"
  for n in 1 2; do
    grep -q 'DIFF_ONLY' "$TMP/$n.stdin"
    grep -q 'PUBLIC_CRITERION' "$TMP/$n.stdin"
    if grep -Eq 'PRIVATE_|/vault/' "$TMP/$n.stdin"; then exit 1; fi
    jq -e --arg dir "$PWD" '.pwd == $dir' "$TMP/$n.env"
  done
  "$S/review-run" second "${opts[@]}" | jq -e 'has("failed") | not'
  jq -e '.verdict == "pass"' "$TMP/run/mixed.json"
  if grep -Eq 'PRIVATE_|/vault/' "$TMP/codex/stdin"; then exit 1; fi
  grep -q 'PUBLIC_CRITERION' "$TMP/codex/stdin"
done

echo "a runner whose provider is in the list gets the brief and the whole spec, its denials kept"
: >"$FAKE_CLAUDE_LOG"
echo 0 >"$TMP/calls"
"$S/review-run" fixture "${opts[@]}" | jq -e '.cost_usd == 0.04'
for n in 1 2; do
  grep -q 'PRIVATE_BRIEF' "$TMP/$n.stdin"
  grep -q 'PRIVATE_SPEC' "$TMP/$n.stdin"
  grep -q 'PRIVATE_ASSUMPTION' "$TMP/$n.stdin"
  if grep -Eq '/vault/' "$TMP/$n.stdin"; then exit 1; fi
done
jq -se --arg skills "$(cd "$TMP/kit/skills" && pwd -P)" --arg dir "$PWD" 'length == 2 and all(.[];
  index("--restricted") and ((.[index("--settings") + 1] | fromjson).permissions.deny
    | index("Read(/\($dir)/.agent-run/**)") and index("Read(/\($dir)/.agent-run/brief.md)")
      and index("Read(/\($skills)/adorno-profile/**)") and index("Read(/\($skills)/adorno-voice/**)")))' "$FAKE_CLAUDE_LOG"

echo "codex starts only when its sandbox refuses the witness, the vault and every private folder"
grep -q '/witness$' "$TMP/codex/sandbox"
grep -qx "$TMP/vault" "$TMP/codex/sandbox"
grep -qx "$PWD/.agent-run" "$TMP/codex/sandbox"
jq -se --arg dir "$PWD" '.[-1] | (index("-s") == null) and (.[index("exec") + 2:] | map(select(startswith("permissions.adorno-review.filesystem=")))
  | length == 1 and (.[0] | contains("\":root\"=\"deny\"") and contains("\"\($dir)/.agent-run\"=\"deny\"")
    and contains("adorno-profile\"=\"deny\"") and contains("\":workspace_roots\"={\".\"=\"read\"}")))' "$FAKE_CODEX_LOG"
: >"$FAKE_CODEX_LOG"
for code in 40 41 1; do
  echo "$code" >"$TMP/codex/sandbox.exit"
  "$S/review-run" second "${opts[@]}" 2>"$TMP/err" | jq -e '.failed == "isolation unavailable"'
  [ ! -s "$FAKE_CODEX_LOG" ]
done
rm "$TMP/codex/sandbox.exit"

echo "criteria that name a note stay local, and a refreshed login goes back to its own home"
printf '%s\n' '## Acceptance criteria' '1. Follow docs/rules#amount.' >.agent-run/spec.md
mkdir -p "$HOME/.codex"
echo old >"$HOME/.codex/auth.json"
"$S/review-run" second "${opts[@]}" 2>"$TMP/err" | jq -e 'has("failed") | not'
grep -q 'criteria name a private note' "$TMP/err"
if grep -q 'rules#amount' "$TMP/codex/stdin"; then exit 1; fi
[ "$(cat "$HOME/.codex/auth.json")" = old ]
FAKE_CODEX_LOGIN=new "$S/review-run" second "${opts[@]}" 2>/dev/null | jq -e '.file'
[ "$(cat "$HOME/.codex/auth.json")" = new ]

echo "a vault that is the reviewed repo itself cannot be closed: no provider starts"
jq --arg vault "$PWD" '.defaults.owner.memory = $vault' "$HOME/.adorno/registry.json" >"$TMP/same"
cp "$HOME/.adorno/registry.json" "$TMP/kept"; cp "$TMP/same" "$HOME/.adorno/registry.json"
: >"$FAKE_CLAUDE_LOG"
"$S/review-run" fixture "${opts[@]}" 2>/dev/null | jq -e '.failed == "isolation unavailable"'
[ ! -s "$FAKE_CLAUDE_LOG" ]
cp "$TMP/kept" "$HOME/.adorno/registry.json"

echo "native failures expose only their category"
export FAKE_CLAUDE_DIR="$TMP/native" FAKE_CLAUDE_LOG="$TMP/native-calls"
mkdir "$FAKE_CLAUDE_DIR"
echo 'private-sentinel' >"$FAKE_CLAUDE_DIR/fail"
"$S/_run-agent" agent:core:planner opus "$brief" --run "$id" >"$TMP/failed" 2>"$TMP/diagnostics"
if grep -q 'private-sentinel' "$TMP/failed" "$TMP/diagnostics" "$events"; then
  echo "native diagnostics escaped" >&2
  exit 1
fi
jq -e '.failed == "error: exit 1"' "$TMP/failed"

echo "invalid plans count as failed attempts inside the router retry"
export FAKE_CLAUDE_DIR="$TMP/router" FAKE_CLAUDE_LOG="$TMP/router-calls"
mkdir "$FAKE_CLAUDE_DIR"
echo '{"result":"steps: []","total_cost_usd":0.01}' >"$FAKE_CLAUDE_DIR/envelope"
"$S/_run-agent" agent:core:router haiku "$brief" --run "$id" |
  jq -e '.failed == "invalid plan" and .cost_usd == 0.02 and (has("result") | not)'
cp "$FAKE_CLAUDE_DIR/envelope" "$FAKE_CLAUDE_DIR/3.envelope"
echo '{"result":"steps: [{agent: agent:core:planner}]","total_cost_usd":0.03}' >"$FAKE_CLAUDE_DIR/envelope"
"$S/_run-agent" agent:core:router haiku "$brief" --run "$id" |
  jq -e '.result == "steps: [{agent: agent:core:planner}]" and .cost_usd == 0.04'
jq -se 'length == 4 and all(.[]; index(["--model", "haiku"]))' "$FAKE_CLAUDE_LOG"
jq -se '[.[] | select(.agent.type == "adorno-agent-core-router" and .type == "agent.return") | .error]
  == [true, false]' "$events"
"$S/run-end" "$id" "done" >/dev/null
