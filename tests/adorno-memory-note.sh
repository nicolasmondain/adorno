#!/usr/bin/env bash
# Called by adorno-memory.test.sh. No installed owner, network or live vault.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
skills="$root/src/skills"
note="$skills/adorno-memory/scripts/repo-note"
ghs="$skills/adorno-github/scripts"
learn="$skills/adorno-learn/scripts"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
export HOME="$tmp/home" ADORNO_JOURNAL=0 GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file
unset ADORNO_DRY_RUN CLAUDE_CODE_SESSION_ID CLAUDE_CONFIG_DIR
mkdir -p "$HOME/.adorno" "$tmp/bin"
ln -s "$root/tests/fake-gh" "$tmp/bin/gh"
export PATH="$tmp/bin:$PATH"
vault="$tmp/vault"
app="$vault/repos/app"
git init -q -b memory "$vault"
git -C "$vault" config user.email fixture@example.com
git -C "$vault" config user.name Fixture
cp -R "$root/tests/fixtures/memory/repos" "$vault/"
git -C "$vault" add repos
git -C "$vault" commit -qm base
git clone -q --bare "$vault" remote.git
git -C "$vault" remote add origin "$tmp/remote.git"
jq -n --arg root "$vault" '{defaults:{owner:{memory:$root,memory_branch:"memory"}},
  repos:{"example/app":{base:"main"},"example/other":{base:"main"}}}' >"$HOME/.adorno/registry.json"
git init -q target
cd target
begin() {
  "$ghs/run-begin" --workflow "workflow:$1" --mode "$2" --level L3 --repo "${3:-example/app}" | jq -er .id
}
reject() {
  local expected="$1" code=0
  shift
  "$@" >"$tmp/out" 2>"$tmp/err" || code=$?
  [ "$code" = "$expected" ] && [ -s "$tmp/err" ] && [ ! -s "$tmp/out" ] || {
    echo "Expected exit $expected from $*, got $code" >&2
    cat "$tmp/out" "$tmp/err" >&2
    exit 1
  }
}
rule=app/rules#refund
file="$app/rules/refund.md"
seen() { "$note" seen example/app "$rule" --evidence "https://example.org/$1"; }
echo "repo-note scopes writes to a trusted active run"
reject 5 seen proof
id="$(begin pr:review pending)"
journal="$(jq -er .journal "$HOME/.adorno/runs/active/$id.json")"
touch .git/adorno-untrusted
seen proof | jq -e '.changed == false'
rm .git/adorno-untrusted
git init -q "$journal"
touch "$journal/.git/adorno-untrusted"
seen proof | jq -e '.changed == false'
rm "$journal/.git/adorno-untrusted"
ADORNO_DRY_RUN=1 seen proof | jq -e '.changed == false'
report="$(begin repo:audit report)"
seen proof | jq -e '.changed == false'
"$ghs/run-end" "$report" "done" >/dev/null
other="$(begin pr:watch auto)"
reject 5 seen proof
"$ghs/run-end" "$other" "done" >/dev/null
[ ! -e "$journal/memory-seen.json" ]
echo staged >"$vault/own"
git -C "$vault" add own
echo unstaged >"$vault/own"
touch "$vault/new"
git -C "$vault" status --porcelain >"$tmp/status"
seen proof | jq -e '.changed and .seen == 3'
seen proof | jq -e '.changed == false'
[ "$(git -C "$vault" log -1 --format=%s)" = "adorno: seen $rule" ]
[ "$(git -C "$vault" diff-tree --no-commit-id --name-only -r HEAD)" = repos/app/rules/refund.md ]
[ "$(grep -c '^- .*https://example.org/proof' "$file")" = 1 ]
grep -q "^last: $(date -u +%F)$" "$file"
grep -q '^Check that retrying' "$file"
jq -e --arg id "$id" --arg tip "$(git -C "$vault" rev-parse HEAD)" '.run==$id and .commit==$tip' "$journal/memory-seen.json"
echo "repo-note preserves staged, unstaged, ignored and untracked work"
git -C "$vault" status --porcelain | cmp "$tmp/status" -
[ "$(git -C "$vault" show :own)" = staged ] && [ "$(cat "$vault/own")" = unstaged ]
cp "$file" "$tmp/save"
git -C "$vault" update-index --assume-unchanged repos/app/rules/refund.md
echo edit >>"$file"
reject 4 seen hidden
git -C "$vault" update-index --no-assume-unchanged repos/app/rules/refund.md
reject 4 seen dirty
grep -q '^edit' "$file"
cp "$tmp/save" "$file"
mv "$file" "$tmp/rule"
ln -s "$tmp/rule" "$file"
reject 4 seen symlink
rm "$file"
mv "$tmp/rule" "$file"
reject 2 "$note" seen example/app 'app/rules#../../escape' --evidence https://example.org/bad
git -C "$vault" switch -qc main
reject 3 seen wrong
git -C "$vault" switch -q memory
touch "$vault/.git/refs/heads/memory.lock"
reject 1 seen locked
rm "$vault/.git/refs/heads/memory.lock"
cmp "$tmp/save" "$file"
git -C "$vault" status --porcelain | cmp "$tmp/status" -
seen second | jq -e '.changed and .seen == 4'
[ "$(git -C "$vault" rev-list --count HEAD)" = 3 ]
echo "ok seen, idempotency, scope and owner work"
reject 5 "$note" drop "$rule"
GIT_TRACE="$tmp/trace" "$ghs/run-end" "$id" "done" >"$tmp/end"
jq -e '.memory.pushed and .usage' "$tmp/end"
[ "$(grep -c 'built-in: git push ' "$tmp/trace")" = 1 ]
[ "$(git -C "$tmp/remote.git" rev-parse memory)" = "$(git -C "$vault" rev-parse HEAD)" ]
echo "ok two seen commits, one run-end push"

