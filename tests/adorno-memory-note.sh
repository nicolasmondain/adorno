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
jq -n --arg root "$vault" '{defaults:{max_level:"L3",owner:{memory:$root,memory_branch:"memory"}},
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
echo "repo-note previews selected decisions without creating a run or writing the vault"
manifest="$tmp/manifest.json"
migrate() { "$note" migrate example/app --manifest "$manifest"; }
echo '{"decisions":{"currency":["payments"]}}' >"$manifest"
cp "$vault/.git/index" "$tmp/before"
migrate | jq -e '.changed==false and [.changes[].path]==["decisions/currency.md"]'
[ ! -e "$HOME/.adorno/runs/repo-note.lock" ]
cmp "$vault/.git/index" "$tmp/before"
[ -z "$(git -C "$vault" status --porcelain)" ]

seen() { "$note" seen example/app "$rule" --evidence "https://example.org/$1"; }
echo "repo-note scopes writes to a trusted active run"
reject 5 seen proof
id="$(begin pr:review pending)"
journal="$(jq -er .journal "$HOME/.adorno/runs/active/$id.json")"
registry="$HOME/.adorno/registry.json"
cp "$registry" "$tmp/registry"
cp "$file" "$tmp/untouched"
tip="$(git -C "$vault" rev-parse HEAD)"
for level in L0 L1; do
  jq --arg level "$level" '.repos["example/app"].max_level=$level' "$tmp/registry" >"$registry"
  reject 5 seen restricted
  cmp "$file" "$tmp/untouched"
  [ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
  [ ! -e "$journal/memory-seen.json" ]
done
cp "$tmp/registry" "$registry"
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
[ ! -e "$journal/memory-seen.json" ]
echo staged >"$vault/own"
git -C "$vault" add own
echo unstaged >"$vault/own"
touch "$vault/new"
git -C "$vault" status --porcelain >"$tmp/status"
"$note" --run "$other" seen EXAMPLE/App "$rule" --evidence https://example.org/proof | jq -e '.changed and .seen == 3'
[ ! -e "$journal/memory-seen.json" ]
: >"$tmp/trace"
GIT_TRACE="$tmp/trace" "$ghs/run-end" "$id" "done" | jq -e 'has("memory") | not'
if grep -q 'built-in: git push ' "$tmp/trace"; then exit 1; fi
id="$other"
journal="$(jq -er .journal "$HOME/.adorno/runs/active/$id.json")"
jq -e '.repo=="example/app"' "$journal/memory-seen.json"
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
"$note" propose rule Example/APP --text 'Check "rule" here.' --tags billing,money --evidence https://example.org/1 |
  jq -e '.seen == 1'
"$note" propose rule example/app --text 'Check "rule" here.' --tags billing,money --evidence https://example.org/2 |
  jq -e '.seen == 2'
"$learn/learn-list" --repo EXAMPLE/app --ready | jq -e 'map(.repo_kind)==["rule"]'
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
grep -q 'reviewer' "$app"/feedbacks/*.md
[ ! -e "$app/feedback" ]
grep -q 'Approved radar.' "$app/review-radar.md"
echo "an approved decision can replace an existing one, and nothing else can"
next="$("$note" propose decision example/app --text 'Invoice in euros.' --tags euro --evidence https://example.org/euro | jq -er .key)"
reject 2 "$note" apply "$next" --supersedes missing
reject 2 "$note" apply "$next" --supersedes ../rules/refund
"$note" apply "$next" --supersedes app/decisions#currency | jq -e '.changed'
grep -qx 'supersedes: "currency"' "$app/decisions/$next.md"
"$skills/adorno-memory/scripts/repo-recall" example/app --tags billing |
  jq -e --arg id "app/decisions#$next" '[.decisions[].id] | index($id) != null and index("app/decisions#currency") == null'
git -C "$vault" rm -q -- "repos/app/decisions/$next.md"
git -C "$vault" commit -qm "drop the replacement" --only -- "repos/app/decisions/$next.md"
other="$("$note" propose rule example/app --text 'No replacement.' --tags euro --evidence https://example.org/euro | jq -er .key)"
reject 2 "$note" apply "$other" --supersedes currency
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

echo "recover a committed apply after the separate candidate decision failed"
broken="$tmp/broken"
mkdir -p "$broken/adorno-learn/scripts"
cp -R "$skills/adorno-memory" "$broken/"
ln -s "$skills/adorno-github" "$broken/adorno-github"
ln -s "$skills/adorno-journal" "$broken/adorno-journal"
ln -s "$learn/learn-list" "$broken/adorno-learn/scripts/learn-list"
printf '%s\n' '#!/bin/sh' 'exit 1' >"$broken/adorno-learn/scripts/learn-decide"
chmod +x "$broken/adorno-learn/scripts/learn-decide"
radar="$app/review-radar.md"
for fixture in radar absent empty heading blank-lines crlf rule; do
  echo "  retry $fixture"
  kind=radar
  case "$fixture" in
    rule) kind=rule ;;
    radar) ;;
    absent) mv "$radar" "$tmp/original-radar" ;;
    empty) : >"$radar" ;;
    heading) printf '# Radar\n\n## Occurrences\n' >"$radar" ;;
    blank-lines) printf '# Radar\n\n## Occurrences\n### prior\n\n' >"$radar" ;;
    crlf) printf '# Radar\r\n- Check the rounding mode.\r\n\r\n## Occurrences\r\n### prior\r\n\r\n' >"$radar" ;;
  esac
  if [ "$fixture" != rule ] && [ "$fixture" != radar ]; then
    git -C "$vault" add -A -- repos/app/review-radar.md
    git -C "$vault" commit -qm "$fixture" --only -- repos/app/review-radar.md
  fi
  key="$("$note" propose "$kind" Example/App --text "Recover $fixture." --tags recovery \
    --evidence https://example.org/recovery | jq -er .key)"
  tip="$(git -C "$vault" rev-parse HEAD)"
  rc=0
  "$broken/adorno-memory/scripts/repo-note" apply "$key" >"$tmp/failure" 2>"$tmp/error" || rc=$?
  [ "$rc" = 1 ] && [ -s "$tmp/error" ] || exit 1
  applied="$(git -C "$vault" rev-parse HEAD)"
  jq -e --arg sha "$applied" '.changed and .commit==$sha and .decision=="pending"' "$tmp/failure"
  jq -e --arg key "$key" '.[$key].status=="pending"' "$state"
  reject 4 "$note" apply "$key" --text "Different approval"
  target="$radar"
  if [ "$kind" = rule ]; then target="$app/rules/$key.md"; fi
  cp "$target" "$tmp/applied"
  if [ "$kind" = rule ]; then
    echo staged >"$target"
    git -C "$vault" add -- "repos/app/rules/$key.md"
    cp "$tmp/applied" "$target"
    reject 4 "$note" apply "$key"
    [ "$(git -C "$vault" show ":repos/app/rules/$key.md")" = staged ]
    jq -e --arg key "$key" '.[$key].status=="pending"' "$state"
    git -C "$vault" restore --staged -- "repos/app/rules/$key.md"
    echo other >"$vault/other"
    git -C "$vault" add other
    git -C "$vault" commit -qm other --only -- other
  fi
  current="$(git -C "$vault" rev-parse HEAD)"
  "$note" apply "$key" | jq -e --arg sha "$applied" '.changed==false and .commit==$sha and .decision=="accepted"'
  [ "$(git -C "$vault" rev-parse HEAD)" = "$current" ]
  [ "$(git -C "$vault" rev-list --count "$tip..HEAD" -- repos)" = 1 ]
  cmp "$tmp/applied" "$target"
  jq -e --arg key "$key" '.[$key].status=="accepted"' "$state"
done
echo "a reverted apply cannot be accepted from a local copy"
key="$("$note" propose rule example/app --text 'Reverted rule.' --tags recovery --evidence https://example.org/revert | jq -er .key)"
rc=0
"$broken/adorno-memory/scripts/repo-note" apply "$key" >"$tmp/failure" 2>"$tmp/error" || rc=$?
[ "$rc" = 1 ]
target="$app/rules/$key.md"
mv "$target" "$tmp/reverted"
git -C "$vault" commit -qm revert --only -- "repos/app/rules/$key.md"
tip="$(git -C "$vault" rev-parse HEAD)"
cp "$tmp/reverted" "$target"
reject 4 "$note" apply "$key"
cmp "$tmp/reverted" "$target"
mv "$target" "$tmp/local"
reject 4 "$note" apply "$key"
jq -e --arg key "$key" '.[$key].status=="pending"' "$state"
[ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
echo "existing content alone does not establish a prior apply"
key="$("$note" propose rule example/app --text 'Foreign rule.' --tags recovery --evidence https://example.org/foreign | jq -er .key)"
echo 'Other work' >"$app/rules/$key.md"
git -C "$vault" add repos
git -C "$vault" commit -qm unrelated --only -- repos
tip="$(git -C "$vault" rev-parse HEAD)"
reject 4 "$note" apply "$key"
key="$("$note" propose radar example/app --text 'Check the rounding mode.' --tags recovery --evidence https://example.org/foreign | jq -er .key)"
reject 4 "$note" apply "$key"
"$learn/learn-note" --kind repo --repo-kind radar --target EXAMPLE/APP --key bad-proof \
  --observation "observation" --proposal "One approved check" --evidence $'https://example.org/1\n- second check' >/dev/null
reject 4 "$note" apply bad-proof
jq -e '.["bad-proof"].status=="pending"' "$state"
[ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]

echo "repo-note purges only known singletons past the cutoff"
ago() { jq -nr --argjson days "$1" 'now - $days * 86400 | strftime("%Y-%m-%d")'; }
for days in 89 90 91; do
  printf '%s\n' '---' 'rule: Protect the boundary.' 'seen: 1' "last: $(ago "$days")" '---' >"$app/rules/d$days.md"
done
sed 's/^seen: 1/seen: 2/' "$app/rules/d91.md" >"$app/rules/double.md"
sed 's/^rule: .*/rule: Held./' "$app/rules/d91.md" | awk 'NR==3 { print "promoted: adorno" } { print }' >"$app/rules/held.md"
sed '/^last:/d' "$app/rules/d91.md" >"$app/rules/unknown.md"
sed 's/^last:/date:/' "$app/rules/d91.md" >"$app/rules/date-only.md"
for name in checked:90 lapsed:91; do
  awk -v day="$(ago "${name#*:}")" 'NR==5 { print "verified: " day } { print }' "$app/rules/d91.md" >"$app/rules/${name%:*}.md"
done
awk -v day="$(ago 200)" 'NR==5 { print "verified: " day } { print }' "$app/rules/d89.md" >"$app/rules/resighted.md"
sed "s/^rule: .*/first: $(ago 12)/" "$app/rules/d91.md" | awk 'NR==2 {print "rule: Reversed."} {print}' >"$app/rules/reversed.md"
echo invalid >"$app/rules/bad.md"
archive="$app/review-radar-archive.md"
printf '%s\n' '# Archive' "- Old (seen: 1) (last: $(ago 91))" "- Keep (seen: 1) (last: $(ago 90))" \
  '- No date (seen: 1)' '- Unknown (seen: 1) (last: 2020-13-40)' '- Held (seen: 2) (last: 2020-01-01)' \
  '- Ambiguous (seen: 2) (seen: 1) (last: 2020-01-01)' '- Two (last: 2099-01-01) (seen: 1) (last: 2020-01-01)' >"$archive"
sed '2d' "$archive" >"$tmp/retained"
git -C "$vault" add repos
git -C "$vault" commit -qm ages --only -- repos
tip="$(git -C "$vault" rev-parse HEAD)"
reject 2 "$note" purge example/app --days -5
"$note" purge example/app --since "$(ago 30)" | jq -e '.purged == []'
[ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
"$note" list example/app | jq -e '.purge == ["app/rules#d91","app/rules#lapsed","app/review-radar-archive#2"]'
"$note" purge example/app --days 90 | jq -e '.purged == ["app/rules#d91","app/rules#lapsed","app/review-radar-archive#2"]'
[ "$(git -C "$vault" rev-list --count "$tip..HEAD")" = 1 ]
[ ! -e "$app/rules/d91.md" ]
[ ! -e "$app/rules/lapsed.md" ]
for name in d89 d90 double held unknown bad date-only reversed checked resighted; do
  git -C "$vault" show "$tip:repos/app/rules/$name.md" | cmp "$app/rules/$name.md" -
done

echo "repo-note lists the applied rules that lapsed, and the owner renews them without the first-promotion bar"
for age in 10 120; do
  printf '%s\n' '---' 'rule: Lock the row.' 'seen: 1' "last: $(ago 400)" 'paths: ["src/pay/**"]' 'severity: blocker' \
    "promoted: adorno ($(ago "$age"))" "verified: $(ago 0)" '---' >"$app/rules/applied-$age.md"
done
git -C "$vault" add repos
git -C "$vault" commit -qm applied --only -- repos
"$note" list example/app | jq -e '
  (.stale_applied | map(select(.id | contains("#applied-")))) as $lapsed
  | ($lapsed | map(.id)) == ["app/rules#applied-120"]
  and ($lapsed[0] | .paths == ["src/pay/**"] and .severity == "blocker" and .text == "Lock the row." and .last != null and .verified != null)
  and ([.promotions[].id, .purge[]] | any(contains("#applied-")) | not)'
"$note" list example/app | jq -e 'any(.stale_applied[]; .id == "app/rules#held" and .severity == "major" and .paths == [])'
"$note" promote app/rules#applied-120 --paths 'src/pay/**' --severity blocker | jq -e '.changed and .seen == 1'
grep -q "^promoted: adorno ($(date -u +%F))$" "$app/rules/applied-120.md"
"$note" list example/app | jq -e 'any(.stale_applied[]; .id == "app/rules#applied-120") | not'
"$skills/adorno-memory/scripts/repo-recall" example/app --paths src/pay/a.ts |
  jq -e 'any(.applied[]; .id == "app/rules#applied-120" and .stale == false)'
reject 4 "$note" promote app/rules#d89 --paths 'src/pay/**'
"$note" demote app/rules#applied-120 | jq -e '.changed'
reject 4 "$note" promote app/rules#applied-120 --paths 'src/pay/**'
for age in 10 120; do "$note" drop "app/rules#applied-$age" | jq -e '.changed'; done
cmp "$archive" "$tmp/retained"
git -C "$vault" status --porcelain | cmp "$tmp/status" -
GIT_TRACE="$tmp/batch" "$skills/adorno-memory/scripts/memory-sync" push | jq -e '.pushed'
GIT_TRACE="$tmp/batch" "$ghs/run-end" "$id" "done" | jq -e 'has("memory") | not'
[ "$(grep -c 'built-in: git push ' "$tmp/batch")" = 1 ]
[ "$(git -C "$tmp/remote.git" rev-parse memory)" = "$(git -C "$vault" rev-parse HEAD)" ]

echo "radar counters at the start of a line are reported, then moved to its end by an approved migration"
id="$(begin repo:learn auto)"
cp "$app/review-radar.md" "$tmp/radar-before"
cp "$archive" "$tmp/archive-before"
printf '%s\n' '# Radar' '' 'Intro.' '' '- (seen: 26, last: 2026-10-27) Check the docs. — refs: PR #1' \
  '- (seen: 2, last: 2026-10-01) Check the locks.' '- Check the rounding mode.' >"$app/review-radar.md"
printf '# Archive\r\n- (seen: 1, last: 2020-01-01) Check an old thing. — refs: PR #9\r\n' >"$archive"
git -C "$vault" commit -qm radar --only -- repos/app/review-radar.md repos/app/review-radar-archive.md
"$note" list example/app 2>"$tmp/err" | jq -e '
  .unrecognized == ["review-radar.md:5","review-radar.md:6","review-radar-archive.md:2"] and .purge == []'
grep -q '3 radar line' "$tmp/err"
echo '{"radar":1}' >"$manifest"
reject 2 migrate
echo '{"radar":true}' >"$manifest"
migrate >"$tmp/preview"
jq -e '[.changes[].path] == ["review-radar-archive.md","review-radar.md"]' "$tmp/preview"
"$note" --run "$id" migrate example/app --manifest "$manifest" --apply "$(jq -er .fingerprint "$tmp/preview")" | jq -e '.changed'
printf '%s\n' '# Radar' '' 'Intro.' '' '- Check the docs. — refs: PR #1 (seen: 26) (last: 2026-10-27)' \
  '- Check the locks. (seen: 2) (last: 2026-10-01)' '- Check the rounding mode.' | cmp "$app/review-radar.md" -
printf '# Archive\r\n- Check an old thing. — refs: PR #9 (seen: 1) (last: 2020-01-01)\r\n' | cmp "$archive" -
migrate | jq -e '.changes == []'
"$note" list example/app 2>"$tmp/err" | jq -e '.unrecognized == [] and .purge == ["app/review-radar-archive#2"]'
[ ! -s "$tmp/err" ]
"$skills/adorno-memory/scripts/repo-check" example/app --diff HEAD 2>/dev/null >"$tmp/out" || true
python3 -BS - "$skills" "$app" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1] + "/adorno-memory/scripts")
from argparse import Namespace
from repo_note import TODAY, checks, radar_match
root = Path(sys.argv[2])
assert [(c["text"], c["seen"]) for c in checks(root, "app") if "/review-radar#" in c["id"]] == [
    ("Check the docs.", 26), ("Check the locks.", 2), ("Check the rounding mode.", 1)]
args = Namespace(repo="example/app", text="Check the docs.", evidence="https://example.org/again")
changes, item = radar_match(args, root)
line = next(l for l in changes[root / "review-radar.md"].splitlines() if "the docs" in l)
assert item["seen"] == 27 and line == f"- Check the docs. — refs: PR #1 (seen: 27) (last: {TODAY})", line
PY
cp "$tmp/radar-before" "$app/review-radar.md"
cp "$tmp/archive-before" "$archive"
git -C "$vault" commit -qm "restore the radar" --only -- repos/app/review-radar.md repos/app/review-radar-archive.md
"$ghs/run-end" "$id" "done" >/dev/null

echo "repo-note previews only the selected evidence, tags and legacy indexes"
currency="$app/decisions/currency.md"
index="$app/rules/rules-index.md"
history="$app/feedbacks/history/note.md"
cp "$file" "$index"
git -C "$vault" add repos/app/rules/rules-index.md
git -C "$vault" commit -qm "real rule at legacy path" --only -- repos/app/rules/rules-index.md
echo '{"remove_indexes":true}' >"$manifest"
reject 4 migrate
cmp "$file" "$index"
mkdir -p "$app/feedbacks/history" "$vault/repos/other"
for folder in rules decisions; do
  echo "legacy $folder" >"$app/$folder/$folder-index.md"
done
: >"$app/feedbacks/feedbacks-index.md"
printf 'See [[rules-index]] and [[decisions/decisions-index.md|list]].\r\n' >>"$currency"
cat >>"$file" <<'MD'
### Earlier
~~~markdown
PR #54
## Related
~~~
- PR #49 (https://github.com/example/other/pull/49), PR#42
- PR #57 — https://github.com/example/other/pull/57
- PR #58 – https://github.com/example/app/issues/58, Pull Request #43
- PR #59 ([link](https://github.com/example/other/pull/59)) and https://github.com/example/app/pull/44
- https://github.com/example/app/pull/43
- 45, #46, issue #47, https://github.com/example/app/issues/48
- [PR #55](https://github.com/example/other/pull/55), https://github.com/example/app/pull/50oops, APR #51
## Related
PR #52 and [[app/rules/rules-index#Details]]
MD
cat >>"$app/rules/login.md" <<'MD'
```markdown
## Occurrences
PR #56
```
PR #53
MD
keep='[[repos/other/rules/rules-index]] [[rules-index-old]] [[other/decisions-index]] [[feedback-index]]'
printf '%s\n%s' '[[repos/app/feedbacks/feedbacks-index.md#Here|list]]' "$keep" >"$history"
echo '[[rules-index]]' >"$vault/repos/other/note.md"
echo keep >"$app/feedbacks/feedback-index.md"
git -C "$vault" add repos
git -C "$vault" commit -qm legacy --only -- repos
tip="$(git -C "$vault" rev-parse HEAD)"
remote="$(git -C "$tmp/remote.git" rev-parse memory)"
cp "$state" "$tmp/candidates"
echo '{"rules":["refund","login"]}' >"$manifest"
migrate | jq -e '[.changes[].path]==["rules/refund.md"] and (.changes[0].diff | contains("`rules/`") | not)'
echo '{"remove_indexes":true}' >"$manifest"
migrate | jq -e '[.changes[]|select(.action=="delete")]|length==3'
echo '{"decisions":{"currency":["billing"," payments ","payments","tax","[[rules-index]]"]},"rules":["refund","login"],"remove_indexes":true}' >"$manifest"
migrate >"$tmp/preview"
migrate | cmp "$tmp/preview" -
jq -e '.id=="example/app" and .changed==false and (has("commit")|not) and (.fingerprint|test("^[0-9a-f]{64}$"))
  and [.changes[].path]==["decisions/currency.md","decisions/decisions-index.md","feedbacks/feedbacks-index.md",
    "feedbacks/history/note.md","rules/refund.md","rules/rules-index.md"]
  and [.changes[].action]==["edit","delete","delete","edit","edit","delete"]
  and (.changes[2].diff|contains("--- a/feedbacks/feedbacks-index.md\n+++ /dev/null"))
  and all(.changes[]|select(.path!="feedbacks/feedbacks-index.md"); .diff|contains("@@"))
  and (.changes[0].diff|contains("payments"))
  and (.changes[4].diff|contains("/pull/44")) and (.changes[5].diff|contains("-legacy rules"))' "$tmp/preview"
fingerprint="$(jq -er .fingerprint "$tmp/preview")"
git -C "$vault" status --porcelain | cmp "$tmp/status" -
reject 5 "$note" migrate example/app --manifest "$manifest" --apply "$fingerprint"
reject 3 "$note" migrate unknown/app --manifest "$manifest"

echo "migration requires a trusted learning run, the configured branch and an approved batch"
apply_migration() { "$note" --run "$id" migrate example/app --manifest "$manifest" --apply "$fingerprint"; }
id="$(begin pr:review pending)"
reject 4 apply_migration
"$ghs/run-end" "$id" "done" >/dev/null
id="$(begin repo:learn auto)"
jq '.repos["example/app"].max_level="L1"' "$tmp/registry" >"$registry"
reject 5 apply_migration
cp "$tmp/registry" "$registry"
ADORNO_DRY_RUN=1 apply_migration | jq -e '.changed==false and .reason'
touch .git/adorno-untrusted
apply_migration | jq -e '.changed==false and .reason'
rm .git/adorno-untrusted
report="$(begin repo:learn report)"
apply_migration | jq -e '.changed==false and .reason'
"$ghs/run-end" "$report" "done" >/dev/null
git -C "$vault" switch -qc other
reject 3 migrate
reject 3 apply_migration
git -C "$vault" switch -q memory
reject 2 "$note" migrate example/app --manifest "$manifest" --apply bad
cp "$manifest" "$tmp/valid"
for invalid in '{' '{}' '{"rules":[]}' '{"decisions":{}}' '{"decisions":{"currency":[]}}' '{"decisions":{"currency":[3]}}' \
    '{"decisions":{"currency":["  "]}}' '{"decisions":{"currency":["a\nb"]}}' '{"rules":[".."]}' \
    '{"rules":["../login"]}' '{"decisions":{"decisions-index":["x"]}}' '{"rules":["rules-index"]}' \
    '{"remove_indexes":1}' '{"remove_indexes":true,"delete":["rules/login.md"]}' \
    '{"rules":["login"],"rules":["refund"]}' '{"decisions":{"currency":["x"],"currency":["y"]}}'; do
  printf '%s\n' "$invalid" >"$manifest"
  reject 2 migrate
done
for invalid in missing bad; do
  jq --arg slug "$invalid" '.rules+=[$slug]' "$tmp/valid" >"$manifest"
  reject 4 migrate
  reject 4 apply_migration
done
cp "$tmp/valid" "$manifest"
[ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
git -C "$vault" status --porcelain | cmp "$tmp/status" -

echo "a clean commit after the scan invalidates both the in-flight write and a retry"
for target in "$index" "$currency"; do
  python3 -BS - "$skills" "$vault" "$target" "$id" "$manifest" "$fingerprint" <<'PY'
from pathlib import Path
import sys
from unittest.mock import patch

skills, vault, target = map(Path, sys.argv[1:4])
sys.path.insert(0, str(skills / "adorno-memory/scripts"))
import repo_note

run, manifest, fingerprint = sys.argv[4:]
sys.argv = ["repo-note", "--run", run, "migrate", "example/app", "--manifest", manifest, "--apply", fingerprint]
commit = repo_note.commit
tip = repo_note.git(vault, "rev-parse", "HEAD")
changed = target.read_bytes() + b"changed\n"


def advance_then_commit(*args, **kwargs):
    target.write_bytes(changed)
    repo_note.git(vault, "commit", "-qm", "changed", "--only", "--", target.relative_to(vault))
    return commit(*args, **kwargs)


with patch.object(repo_note, "commit", advance_then_commit):
    try:
        repo_note.main()
    except SystemExit as error:
        assert error.code == 4
    else:
        raise AssertionError(f"migration overwrote a newer commit at {target}")
assert target.read_bytes() == changed and repo_note.git(vault, "rev-parse", "HEAD^") == tip
assert not repo_note.git(vault, "status", "--porcelain", "--", "repos")
PY
  reject 4 apply_migration
  migrate >"$tmp/preview"
  fingerprint="$(jq -er .fingerprint "$tmp/preview")"
done
tip="$(git -C "$vault" rev-parse HEAD)"
echo "unsafe and dirty paths cannot partially apply a migration"
mv "$history" "$tmp/history"
reject 4 migrate
reject 4 apply_migration
echo "draft without the tracked link" >"$history"
reject 4 migrate
reject 4 apply_migration
grep -qx 'draft without the tracked link' "$history"
mv "$tmp/history" "$history"
mv "$app/decisions" "$tmp/decisions"
ln -s "$tmp/decisions" "$app/decisions"
reject 4 migrate
reject 4 apply_migration
rm "$app/decisions"
mv "$tmp/decisions" "$app/decisions"
ln "$history" "$tmp/alias"
reject 4 migrate
reject 4 apply_migration
rm "$tmp/alias"
mv "$index" "$tmp/index"
reject 4 apply_migration
ln -s "$tmp/index" "$index"
reject 4 migrate
reject 4 apply_migration
rm "$index"
mv "$tmp/index" "$index"
echo staged >"$index"
git -C "$vault" add repos
git -C "$vault" restore --source=HEAD --worktree -- repos/app/rules/rules-index.md
reject 4 apply_migration
[ "$(git -C "$vault" show :repos/app/rules/rules-index.md)" = staged ]
git -C "$vault" restore --staged -- repos/app/rules/rules-index.md
touch "$vault/.git/refs/heads/memory.lock"
reject 1 apply_migration
rm "$vault/.git/refs/heads/memory.lock"
[ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
git -C "$vault" status --porcelain | cmp "$tmp/status" -

echo "one scoped commit merges metadata and wikilinks, then replays without a write or sync"
echo "unrelated draft" >>"$app/architecture.md"
apply_migration >"$tmp/result"
commit="$(git -C "$vault" rev-parse HEAD)"
jq -e --arg sha "$commit" --slurpfile preview "$tmp/preview" '.==($preview[0]+{changed:true,commit:$sha})' "$tmp/result"
[ "$(git -C "$vault" rev-list --count "$tip..HEAD")" = 1 ]
jq -r '.changes[]|"repos/app/"+.path' "$tmp/preview" >"$tmp/paths"
git -C "$vault" diff-tree --no-commit-id --name-only -r HEAD | cmp "$tmp/paths" -
for folder in rules decisions feedbacks; do [ ! -e "$app/$folder/$folder-index.md" ]; done
git -C "$vault" show "$tip:repos/app/decisions/currency.md" |
  sed -e '/^tags:/d' -e '/^  - billing/d' -e 's/See .*\./See `rules\/` and `decisions\/`./' |
  awk '{print} /^revisit:/{print "tags: [\"billing\", \"payments\", \"tax\", \"[[rules-index]]\"]"}' | cmp "$currency" -
git -C "$vault" show "$tip:repos/app/rules/refund.md" |
  sed -e '/^links:/s|]$|, "https://github.com/example/app/pull/42", "https://github.com/example/app/pull/43", "https://github.com/example/app/pull/44"]|' \
      -e 's|^PR #52 .*|PR #52 and `rules/`|' | cmp "$file" -
printf '%s\n%s' '`feedbacks/`' "$keep" | cmp "$history" -
for tag in payments '[[rules-index]]'; do
  "$skills/adorno-memory/scripts/repo-recall" example/app --tags "$tag" | jq -e '[.decisions[].id]==["app/decisions#currency"]'
done
apply_migration | jq -e '.changes==[] and .changed==false and (has("commit")|not)'
"$ghs/run-end" "$id" "done" | jq -e 'has("memory") | not'
[ "$(git -C "$vault" rev-parse HEAD)" = "$commit" ]
[ "$(git -C "$tmp/remote.git" rev-parse memory)" = "$remote" ]
grep -qx 'unrelated draft' "$app/architecture.md"
git -C "$vault" restore -- repos/app/architecture.md
git -C "$vault" status --porcelain | cmp "$tmp/status" -
[ "$(git -C "$vault" show :own)" = staged ]
[ "$(cat "$vault/own")" = unstaged ]
cmp "$state" "$tmp/candidates"

echo "unattended learning inspects only the two read-only lists"
awk '/learn-list --repo owner\/repo --ready/ {listing=NR}
     /--unattended.*stops after listing/ {stop=NR}
     /Apply only the owner/ {approval=NR}
     /apply KEY/ {apply=NR}
     /memory-sync push/ {sync=NR; n++}
     END {exit !(listing && listing<stop && stop<approval && approval<apply && apply<sync && n==1)}' \
  "$root/dist/claude-plugin/commands/adorno-repo-learn.md"
git -C "$vault" restore --staged -- own
mv "$vault/own" "$tmp/own"
mv "$vault/new" "$tmp/new"
git -C "$vault" commit -qm unrelated --allow-empty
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

echo "run-end and repo-note coordinate both orders without a timing assumption"
python3 -BS - "$skills" "$tmp" <<'PY'
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

skills, tmp = map(Path, sys.argv[1:])
sys.path.insert(0, str(skills / "adorno-memory/scripts"))
import repo_note

github = skills / "adorno-github/scripts"
trace = tmp / "race"
repo = "example/app"
flock = fcntl.flock
commit = repo_note.commit


def begin():
    grant = json.loads(subprocess.check_output([github / "run-begin", "--workflow", "workflow:pr:review",
                                               "--mode", "pending", "--level", "L3", "--repo", repo]))
    sys.argv = ["repo-note", "--run", grant["id"], "seen", repo, "app/rules#refund", "--evidence",
                "https://example.org/" + grant["id"]]
    return grant


def close():
    return subprocess.Popen(["/bin/bash", "-x", github / "run-end", grant["id"], "done"],
                            env=dict(os.environ, GIT_TRACE=str(trace)), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)


def ended(process):
    out, err = process.communicate(timeout=20)
    assert process.returncode == 0, err
    result = json.loads(out)
    assert result["usage"] and result["ended"] == grant["id"]
    assert not (Path.home() / ".adorno/runs/active" / (grant["id"] + ".json")).exists()
    return result


def delayed_entry(lock, flags):
    # The writer reached its lock but run-end gets there first.
    assert "memory" not in ended(close())
    return flock(lock, flags)


grant = begin()
tip = repo_note.git(tmp / "vault", "rev-parse", "HEAD")
with patch.object(fcntl, "flock", delayed_entry):
    try:
        repo_note.main()
    except SystemExit as error:
        assert error.code == 5
    else:
        raise AssertionError("late write after grant withdrawal")
assert repo_note.git(tmp / "vault", "rev-parse", "HEAD") == tip
assert not (Path(grant["journal"]) / "memory-seen.json").exists()


def closing_during_commit(*args):
    # Both closers reach grant withdrawal before the writer publishes the receipt.
    for process in (close(), close()):
        closers.append(process)
        for line in process.stderr:
            if "python3 -IS -" in line and grant["id"] + ".json" in line:
                break
        else:
            raise AssertionError("run-end did not reach the writer lock")
    return commit(*args)


grant = begin()
closers = []
with patch.object(repo_note, "commit", closing_during_commit):
    written = repo_note.main()
results = [process.communicate(timeout=20)[0] for process in closers]
assert sorted(process.returncode for process in closers) == [0, 2]
result, = [json.loads(out) for out in results if out]
assert result["usage"] and result["memory"]["pushed"]
runs = Path.home() / ".adorno/runs"
assert not (runs / "active" / (grant["id"] + ".json")).exists()
assert sum(json.loads(line)["id"] == grant["id"] for line in (runs / "usage.jsonl").read_text().splitlines()) == 1
assert trace.read_text().count("built-in: git push ") == 1
assert repo_note.git(tmp / "remote.git", "rev-parse", "memory") == written["commit"]
PY
