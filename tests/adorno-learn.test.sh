#!/usr/bin/env bash
# Tests for src/skills/adorno-learn/scripts. Usage: tests/adorno-learn.test.sh
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/src/skills/adorno-learn/scripts"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home"; mkdir -p "$HOME"
pass=0 fail=0
ok() { pass=$((pass + 1)); printf '  ok   %s\n' "$1"; }
ko() { fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; [ -z "${2:-}" ] || printf '       %s\n' "$2"; }
expect_exit() {
  local code="$1" name="$2"; shift 3
  out="$("$@" 2>"$TMP/err" </dev/null)"; got=$?
  if [ "$got" = "$code" ]; then ok "$name"; else ko "$name" "exit $got, want $code: $(cat "$TMP/err")"; fi
}
expect_jq() { if jq -e "$2" >/dev/null 2>&1 <<<"$out"; then ok "$1"; else ko "$1" "$2 on: $out"; fi; }
note() { "$S/learn-note" --kind code --target engineering-types.md --observation "o" --proposal "p" "$@"; }

echo "learn"
expect_exit 2 "evidence required" -- note --key batch-reads
expect_exit 2 "bad kind" -- "$S/learn-note" --key ab-c --kind food --target x --observation o --proposal p --evidence e
expect_exit 0 "first sighting" -- note --key batch-reads --evidence pr/1
expect_jq "pending, seen once" '.seen == 1 and .status == "pending" and .strength == "inferred"'
expect_exit 0 "not ready after one inferred sighting" -- "$S/learn-list" --ready
expect_jq "ready empty" '. == []'
expect_exit 0 "second sighting" -- note --key batch-reads --evidence pr/2 --evidence pr/1
expect_jq "merged, evidence unique" '.seen == 2 and .evidence == ["pr/1", "pr/2"]'
expect_exit 0 "explicit statement" -- "$S/learn-note" --key no-any --kind code --target engineering-types.md \
  --observation "said: never any" --proposal "No any, ever." --evidence slack/1 --strength explicit
expect_exit 0 "ready list" -- "$S/learn-list" --ready
expect_jq "explicit first, then seen twice" '[.[].key] == ["no-any", "batch-reads"]'
expect_exit 0 "reject" -- "$S/learn-decide" no-any rejected "too strict"
expect_exit 0 "noted again after rejection" -- "$S/learn-note" --key no-any --kind code --target t --observation o \
  --proposal p --evidence slack/2 --strength explicit
expect_jq "stays rejected" '.status == "rejected"'
expect_exit 0 "pending list" -- "$S/learn-list"
expect_jq "rejected not proposed" '[.[].key] == ["batch-reads"]'
expect_exit 0 "all" -- "$S/learn-list" --all
expect_jq "all keys" '(map(.key) | sort) == ["batch-reads", "no-any"]'
expect_exit 3 "unknown key" -- "$S/learn-decide" nope accepted

echo "purge"
F="$HOME/.adorno/learn/candidates.json"
old=2020-01-01T00:00:00Z
near="$(jq -nr 'now - 80 * 86400 | floor | todate')" past="$(jq -nr 'now - 100 * 86400 | floor | todate')"
entry() {  # KEY STATUS STRENGTH SEEN LAST [DECIDED]
  jq -n --arg k "$1" --arg st "$2" --arg sg "$3" --argjson n "$4" --arg l "$5" --arg d "${6:-}" \
    '{key: $k, kind: "code", target: "t", observation: "o", proposal: "p", strength: $sg, evidence: ["e"],
      seen: $n, first: $l, last: $l, status: $st} + (if $d == "" then {} else {decided: $d} end)'
}
{ entry weak-old pending inferred 1 "$old"; entry weak-near pending inferred 1 "$near"
  entry weak-past pending inferred 1 "$past"
  entry seen-twice pending inferred 2 "$old"; entry said-once pending explicit 1 "$old"
  entry was-rejected rejected inferred 1 "$old" "$old"; entry was-accepted accepted inferred 1 "$old" "$old"
  entry later-old later explicit 1 "$old" "$old"; entry later-near later explicit 1 "$old" "$near"
  entry later-past later explicit 1 "$old" "$past"
} | jq -s 'map({(.key): .}) | add' >"$F"
expect_exit 0 "purge" -- "$S/learn-purge"
expect_jq "weak signals past 90 days purged, in full, 80 days kept" \
  '([.purged[].key] | sort) == ["weak-old", "weak-past"] and all(.purged[]; .observation == "o")'
expect_jq "later decided past 90 days listed, 80 days not" \
  '([.stale_later[].key] | sort) == ["later-old", "later-past"]'
expect_jq "cutoff is an ISO date" '.cutoff | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T")'
out="$(cat "$F")"
expect_jq "every other entry kept" '(keys | sort) == ["later-near", "later-old", "later-past", "said-once",
  "seen-twice", "was-accepted", "was-rejected", "weak-near"]'
expect_jq "accepted kept as accepted, later untouched" \
  '.["was-accepted"].status == "accepted" and .["later-past"].status == "later"'
expect_exit 0 "noted again after purge" -- note --key was-rejected --evidence pr/9
expect_jq "rejected survives the purge" '.status == "rejected"'
expect_exit 0 "nothing left to purge" -- "$S/learn-purge"
expect_jq "second run purges nothing" '.purged == []'
cp "$F" "$TMP/before"
expect_exit 2 "purge takes no option" -- "$S/learn-purge" --anything
if cmp -s "$F" "$TMP/before"; then ok "state untouched on usage error"; else ko "state untouched on usage error"; fi
rm -rf "$HOME/.adorno"
expect_exit 0 "purge without state" -- "$S/learn-purge"
expect_jq "empty report with cutoff" '.purged == [] and .stale_later == [] and (.cutoff | type) == "string"'
if [ ! -e "$HOME/.adorno" ]; then ok "nothing created"; else ko "nothing created"; fi
echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
