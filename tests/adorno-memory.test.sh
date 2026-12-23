#!/usr/bin/env bash
# Synthetic vault, registry and Git worktree only.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/src/skills/adorno-memory/scripts"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home"
vault="$TMP/vault"
app="$vault/repos/app"
mkdir -p "$HOME/.adorno" "$vault" "$TMP/work"
cp -R "$ROOT/tests/fixtures/memory/repos" "$vault/"
jq -n --arg root "$vault" '{defaults:{owner:{memory:$root}},repos:{
  "example/shop":{memory_dir:"app"}, "example/empty":{}, "example/app":{}
}}' >"$HOME/.adorno/registry.json"
cd "$TMP/work"
git init -q
git -c user.email=t@t -c user.name=t commit -qm base --allow-empty
mkdir -p src/billing
touch src/billing/x.ts
git add src
git -c user.email=t@t -c user.name=t commit -qm billing

reject() {
  local expected="$1" code=0
  shift
  "$@" >"$TMP/out" 2>"$TMP/err" || code=$?
  [ "$code" = "$expected" ] && [ -s "$TMP/err" ] && [ ! -s "$TMP/out" ] || {
    echo "Expected exit $expected and a diagnostic from $*, got $code" >&2
    exit 1
  }
}

snapshot() {
  python3 -BS - "$vault" "$HOME" <<'PY'
import sys
from pathlib import Path
for root in sys.argv[1:]:
    for p in sorted(Path(root).rglob("*")):
        print(p, p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else "")
PY
}

snapshot >"$TMP/before"
"$S/repo-recall" example/app --diff HEAD^ >"$TMP/diff"
"$S/repo-recall" example/app --paths src/billing/x.ts --for review >"$TMP/paths"
cmp "$TMP/diff" "$TMP/paths"
jq -e --arg dir "$app" '
  .memory == $dir and .always == [$dir+"/principles.md", $dir+"/architecture.md"]
  and .applied[0].id == "app/rules#amount" and .applied[0].status == "applied"
  and .applied[0].text == "Keep invoice amounts in cents."
  and .confirmed == [{id:"app/rules#refund",file:($dir+"/rules/refund.md"),
    text:"Refund once.\n\nCheck that retrying a refund cannot issue it twice.",status:"confirmed",
    seen:2,last:"2026-06-05",links:["https://example.org/refunds"]}]
  and .observed == [] and [.decisions[].id] == ["app/decisions#currency"]
  and .revisit_due == .decisions and .bad_notes == 0 and (.truncated|not)' "$TMP/diff"
"$S/repo-recall" example/shop --tags auth,irrelevant --for plan |
  jq -e '(.observed[0].seen == 1) and .confirmed == [] and .applied == []
    and .decisions[0].text == "Use secure cookies for sessions."
    and ((keys_unsorted|index("decisions")) < (keys_unsorted|index("applied")))'
"$S/repo-recall" example/empty | jq -e '. == {memory:null}'
reject 3 "$S/repo-recall" unknown/repo
reject 2 "$S/repo-recall" ../app
reject 2 "$S/repo-recall" example/app --diff HEAD --paths foo
reject 2 "$S/repo-recall" example/app --limit -1
reject 2 "$S/repo-recall" example/app --diff=--output=oops
[ ! -e oops ]
echo "ok recall by diff, paths and tags, missing memory and invalid inputs"
snapshot >"$TMP/after"
cmp "$TMP/before" "$TMP/after"

git config diff.relative true
(cd src && "$S/repo-recall" example/app --diff HEAD^) | cmp "$TMP/paths" -
mkdir src/auth
git mv src/billing/x.ts src/auth/x.ts
git -c user.email=t@t -c user.name=t commit -qm move
"$S/repo-recall" example/app --paths src/billing/x.ts src/auth/x.ts >"$TMP/moved"
for renames in true false; do
  git config diff.renames "$renames"
  "$S/repo-recall" example/app --diff HEAD^ | cmp "$TMP/moved" -
done
echo "ok repo-relative paths and both sides of a move regardless of diff settings"

for n in {1..29}; do
  printf '%s\n' '---' "rule: Invoice $n." 'tags: [billing]' "seen: $((n+2))" '---' >"$app/rules/r$n.md"
