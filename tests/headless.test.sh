#!/usr/bin/env bash
# Shared read-only launcher with a synthetic session, repo and Claude CLI. No model or network.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home" PATH="$TMP/bin:$PATH" CLAUDE_CODE_SESSION_ID=synthetic
mkdir -p "$HOME/.adorno" "$TMP/bin" "$TMP/kit/skills" "$TMP/work" "$TMP/run"
cp -R "$ROOT/src/skills/adorno-github" "$ROOT/src/skills/adorno-journal" "$TMP/kit/skills/"
ln -s "$ROOT/dist/claude-plugin/agents" "$TMP/kit/agents"
ln -s "$ROOT/tests/fake-gh" "$TMP/bin/gh"
ln -s "$ROOT/tests/fake-claude" "$TMP/bin/claude"
jq '.defaults.models.runners.fixture = {cli:"claude",model:"standard"}' \
  "$ROOT/tests/fixtures/repos.json" >"$HOME/.adorno/registry.json"
S="$TMP/kit/skills/adorno-github/scripts"
export FAKE_CLAUDE_DIR="$TMP" FAKE_CLAUDE_LOG="$TMP/log" FAKE_CLAUDE_ENVELOPE="$ROOT/tests/fixtures/bench/claude-result.json"
cd "$TMP/work"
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
"$S/run-end" "$id" "done" >/dev/null