echo "repo-note proposes locally and applies only approved changes to the matching repository"
id="$(begin repo:learn auto)"
state="$HOME/.adorno/learn/candidates.json"
tip="$(git -C "$vault" rev-parse HEAD)"
for kind in rule decision feedback radar; do
  "$note" propose "$kind" example/app --text "Check \"$kind\" here." --tags billing,money --from reviewer \
    --evidence https://example.org/1 | jq -e --arg k "$kind" \
    '.kind == "repo" and .target == "example/app" and .repo_kind==$k and .seen == 1'
done
"$note" propose rule example/app --text 'Check "rule" here.' --tags billing,money --evidence https://example.org/1 |
  jq -e '.seen == 1'
"$note" propose rule example/app --text 'Check "rule" here.' --tags billing,money --evidence https://example.org/2 |
  jq -e '.seen == 2'
"$learn/learn-list" --repo example/app --ready | jq -e 'map(.repo_kind)==["rule"]'
"$learn/learn-list" --all | jq -e '.==[]'
git -C "$vault" status --porcelain | cmp "$tmp/status" -
[ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
key="$(jq -er '.[]|select(.repo_kind=="rule")|.key' "$state")"
other="$(begin repo:learn auto example/other)"
reject 4 "$note" --run "$other" apply "$key"
"$ghs/run-end" "$other" "done" >/dev/null
touch "$vault/.git/refs/heads/memory.lock"
reject 1 "$note" apply "$key"
rm "$vault/.git/refs/heads/memory.lock"
jq -e --arg key "$key" '.[$key].status=="pending"' "$state"
git -C "$vault" status --porcelain | cmp "$tmp/status" -
"$note" apply "$key" | jq -e '.changed'
[ "$(git -C "$vault" rev-list --count "$tip..HEAD")" = 1 ]
jq -e --arg key "$key" '.[$key].status=="accepted"' "$state"
reject 4 "$note" apply "$key"
"$skills/adorno-memory/scripts/repo-recall" example/app --tags money |
  jq -e '.confirmed[0].text=="Check \"rule\" here." and .confirmed[0].seen==2 and (.confirmed[0].links|length)==2'
for kind in decision feedback radar; do
  item="$(jq -er --arg kind "$kind" '.[]|select(.repo_kind==$kind)|.key' "$state")"
  "$note" apply "$item" --text "Approved $kind." | jq -e '.changed'
done
"$skills/adorno-memory/scripts/repo-recall" example/app --tags money | jq -e '.decisions[0].text=="Approved decision."'
grep -q 'reviewer' "$app"/feedback/*.md
grep -q 'Approved radar.' "$app/review-radar.md"
echo "repo-note derives rule status from sightings and owner promotion"
reject 4 "$note" promote "app/rules#$key" --paths 'src/**'
"$note" promote "app/rules#$key" --paths 'src/**' --severity blocker --force | jq -e '.changed'
grep -q '^severity: blocker$' "$app/rules/$key.md"
"$note" demote "app/rules#$key" | jq -e '.changed'
"$note" seen example/app "app/rules#$key" --evidence https://example.org/3 | jq -e '.seen==3'
"$note" list example/app | jq -e --arg id "app/rules#$key" 'any(.promotions[]; .id==$id and .severity=="major")'
"$note" promote "app/rules#$key" --paths 'src/**' | jq -e '.changed'
grep -q "^promoted: adorno ($(date -u +%F))$" "$app/rules/$key.md"
grep -q '^severity: major$' "$app/rules/$key.md"
"$skills/adorno-memory/scripts/repo-recall" example/app --paths src/file | jq -e --arg id "app/rules#$key" '.applied[0].id==$id'
"$note" drop "app/rules#$key" | jq -e '.changed'
[ ! -e "$app/rules/$key.md" ]
git -C "$vault" status --porcelain | cmp "$tmp/status" -

echo "repo-note purges only known singletons past the cutoff"
ago() { jq -nr --argjson days "$1" 'now - $days * 86400 | strftime("%Y-%m-%d")'; }
for days in 89 90 91; do
  printf '%s\n' '---' 'rule: Protect the boundary.' 'seen: 1' "last: $(ago "$days")" '---' >"$app/rules/d$days.md"
done
sed 's/^seen: 1/seen: 2/' "$app/rules/d91.md" >"$app/rules/double.md"
sed 's/^rule: .*/rule: Held./' "$app/rules/d91.md" | awk 'NR==3 { print "promoted: adorno" } { print }' >"$app/rules/held.md"
sed '/^last:/d' "$app/rules/d91.md" >"$app/rules/unknown.md"
echo invalid >"$app/rules/bad.md"
archive="$app/review-radar-archive.md"
printf '%s\n' '# Archive' "- Old (seen: 1) (last: $(ago 91))" "- Keep (seen: 1) (last: $(ago 90))" \
  '- No date (seen: 1)' '- Unknown (seen: 1) (last: 2020-13-40)' '- Held (seen: 2) (last: 2020-01-01)' >"$archive"
git -C "$vault" add repos
git -C "$vault" commit -qm ages --only -- repos
tip="$(git -C "$vault" rev-parse HEAD)"
reject 2 "$note" purge example/app --days -5
"$note" purge example/app --since "$(ago 30)" | jq -e '.purged == []'
[ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
"$note" purge example/app --days 90 | jq -e '.purged == ["app/rules#d91","app/review-radar-archive#2"]'
[ "$(git -C "$vault" rev-list --count "$tip..HEAD")" = 1 ]
[ ! -e "$app/rules/d91.md" ]
for name in d89 d90 double held unknown bad; do [ -f "$app/rules/$name.md" ]; done
[ "$(wc -l <"$archive" | tr -d ' ')" = 5 ]
if grep -q '^. Old' "$archive"; then exit 1; fi
git -C "$vault" status --porcelain | cmp "$tmp/status" -
"$ghs/run-end" "$id" "done" | jq -e 'has("memory") | not'

echo "unattended learning inspects only the two read-only lists"
git -C "$vault" restore --staged -- own
mv "$vault/own" "$tmp/own"
mv "$vault/new" "$tmp/new"
cp "$state" "$tmp/candidates"
tip="$(git -C "$vault" rev-parse HEAD)"
remote="$(git -C "$tmp/remote.git" rev-parse memory)"
"$learn/learn-list" --repo example/app --ready | jq -e '.==[]'
"$note" list example/app | jq -e '.purge==[] and (.promotions|length)>0'
cmp "$state" "$tmp/candidates"
[ -z "$(git -C "$vault" status --porcelain)" ]
[ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
[ "$(git -C "$tmp/remote.git" rev-parse memory)" = "$remote" ]
[ "$(git -C "$vault" rev-list --count "$remote..HEAD")" -gt 0 ]
echo "ok repo-note status, candidate decisions, purge and unattended command sequence"
