#!/usr/bin/env bash
# Synthetic journals, a throwaway registry and no network.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
TMP="$(cd "$TMP" && pwd -P)"
export HOME="$TMP/home" PATH="$TMP/bin:$PATH"
unset CLAUDE_CODE_SESSION_ID CLAUDE_CONFIG_DIR
S="$ROOT/src/skills/adorno-recall/scripts"
runs="$HOME/.adorno/runs"
db="$runs/index.sqlite"

echo "read-only recall with no index"
"$S/run-recall" --repo acme/app | jq -e '. == []'
[ ! -e "$runs" ]

echo "index closed fixture attempts once"
id=20260101T150000-1003-4
facts="$runs/facts-$id"
mkdir -p "$facts"
sed "s|__RUNS__|$runs|g" "$ROOT/tests/fixtures/journal/facts-$id/events.jsonl" >"$facts/events.jsonl"
cat >"$facts/spec.md" <<'MD'
## Provided plan
````markdown
```sh
## Blocking
- Quoted shell example
```
````text
## Assumptions
- Quoted plan example
`````

## Blocking
1. Missing cursor
   check

## Assumptions
- Stable page order
MD
printf '## Deviations from the provided plan\n- Use keyset pagination\n' >"$facts/plan.md"
printf '## Assumptions\n- Stable page order\n\n## Notes\npassword=SyntheticCanary\n' >"$facts/status.md"
echo '{"by_area":{"back":{},"api":{}}}' >"$facts/areas.json"
touch "$facts/source.md"
"$S/run-index" | jq -e '.indexed == 1'
"$S/run-index" | jq -e '.indexed == 0'
"$S/run-recall" --repo acme/app | jq -e --arg id "$id" --arg path "$facts" '
  length == 1 and (.[0] | .run == $id and .date == "2026-01-01" and .workflow == "workflow:issue:fix"
  and .outcome == "ended" and has("usd") and .usd == null and .path == $path and .untrusted == true
  and (.why_relevant | type == "string" and length > 0) and .what_blocked == ["Missing cursor check"]
  and .deviations == ["Use keyset pagination"]) and (tostring | contains("SyntheticCanary") | not)'
python3 - "$db" <<'PY'
import json, sqlite3, stat, sys
from pathlib import Path
db = Path(sys.argv[1])
assert stat.S_IMODE(db.stat().st_mode) == 0o600
assert b"SyntheticCanary" not in db.read_bytes()
with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE lower(sql) LIKE '%using fts5(%'").fetchone()
    (areas, rounds, summary), = conn.execute("SELECT areas, rounds, summary FROM runs")
    assert sorted(json.loads(areas)) == ["api", "back"] and rounds == 1
    assert "redacted" in summary and "2 major" in summary
    assert sorted(conn.execute("SELECT severity, title FROM findings")) == [
        ("major", "The cursor is not validated"), ("major", "The page size is unbounded"), ("minor", "Unused import")]
    assert sorted(conn.execute("SELECT kind, text FROM gates")) == [
        ("assumption", "Stable page order"), ("blocking", "Missing cursor check"), ("deviation", "Use keyset pagination")]
PY

echo "isolate malformed, unfinished, active, linked and ambiguous journals"
attempt() {
  local run="2026010$1T150000-1003-4" dir="$runs/copy-2026010$1T150000-1003-4"
  mkdir "$dir"
  jq -c --arg run "$run" --arg dir "$dir" --arg day "$1" --arg repo "${2:-acme/app}" '
    select(.type == "run.begin" or .type == "run.end")
    | .run = $run | .session = $run | .t |= sub("01T";"0" + $day + "T")
    | .workflow = "workflow:feature:build" | if .type == "run.begin" then .dir=$dir | .repos=[$repo] else . end
  ' "$facts/events.jsonl" >"$dir/events.jsonl"
}
for day in 2 3 4 5 6 7 8; do attempt "$day"; done
attempt 9 acme/application
second="$runs/copy-20260102T150000-1003-4"
third="$runs/copy-20260103T150000-1003-4"
fourth="$runs/copy-20260104T150000-1003-4"
echo '{"by_area":{"back":{}}}' >"$second/areas.json"
echo 'Filter by pagination' >"$third/spec.md"
jq -c 'select(.type == "run.begin") | .type="script.call" | .script="pr-workspace"' "$third/events.jsonl" >"$TMP/fork"
cat "$TMP/fork" >>"$third/events.jsonl"
echo 'UNSAFE_LINK' >"$TMP/other"
ln -s "$TMP/other" "$fourth/status.md"
printf 'not json\n' >>"$fourth/events.jsonl"
echo 'broken' >"$runs/copy-20260105T150000-1003-4/events.jsonl"
sed -n '1p' "$runs/copy-20260106T150000-1003-4/events.jsonl" >"$TMP/open"
mv "$TMP/open" "$runs/copy-20260106T150000-1003-4/events.jsonl"
mkdir "$runs/active"
touch "$runs/active/20260107T150000-1003-4.json"
sed 's|"acme/app"|"acme/app","acme/other"|' "$runs/copy-20260108T150000-1003-4/events.jsonl" >"$TMP/multi"
mv "$TMP/multi" "$runs/copy-20260108T150000-1003-4/events.jsonl"
"$S/run-index" | jq -e '.indexed == 4'
if grep -aFq UNSAFE_LINK "$db"; then exit 1; fi

echo "exact repository and workflow, shared areas before text hits before recency"
"$S/run-recall" --repo acme/app | jq -e 'map(.date) == ["2026-01-04","2026-01-03","2026-01-02"]
  and .[1].untrusted and .[0].untrusted == false'
"$S/run-recall" --repo acme/app --areas api,back --query pagination --limit 4 |
  jq -e 'map(.date) == ["2026-01-01","2026-01-02","2026-01-03","2026-01-04"]'
"$S/run-recall" --repo acme/app --workflow workflow:feature:build --query 'pagination "*:' --limit 1 |
  jq -e 'map(.date) == ["2026-01-03"]'
"$S/run-recall" --repo acme/app --workflow workflow:feature | jq -e '. == []'
for limit in 0 101; do
  code=0
  "$S/run-recall" --repo acme/app --limit "$limit" 2>"$TMP/err" || code=$?
  [ "$code" = 2 ]
done

echo "skip pruned journals before limiting, rebuild changed artifacts and retain provenance"
mv "$fourth" "$TMP/pruned"
mv "$facts/source.md" "$TMP/source"
printf '## Blocking\n- Updated blocker\n' >"$facts/spec.md"
echo '## Blocking' >"$facts/status.md"
"$S/run-recall" --repo acme/app --limit 1 | jq -e 'map(.date) == ["2026-01-03"]'
"$S/run-index" --rebuild | jq -e '.indexed == 4'
"$S/run-recall" --repo acme/app |
  jq -e 'length == 3 and .[0].untrusted and .[2].untrusted and .[2].what_blocked == ["Updated blocker"]'
python3 - "$db" <<'PY'
import sqlite3, sys
assert sqlite3.connect(sys.argv[1]).execute("SELECT count(*) FROM runs").fetchone() == (4,)
PY
mv "$db" "$TMP/saved"
"$S/run-recall" --repo acme/app | jq -e '. == []'
[ ! -e "$db" ]
ln -s "$TMP/other" "$db"
if "$S/run-index" --rebuild 2>"$TMP/err"; then exit 1; fi
[ "$(cat "$TMP/other")" = UNSAFE_LINK ]
unlink "$db"

echo "run-end indexes only the closing attempt, including distinct costs for a resumed plan"
mkdir "$TMP/bin" "$TMP/kit"
ln -s "$ROOT/tests/fake-gh" "$TMP/bin/gh"
cp "$ROOT/tests/fixtures/repos.json" "$HOME/.adorno/registry.json"
cp -R "$ROOT/src/skills/adorno-github" "$ROOT/src/skills/adorno-journal" "$ROOT/src/skills/adorno-recall" "$TMP/kit/"
G="$TMP/kit/adorno-github/scripts"
cat >"$G/run-usage" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
jq -n --argjson usd "$FIXTURE_COST" '{totals:{usd:$usd},summary:"fixture cost"}'
SH
begin=("$G/run-begin" --workflow workflow:feature:build --mode report --level L0 --repo acme/docs)
plan="$TMP/.agent-run/plan"
for outcome in stopped "done"; do
  rid="$("${begin[@]}" --dir "$plan" | jq -r .id)"
  printf '## Blocking\n- Attempt %s\n' "$outcome" >"$plan/status.md"
  if [ "$outcome" = stopped ]; then first="$rid"; cost=1; else cost=2; fi
  FIXTURE_COST=$cost "$G/run-end" "$rid" "$outcome" |
    jq -se --arg id "$rid" 'length == 1 and .[0].ended == $id and .[0].usage == "Cost: fixture cost"'
  [ ! -e "$runs/active/$rid.json" ]
done
"$S/run-recall" --repo acme/app | jq -e '. == []'
"$S/run-recall" --repo acme/docs | jq -e --arg first "$first" --arg last "$rid" '
  sort_by(.usd) | map([.run,.outcome,.usd,.what_blocked]) ==
  [[$first,"stopped",1,["Attempt stopped"]],[$last,"done",2,["Attempt done"]]]'
"$S/run-index" --rebuild >/dev/null
"$S/run-recall" --repo acme/docs | jq -e 'sort_by(.usd) | map([.outcome,.usd]) == [["stopped",1],["done",2]]'

echo "a live second owner and a redirected ancestor cannot supply another repository's documents"
export CLAUDE_CODE_SESSION_ID=synthetic
other="$("$G/run-begin" --workflow workflow:issue:fix --mode report --level L0 --repo acme/strict --dir "$plan" | jq -r .id)"
printf '## Blocking\n- ForeignPlan\n' >"$plan/status.md"
alias_plan="$TMP/parent/checkout/.agent-run/plan"
target="$("${begin[@]}" --dir "$alias_plan" | jq -r .id)"
mv "$TMP/parent" "$TMP/original"
mkdir -p "$TMP/foreign/checkout/.agent-run/plan"
ln -s "$TMP/foreign" "$TMP/parent"
printf '## Blocking\n- RedirectedPlan\n' >"$alias_plan/status.md"

echo "only targeted findings and loop rounds survive an overlap"
J="$TMP/kit/adorno-journal/scripts/journal.py"
python3 "$J" event finding '{"stage":"decided","severity":"major","title":"ScopedFinding"}' --run "$target"
"$G/run-mark" round 2 3 --run "$target" >/dev/null
python3 "$J" event message '{"kind":"prompt","from":"you","to":"session","text":"SharedExcerpt"}'
events="$runs/feature-build-$target/events.jsonl"
jq -se 'any(.[]; .type == "finding" and .shared == false) and any(.[]; .type == "loop" and .shared == false)
  and any(.[]; .excerpt == "SharedExcerpt" and .shared == true)' "$events"
jq -c 'select(.excerpt == "SharedExcerpt") | del(.shared) | .excerpt="LegacyExcerpt"' "$events" >"$TMP/legacy"
cat "$TMP/legacy" >>"$events"
FIXTURE_COST=3 "$G/run-end" "$target" "done" >/dev/null
jq -se --arg id "$target" 'any(.[]; .id == $id and .overlap)' "$runs/usage.jsonl"
for phase in incremental active closed rebuilt; do
  case "$phase" in
    active|rebuilt) "$S/run-index" --rebuild >/dev/null ;;
    closed) FIXTURE_COST=4 "$G/run-end" "$other" "done" >/dev/null ;;
  esac
  "$S/run-recall" --repo acme/docs | jq -e 'length == 3 and (tostring | test("ForeignPlan|RedirectedPlan") | not)'
  python3 - "$db" "$target" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
target = sys.argv[2]
assert db.execute("SELECT rounds FROM runs WHERE run=?", (target,)).fetchone() == (2,)
assert db.execute("SELECT run FROM findings WHERE title='ScopedFinding'").fetchall() == [(target,)]
hits = "SELECT run FROM runs JOIN search ON runs.rowid=search.rowid WHERE repo='acme/docs' AND search MATCH ?"
assert db.execute(hits, ("ScopedFinding",)).fetchall() == [(target,)]
for text in ("ForeignPlan", "RedirectedPlan", "SharedExcerpt", "LegacyExcerpt"):
    assert not db.execute("SELECT run FROM runs LEFT JOIN gates USING(run) WHERE repo='acme/docs' "
                          "AND (instr(summary, ?) OR instr(text, ?))", (text, text)).fetchall(), text
    assert not db.execute(hits, (text,)).fetchall(), text
PY
done

echo "a failing hook leaves the closure response intact and suppresses private diagnostics"
cat >"$TMP/kit/adorno-recall/scripts/run-index" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
echo PRIVATE_FAILURE >&2
echo PRIVATE_OUTPUT
exit 1
SH
rid="$("${begin[@]}" | jq -r .id)"
FIXTURE_COST=0 "$G/run-end" "$rid" "done" 2>"$TMP/err" |
  jq -se --arg id "$rid" 'length == 1 and .[0].ended == $id and .[0].usage == "Cost: fixture cost"'
[ ! -e "$runs/active/$rid.json" ]
grep -q run-index "$TMP/err"
if grep -q PRIVATE "$TMP/err"; then exit 1; fi
