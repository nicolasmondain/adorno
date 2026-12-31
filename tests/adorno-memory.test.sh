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
"$S/repo-recall" example/app --paths src/billing/x.ts >"$TMP/paths"
cmp "$TMP/diff" "$TMP/paths"
"$S/repo-recall" example/app --paths src/billing/x.ts --for review |
  jq -e --slurpfile build "$TMP/diff" --arg dir "$app" '.always == [$dir+"/principles.md"]
    and del(.always) == ($build[0]|del(.always))'
jq -e --arg dir "$app" '
  .memory == $dir and .always == [$dir+"/principles.md", $dir+"/architecture.md"]
  and .applied[0].id == "app/rules#amount" and .applied[0].status == "applied"
  and .applied[0].text == "Keep invoice amounts in cents."
  and .confirmed == [{id:"app/rules#refund",file:($dir+"/rules/refund.md"),
    text:"Refund once.\n\nCheck that retrying a refund cannot issue it twice.",status:"confirmed",
    seen:2,last:"2026-06-05",links:["https://example.org/refunds"],stale:.confirmed[0].stale,why:{tags:["billing"]}}]
  and .applied[0].why == {paths:["src/billing/**"]} and .applied[0].stale and .ignored_tags == []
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
    and .observed[0].id=="app/rules#o1" and .applied[0].id=="app/rules#amount"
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

echo "a path first, then the rarest tag, then sightings"
mkdir -p "$vault/repos/rank/rules" "$vault/repos/rank/decisions"
rank="$vault/repos/rank"
today="$(date -u +%F)"
jq '.repos["example/rank"]={}' "$HOME/.adorno/registry.json" >"$TMP/registry"
mv "$TMP/registry" "$HOME/.adorno/registry.json"
rule() {  # NAME SEEN LAST TAGS [FIELD…]
  local name="$1" seen="$2" last="$3" tags="$4"
  shift 4
  printf '%s\n' '---' "rule: $name." "tags: [$tags]" "seen: $seen" "last: $last" "$@" '---' >"$rank/rules/$name.md"
}
ago() { jq -nr --argjson days "$1" 'now - $days * 86400 | strftime("%Y-%m-%d")'; }
rule path 2 "$today" other 'paths: ["src/server/elastic/**"]'
rule rare 2 "$today" "elastic, server"
rule common 9 "$today" server
rule usual 5 "$today" server
"$S/repo-recall" example/rank --paths src/server/elastic/a.ts | jq -e '
  [.confirmed[].id] == ["rank/rules#path","rank/rules#rare","rank/rules#common","rank/rules#usual"]
  and .confirmed[1].why == {tags:["elastic","server"]}'

echo "a folder that covers the repo selects nothing alone, unless it is asked for"
mkdir -p "$TMP/large/src/server/elastic" "$TMP/large/docs"
cd "$TMP/large"
git init -q
for n in {1..120}; do : >"src/server/f$n.ts"; done
touch src/server/elastic/a.ts docs/a.md
git add .
"$S/repo-recall" example/rank --paths src/server/elastic/a.ts | jq -e '
  [.confirmed[].id] == ["rank/rules#path","rank/rules#rare"] and .confirmed[1].why == {tags:["elastic"]}
  and .ignored_tags == ["server"]'
(cd docs && "$S/repo-recall" example/rank --paths src/server/f1.ts) |
  jq -e '.confirmed == [] and .ignored_tags == ["server"] and .bad_notes == 0'
"$S/repo-recall" example/rank --paths src/server/f1.ts --tags server |
  jq -e '(.confirmed|length) == 3 and .ignored_tags == []'

echo "a rule is stale without a recent sighting or promotion"
rule fresh 2 "$(ago 90)" age
rule old 2 "$(ago 91)" age
rule kept 2 "$(ago 400)" age "promoted: adorno ($(ago 10))"
rule expired 2 "$(ago 400)" age "promoted: adorno ($(ago 120))"
printf '%s\n' '---' 'rule: undated.' 'tags: [age]' 'seen: 2' '---' >"$rank/rules/undated.md"
"$S/repo-recall" example/rank --tags age | jq -e '
  ([.applied[],.confirmed[]] | map({(.id|sub(".*#";"")):.stale}) | add)
  == {fresh:false,old:true,kept:false,expired:true,undated:true}'

echo "a check renews a rule, except an applied one: its owner does"
rule checked 2 "$(ago 400)" check "verified: $(ago 90)"
rule lapsed 2 "$(ago 400)" check "verified: $(ago 91)"
rule mandatory 2 "$(ago 400)" check "promoted: adorno ($(ago 120))" "verified: $today"
rule undated-promotion 2 "$(ago 400)" check 'promoted: adorno' "verified: $today"
rule malformed 2 "$(ago 400)" check 'verified: 20260101'
rule resighted 2 "$(ago 10)" check "verified: $(ago 200)"
printf '%s\n' '---' 'rule: unseen.' 'tags: [check]' 'seen: 2' "verified: $today" '---' >"$rank/rules/unseen.md"
"$S/repo-recall" example/rank --tags check | jq -e --arg day "$(ago 90)" '
  ([.applied[],.confirmed[]] | map({(.id|sub(".*#";"")):.stale}) | add)
  == {checked:false,lapsed:true,mandatory:true,"undated-promotion":true,unseen:false,resighted:false}
  and .bad_notes == 1 and any(.confirmed[]; .id == "rank/rules#checked" and .verified == $day)'
