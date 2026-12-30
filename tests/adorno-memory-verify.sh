#!/usr/bin/env bash
# Called by adorno-memory.test.sh. A synthetic vault and local Git repositories only.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
skills="$root/src/skills"
note="$skills/adorno-memory/scripts/repo-note"
ghs="$skills/adorno-github/scripts"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" ADORNO_JOURNAL=0 GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file
unset ADORNO_DRY_RUN ADORNO_LEVEL CLAUDE_CODE_SESSION_ID CLAUDE_CONFIG_DIR
vault="$tmp/vault"
rules="$vault/repos/app/rules"
registry="$HOME/.adorno/registry.json"
checks="$tmp/review-memory.json"
today="$(date -u +%F)"
ago() { jq -nr --argjson days "$1" 'now - $days * 86400 | strftime("%Y-%m-%d")'; }
mkdir -p "$HOME/.adorno" "$tmp/bin" "$rules"
ln -s "$root/tests/fake-gh" "$tmp/bin/gh"
export PATH="$tmp/bin:$PATH"
for name in one two three four five six seven eight nine ten; do
  printf '%s\n' '---' "rule: Rule $name." 'seen: 1' "last: $(ago 400)" '---' '' "Why $name." >"$rules/$name.md"
done
printf -- '---\r\nrule: Rule crlf.\r\nseen: 1\r\n---\r\nWhy.\r\n' >"$rules/crlf.md"
echo 'No front matter' >"$rules/broken.md"
git init -q -b memory "$vault"
git -C "$vault" config user.email fixture@example.com
git -C "$vault" config user.name Fixture
git -C "$vault" config core.autocrlf false
git -C "$vault" add repos
git -C "$vault" commit -qm base
git clone -q --bare "$vault" "$tmp/remote.git"
git -C "$vault" remote add origin "$tmp/remote.git"
jq -n --arg root "$vault" '{defaults:{max_level:"L3",owner:{memory:$root,memory_branch:"memory"}},
  repos:{"example/app":{base:"main"},"example/other":{}}}' >"$registry"
git init -q "$tmp/target"
cd "$tmp/target"
git remote add origin git@github.com:Example/App.git
mkdir src
printf 'a\nb\nc\n' >src/pay.ts
git add src
git -c user.email=t@t -c user.name=t commit -qm code
echo later >src/new.ts

run=""
begin() { "$ghs/run-begin" --workflow "workflow:$1" --mode "$2" --level L3 --repo example/app | jq -er .id; }
entries() {  # "RULE EVIDENCE"…: a review file that hands over these checks
  jq -n '{agent:"agent:review:memory",verdict:"pass",findings:[],
    verified:($ARGS.positional | map(split(" ") | {rule:("app/rules#" + .[0]),evidence:.[1]}))}' --args "$@" >"$checks"
}
verify() { "$note" ${run:+--run "$run"} verify example/app "$checks" "$@"; }
tip() { git -C "$vault" rev-parse HEAD; }
commits() { git -C "$vault" rev-list --count "$before..HEAD"; }
untouched() { [ "$(tip)" = "$before" ] && [ -z "$(git -C "$vault" status --porcelain)" ]; }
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

echo "verify dates every rule whose evidence exists, in one commit"
entries 'one src/pay.ts:2' 'one src/pay.ts:1-3' 'two src/pay.ts:3' 'crlf src/pay.ts:1'
before="$(tip)"
reject 5 verify
untouched
review="$(begin pr:review pending)"
(cd src && verify) >"$tmp/out"
jq -e --arg sha "$(tip)" '.changed and .commit == $sha and .skipped == []
  and .verified == ["app/rules#one","app/rules#two","app/rules#crlf"]' "$tmp/out"
[ "$(commits)" = 1 ]
[ "$(git -C "$vault" diff --name-only "$before" | sed 's/.*\///' | tr '\n' ' ')" = 'crlf.md one.md two.md ' ]
git -C "$vault" diff -U0 "$before" | tr -d '\r' | grep '^[-+][^-+]' >"$tmp/lines"
[ "$(sort "$tmp/lines" | uniq -c | tr -s ' ')" = " 3 +verified: $today" ]
[ "$(git -C "$vault" log -1 --format=%s)" = 'adorno: verify example/app' ]
[ "$(git -C "$vault" log -1 --format=%b)" = 'app/rules#one src/pay.ts:2
app/rules#one src/pay.ts:1-3
app/rules#two src/pay.ts:3
app/rules#crlf src/pay.ts:1' ]

echo "evidence that names no line at HEAD is skipped, the rest is recorded"
before="$(tip)"
entries 'three src/pay.ts:3' 'four src/none.ts:1' 'four src/pay.ts:4' 'four src/pay.ts:3-2' 'four src/pay.ts:2-4' \
  "four $PWD/src/pay.ts:1" 'four src/../src/pay.ts:1' 'four ./src/pay.ts:1' 'four src/pay.ts' 'four src/pay.ts:0' \
  'four src:1' 'four src/new.ts:1' "four src/pay.ts:$(printf '9%.0s' {1..5000})"
verify | jq -e '.changed and .verified == ["app/rules#three"] and (.skipped | length) == 12
  and all(.skipped[]; .rule == "app/rules#four" and (.reason | length) > 0)'
[ "$(commits)" = 1 ]
if grep -q '^verified:' "$rules/four.md"; then exit 1; fi

echo "a bad entry is reported, and a list with nothing to accept commits nothing"
before="$(tip)"
jq -n '{verified:["text", {rule:"app/rules#four"}, {evidence:"src/pay.ts:1"}, {rule:7,evidence:"src/pay.ts:1"},
  {rule:"app/rules#gone",evidence:"src/pay.ts:1"}, {rule:"other/rules#four",evidence:"src/pay.ts:1"},
  {rule:"app/rules#../four",evidence:"src/pay.ts:1"}, {rule:"app/rules#broken",evidence:"src/pay.ts:1"}]}' >"$checks"
