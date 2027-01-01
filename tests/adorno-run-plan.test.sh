#!/usr/bin/env bash
# Synthetic run plans, an isolated worktree and a throwaway grant. No network.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NEXT="$ROOT/src/skills/adorno-run-plan/scripts/plan-next"
S="$ROOT/src/skills/adorno-github/scripts"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home" PATH="$TMP/bin:$PATH"
mkdir -p "$HOME/.adorno" "$TMP/bin" "$TMP/run"
ln -s "$ROOT/tests/fake-gh" "$TMP/bin/gh"
cp "$ROOT/tests/fixtures/repos.json" "$HOME/.adorno/registry.json"
unset CLAUDE_CODE_SESSION_ID CLAUDE_CONFIG_DIR
cd "$TMP/run"
git init -q
git -c user.email=t@t -c user.name=t commit -qm base --allow-empty

check_next() {
  local result
  result="$("$NEXT" .)"
  jq -e "$1" >/dev/null <<<"$result" || { echo "FAIL $1 on $result" >&2; exit 1; }
  echo "ok $1"
}
reject() {
  local code="$1" got=0
  shift
  "$@" >"$TMP/out" 2>"$TMP/err" || got=$?
  [ "$got" = "$code" ] || { echo "FAIL $* returned $got, expected $code" >&2; cat "$TMP/err" >&2; exit 1; }
}

echo "previous formats"
cat >run-plan.yaml <<'YAML'
workflow: workflow:feature:build
why: "a quoted # reason, with { and : inside"
steps:
  - {agent: agent:core:planner, out: plan.md}
  - {per: slice, agent: from_plan, loop: {evaluator: tests, max: 3}}
  - {parallel: [agent:review:code, agent:review:ponytail], merge: strictest,
     loop: {fix_with: same_agent, until: no_blocker, max: 2}}
  - {workflow: workflow:pr:ship}
gates: [spec, merge]
YAML
"$NEXT" --check run-plan.yaml | jq -e '.valid'
cp run-plan.yaml "$TMP/legacy"
printf 'steps:\n- id: one\n- id: two\n  needs:\n  - one\ngates: [merge]\n' | "$NEXT" --check
printf 'workflow: workflow:feature:build\nsteps: [one, two]\nwhy: A sequence of tasks, checks and handoffs.\n' | "$NEXT" --check
check_next '(.ready | map(.agent)) == ["agent:core:planner"] and (.waiting | length) == 3'
echo "steps: [patch, ship, watch]" >run-plan.yaml
check_next '(.ready | map(.name)) == ["patch"]'
printf 'steps:\n  - {name: build}\n  - {name: review}\n' >run-plan.yaml
check_next '(.ready | map(.name)) == ["build"]'
[ ! -e state.json ]

echo "syntax, cycles and unknown ids"
for invalid in 'workflow: workflow:feature:build\nsteps: []' '{workflow: workflow:feature:build,\n steps: bad}' \
  '\nworkflow: workflow:feature:build'; do
  printf '# Plan\n%b\n' "$invalid" >run-plan.yaml
  reject 2 "$NEXT" --check run-plan.yaml
  grep -q 'line 3: expected a nonempty steps list' "$TMP/err"
  reject 2 "$NEXT" .
  grep -q 'line 3: expected a nonempty steps list' "$TMP/err"
done
for line in 'needs: [ghost]' 'when: ghost.status == done' 'when: unknown()' 'when: always or bad' \
  'when: never and' 'when: a.status == pending' 'id: b' 'needs: a' 'when: b.verdict == pass'; do
  printf 'steps:\n  - id: a\n  - id: b\n    %s\n' "$line" >run-plan.yaml
  reject 2 "$NEXT" --check run-plan.yaml
  grep -q 'line 4' "$TMP/err"
  reject 2 "$NEXT" .
done
printf 'steps:\n  - {id: left, needs: [right]}\n  - {id: right, when: left.status == done}\n' >run-plan.yaml
reject 2 "$NEXT" .
grep -q 'line [23]' "$TMP/err"; grep -q left "$TMP/err"; grep -q right "$TMP/err"
printf 'steps:\n  - &bad {id: a}\n  - *bad\n' >run-plan.yaml
reject 2 "$NEXT" .
printf 'steps:\n  - {id: a,\n     when: unknown()}\n' >run-plan.yaml
reject 2 "$NEXT" .
grep -q 'line 3' "$TMP/err"
printf 'steps:\n  - {id: a, when: never}\n  - {id: b, needs: [a]}\n  - {id: c, needs: [b]}\n' >run-plan.yaml
check_next '.done and (.skipped | map(.id)) == ["a","b","c"]'
printf 'steps: [{id: one, when: areas has back.migration}, {id: two, when: state.blockers > 0}]\n' >run-plan.yaml
check_next '(.done | not) and (.waiting | map(.on)) == [["areas"],["blockers"]]'
for actor in 'agent: agent:feat:back' 'workflow: workflow:feature:build'; do
  printf 'steps:\n  - {id: review_build, %s}\n  - id: ship\n    needs: [review_build]\n    when: review_build.verdict == pass\n' "$actor" >run-plan.yaml
  reject 2 "$NEXT" --check run-plan.yaml
  grep -q 'line 5' "$TMP/err"
  reject 2 "$NEXT" .
  grep -q 'line 5' "$TMP/err"
done
printf 'steps: [{id: ship, when: audit.verdict == pass}, {id: audit, agent: agent:review:code}]\n' >run-plan.yaml
check_next '(.ready | map(.id)) == ["audit"] and .waiting[0].on == ["audit"]'
echo "ok invalid plans"

cat >run-plan.yaml <<'YAML'
workflow: workflow:feature:build
steps:
  - id: api
    agent: agent:feat:api
  - {id: ui, agent: agent:feat:front, when: 'always or never and not always'}
  - id: review
    parallel: [agent:review:code, agent:review:tests]
    merge: strictest
    needs: [api, ui]
  - {id: fix, when: review.verdict == block}
  - {id: follow, needs: [fix]}
  - {id: report, when: review.status == failed}
  - {id: alert, when: state.blockers > 0 and areas has api and not never}
  - {id: unused, when: never}
YAML
check_next '(.ready | map(.id)) == ["api","ui"] and (.done | not)
  and .waiting[0] == {id:"review",on:["api","ui"]} and .waiting[1].on == ["review"]
  and .skipped[0].id == "unused"'
[ ! -e state.json ]

begin() {
  rid="$("$S/run-begin" --dir "$PWD" --workflow workflow:feature:build --mode auto --level L1 --repo acme/docs | jq -r .id)"
}
mark() { "$S/run-mark" "$@" --run "$rid" >/dev/null; }
resume() { "$S/run-resume" . | jq -e "$1" >/dev/null || { echo "FAIL resume $1" >&2; exit 1; }; }
reject_progress() {
  cp state.json "$TMP/damaged"
  resume '(.resumable | not) and .done == [] and .reason'
  reject 2 "$NEXT" .
  reject 1 mark set blockers 0
  cmp "$TMP/damaged" state.json
}
echo "parallel marks, round attribution and resume"
reject 2 "$S/run-mark" set blockers 0
begin
git -c user.email=t@t -c user.name=t commit -qm slice --allow-empty
mark set blockers 0
mark set areas '["api","front"]'
mark step-begin 1 api --model deep
mark step-begin 2 ui
reject 1 mark round 1 3
mark round 2 3 --step 1
reject 1 mark step-begin 3 review
reject 1 mark step-end 1 ui
mark step-end 2 ui
check_next '.ready == [] and (.done | not) and .waiting[0].id == "api"'
resume '.resumable and .next == {index:1,name:"api"} and .done == [2]'
git checkout -q --detach HEAD^
resume '(.resumable | not) and .done == []'
reject 2 "$NEXT" .
git checkout -q -
cp state.json "$TMP/mid-batch"
for damage in '.steps[7]=(.steps[0] + {index:8,name:"unused"})' \
  '.steps[3]=(.steps[1] + {index:4,name:"fix"})' '.steps[5]=(.steps[0] + {index:6,name:"report"})'; do
  jq "$damage" "$TMP/mid-batch" >state.json
  reject_progress