"$S/repo-recall" example/rank --tags age | jq -e 'all(.applied[],.confirmed[]; has("verified")|not)'

echo "the decision that replaces another one is returned in its place"
decision() {  # NAME STATUS TAGS [FIELD…]
  local name="$1" status="$2" tags="$3"
  shift 3
  printf '%s\n' '---' 'date: 2026-01-03' "status: $status" "tags: [$tags]" "$@" '---' "Decision $name." >"$rank/decisions/$name.md"
}
decision first accepted queue
decision second validated broker 'supersedes: first' 'revisit: Next year.'
decision third accepted stream 'supersedes: second.md'
decision idea proposed stream 'supersedes: third'
decision loop-a accepted cycle 'supersedes: loop-b'
decision loop-b accepted cycle 'supersedes: loop-a'
"$S/repo-recall" example/rank --tags queue,broker | jq -e '
  [.decisions[].id] == ["rank/decisions#third"] and .revisit_due == []'
"$S/repo-recall" example/rank --tags stream | jq -e '[.decisions[].id]|sort == ["rank/decisions#idea","rank/decisions#third"]'
"$S/repo-recall" example/rank --tags cycle | jq -e '.decisions|length == 2'
cd "$TMP/work"
echo "ok specificity, broad folders, stale rules and superseded decisions"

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

echo "the provider rule: who may read the repo's memory (same table as _lib.sh › model_provider)"
python3 -B - "$S" "$ROOT/tests/fixtures/memory-providers.json" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import memory_lib

with open(sys.argv[2], encoding="utf-8") as handle:
    cases = json.load(handle)
bad = 0
for case in cases:
    got = memory_lib.model_provider(case["name"], {"models": case["models"]})
    want = (case["provider"], case["allowed"], case["reason"])
    if got != want:
        bad += 1
        print(f"FAIL provider: {case['why']}: got {got}, want {want}", file=sys.stderr)
if bad:
    sys.exit(1)
print(f"ok provider rule, {len(cases)} cases")
PY

echo "a forced run reads the vault only on a provider models.memory_providers allows"
mkdir -p "$vault/repos/other/rules"
printf '%s\n' '---' 'rule: Keep the invoice in cents.' 'tags: [billing]' 'seen: 2' '---' >"$vault/repos/other/rules/one.md"
jq '.repos["example/other"] = {memory_dir:"other", models:{memory_providers:["deepseek"], runners:{
      ds:{cli:"claude", model:"deepseek-chat", base_url:"https://openrouter.ai/api", provider:"deepseek"},
      gw:{cli:"claude", model:"m", base_url:"https://openrouter.ai/api"}}}}
    | .repos["example/none"] = {memory_dir:"other", models:{memory_providers:[],
        runners:.repos["example/other"].models.runners}}
    | .repos["example/local"] = {memory_dir:"other", models:{external:false, memory_providers:["anthropic"]}}
    | .repos["example/openai"] = {memory_dir:"other", models:{memory_providers:["openai"],
        runners:{astra:{cli:"codex", model:"gpt-6.2-astra"}}}}
    | .repos["example/anth"] = {memory_dir:"other", models:{memory_providers:["anthropic"]}}' \
  "$HOME/.adorno/registry.json" >"$TMP/registry"
mv "$TMP/registry" "$HOME/.adorno/registry.json"
"$S/repo-recall" example/other --tags billing >"$TMP/plain"
ADORNO_FORCE_MODEL=ds "$S/repo-recall" example/other --tags billing >"$TMP/forced"
cmp "$TMP/plain" "$TMP/forced"
jq -e '.memory != null and [.confirmed[].id] == ["other/rules#one"]' "$TMP/forced" >/dev/null
# AC 12: a codex runner (astra, openai) and a tier (anthropic), their provider in the list: as today
while IFS=: read -r model repo; do
  "$S/repo-recall" "$repo" --tags billing >"$TMP/plain-$model"
  ADORNO_FORCE_MODEL="$model" "$S/repo-recall" "$repo" --tags billing >"$TMP/forced-$model"
  cmp "$TMP/plain-$model" "$TMP/forced-$model"
  jq -e --arg id "${repo#*/}/rules#one" '.memory != null and [.confirmed[].id] == [$id]' "$TMP/forced-$model" >/dev/null
done <<'CASES'
astra:example/openai
fast:example/anth
CASES
# The notes stay unreadable to a forced model that may not read the vault: no note is opened, the reason, exit 0.
chmod a-r "$vault/repos/other/rules/"*.md
while IFS=: read -r model repo reason; do
  ADORNO_FORCE_MODEL="$model" "$S/repo-recall" "$repo" --tags billing |
    jq -e --arg reason "$reason" '. == {memory:null, reason:$reason}' >/dev/null
done <<'CASES'
gw:example/other:the provider of gw is unknown
fast:example/other:provider anthropic is not in models.memory_providers
ds:example/none:provider deepseek is not in models.memory_providers
fast:example/local:models.external is false
CASES
chmod u+r "$vault/repos/other/rules/"*.md
echo "ok a forced run reads the vault only on a provider models.memory_providers allows"

/bin/bash "$ROOT/tests/adorno-memory-sync.sh"
/bin/bash "$ROOT/tests/adorno-memory-profile.sh"
/bin/bash "$ROOT/tests/adorno-memory-verify.sh"
/bin/bash "$ROOT/tests/adorno-memory-note.sh"