printf '%s' "$(sed 's/"text"/{"rule":"app\/rules#four","evidence":"\\ud800:1"}/' "$checks")" >"$tmp/surrogate"
verify | jq -e '.changed == false and .verified == [] and (.skipped | length) == 8 and (has("commit") | not)'
"$note" verify example/app "$tmp/surrogate" | jq -e '.changed == false and (.skipped | length) == 8'
for content in '{}' '{"verified":[]}' '{"agent":"agent:review:memory","failed":"timeout"}'; do
  printf '%s' "$content" >"$checks"
  verify | jq -e '.changed == false and .verified == [] and .skipped == []'
done
for content in '[]' '{"verified":{}}' '{"verified":null}' 'text' '' "$(printf '[%.0s' {1..100000})"; do
  printf '%s' "$content" >"$checks"
  reject 2 verify
done
untouched

echo "a replay changes nothing, and --date never moves a date back"
entries 'one src/pay.ts:2'
verify | jq -e '.changed == false and .verified == ["app/rules#one"]'
entries 'four src/pay.ts:1'
untouched
verify --date "$(ago 5)" | jq -e '.changed'
grep -qx "verified: $(ago 5)" "$rules/four.md"
verify --date "$(ago 9)" | jq -e '.changed == false'
verify | jq -e '.changed'
[ "$(grep '^verified:' "$rules/four.md")" = "verified: $today" ]
[ "$(commits)" = 2 ]
for day in "$(ago -2)" 20260101 soon; do reject 2 verify --date "$day"; done

echo "evidence read in a checkout of another repository dates nothing"
before="$(tip)"
entries 'five src/pay.ts:1'
for origin in https://github.com/example/other.git https://example.com/example/app.git; do
  git remote set-url origin "$origin"
  reject 2 verify
  grep -q 'expected a checkout of example/app' "$tmp/err"
done
grep -q 'not a GitHub remote' "$tmp/err"
git remote set-url origin https://github.com/example/app.git
untouched

echo "verify has the rights of seen, and the owner's verbs keep theirs"
reject 4 "$note" purge example/app
ADORNO_DRY_RUN=1 verify | jq -e '.changed == false and .reason'
touch .git/adorno-untrusted
verify | jq -e '.changed == false and .reason'
rm .git/adorno-untrusted
cp "$registry" "$tmp/registry"
jq '.repos["example/app"].max_level="L1"' "$tmp/registry" >"$registry"
reject 5 verify
cp "$tmp/registry" "$registry"
report="$(begin repo:audit report)"
verify | jq -e '.changed == false and .reason'
"$ghs/run-end" "$report" "done" >/dev/null
git -C "$vault" switch -qc elsewhere
reject 3 verify
git -C "$vault" switch -q memory
untouched

echo "a note the owner is editing is skipped and left as is, the others are dated"
echo edit >>"$rules/five.md"
verify | jq -e '.changed == false and .verified == []
  and .skipped == [{rule:"app/rules#five",reason:"the note has local changes"}]'
[ "$(tip)" = "$before" ]
echo edit >>"$rules/one.md"
entries 'five src/pay.ts:1' 'ten src/pay.ts:2' 'five src/pay.ts:3' 'one src/pay.ts:1'
verify | jq -e '.changed and .verified == ["app/rules#ten","app/rules#one"]
  and .skipped == [{rule:"app/rules#five",reason:"the note has local changes"}]'