done
for damage in '.steps[1].name="api"' '.vars.areas=1' '.steps[2].status="done"' \
  '.workflow="workflow:issue:fix"' '.steps[2]=(.steps[1] + {index:3,name:"review"})'; do
  jq "$damage" "$TMP/mid-batch" >state.json
  resume '(.resumable | not) and .done == []'
  reject 2 "$NEXT" .
done
cp "$TMP/mid-batch" state.json
"$S/run-end" "$rid" stopped >/dev/null
begin
mark step-begin 1 api
jq -e '.steps[0].rounds == 2 and .steps[0].model == "deep" and .steps[1].head' state.json >/dev/null
mark step-end 1 api
check_next '(.ready | map(.id)) == ["review"]'
resume '.next.index == 3'
mark step-begin 3 review
cp state.json "$TMP/running"
for pair in 'owner true' 'ghost.verdict pass' 'api.verdict pass' 'review.verdict maybe' \
  'blockers -1' 'blockers true' 'areas [42]' 'areas {}'; do
  read -r key value <<<"$pair"
  reject 2 mark set "$key" "$value"
  cmp "$TMP/running" state.json
done
mark set review.verdict pass
check_next '(.ready | length) == 0 and (.done | not)'
mark step-end 3 review
check_next '.done and .ready == [] and .waiting == [] and (.skipped | map(.id)) == ["fix","follow","report","alert","unused"]'
resume '.resumable and .next == null and .done == [1,2,3]'
cp state.json "$TMP/pass"
reject 1 mark set review.verdict block
reject 1 mark set blockers 1
cmp "$TMP/pass" state.json
check_next '.done and .ready == []'
jq '.steps[3]=(.steps[1] + {index:4,name:"fix"})' "$TMP/pass" >state.json
reject_progress
cp "$TMP/running" state.json
mark set review.verdict fix
mark step-end 3 review
check_next '.done and .skipped[0].id == "fix"'
cp "$TMP/running" state.json
mark set blockers 1
mark set review.verdict block
mark step-end 3 review
cp state.json "$TMP/block"
check_next '(.ready | map(.id)) == ["fix","alert"] and (.done | not)'
cmp "$TMP/block" state.json
mark step-begin 7 alert
mark set blockers 0
mark set areas '[]'
resume '.resumable and .next.name == "alert"'
mark step-end 7 alert
check_next '(.ready | map(.id)) == ["fix"]'
resume '.resumable and .done == [1,2,3,7]'
cp "$TMP/running" state.json
mark step-end 3 review --status failed
check_next '(.ready | map(.id)) == ["report"]'
mark step-begin 6 report
resume '.resumable and .next.name == "report"'
mark step-end 6 report
check_next '.done and .ready == []'
resume '.resumable and .next == null and .done == [1,2,6]'
echo "# changed" >>run-plan.yaml
resume '(.resumable | not) and .reason == "plan changed"'
reject 1 mark set blockers 0
reject 2 "$NEXT" .
"$S/run-end" "$rid" "done" >/dev/null

echo "legacy per-slice expansion and resume"
mkdir "$TMP/slices"
cd "$TMP/slices"
git init -q
git -c user.email=t@t -c user.name=t commit -qm base --allow-empty
cp "$TMP/legacy" run-plan.yaml
begin
mark step-begin 1 plan
printf '| # | slice | agent | depends on | acceptance test |\n| 1 | api | a | - | x |\n| 2 | ui | b | 1 | y |\n' >plan.md
mark step-end 1 plan --next slice-1
check_next '.ready[0].per == "slice" and .ready[0].index == 2'
mark step-begin 2 slice-1
mark step-end 2 slice-1 --next slice-2
check_next '.ready[0].per == "slice" and .ready[0].index == 3'
mark step-begin 3 slice-2
"$ROOT/src/skills/adorno-run-plan/scripts/run-exec" . | jq -e '.running and .step.name == "slice-2"'
mark step-end 3 slice-2 --next review
check_next '.ready[0].index == 4 and .ready[0].loop.max == 2 and (.ready[0].parallel | length) == 2'
mark step-begin 4 review
mark step-end 4 review --status failed
resume '.next.index == 4'
check_next '.ready[0].index == 4 and .ready[0].merge == "strictest"'
"$S/run-end" "$rid" stopped >/dev/null

echo "only count the planner's slice table"
mkdir single
cd single
cp "$TMP/legacy" run-plan.yaml
printf '# | slice | agent | depends on | acceptance test\n---|---|---|---|---\n1 | api | a | - | x\n\n| # | risk |\n| 1 | retry |\n' >plan.md
begin
mark step-begin 1 plan
mark step-end 1 plan --next slice-1
mark step-begin 2 slice-1
mark step-end 2 slice-1 --next review
resume '.next == {index:3,name:"review"}'
check_next '.ready[0].index == 3 and .ready[0].merge == "strictest"'
"$S/run-end" "$rid" stopped >/dev/null

echo "successful legacy tail without a pending successor"
mkdir tail
cd tail
echo "steps: [patch, ship, watch]" >run-plan.yaml
begin
mark step-begin 1 patch
mark step-end 1 patch
check_next '.ready[0].name == "ship"'
resume '.resumable and .next == {index:2,name:"ship"} and .done == [1]'
"$S/run-end" "$rid" stopped >/dev/null

echo "read-only executor: checkpoint paths and session handoff"
mkdir -p "$TMP/kit/skills"
cp -R "$ROOT/src/skills/adorno-github" "$ROOT/src/skills/adorno-run-plan" "$ROOT/src/skills/adorno-journal" \
  "$ROOT/src/skills/adorno-recall" "$TMP/kit/skills/"
cp -R "$ROOT/dist/claude-plugin/agents" "$TMP/kit/agents"
ln -s "$ROOT/tests/fake-claude" "$TMP/bin/claude"
EXEC="$TMP/kit/skills/adorno-run-plan/scripts/run-exec"
git rev-parse --verify main >/dev/null 2>&1 || git branch main
git remote add origin https://github.com/acme/docs.git
jq --slurpfile kit "$ROOT/dist/claude-plugin/skills/adorno-github/repos.json" '
  . + ($kit[0] | {tiers, declared_models})
  | .defaults.review = {agents:["agent:review:code"], panel:["fixture"]}
  | .defaults.models.runners.fixture = {cli:"claude",model:"fake-provider"}
' "$ROOT/tests/fixtures/repos.json" >"$HOME/.adorno/registry.json"
mkdir "$TMP/slices/build"
cd "$TMP/slices/build"
cat >run-plan.yaml <<'YAML'
steps:
  - {id: build, agent: agent:feat:api, model: balanced, loop: {evaluator: tests, max: 3}}
  - {id: check, needs: [build], script: plan-next}
