#!/usr/bin/env bash
# Only local fixtures. The existing readers test matching and sync separately.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/src/skills/adorno-memory/scripts"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home"
mkdir -p "$HOME/.adorno" "$TMP/repos/app/rules"
jq -n --arg root "$TMP" '{defaults:{owner:{memory:$root}},repos:{"example/app":{}}}' >"$HOME/.adorno/registry.json"

for severity in blocker major minor question unsupported; do
  printf '%s\n' '---' 'rule: Check totals.' 'tags: [billing]' 'promoted: adorno' "severity: $severity" '---' \
    >"$TMP/repos/app/rules/$severity.md"
done
"$S/repo-recall" example/app --paths src/billing/x.ts --for review | jq -e '
  [.applied[].severity] == ["blocker","major","minor","question",null] and .bad_notes == 0'
echo "ok valid severity overrides survive recall and unsupported overrides leave the rule in place"

export PATH="$TMP/bin:$PATH"
mkdir -p "$TMP/bin" "$TMP/a" "$TMP/b"
ln -s "$ROOT/tests/fake-gh" "$TMP/bin/gh"
G="$ROOT/src/skills/adorno-github/scripts"
cp "$ROOT/tests/fixtures/repos.json" "$HOME/.adorno/registry.json"
for name in a b; do
  "$G/run-begin" --dir "$TMP/$name" --workflow workflow:feature:build --mode auto --level L1 --repo acme/docs >"$TMP/$name.json"
done
id="$(jq -r .id "$TMP/a.json")"
other="$(jq -r .id "$TMP/b.json")"
if "$G/run-mark" memory agent:feat:back '["docs/rules#amount"]' 2>"$TMP/err"; then exit 1; fi
"$G/run-mark" memory agent:feat:back '["docs/rules#amount","docs/rules#amount"]' --run "$id" >/dev/null
jq -se '[.[] | select(.kind=="memory") | .rules] == [["docs/rules#amount"]]' "$(jq -r .journal "$TMP/a.json")/events.jsonl"
jq -se 'all(.[]; .kind != "memory")' "$(jq -r .journal "$TMP/b.json")/events.jsonl"
"$G/run-end" "$id" "done" >/dev/null
"$G/run-end" "$other" "done" >/dev/null
echo "ok memory handoffs reach only the requested run"
