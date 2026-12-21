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