YAML
begin
reject 2 "$EXEC" . --max-parallel 0
reject 2 env CLAUDE_CODE_SESSION_ID=other "$EXEC" .
"$EXEC" . --only-read-only | jq -e '.stopped == "needs-session" and .step.id == "build" and .model == "sonnet"'
[ ! -e state.json ]
mark step-begin 1 build
mark round 1 3 --open 4 --step 1
"$EXEC" . | jq -e '.round == 2 and .effort == "high"'
echo "a round that starts with no fewer open points waits for a rejected approach"
cp state.json "$TMP/before-stagnant"
reject 4 "$S/run-mark" round 2 3 --open 4 --step 1 --run "$rid"
cmp state.json "$TMP/before-stagnant"
reject 2 "$S/run-mark" reject "Retry the call" "Same failure" --run "$rid"
reject 2 "$S/run-mark" round 2 3 --open many --run "$rid"
"$S/run-mark" reject "Retry the call" "The lock is never released" "tests.log:12" --run "$rid" |
  jq -e '.rejected == [{approach:"Retry the call",reason:"The lock is never released",evidence:"tests.log:12"}]'
"$S/run-mark" round 2 3 --open 4 --step 1 --run "$rid" | jq -e '.stagnant and (.rejected|length) == 1'
"$S/run-mark" round 2 3 --open 4 --step 1 --run "$rid" | jq -e '.stagnant'
reject 4 "$S/run-mark" round 3 3 --open 5 --step 1 --run "$rid"
"$S/run-mark" round 3 3 --open 1 --step 1 --run "$rid" | jq -e '.stagnant == false'
jq -e '.steps[0].rounds == 3' state.json
if grep -q 'never released' "$HOME/.adorno/runs/"*"-$rid/events.jsonl"; then exit 1; fi
jq '.steps[0].rounds = 2' state.json >"$TMP/two"
cp "$TMP/two" state.json
"$EXEC" . | jq -e '.round == 3 and .model == "opus"'
mark round 3 3
"$EXEC" . | jq -e '.stopped == "cap"'
ln -s "$TMP/legacy" unsafe
reject 1 mark step-end 1 build --out unsafe
reject 1 mark step-end 1 build --out ../tail/run-plan.yaml
echo "done" >slice.md
mark step-end 1 build --out slice.md
"$EXEC" . | jq -e '.done'
jq -e '.steps[0].out == "slice.md" and .steps[1].status == "done"' state.json
"$S/run-end" "$rid" "done" >/dev/null

echo "no plan-supplied commands, writes or link escapes"
mkdir "$TMP/slices/unsafe"
cd "$TMP/slices/unsafe"
begin
echo 'steps: [{id: trick, script: "touch ../escaped"}]' >run-plan.yaml
"$EXEC" . | jq -e '.stopped == "needs-session"'
[ ! -e ../escaped ]
echo 'steps: [{id: trick, agent: agent:core:planner, out: ../escaped}]' >run-plan.yaml
reject 2 "$EXEC" .
echo 'steps: [{id: trick, agent: agent:core:planner}]' >run-plan.yaml
echo 'prior plan' >plan.md
reject 2 "$EXEC" .
grep -qx 'prior plan' plan.md
echo 'steps: [{id: check, script: plan-next}]' >run-plan.yaml
echo '{"delegations":-1}' >auto-launches.json
reject 2 "$EXEC" .
mv auto-launches.json "$TMP/invalid-counter"
ln -s "$TMP/legacy" status.md
reject 2 "$EXEC" .
[ ! -e state.json ]
"$S/run-end" "$rid" stopped >/dev/null

echo "router, planner and concurrent reviews with restricted CLI"
mkdir -p "$TMP/claude" "$TMP/slices/headless"
export FAKE_CLAUDE_DIR="$TMP/claude" FAKE_CLAUDE_LOG="$TMP/calls"
export FAKE_CLAUDE_ENVELOPE="$ROOT/tests/fixtures/bench/claude-result.json"
echo "a misplaced fix loop cannot start a planner or consume a delegation"
mkdir "$TMP/slices/bad-fixer"
cd "$TMP/slices/bad-fixer"
echo 'steps: [{id: plan, agent: agent:core:planner, loop: {fix_with: same_agent, max: 2}}]' >run-plan.yaml
begin
mark set blockers 0
echo '{"delegations":1}' >auto-launches.json
cp state.json "$TMP/before"
reject 2 "$EXEC" .
cmp state.json "$TMP/before"
jq -e '.delegations == 1' auto-launches.json
[ ! -e "$FAKE_CLAUDE_LOG" ]
"$S/run-end" "$rid" stopped >/dev/null

echo "a changed condition skips the entire unstarted panel between waves"
mkdir "$TMP/slices/changed"
cd "$TMP/slices/changed"
cat >run-plan.yaml <<'YAML'
steps:
  - {id: classify, script: pr-areas}
  - {id: audit, parallel: [agent:review:code, agent:review:tests], when: areas has api}
YAML
begin
mark set areas '["api"]'
check_next '(.ready | map(.id)) == ["classify","audit"]'
"$EXEC" . --max-parallel 1 --review-panel off | jq -e '.done and (.skipped | map(.id)) == ["audit"]'
jq -e '.vars.areas == [] and .steps[0].status == "done" and .steps[1].status == "pending"' state.json
[ ! -e panel.json ] && [ ! -e reviews ] && [ ! -e auto-launches.json ] && [ ! -e "$FAKE_CLAUDE_LOG" ] || exit 1
"$S/run-end" "$rid" "done" >/dev/null

echo "interruption after verdict marks and before step-end only offers a round for a complete fix"
mkdir -p "$TMP/slices/interrupted/review-1" "$TMP/slices/interrupted/review-2"
cd "$TMP/slices/interrupted"
cat >run-plan.yaml <<'YAML'
steps:
  - {id: first, agent: agent:review:code, loop: {fix_with: same_agent, max: 2}}
  - {id: second, agent: agent:review:tests, loop: {fix_with: same_agent, max: 2}}
YAML
begin
mark step-begin 1 first
mark set first.verdict pass
mark set blockers 0
echo '{"complete":true,"verdict":"pass","findings":[]}' >review-1/review.json
"$EXEC" . | jq -e '.stopped == "needs-session" and .running and .round == null and (.partial | not)'
mark set first.verdict fix
echo '{"complete":true,"verdict":"fix","findings":[]}' >review-1/review.json
"$EXEC" . | jq -e '.stopped == "needs-session" and .running and .round == 1'
mark step-begin 2 second
mark set second.verdict pass
echo '{"complete":false,"verdict":"pass","findings":[]}' >review-2/review.json
"$EXEC" . | jq -e '.stopped == "incomplete" and .step.id == "second" and .round == null'
mark set second.verdict block
mark set blockers 1
echo '{"complete":true,"verdict":"block","findings":[{"severity":"blocker","title":"Stop"}]}' >review-2/review.json
"$EXEC" . | jq -e '.stopped == "block" and .step.id == "second" and .round == null'
jq -e 'all(.steps[]; .status == "running" and .rounds == 0)' state.json
[ ! -e auto-launches.json ] && [ ! -e "$FAKE_CLAUDE_LOG" ] || exit 1
"$S/run-end" "$rid" stopped >/dev/null

echo "other tool installations and reviewers routed by area stay in the session"
mkdir "$TMP/slices/session"
cd "$TMP/slices/session"
echo 'steps: [{id: plan, agent: agent:core:planner}]' >run-plan.yaml
begin
mv "$TMP/kit/agents" "$TMP/kit/claude-agents"
"$EXEC" . | jq -e '.stopped == "needs-session"'
mkdir "$TMP/kit/agents"
printf '%s\n' '---' 'tools:' '- read_file' '---' >"$TMP/kit/agents/adorno-agent-core-planner.md"
"$EXEC" . | jq -e '.stopped == "needs-session"'
mv "$TMP/kit/agents" "$TMP/kit/gemini-agents"
mv "$TMP/kit/claude-agents" "$TMP/kit/agents"
cp "$HOME/.adorno/registry.json" "$TMP/registry"
jq '.defaults.areas.always.review = ["agent:review:security"]
  | .defaults.models.agents["agent:review:security"] = {route:"custom"}' "$TMP/registry" >"$HOME/.adorno/registry.json"