done
for n in {1..6}; do
  printf '%s\n' '---' "rule: Check $n." 'tags: [billing]' '---' >"$app/rules/o$n.md"
  printf '%s\n' '---' 'date: 2026-01-03' 'status: accepted' 'tags: [billing]' '---' "Decision $n." >"$app/decisions/d$n.md"
done
echo 'No front matter' >"$app/rules/bad.md"
printf '%s\n' '---' 'rule: first' 'rule: duplicate' '---' >"$app/rules/duplicate.md"
printf '%s\n' '---' 'rule: type' 'seen: many' '---' >"$app/rules/type.md"
printf '%s\n' '---' 'rule: tags' 'tags: invalid' '---' >"$app/rules/list.md"
printf '%s\n' '---' 'rule: list syntax' 'tags: [billing, "broken]' '---' >"$app/rules/broken.md"
printf '%s\n' '---' 'rule: Only top level' 'paths: ["src/*.ts"]' '---' >"$app/rules/direct.md"
"$S/repo-recall" example/app --paths src/billing/x.ts |
  jq -e '(.confirmed|length)==10 and (.observed|length)==5 and (.decisions|length)==5
    and .truncated and .bad_notes == 5 and .confirmed[0].seen == 31
    and .observed[0].id=="app/rules#o1"
    and [.revisit_due[].id] == ["app/decisions#currency"]'
"$S/repo-recall" example/app --paths src/file.ts |
  jq -e '[.observed[].id] == ["app/rules#direct"] and .applied == [] and .confirmed == []'
cp "$app/rules/amount.md" "$app/rules/tax.md"
"$S/repo-recall" example/app --paths src/billing/sub/file --limit 1 |
  jq -e '(.confirmed|length)==1 and (.observed|length)==1 and (.decisions|length)==1
    and [.applied[].id]==["app/rules#amount","app/rules#tax"] and .truncated'
for value in 20260101 2026-W01-1; do
  sed "s/^last:.*/last: $value/" "$app/rules/refund.md" >"$app/rules/$value.md"
done
sed 's/^first:.*/first: 20260101/' "$app/rules/refund.md" >"$app/rules/first.md"
sed 's/^date:.*/date: 2026-W01-1/' "$app/decisions/currency.md" >"$app/decisions/week.md"
"$S/repo-recall" example/app --tags refunds --limit 1 |
  jq -e '.bad_notes == 9 and [.confirmed[].id] == ["app/rules#refund"]'
echo "ok limits, ranking, matching decisions and malformed notes"

snapshot >"$TMP/before-checks"
"$S/repo-check" example/app --diff HEAD^ >"$TMP/checks"
jq -e '[.[].text] == ["Check the amount on a test invoice.", "Repeat a refund request.",
  "Check the client\u0027s retry policy.", "Check the rounding mode."]
  and [.[].seen] == [1,1,3,1] and ([.[].id] | unique | length) == 4' "$TMP/checks"
"$S/repo-check" example/empty --diff HEAD^ | jq -e '. == []'
reject 2 "$S/repo-check" example/app
reject 2 "$S/repo-check" example/app --diff missing-ref
echo "ok complete checklist and review radar"
snapshot >"$TMP/after-checks"
cmp "$TMP/before-checks" "$TMP/after-checks"
sed 's/seen: 3/seen: 7/' "$app/review-radar.md" >"$TMP/radar"
mv "$TMP/radar" "$app/review-radar.md"
"$S/repo-check" example/app --diff HEAD^ |
  jq -e --slurpfile previous "$TMP/checks" '.[2].seen == 7 and .[2].id == $previous[0][2].id'

mv "$app/rules/refund.md" "$vault/private.md"
ln -s "$vault/private.md" "$app/rules/refund.md"
mv "$app/decisions" "$vault/private"
ln -s "$vault/private" "$app/decisions"
ln -sf "$vault/private.md" "$app/principles.md"
ln -sf "$vault/private.md" "$app/review-radar.md"
"$S/repo-recall" example/app --tags refunds,billing --limit 50 |
  jq -e '(.confirmed|length)==29 and .decisions==[] and (.always|length)==1'
"$S/repo-check" example/app --diff HEAD^ | jq -e 'length == 2'
ln -s "$app" "$vault/repos/empty"
"$S/repo-recall" example/empty | jq -e '. == {memory:null}'
echo "ok no symlinks followed"

/bin/bash "$ROOT/tests/adorno-memory-sync.sh"
/bin/bash "$ROOT/tests/adorno-memory-note.sh"