[ "$(commits)" = 1 ]
[ "$(git -C "$vault" diff --name-only "$before" HEAD)" = repos/app/rules/ten.md ]
[ "$(git -C "$vault" log -1 --format=%b)" = 'app/rules#ten src/pay.ts:2
app/rules#one src/pay.ts:1' ]
grep -qx "verified: $today" "$rules/ten.md"
grep -qx edit "$rules/five.md"
if grep -q '^verified:' "$rules/five.md"; then exit 1; fi
git -C "$vault" restore repos/app/rules/five.md repos/app/rules/one.md

echo "a rule linked to a file outside the vault is neither written nor listed"
printf '%s\n' '---' 'rule: Rule outside.' 'seen: 3' "last: $(ago 400)" '---' '' 'Why outside.' >"$tmp/outside.md"
cp "$tmp/outside.md" "$rules/hard.md"
ln -s "$tmp/outside.md" "$rules/soft.md"
git -C "$vault" add repos
git -C "$vault" commit -qm links
ln "$rules/hard.md" "$tmp/alias.md"
before="$(tip)"
entries 'hard src/pay.ts:1' 'soft src/pay.ts:1'
verify | jq -e '.changed == false and .verified == [] and [.skipped[].rule] == ["app/rules#hard","app/rules#soft"]
  and all(.skipped[]; .reason == "unknown rule or malformed note")'
cmp "$tmp/outside.md" "$tmp/alias.md"
if grep -q '^verified:' "$tmp/outside.md"; then exit 1; fi
"$note" list example/app >"$tmp/list"
jq -e '.purge | length > 0' "$tmp/list"
if grep -Eq 'rules#(hard|soft)' "$tmp/list"; then exit 1; fi
untouched
mv "$rules" "$tmp/rules"
ln -s "$tmp/rules" "$rules"
reject 4 verify
reject 4 "$note" list example/app
grep -q 'unsafe rules folder' "$tmp/err"
rm "$rules"
mv "$tmp/rules" "$rules"
untouched

echo "run-end pushes the dates once, and only when a call recorded some"
GIT_TRACE="$tmp/trace" "$ghs/run-end" "$review" "done" | jq -e '.memory.pushed'
[ "$(grep -c 'built-in: git push ' "$tmp/trace")" = 1 ]
[ "$(git -C "$tmp/remote.git" rev-parse memory)" = "$(tip)" ]
review="$(begin pr:review pending)"
entries 'one src/pay.ts:2'
verify | jq -e '.changed == false'
"$ghs/run-end" "$review" "done" | jq -e 'has("memory") | not'
learn="$(begin repo:learn auto)"
entries 'six src/pay.ts:1'
verify --date "$(ago 1)" | jq -e '.changed'
"$ghs/run-end" "$learn" "done" | jq -e 'has("memory") | not'
[ "$(git -C "$tmp/remote.git" rev-parse memory)" != "$(tip)" ]

echo "two runs at once lose nothing"
first="$(begin pr:review pending)"
second="$(begin pr:watch auto)"
both() {  # FILE FILE: one call in each run, both held at the lock, then let go together
  local a b
  before="$(tip)"
  exec 8>>"$HOME/.adorno/runs/repo-note.lock"
  python3 -IS -c 'import fcntl; fcntl.flock(8, fcntl.LOCK_EX)'
  "$note" --run "$first" verify example/app "$1" >"$tmp/a" 8>&- & a=$!
  "$note" --run "$second" verify example/app "$2" >"$tmp/b" 8>&- & b=$!
  sleep 2
  kill -0 "$a"
  kill -0 "$b"
  [ "$(tip)" = "$before" ]
  exec 8>&-
  wait "$a"
  wait "$b"
  [ -z "$(git -C "$vault" status --porcelain)" ]
}
entries 'seven src/pay.ts:1'
cp "$checks" "$tmp/seven"
entries 'eight src/pay.ts:2'
both "$tmp/seven" "$checks"
[ "$(commits)" = 2 ]
grep -qx "verified: $today" "$rules/seven.md"
grep -qx "verified: $today" "$rules/eight.md"
entries 'nine src/pay.ts:3'
both "$checks" "$checks"
[ "$(commits)" = 1 ]
jq -se '[.[].changed] | sort == [false,true]' "$tmp/a" "$tmp/b"
"$ghs/run-end" "$first" "done" >/dev/null
entries 'five src/pay.ts:1'
before="$(tip)"
run="$first"
reject 5 verify
untouched
"$ghs/run-end" "$second" "done" >/dev/null

echo "the merge leaves the list out, the built instructions ask for it and record it"
mkdir "$tmp/with" "$tmp/without"
cp "$checks" "$tmp/with/review-memory.json"
jq 'del(.verified)' "$checks" >"$tmp/without/review-memory.json"
"$ghs/review-merge" "$tmp/with" >"$tmp/merged"
"$ghs/review-merge" "$tmp/without" | cmp "$tmp/merged" -
plugin="$root/dist/claude-plugin"
grep -q '^"verified": \[{"rule": "app/rules#amount", "evidence": "src/billing/total.ts:42"}\]$' \
  "$plugin/agents/adorno-agent-review-memory.md"
for words in 'each stale rule you answered .true., with the line of current code outside$' \
  'Leave out a rule answered .false. or$'; do
  grep -q "$words" "$plugin/agents/adorno-agent-review-memory.md"
done
for command in adorno-pr-review adorno-pr-ship; do
  awk '/review-merge --run/ && !merge {merge=NR}
       /repo-note --run <id> verify owner\/repo .*review-memory\.json/ {verify=NR; n++}
       /A refusal or a .skipped. entry is one line of/ {said=NR}
       END {exit !(merge && merge<verify && n==1 && said==verify+1)}' "$plugin/commands/$command.md"
done
echo "ok verify records the checks of a review"