echo 'steps: [{id: audit, agent: agent:review:code}]' >run-plan.yaml
"$EXEC" . | jq -e '.stopped == "needs-session" and .step.id == "audit"'
[ ! -e state.json ] && [ ! -e "$FAKE_CLAUDE_LOG" ] || exit 1
cp "$TMP/registry" "$HOME/.adorno/registry.json"
"$S/run-end" "$rid" stopped >/dev/null

cd "$TMP/slices/headless"
echo '# Validated request' >spec.md
cat >"$FAKE_CLAUDE_DIR/router.message" <<'YAML'
workflow: workflow:feature:build
steps:
  - {id: plan, agent: agent:core:planner, out: plan.md}
  - {id: review, needs: [plan], parallel: [agent:review:code, agent:review:tests], merge: strictest}
YAML
echo '# Plan' >"$FAKE_CLAUDE_DIR/planner.message"
echo '{"verdict":"pass","findings":[]}' >"$FAKE_CLAUDE_DIR/code.message"
cp "$FAKE_CLAUDE_DIR/code.message" "$FAKE_CLAUDE_DIR/tests.message"
start="$("$S/run-begin" --dir "$PWD" --workflow workflow:feature:build --mode auto --level L1 --repo acme/docs)"
rid="$(jq -r .id <<<"$start")"
journal="$(jq -r .journal <<<"$start")"
ADORNO_DRY_RUN=1 "$EXEC" . | jq -e '.dryRun'
[ ! -e "$FAKE_CLAUDE_LOG" ] && [ ! -e run-plan.yaml ] || exit 1
mkdir "$TMP/barrier"
FAKE_CLAUDE_BARRIER="$TMP/barrier" "$EXEC" . --max-parallel 2 --review-panel off | jq -e '.done'
[ -f "$TMP/barrier/code" ] && [ -f "$TMP/barrier/tests" ] || exit 1
jq -e '.steps[0].out == "plan.md" and .steps[1].out == "review.json"
    and all(.steps[]; .status == "done") and .vars.verdict.review == "pass"' state.json
jq -e '.complete and (.runs.ok | length) == 2' review.json
[ ! -e memory-sync.json ] && [ ! -e memory-adorno.json ] || exit 1
test -f reviews/review-code.json
grep -q '0.01' status.md
jq -se '([.[]|select(.type=="agent.spawn")] | length) == 4 and
    ([.[]|select(.type=="agent.return")] | length) == 4' "$journal/events.jsonl"
"$EXEC" . | jq -e '.done'
jq -se 'length == 4 and (.[0] | index("haiku")) and (.[1] | index("fable"))' "$FAKE_CLAUDE_LOG"
"$S/run-end" "$rid" "done" >/dev/null

echo "configured panel, read-only scripts, notes and charged retries"
mkdir "$TMP/slices/panel"
cd "$TMP/slices/panel"
cat >run-plan.yaml <<'YAML'
steps:
  - {id: areas, script: pr-areas}
  - {id: audit, needs: [areas], agent: agent:review:code}
  - {id: notes, needs: [audit], agent: agent:adorno, out: review-notes.md}
YAML
echo 'Clean.' >"$FAKE_CLAUDE_DIR/adorno.message"
begin
"$EXEC" . | jq -e '.done'
jq -e '.steps[2].out == "review-notes.md" and .vars.areas == []' state.json
jq -e '.runs.ok[0].model == "fixture"' review.json
grep -q 'diff sent to provider' status.md
"$S/run-end" "$rid" "done" >/dev/null

echo "notes consume only completed prerequisite panels and fail closed on missing output"
mkdir "$TMP/slices/notes" "$TMP/capture"
cd "$TMP/slices/notes"
cat >run-plan.yaml <<'YAML'
steps:
  - {id: first, agent: agent:review:code}
  - {id: skipped, agent: agent:review:security, when: never}
  - {id: second, needs: [first], agent: agent:review:tests}
  - {id: notes, needs: [second], agent: agent:adorno, out: review-notes.md}
YAML
echo '{"verdict":"pass","findings":[{"severity":"minor","title":"Code finding"}]}' >"$FAKE_CLAUDE_DIR/code.message"
echo '{"verdict":"pass","findings":[{"severity":"minor","title":"Tests finding"}]}' >"$FAKE_CLAUDE_DIR/tests.message"
echo 'stale report' >review.json
cat >"$TMP/capture/claude" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
tee "$FAKE_CLAUDE_DIR/prompt" | "$FAKE_CLAUDE_DIR/../bin/claude" "$@"
SH
chmod +x "$TMP/capture/claude"
echo "native planning refreshes private history without a vault and discards stale handoffs"
(
  db="$HOME/.adorno/runs/index.sqlite"
  mv "$db" "$TMP/previous-index"
  past="$("$S/run-begin" --workflow workflow:issue:fix --mode report --level L0 --repo acme/docs)"
  printf '## Blocking\n- PRIVATE_CURSOR_CHECK\n' >"$(jq -r .dir <<<"$past")/spec.md"
  "$S/run-end" "$(jq -r .id <<<"$past")" stopped >/dev/null
  for kind in hit empty error fresh; do
    mkdir "$TMP/slices/history-$kind"
    cd "$TMP/slices/history-$kind"
    echo 'steps: [{id: plan, agent: agent:core:planner}]' >run-plan.yaml
    if [ "$kind" != fresh ]; then echo '[{"run":"WRONG_REPO"}]' >past-runs.json; fi
    begin
    if [ "$kind" != hit ]; then mv "$db" "$TMP/saved"; fi
    if [ "$kind" = error ]; then echo invalid >"$db"; fi
    PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.done'
    if grep -q WRONG_REPO "$FAKE_CLAUDE_DIR/prompt"; then exit 1; fi
    if [ "$kind" = hit ]; then
      jq -e --arg id "$(jq -r .id <<<"$past")" 'map(.run) == [$id]' past-runs.json
      grep -q PRIVATE_CURSOR_CHECK "$FAKE_CLAUDE_DIR/prompt"
      python3 -c 'import os, stat; assert stat.S_IMODE(os.stat("past-runs.json").st_mode) == 0o600'
    else
      if [ "$kind" = fresh ]; then [ ! -e past-runs.json ]; else jq -e '. == []' past-runs.json; fi
      if grep -q PRIVATE_CURSOR_CHECK "$FAKE_CLAUDE_DIR/prompt"; then exit 1; fi
      mv "$TMP/saved" "$db"
    fi
    "$S/run-end" "$rid" "done" >/dev/null
  done
  mv "$TMP/previous-index" "$db"
)
begin
PATH="$TMP/capture:$PATH" "$EXEC" . --review-panel off | jq -e '.done'
grep -q 'Code finding' "$FAKE_CLAUDE_DIR/prompt"
grep -q 'Tests finding' "$FAKE_CLAUDE_DIR/prompt"
if grep -q 'stale report' "$FAKE_CLAUDE_DIR/prompt"; then exit 1; fi
"$S/run-end" "$rid" "done" >/dev/null
mkdir missing
cd missing
cp ../run-plan.yaml .
begin
mark step-begin 1 first
mark step-end 1 first
mark step-begin 3 second
mark step-end 3 second
: >"$FAKE_CLAUDE_LOG"
"$EXEC" . | jq -e '.stopped == "needs-session" and .step.id == "notes"'
[ ! -s "$FAKE_CLAUDE_LOG" ]
"$S/run-end" "$rid" stopped >/dev/null

echo "the cumulative delegation cap applies to expanded panels before the next batch"
mkdir "$TMP/slices/limit"
cd "$TMP/slices/limit"
cat >run-plan.yaml <<'YAML'
steps:
  - {id: plan, agent: agent:core:planner}
  - {id: a, needs: [plan], agent: agent:review:code}
  - {id: b, needs: [plan], agent: agent:review:code}
  - {id: c, needs: [plan], agent: agent:review:code}
  - {id: d, needs: [plan], agent: agent:review:code}
YAML
begin
for attempt in 1 2; do
  echo "delegation limit on call $attempt"
  "$EXEC" . --max-parallel 1 --review-panel fast,balanced,deep,frontier | jq -e '
    .stopped == "needs-session" and .reason == "agent-limit" and .step.id == "a"'
  jq -se 'length == 1' "$FAKE_CLAUDE_LOG"
  jq -e '.steps[0].status == "done" and all(.steps[1:][]; .status == "pending")' state.json
done
"$S/run-end" "$rid" stopped >/dev/null

echo "invalid router YAML twice records a single failed delegation with both charges"
mkdir "$TMP/slices/invalid-route"
cd "$TMP/slices/invalid-route"
echo '# Request' >spec.md
echo 'steps: []' >"$FAKE_CLAUDE_DIR/router.message"
start="$("$S/run-begin" --dir "$PWD" --workflow workflow:feature:build --mode auto --level L1 --repo acme/docs)"
rid="$(jq -r .id <<<"$start")"
journal="$(jq -r .journal <<<"$start")"
: >"$FAKE_CLAUDE_LOG"
"$EXEC" . | jq -e '.stopped == "failed" and .step.agent == "agent:core:router"'
jq -e '.failed == "invalid plan"' run-plan.failed.json
"$EXEC" . | jq -e '.stopped == "failed"'
jq -se 'length == 2 and all(.[]; index("haiku"))' "$FAKE_CLAUDE_LOG"
jq -se '[.[] | select(.type == "agent.return") | .error] == [true]' "$journal/events.jsonl"
[ ! -e run-plan.yaml ] && [ ! -e plan.md ] || exit 1
grep -q 'USD 0.02' status.md
"$S/run-end" "$rid" stopped >/dev/null

echo "a review requesting fixes hands the loop to the session without using a fix round"
echo '{"verdict":"fix","findings":[]}' >"$FAKE_CLAUDE_DIR/code.message"
for shape in 'agent: agent:review:code' 'parallel: [agent:review:tests, agent:review:code]'; do
  mkdir "$TMP/slices/fix-${shape%%:*}"
  cd "$TMP/slices/fix-${shape%%:*}"
  echo "steps: [{id: audit, $shape, loop: {fix_with: same_agent, max: 2}}]" >run-plan.yaml
  begin
  "$EXEC" . --review-panel off --max-parallel 1 | jq -e '
    .stopped == "needs-session" and .running and .round == 1 and .model == null'
  jq -e '.steps[0].status == "running" and .steps[0].rounds == 0 and .steps[0].model == null
    and .vars.verdict.audit == "fix"' state.json
  mark round 1 2 --model opus --step 1
  "$EXEC" . | jq -e '.round == 2 and .model == "fable"'
  mark round 1 2 --model fable --step 1
  "$EXEC" . | jq -e '.round == 2 and .model == "fable" and .effort == "high"'
  mark round 1 2 --model fixture --step 1
  "$EXEC" . | jq -e '.round == 2 and .model == "fixture"'
  mark round 2 2 --step 1
  "$EXEC" . | jq -e '.stopped == "cap"'
  "$S/run-end" "$rid" stopped >/dev/null
done

echo "a terminal review wins over a fix request, including on resume"
fix='{id: fix, agent: agent:review:code, loop: {fix_with: same_agent, max: 2}}'
terminal='{id: terminal, agent: agent:review:tests}'
for failure in block incomplete; do
  if [ "$failure" = block ]; then
    echo '{"verdict":"block","findings":[{"severity":"blocker","title":"Stop"}]}' >"$FAKE_CLAUDE_DIR/tests.message"
  else
    echo 'invalid' >"$FAKE_CLAUDE_DIR/tests.message"
  fi
  for order in "$fix, $terminal" "$terminal, $fix"; do
    cd "$(mktemp -d "$TMP/slices/terminal.XXXXXX")"
    echo "steps: [$order, {id: pass, agent: agent:review:security}]" >run-plan.yaml
    echo '{"verdict":"pass","findings":[]}' >"$FAKE_CLAUDE_DIR/security.message"
    begin
    "$EXEC" . --review-panel off | jq -e --arg failure "$failure" '.stopped == $failure and .step.id == "terminal"'
    if [ "$failure" = block ]; then
      jq -e '.vars.blockers == 1 and .vars.verdict.terminal == "block" and .vars.verdict.pass == "pass"' state.json
      jq -e '.complete and .verdict == "block"' "$(jq -r '.steps[] | select(.name=="terminal").out' state.json)"
    fi
    : >"$FAKE_CLAUDE_LOG"
    "$EXEC" . | jq -e '.stopped == "failed" and .step.name == "terminal"'
    [ ! -s "$FAKE_CLAUDE_LOG" ]
    "$S/run-end" "$rid" stopped >/dev/null
  done
done
cp "$FAKE_CLAUDE_DIR/security.message" "$FAKE_CLAUDE_DIR/tests.message"

echo "ordinary graph failures still allow a failure handler"
mkdir "$TMP/slices/handler"
cd "$TMP/slices/handler"
echo 'steps: [{id: build}, {id: report, when: build.status == failed, script: plan-next}]' >run-plan.yaml
begin
mark step-begin 1 build
mark step-end 1 build --status failed
"$EXEC" . | jq -e '.done and .failed == ["build"]'
"$S/run-end" "$rid" stopped >/dev/null

mkdir "$TMP/slices/retry"
cd "$TMP/slices/retry"
echo 'steps: [{id: audit, agent: agent:review:code}]' >run-plan.yaml
echo 'invalid' >"$FAKE_CLAUDE_DIR/code.message"
begin
"$EXEC" . | jq -e '.stopped == "incomplete"'
grep -q 'USD 0.02' status.md
"$S/run-end" "$rid" stopped >/dev/null

echo "one failed reviewer gets one retry, incomplete review cannot advance"
mkdir "$TMP/slices/failed"
cd "$TMP/slices/failed"
echo 'steps: [{id: review, agent: agent:review:tests}, {id: follow, needs: [review], script: plan-next}]' >run-plan.yaml
begin
: >"$FAKE_CLAUDE_LOG"
FAKE_CLAUDE_FAIL=tests "$EXEC" . | jq -e '.stopped == "incomplete"'
jq -se 'length == 2' "$FAKE_CLAUDE_LOG"
jq -e '.failed' reviews/review-tests.json
jq -e '.complete == false and .runs.failed[0].agent == "agent:review:tests"' review.json
jq -e '.steps[0].status == "failed" and .steps[1].status == "pending"' state.json
grep -q 'Missing review' status.md
"$S/run-end" "$rid" stopped >/dev/null

echo "a nonzero budget check prevents the next batch"
mkdir "$TMP/slices/budget"
cd "$TMP/slices/budget"
echo 'steps: [{id: first, script: plan-next}, {id: second, needs: [first], agent: agent:core:planner}]' >run-plan.yaml
begin
cp "$TMP/kit/skills/adorno-github/scripts/run-budget" "$TMP/budget"
cat >"$TMP/kit/skills/adorno-github/scripts/run-budget" <<'SH'
#!/usr/bin/env bash
if [ -f state.json ]; then echo "over test cap" >&2; exit 7; fi
echo '{}'
SH
: >"$FAKE_CLAUDE_LOG"
reject 7 "$EXEC" .
[ ! -s "$FAKE_CLAUDE_LOG" ]
head -1 status.md | grep -qx 'Stopped: budget'
jq -e '.steps[0].status == "done" and .steps[1].status == "pending"' state.json
"$S/run-end" "$rid" stopped >/dev/null

echo "parallelism applies inside a review panel, budget checked between waves"
mkdir "$TMP/slices/waves"
cd "$TMP/slices/waves"
echo 'steps: [{id: audit, parallel: [agent:review:tests, agent:review:code]}]' >run-plan.yaml
begin
reject 7 "$EXEC" . --max-parallel 1
jq -se 'length == 1' "$FAKE_CLAUDE_LOG"
[ ! -e review.json ]
"$EXEC" . | jq -e '.stopped == "needs-session" and .partial and .round == null'
"$S/run-end" "$rid" stopped >/dev/null

echo "budget stop before a second ready step leaves that review unstarted"
mkdir "$TMP/slices/ready"
cd "$TMP/slices/ready"
echo 'steps: [{id: first, script: plan-next}, {id: next, agent: agent:review:tests, loop: {max: 1}}]' >run-plan.yaml
begin
reject 7 "$EXEC" . --max-parallel 1
jq -e '.steps[0].status == "done" and .steps[1].status == "pending" and .steps[1].rounds == 0' state.json
[ ! -e panel.json ] && [ ! -e reviews ] || exit 1
"$S/run-end" "$rid" stopped >/dev/null
cp "$TMP/budget" "$TMP/kit/skills/adorno-github/scripts/run-budget"
begin
"$EXEC" . | jq -e '.done'
jq -e '.steps[1].status == "done" and .steps[1].rounds == 1' state.json
"$S/run-end" "$rid" "done" >/dev/null

echo "per-agent memory, offline sync once across a handoff, external brief without private inputs"
cp -R "$ROOT/src/skills/adorno-memory" "$TMP/kit/skills/"
cp -R "$ROOT/tests/fixtures/memory" "$TMP/vault"
git -C "$TMP/vault" init -q
git -C "$TMP/vault" symbolic-ref HEAD refs/heads/memory
jq --arg vault "$TMP/vault" '
  .defaults.owner.memory = $vault | .defaults.owner.memory_branch = "memory"
  | .repos["acme/docs"].memory_dir = "app"
  | .defaults.areas.billing = {paths:["src/billing/*","*.test.ts"], review:["agent:review:tests"]}
' "$TMP/registry" >"$HOME/.adorno/registry.json"
cd "$TMP/slices"
git checkout -q -b with-memory main
mkdir -p src/billing src/auth with-memory
echo 'export const cents = 125' >src/billing/x.ts
echo 'export const timeout = 60' >src/auth/session.ts
echo 'test("amount")' >-invoice.test.ts
printf '%s\n' '---' 'rule: Test rounding.' 'paths: ["-invoice.test.ts"]' 'seen: 3' '---' >"$TMP/vault/repos/app/rules/invoice.md"
for n in {1..10}; do
  printf '%s\n' '---' 'rule: Check auth.' 'tags: [auth]' 'seen: 12' '---' >"$TMP/vault/repos/app/rules/auth$n.md"
done
cd with-memory
cat >run-plan.yaml <<'YAML'
steps:
  - {id: plan, agent: agent:core:planner}
  - {id: build, needs: [plan], agent: agent:feat:back}
  - {id: audit, needs: [build], parallel: [agent:review:code, agent:review:front], merge: strictest}
  - {id: notes, needs: [audit], agent: agent:adorno, out: review-notes.md}
YAML
echo 'PRIVATE_SPEC' >spec.md
echo 'PRIVATE_PRINCIPLE' >"$TMP/vault/repos/app/principles.md"
echo '{"verdict":"pass","findings":[]}' >"$FAKE_CLAUDE_DIR/code.message"
cp "$FAKE_CLAUDE_DIR/code.message" "$FAKE_CLAUDE_DIR/front.message"
echo '{"verdict":"pass","findings":[{"severity":"minor","title":"Refund twice","file":"src/billing/x.ts","line":1,"rules":["docs/rules#refund"]}]}' >"$FAKE_CLAUDE_DIR/memory.message"
echo '{"verdict":"pass","findings":[{"severity":"minor","title":"Uncited","file":"src/billing/x.ts","line":2,"rules":["docs/rules#refund"]}]}' >"$FAKE_CLAUDE_DIR/tests.message"
cat >"$TMP/capture/claude" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
IFS= read -r role
pwd >"$FAKE_CLAUDE_DIR/${role##*:}.cwd"
{ echo "$role"; cat; } | tee "$FAKE_CLAUDE_DIR/${role##*:}.prompt" | "$FAKE_CLAUDE_DIR/../bin/claude" "$@"
SH
reader="$TMP/kit/skills/adorno-memory/scripts/repo-recall"
"$reader" acme/docs --for plan --tags auth >memory-core-intake.json
"$reader" acme/docs --for plan --paths src/billing/x.ts >memory-core-planner.json
begin
ADORNO_DRY_RUN=1 "$EXEC" . | jq -e '.dryRun'
[ ! -e memory-sync.json ]
git -C "$TMP/vault" symbolic-ref HEAD refs/heads/wrong
reject 2 "$S/run-mark" memory agent:feat:back '["app/rules#../bad"]' --run "$rid"
reject 3 "$EXEC" .
[ ! -e state.json ]
git -C "$TMP/vault" symbolic-ref HEAD refs/heads/memory
mv memory-core-planner.json "$TMP/planner.json"
jq '.memory = "/other/repo"' "$TMP/planner.json" >memory-core-planner.json
reject 2 "$EXEC" .
grep -q 'does not match this repository' "$TMP/err"
jq '.decisions = [false]' "$TMP/planner.json" >memory-core-planner.json
reject 2 "$EXEC" .
grep -q 'invalid memory-core-planner.json' "$TMP/err"
mv "$TMP/planner.json" memory-core-planner.json
PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.step.id == "build"'
grep -q 'docs/decisions#currency' "$FAKE_CLAUDE_DIR/planner.prompt"
if grep -q 'docs/decisions#cookies' "$FAKE_CLAUDE_DIR/planner.prompt"; then exit 1; fi
mark step-begin 2 build
git -C .. add -- src -invoice.test.ts
git -C .. -c user.email=t@t -c user.name=t commit -qm change
mark step-end 2 build
PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.done'
[ "$(grep -c 'no origin remote' status.md)" = 1 ]
jq -e 'map([.agent, .runner != null]) | sort == [["agent:review:code",true],["agent:review:front",false],["agent:review:memory",false],["agent:review:tests",false]]' panel.json
cmp memory-review-memory.json memory-adorno.json
jq -e '.applied[0].id == "docs/rules#amount" and .confirmed[0].id == "docs/rules#invoice"
  and .truncated and any(.confirmed[]; .id == "docs/rules#refund")' memory-adorno.json
jq -e '[.findings[] | [.title, .rules]] == [["Refund twice", ["docs/rules#refund"]], ["Uncited", null]]
  and .unknown_rules == ["docs/rules#refund"]' review.json
for role in front tests; do
  [ ! -e "memory-review-$role.json" ]
  grep -q 'PRIVATE_SPEC' "$FAKE_CLAUDE_DIR/$role.prompt"
  if grep -Eq 'docs/rules#|docs/decisions#|/vault/' "$FAKE_CLAUDE_DIR/$role.prompt"; then exit 1; fi
done
grep -q 'docs/rules#amount' "$FAKE_CLAUDE_DIR/memory.prompt"
grep -q 'PRIVATE_PRINCIPLE' "$FAKE_CLAUDE_DIR/adorno.prompt"
grep -q 'Check the rounding mode' "$FAKE_CLAUDE_DIR/adorno.prompt"
jq -se '[.[] | select(.type == "message" and .kind == "memory")] as $m
  | ($m | map(.to) | sort) == ["agent:adorno","agent:core:planner","agent:review:memory"]
  and all($m[]; (.rules | index("docs/rules#amount")) != null and (has("excerpt") | not))' "$HOME/.adorno/runs/"*"-$rid/events.jsonl"
test -s "$FAKE_CLAUDE_DIR/code.prompt"
if grep -Eq 'PRIVATE_|docs/rules#|docs/decisions#|/vault/' "$FAKE_CLAUDE_DIR/code.prompt"; then exit 1; fi
"$S/run-end" "$rid" "done" >/dev/null

echo "a real diff replaces cached intake and planner selections"
mkdir ../memory-changed
cp memory-core-*.json ../memory-changed/
cd ../memory-changed
echo 'steps: [{id: plan, agent: agent:core:planner}]' >run-plan.yaml
begin
PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.done'
jq -e '[.decisions[].id] == ["docs/decisions#cookies","docs/decisions#currency"]' memory-core-planner.json
"$S/run-end" "$rid" "done" >/dev/null

echo "a pure rename from a subdirectory refreshes the planner from both sides of the move"
git -C .. branch -f main HEAD
git -C .. config diff.renames true
git -C .. config diff.relative true
git -C .. mv src/billing/x.ts src/auth/x.ts
git -C .. -c user.email=t@t -c user.name=t commit -qm move
mkdir ../memory-move
cp run-plan.yaml ../memory-move/
cd ../memory-move
"$reader" acme/docs --for plan --tags refunds >memory-core-intake.json
cp memory-core-intake.json memory-core-planner.json
begin
PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.done'
jq -e '[.decisions[].id] == ["docs/decisions#cookies","docs/decisions#currency"]' memory-core-planner.json
"$S/run-end" "$rid" "done" >/dev/null
git -C .. config diff.relative false

echo "a mixed review resumed after planning keeps the provider brief and prompt isolated"
runner="$TMP/kit/skills/adorno-github/scripts/review-run"
mv "$runner" "$runner.original"
cat >"$runner" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
cp "$4" "$FAKE_CLAUDE_DIR/runner.brief"
exec "$0.original" "$@"
SH
chmod +x "$runner"
for kind in missing linked; do
  mkdir "../resume-$kind"
  cd "../resume-$kind"
  cp ../with-memory/run-plan.yaml ../with-memory/spec.md .
  begin
  PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.step.id == "build"'
  grep -q 'docs/decisions#currency' "$FAKE_CLAUDE_DIR/planner.prompt"
  mark step-begin 2 build
  mv "$TMP/vault/repos/app" "$TMP/app"
  if [ "$kind" = linked ]; then ln -s "$TMP/app" "$TMP/vault/repos/app"; fi
  mark step-end 2 build
  : >"$FAKE_CLAUDE_LOG"
  PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.done'
  grep -q 'PRIVATE_SPEC' "$FAKE_CLAUDE_DIR/front.prompt"
  grep -q 'rename from src/billing/x.ts' "$FAKE_CLAUDE_DIR/code.prompt"
  if grep -Eq 'PRIVATE_|docs/rules#|docs/decisions#|/vault/' "$FAKE_CLAUDE_DIR/code.prompt" "$FAKE_CLAUDE_DIR/runner.brief"; then exit 1; fi
  jq -se 'any(.[]; index("fake-provider") and index(["--tools","Read,Grep,Glob"])
    and ((.[index("--settings") + 1] | fromjson).permissions.deny | any(.[]; endswith("/resume-'"$kind"'/**)"))))' "$FAKE_CLAUDE_LOG"
  "$S/run-end" "$rid" "done" >/dev/null
  if [ "$kind" = linked ]; then unlink "$TMP/vault/repos/app"; fi
  mv "$TMP/app" "$TMP/vault/repos/app"
done

echo "a runner whose provider is in the list gets the brief and the whole spec"
cp "$HOME/.adorno/registry.json" "$TMP/registry-unlisted"
jq '.defaults.models.memory_providers = ["anthropic"]' "$TMP/registry-unlisted" >"$HOME/.adorno/registry.json"
mkdir ../allowed-provider
cd ../allowed-provider
cp ../with-memory/run-plan.yaml ../with-memory/spec.md .
echo 'PRIVATE_DIAGNOSIS' >diagnosis.md
begin
PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.step.id == "build"'
mark step-begin 2 build
mark step-end 2 build
: >"$FAKE_CLAUDE_LOG"
PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.done'
grep -q 'PRIVATE_DIAGNOSIS' "$FAKE_CLAUDE_DIR/runner.brief"
grep -q 'PRIVATE_SPEC' "$FAKE_CLAUDE_DIR/code.prompt"
if grep -Eq 'docs/rules#|/vault/' "$FAKE_CLAUDE_DIR/code.prompt"; then exit 1; fi
"$S/run-end" "$rid" "done" >/dev/null
cp "$TMP/registry-unlisted" "$HOME/.adorno/registry.json"

echo "missing or linked memory skips sync even with a wrong vault branch"
git -C "$TMP/vault" symbolic-ref HEAD refs/heads/wrong
mv "$TMP/vault/repos/app" "$TMP/app"
for kind in missing linked; do
  if [ "$kind" = linked ]; then ln -s "$TMP/app" "$TMP/vault/repos/app"; fi
  mkdir "../memory-$kind"
  cp ../memory-move/run-plan.yaml "../memory-$kind/"
  cd "../memory-$kind"
  echo 'PLAIN_SPEC' >spec.md
  begin
  PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.done'
  [ ! -e memory-sync.json ] && [ ! -e memory-core-planner.json ] || exit 1
  grep -q 'PLAIN_SPEC' "$FAKE_CLAUDE_DIR/planner.prompt"
  if grep -Eq 'docs/rules#|/vault/' "$FAKE_CLAUDE_DIR/planner.prompt" || grep -q 'Memory sync' status.md; then exit 1; fi
  "$S/run-end" "$rid" "done" >/dev/null
done
echo "a forced run keeps one model: every headless call, no tier climb, no review-run"
jq '.defaults.models.runners.forcedrun = {cli: "claude", model: "forced-model",
  base_url: "https://api.deepseek.com/anthropic", token_env: "FORCED_RUN_KEY"}' \
  "$HOME/.adorno/registry.json" >"$TMP/registry-forced"
cp "$TMP/registry-forced" "$HOME/.adorno/registry.json"
export FORCED_RUN_KEY=forced-secret
mkdir "$TMP/slices/forced"
cd "$TMP/slices/forced"
echo 'steps: [{id: build, agent: agent:feat:api, model: balanced, loop: {evaluator: tests, max: 3}}]' >run-plan.yaml
begin
mark step-begin 1 build
mark round 1 3 --open 4 --step 1
mark round 2 3 --open 3 --step 1
"$EXEC" . | jq -e '.round == 3 and .model == "opus" and (has("effort") | not)'
ADORNO_FORCE_MODEL=forcedrun "$EXEC" . | jq -e '.round == 3 and .model == "forcedrun" and .effort == "high"'
"$S/run-end" "$rid" stopped >/dev/null
agent_run="$TMP/kit/skills/adorno-github/scripts/_run-agent"
mv "$agent_run" "$agent_run.original"
cat >"$agent_run" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
echo "$2" >>"$FAKE_CLAUDE_DIR/forced.agents"
exec "$0.original" "$@"
SH
chmod +x "$agent_run"
cat >"$TMP/kit/skills/adorno-github/scripts/review-run" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
: >"$FAKE_CLAUDE_DIR/review-run.called"
exit 1
SH
chmod +x "$TMP/kit/skills/adorno-github/scripts/review-run"
cat >"$TMP/capture/claude" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n%s\n%s\n' "${ANTHROPIC_BASE_URL:-}" "${ANTHROPIC_AUTH_TOKEN:-}" "${ANTHROPIC_API_KEY:-}" \
  >"$FAKE_CLAUDE_DIR/forced.env"
IFS= read -r role
{ echo "$role"; cat; } | tee "$FAKE_CLAUDE_DIR/${role##*:}.prompt" | "$FAKE_CLAUDE_DIR/../bin/claude" "$@"
SH
chmod +x "$TMP/capture/claude"
mkdir "$TMP/slices/forced-run"
cd "$TMP/slices/forced-run"
cat >run-plan.yaml <<'YAML'
steps:
  - {id: plan, agent: agent:core:planner, out: plan.md}
  - {id: review, needs: [plan], parallel: [agent:review:code], merge: strictest}
YAML
echo '# Plan' >"$FAKE_CLAUDE_DIR/planner.message"
echo '{"verdict":"pass","findings":[]}' >"$FAKE_CLAUDE_DIR/code.message"
begin
: >"$FAKE_CLAUDE_LOG"
ADORNO_FORCE_MODEL=forcedrun PATH="$TMP/capture:$PATH" "$EXEC" . | jq -e '.done'
[ "$(sort -u "$FAKE_CLAUDE_DIR/forced.agents")" = forcedrun ]
[ ! -e "$FAKE_CLAUDE_DIR/review-run.called" ]
[ "$(sed -n 1p "$FAKE_CLAUDE_DIR/forced.env")" = "https://api.deepseek.com/anthropic" ]
[ "$(sed -n 2p "$FAKE_CLAUDE_DIR/forced.env")" = "forced-secret" ]
[ -z "$(sed -n 3p "$FAKE_CLAUDE_DIR/forced.env")" ]
jq -se 'length == 2 and all(.[]; index("forced-model") and index(["--tools","Read,Grep,Glob"]))' "$FAKE_CLAUDE_LOG"
jq -e '.runs.ok[0].model == "forced-model"' review.json
grep -q 'forced model' status.md
if grep -q 'forced-secret' status.md state.json "$FAKE_CLAUDE_DIR/planner.prompt" "$FAKE_CLAUDE_DIR/code.prompt"; then exit 1; fi
jrun="$(jq -r .journal "$HOME/.adorno/runs/active/$rid.json")"  # the token in no journal event either
[ -s "$jrun/events.jsonl" ] && ! grep -rq 'forced-secret' "$jrun"
"$S/run-end" "$rid" "done" >/dev/null

echo "a forced run refuses a name that is no model of the repo, and a runner when models.external is false"
mkdir "$TMP/slices/forced-refuse"
cd "$TMP/slices/forced-refuse"
echo 'steps: [{id: plan, agent: agent:core:planner, out: plan.md}]' >run-plan.yaml
begin
: >"$FAKE_CLAUDE_LOG"
reject 2 env ADORNO_FORCE_MODEL=ghost/thing PATH="$TMP/capture:$PATH" "$EXEC" .
grep -q 'ADORNO_FORCE_MODEL=ghost/thing is no runner, tier or model id of acme/docs' "$TMP/err"
[ ! -s "$FAKE_CLAUDE_LOG" ]
"$S/run-end" "$rid" failed >/dev/null
jq '.defaults.models.external = false' "$TMP/registry-forced" >"$TMP/registry-noext"
cp "$TMP/registry-noext" "$HOME/.adorno/registry.json"
mkdir "$TMP/slices/forced-refuse-ext"
cd "$TMP/slices/forced-refuse-ext"
echo 'steps: [{id: plan, agent: agent:core:planner, out: plan.md}]' >run-plan.yaml
begin
: >"$FAKE_CLAUDE_LOG"
reject 4 env ADORNO_FORCE_MODEL=forcedrun PATH="$TMP/capture:$PATH" "$EXEC" .
grep -q 'models.external is false for acme/docs: no runner, nothing leaves this machine' "$TMP/err"
[ ! -s "$FAKE_CLAUDE_LOG" ]
"$S/run-end" "$rid" failed >/dev/null
cp "$TMP/registry-forced" "$HOME/.adorno/registry.json"

echo "a forced run keeps its model on an agent a route or inherit would send elsewhere"
mkdir "$TMP/slices/forced-route"
cd "$TMP/slices/forced-route"
echo 'steps: [{id: build, agent: agent:feat:api, model: balanced, loop: {evaluator: tests, max: 3}}]' >run-plan.yaml
jq '.defaults.models.agents["agent:feat:api"] = {route: "custom"}
    | .defaults.models.routes.custom = {base_url: "https://llm.example/v1", model: "m"}' \
  "$TMP/registry-forced" >"$TMP/registry-route"
cp "$TMP/registry-route" "$HOME/.adorno/registry.json"
begin
mark step-begin 1 build
"$EXEC" . | jq -e '.route == true'
ADORNO_FORCE_MODEL=forcedrun "$EXEC" . | jq -e '.model == "forcedrun" and (has("route") | not)'
"$S/run-end" "$rid" stopped >/dev/null
jq '.defaults.models.agents["agent:feat:api"] = "inherit"' "$TMP/registry-forced" >"$TMP/registry-inherit"
cp "$TMP/registry-inherit" "$HOME/.adorno/registry.json"
mkdir "$TMP/slices/forced-inherit"
cd "$TMP/slices/forced-inherit"
echo 'steps: [{id: build, agent: agent:feat:api, loop: {evaluator: tests, max: 3}}]' >run-plan.yaml
begin
mark step-begin 1 build
"$EXEC" . | jq -e '.route == true'
ADORNO_FORCE_MODEL=forcedrun "$EXEC" . | jq -e '.model == "forcedrun" and (has("route") | not)'
"$S/run-end" "$rid" stopped >/dev/null
cp "$TMP/registry-forced" "$HOME/.adorno/registry.json"

echo "a run opened with --model forces its model on its agents, the reviewers keep theirs"
mkdir "$TMP/slices/run-model"
cd "$TMP/slices/run-model"
cat >run-plan.yaml <<'YAML'
steps:
  - {id: plan, agent: agent:core:planner, out: plan.md}
  - {id: review, needs: [plan], parallel: [agent:review:code], merge: strictest}
YAML
echo '# Plan' >"$FAKE_CLAUDE_DIR/planner.message"
echo '{"verdict":"pass","findings":[]}' >"$FAKE_CLAUDE_DIR/code.message"
rid="$("$S/run-begin" --dir "$PWD" --workflow workflow:feature:build --mode auto --level L1 --repo acme/docs --model balanced | jq -r .id)"
: >"$FAKE_CLAUDE_LOG"
"$EXEC" . --review-panel off | jq -e '.done'
jq -se 'length == 2 and (.[0] | index("sonnet")) and (.[1] | index("opus"))' "$FAKE_CLAUDE_LOG"
jq -e '.steps[0].model == "sonnet" and .steps[1].model == "opus"' state.json
"$S/run-end" "$rid" "done" >/dev/null
mkdir "$TMP/slices/run-model-build"
cd "$TMP/slices/run-model-build"
echo 'steps: [{id: build, agent: agent:feat:api, model: fast, loop: {evaluator: tests, max: 3}}]' >run-plan.yaml
rid="$("$S/run-begin" --dir "$PWD" --workflow workflow:feature:build --mode auto --level L1 --repo acme/docs --model opus | jq -r .id)"
"$EXEC" . | jq -e '.stopped == "needs-session" and .model == "opus" and .round == 1'
mark step-begin 1 build
mark round 2 3 --open 3 --step 1
"$EXEC" . | jq -e '.model == "opus" and .effort == "high"'
"$S/run-end" "$rid" stopped >/dev/null
