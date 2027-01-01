#!/usr/bin/env bash
# Invoked by adorno-memory.test.sh. A private registry and local Git repositories only.
set -euo pipefail

skills="$(cd "$(dirname "$0")/../src/skills" && pwd)"
sync="$skills/adorno-memory/scripts/memory-sync"
github="$skills/adorno-github/scripts"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file
unset ADORNO_LEVEL ADORNO_DRY_RUN ADORNO_FORCE_MODEL CLAUDE_CODE_SESSION_ID CLAUDE_CONFIG_DIR
mkdir -p "$HOME/.adorno" "$tmp/bin"
ln -s "$skills/../../tests/fake-gh" "$tmp/bin/gh"
export PATH="$tmp/bin:$PATH" ADORNO_JOURNAL=0
registry="$HOME/.adorno/registry.json"
vault="$tmp/my vault"
source_repo="$tmp/source"
remote="$tmp/remote.git"
branch=notes/team

configure() {
  jq -n --arg root "$1" --arg branch "${2:-$branch}" \
    '{defaults:{owner:{memory:$root, memory_branch:$branch}},repos:{"example/app":{base:"main"}}}' >"$registry"
}
local_only() {
  echo "  $1"
  "$sync" pull >"$tmp/out" 2>"$tmp/err"
  jq -e '.synced == false and (.reason | type == "string" and length > 0)' "$tmp/out" >/dev/null
  [ ! -s "$tmp/err" ]
  [ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
}

echo "memory-sync pull"
git init -q -b "$branch" "$source_repo"
git -C "$source_repo" config user.name Fixture
git -C "$source_repo" config user.email fixture@example.com
echo first >"$source_repo/note.md"
git -C "$source_repo" add note.md
git -C "$source_repo" commit -qm first
git clone -q "$source_repo" "$vault"
tip="$(git -C "$vault" rev-parse HEAD)"
git -C "$source_repo" branch other
echo second >"$source_repo/note.md"
echo added >"$source_repo/new.md"
printf '#!/bin/sh\ntouch hook-ran\n' >"$source_repo/post-merge"
chmod +x "$source_repo/post-merge"
git -C "$source_repo" add note.md new.md post-merge
git -C "$source_repo" commit -qm second
git clone -q --bare "$source_repo" "$remote"
git -C "$vault" remote set-url origin "$remote"
git -C "$vault" config "branch.$branch.merge" refs/heads/other
git -C "$vault" config "branch.$branch.mergeOptions" --squash
git -C "$vault" config merge.autoStash true
git -C "$vault" config core.hooksPath .

local_only "no installed registry"
echo '{}' >"$registry"
local_only "no configured owner"
jq -n '{defaults:{owner:{}}}' >"$registry"
local_only "no configured memory"
report="$("$github/run-begin" --workflow workflow:repo:audit --mode report --level L0 --repo example/app | jq -er .id)"
"$github/run-end" "$report" "done" >/dev/null
[ ! -e "$HOME/.adorno/runs/repo-note.lock" ]
mkdir "$vault/sub"
configure "$vault/sub"
local_only "a directory inside a checkout is not the vault root"
ln -s "$vault" "$tmp/link"
configure "$tmp/link"
local_only "a symlink cannot replace the installed vault"
configure "$vault" other
rc=0
"$sync" pull >"$tmp/out" 2>"$tmp/err" || rc=$?
[ "$rc" = 3 ] && [ ! -s "$tmp/out" ] && [ "$(wc -l <"$tmp/err")" -eq 1 ] || exit 1
[ ! -e "$vault/.git/FETCH_HEAD" ]
configure "$vault"
rc=0
"$sync" pull extra >/dev/null 2>&1 || rc=$?
[ "$rc" = 2 ]
ADORNO_DRY_RUN=1 local_only "dry run"
[ ! -e "$vault/.git/FETCH_HEAD" ]

echo "  a repo-note writer prevents both pull and a rejected push from advancing the vault"
memory_lock="$HOME/.adorno/runs/repo-note.lock"
python3 -IS - "$memory_lock" "$sync" <<'PY'
import fcntl
import json
import subprocess
import sys

with open(sys.argv[1], "a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    for action, field in (("pull", "synced"), ("push", "pushed")):
        result = json.loads(subprocess.check_output([sys.argv[2], action], timeout=10))
        assert result[field] is False and "lock" in result["reason"], result
PY
[ "$(git -C "$vault" rev-parse "refs/remotes/origin/$branch")" = "$(git -C "$remote" rev-parse HEAD)" ]
[ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
git -C "$vault" diff --cached --quiet HEAD
[ "$(cat "$vault/note.md")" = first ]
[ ! -e "$vault/new.md" ]

lock="$(git -C "$vault" rev-parse --path-format=absolute --git-path "refs/heads/$branch.lock")"
echo busy >"$lock"
local_only "a locked branch leaves the index and working files intact"
jq -e '.reason | contains("locked")' "$tmp/out" >/dev/null
[ "$(cat "$lock")" = busy ]
git -C "$vault" diff --cached --quiet HEAD
[ "$(cat "$vault/note.md")" = first ]
[ ! -e "$vault/new.md" ] && [ ! -e "$vault/post-merge" ] || exit 1
mv "$lock" "$tmp/old-lock"

echo staged >"$vault/note.md"
git -C "$vault" add note.md
echo unstaged >"$vault/note.md"
local_only "a blocking edit stays intact even with autoStash configured"
[ "$(git -C "$vault" show :note.md)" = staged ]
[ "$(cat "$vault/note.md")" = unstaged ]
[ ! -e "$vault/new.md" ]
echo first >"$vault/note.md"
git -C "$vault" add note.md
echo new.md >>"$vault/.git/info/exclude"
echo ignored >"$vault/new.md"
local_only "protect ignored local files"
[ "$(cat "$vault/new.md")" = ignored ]
mv "$vault/new.md" "$vault/unrelated.md"

echo "  fast-forward the configured branch only, preserve unrelated edits"
GIT_DIR="$source_repo/.git" GIT_WORK_TREE="$source_repo" "$sync" pull | jq -e '. == {synced:true}' >/dev/null
[ "$(git -C "$vault" rev-parse HEAD)" = "$(git -C "$remote" rev-parse HEAD)" ]
[ "$(cat "$vault/note.md")" = second ]
[ "$(cat "$vault/unrelated.md")" = ignored ]
[ ! -e "$vault/hook-ran" ]

echo "a forced run reads the vault only on a provider models.memory_providers allows"
tip="$(git -C "$vault" rev-parse HEAD)"
echo forced >"$source_repo/forced.md"
git -C "$source_repo" add forced.md
git -C "$source_repo" commit -qm forced
git -C "$remote" fetch -q "$source_repo" "$branch:$branch"
remote_tip="$(git -C "$remote" rev-parse HEAD)"
jq '.repos["example/app"] = {base:"main", models:{memory_providers:["deepseek"], runners:{
  ds:{cli:"claude", model:"deepseek-chat", base_url:"https://openrouter.ai/api", provider:"deepseek"},
  gw:{cli:"claude", model:"m", base_url:"https://openrouter.ai/api"}}}}' "$registry" >"$tmp/registry"
mv "$tmp/registry" "$registry"
forced_only() {  # MODEL, what: the vault is not fetched and does not move
  echo "  $2"
  : >"$tmp/trace"
  GIT_TRACE="$tmp/trace" ADORNO_FORCE_MODEL="$1" "$sync" pull >"$tmp/out" 2>"$tmp/err"
  jq -e '.synced == false and (.reason | type == "string" and length > 0)' "$tmp/out" >/dev/null
  [ ! -s "$tmp/err" ]
  [ "$(grep -c 'built-in: git \(fetch\|merge\)' "$tmp/trace" || true)" = 0 ]
  [ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
}
mkdir "$tmp/plain"
git init -q "$tmp/checkout"
git -C "$tmp/checkout" remote add origin https://github.com/example/app.git
(cd "$tmp/plain" && forced_only ds "no active run and no origin: read nothing")
jq -e '.reason | contains("repo")' "$tmp/out" >/dev/null
echo "  the current folder's origin, provider in the list: as today"
(cd "$tmp/checkout" && ADORNO_FORCE_MODEL=ds "$sync" pull) | jq -e '. == {synced:true}' >/dev/null
[ "$(git -C "$vault" rev-parse HEAD)" = "$remote_tip" ]
tip="$remote_tip"
report="$("$github/run-begin" --workflow workflow:repo:audit --mode report --level L0 --repo example/app | jq -er .id)"
(cd "$tmp/plain" && forced_only fast "the active run's repo, provider not in the list")
jq -e '.reason | contains("memory_providers")' "$tmp/out" >/dev/null
(cd "$tmp/plain" && forced_only gw "unknown provider")
jq -e '.reason | contains("unknown")' "$tmp/out" >/dev/null
jq '.repos["example/app"].models.memory_providers = []' "$registry" >"$tmp/registry"
mv "$tmp/registry" "$registry"
(cd "$tmp/plain" && forced_only ds "memory_providers: []")
jq -e '.reason | contains("memory_providers")' "$tmp/out" >/dev/null
"$github/run-end" "$report" "done" >/dev/null
configure "$vault"

echo third >"$source_repo/note.md"
git -C "$source_repo" commit -qam third
git -C "$remote" fetch -q "$source_repo" "$branch:$branch"

echo "memory-sync push"
deferred() {
  echo "  $1"
  "$sync" push >"$tmp/out" 2>"$tmp/err"
  jq -e --argjson count "$2" '.pushed == false and .ahead == $count and (.reason | length > 0)' "$tmp/out" >/dev/null
  [ ! -s "$tmp/err" ]
  [ "$(git -C "$vault" rev-parse HEAD)" = "$tip" ]
  [ "$(git -C "$remote" rev-parse HEAD)" = "$upstream" ]
}
upstream="$(git -C "$remote" rev-parse HEAD)"
git -C "$vault" checkout -qb main
rc=0
"$sync" push >"$tmp/out" 2>"$tmp/err" || rc=$?
[ "$rc" = 3 ] && [ ! -s "$tmp/out" ] && [ "$(git -C "$remote" rev-parse HEAD)" = "$upstream" ] || exit 1
git -C "$vault" checkout -q "$branch"
rc=0
"$sync" push extra >/dev/null 2>&1 || rc=$?
[ "$rc" = 2 ]

echo "  one fast-forward and one retry when origin moved ahead"
printf '#!/bin/sh\ntouch hook-ran\n' >"$vault/pre-push"
chmod +x "$vault/pre-push"
GIT_TRACE="$tmp/trace" "$sync" push | jq -e '.pushed' >/dev/null
[ "$(grep -c 'built-in: git push ' "$tmp/trace")" -eq 2 ]
[ "$(grep -c 'built-in: git fetch ' "$tmp/trace")" -eq 1 ]
[ "$(git -C "$vault" rev-parse HEAD)" = "$upstream" ]
[ ! -e "$vault/hook-ran" ]

git -C "$vault" config user.name Fixture
git -C "$vault" config user.email fixture@example.com
echo fourth >"$vault/note.md"
git -C "$vault" commit -qam fourth
tip="$(git -C "$vault" rev-parse HEAD)"
ADORNO_DRY_RUN=1 deferred "dry run" 1
jq '.defaults.owner.memory_push = false' "$registry" >"$tmp/opt-out"
mv "$tmp/opt-out" "$registry"
deferred "owner disabled push" 1
configure "$vault"
git -C "$vault" config remote.origin.pushurl "$source_repo"
deferred "a different push URL" 1
git -C "$vault" config --unset remote.origin.pushurl

echo "  only the configured ref, even with other refs configured for push"
git -C "$vault" config push.followTags true
git -C "$vault" config push.pushOption ignored
git -C "$vault" config remote.origin.push refs/heads/main:refs/heads/main
git -C "$vault" config remote.origin.mirror true
git -C "$vault" tag -am private "$branch"
GIT_DIR="$source_repo/.git" GIT_WORK_TREE="$source_repo" "$sync" push | jq -e '.pushed' >/dev/null
[ "$(git -C "$remote" rev-parse HEAD)" = "$tip" ]
[ "$(git -C "$remote" for-each-ref --format='%(refname)')" = "$(printf 'refs/heads/%s\nrefs/heads/other' "$branch")" ]
[ ! -e "$vault/hook-ran" ]

git -C "$source_repo" fetch -q "$remote" "refs/heads/$branch"
git -C "$source_repo" merge -q --ff-only FETCH_HEAD
git -C "$source_repo" commit -q --allow-empty -m divergent
git -C "$remote" fetch -q "$source_repo" "refs/heads/$branch:refs/heads/$branch"
upstream="$(git -C "$remote" rev-parse HEAD)"
git -C "$vault" commit -q --allow-empty -m pending
echo local >"$vault/note.md"
git -C "$vault" commit -qam local
tip="$(git -C "$vault" rev-parse HEAD)"
deferred "diverged history leaves two local commits" 2
[ "$(git -C "$vault" rev-parse "refs/remotes/origin/$branch")" = "$upstream" ]
local_only "diverged history"

echo "run-end scopes the private receipt and retains usage on a deferred push"
active="$HOME/.adorno/runs/active"
work="$tmp/work"
git init -q "$work"
begin_seen() {
  "$github/run-begin" --workflow workflow:pr:review --mode "${1:-pending}" --level L3 \
    --repo example/app --dir "$work" >"$tmp/grant"
  id="$(jq -er .id "$tmp/grant")"
  journal="$(jq -er .journal "$tmp/grant")"
  mkdir -p "$journal"
  jq -n --arg id "$id" --arg vault "$vault" --arg branch "$branch" --arg commit "$tip" \
    '{run:$id,repo:"EXAMPLE/App",vault:$vault,branch:$branch,commit:$commit}' >"$journal/memory-seen.json"
}
end_without_push() {
  echo "  $1"
  : >"$tmp/trace"
  GIT_TRACE="$tmp/trace" "$github/run-end" "$id" "done" >"$tmp/end"
  jq -e '(.usage | startswith("Cost: ")) and .memory.pushed != true' "$tmp/end" >/dev/null
  [ ! -e "$active/$id.json" ]
  [ -f "$work/usage.json" ]
  if grep -q 'built-in: git push ' "$tmp/trace"; then exit 1; fi
}
begin_seen
touch "$work/status.md"
other="$(CLAUDE_CODE_SESSION_ID=other "$github/run-begin" --workflow workflow:repo:audit --mode report \
  --level L0 --repo example/app | jq -er .id)"
"$github/run-end" "$id" "done" | jq -e '.memory.pushed == false and .memory.ahead == 2 and
  (.memory.reason | contains("fast-forward")) and .usage' >/dev/null
[ -f "$active/$other.json" ]
CLAUDE_CODE_SESSION_ID=other "$github/run-end" "$other" "done" >/dev/null
grep -q 'Memory: 2' "$work/status.md"
grep -q '^Cost: ' "$work/status.md"
[ ! -e "$active/$id.json" ]
begin_seen
mv "$memory_lock" "$tmp/writer-lock"
mkdir "$memory_lock"
: >"$work/status.md"
end_without_push "failed writer lock still retires the grant" 2>"$tmp/err"
jq -e '.memory.pushed == false and (.memory.reason | contains("lock"))' "$tmp/end" >/dev/null
grep -q 'lock' "$tmp/err"
grep -q '^Memory: .*lock' "$work/status.md"
rc=0
"$github/run-end" "$id" "done" >"$tmp/duplicate" 2>"$tmp/err" || rc=$?
[ "$rc" = 2 ] && [ ! -s "$tmp/duplicate" ] || exit 1
[ "$(grep -c '^Cost: ' "$work/status.md")" = 1 ]
jq -se --arg id "$id" '[.[] | select(.id==$id)] | length==1' "$HOME/.adorno/runs/usage.jsonl" >/dev/null
[ "$(git -C "$remote" rev-parse HEAD)" = "$upstream" ]
rmdir "$memory_lock"
mv "$tmp/writer-lock" "$memory_lock"
begin_seen
mv "$journal/memory-seen.json" "$work/memory-seen.json"
end_without_push "a receipt in the public run folder is ignored"
for field in run repo vault branch commit; do
  begin_seen
  jq --arg field "$field" '.[$field] = "other"' "$journal/memory-seen.json" >"$tmp/wrong"
  mv "$tmp/wrong" "$journal/memory-seen.json"
  end_without_push "mismatched $field"
done
begin_seen
jq --arg upstream "$upstream" '.commit = $upstream' "$journal/memory-seen.json" >"$tmp/wrong"
mv "$tmp/wrong" "$journal/memory-seen.json"
end_without_push "a commit outside the local branch"
begin_seen
CLAUDE_CODE_SESSION_ID=other end_without_push "another session"
begin_seen
touch "$work/.git/adorno-untrusted"
end_without_push "fork workspace"
mv "$work/.git/adorno-untrusted" "$tmp/marker"
begin_seen
ADORNO_DRY_RUN=1 end_without_push "dry run"
begin_seen
jq '.defaults.owner.memory_push = false' "$registry" >"$tmp/opt-out"
mv "$tmp/opt-out" "$registry"
end_without_push "disabled publication"
jq -e '.memory.ahead == 2 and (.memory.reason | contains("memory_push"))' "$tmp/end" >/dev/null
configure "$vault"
begin_seen
report="$("$github/run-begin" --workflow workflow:repo:audit --mode report --level L0 --repo example/app | jq -er .id)"
end_without_push "an overlapping report on the same repo"
deferred "an explicit push in report mode" 2
jq -e '.reason | contains("restricts")' "$tmp/out" >/dev/null
"$github/run-end" "$report" "done" >/dev/null
begin_seen report
end_without_push "report mode"
begin_seen
git -C "$vault" checkout -q main
end_without_push "wrong branch" 2>"$tmp/err"
grep -q 'owner.memory_branch' "$tmp/err"
git -C "$vault" checkout -q "$branch" 2>"$tmp/err"

git -C "$vault" remote set-url origin "$tmp/unavailable"
deferred "unavailable origin uses the last known tracking ref" 2
local_only "unavailable origin"
git -C "$vault" remote remove origin
deferred "no origin or tracking ref counts the local branch" "$(git -C "$vault" rev-list --count HEAD)"
local_only "no origin"
[ "$(cat "$vault/note.md")" = local ]
git -C "$vault" diff --quiet HEAD

echo "memory guard"
guard() {  # decision, directory, command
  local got
  got="$(jq -cn --arg c "$3" --arg d "$2" '{tool_name:"Bash", cwd:$d, tool_input:{command:$c}}' \
    | python3 "$hook" deny | jq -r '.hookSpecificOutput.permissionDecision')"
  [ "${got:-pass}" = "$1" ] || { echo "expected $1, got ${got:-pass} for $3" >&2; exit 1; }
}
hook="$skills/adorno-github/scripts/guard_bash.py"
ln -s "$vault" "$HOME/notes"
guard deny "$vault" "git pull"
guard deny "$vault/sub" "git pull --ff-only origin $branch"
guard deny "$tmp" 'git -C "my vault" pull'
guard deny "$tmp" 'git -C link -C sub pull'
guard deny "$tmp" 'git -C "$HOME/notes" pull'
guard deny "$tmp" 'git -C link -c alias.update=pull update'
guard deny "$tmp" 'cd "my vault" && git pull'
guard deny "$tmp" 'cd "my vault" >/dev/null && git pull'
guard deny "$vault" '(cd ../source && git status) && git pull'
guard pass "$source_repo" '(cd "../my vault" && git status) && git pull'
guard deny "$vault" 'pushd ../source && popd && git pull'
guard pass "$source_repo" 'pushd "../my vault" && popd && git pull'
guard deny "$vault" 'cd ../missing || git pull'
guard pass "$source_repo" 'cd "../my vault" || git pull'
guard ask "$source_repo" 'cd "../my vault" || true; git pull'
guard ask "$vault" 'cd ../source && git status || git pull'
guard pass "$vault" 'cd ../source && git pull'
guard ask "$vault" 'test -d missing && cd ../source; git pull'
guard ask "$vault" 'test -d . || cd ../source; git pull'
guard ask "$vault" 'test -d . || cd ../source && git pull'
guard ask "$vault" 'if test -d missing; then cd ../source; fi; git pull'
git -C "$vault" config alias.publish push
git -C "$vault" config alias.update pull
guard deny "$vault" 'cd . || exit 1; git publish'
guard deny "$vault" 'cd . || exit 1; git update'
guard deny "$source_repo" 'cd "../my vault" || exit 1; git update'
guard ask "$vault" 'cd ../source || true; git publish'
guard deny "$vault" 'cd ../source || true; git -c alias.send=push send'
guard ask "$vault" 'test -d missing && cd ../source; git update'
guard pass "$vault" 'test -d missing && cd ../source; git status'
guard deny "$vault" 'cd ../source | cat; git pull'
guard ask "$source_repo" 'popd && git pull'
guard ask "$source_repo" 'cd "$unknown" && git pull'
guard pass "$source_repo" 'cd "$unknown" && git status'
guard pass "$source_repo" "git pull"
guard pass "$vault" "git -C ../source pull"
guard deny "$vault" "git push"
guard allow "$tmp" "$sync pull"
guard allow "$tmp" "$sync push"
guard deny "$skills/adorno-memory/scripts" "HOME=/tmp/other ./memory-sync push"
guard deny "$tmp" "$sync push origin"
guard deny "$tmp" "$sync pull extra"
guard deny "$tmp" "$sync pull && git push"

# Install-by-link points both files back to one trusted tree. A lookalike is not trusted.
mkdir -p "$tmp/adorno-github/scripts" "$tmp/adorno-memory/scripts"
ln -s "$hook" "$tmp/adorno-github/scripts/guard_bash.py"
ln -s "$sync" "$tmp/adorno-memory/scripts/memory-sync"
hook="$tmp/adorno-github/scripts/guard_bash.py"
guard allow "$tmp" "./adorno-memory/scripts/memory-sync pull"
guard allow "$tmp" "./adorno-memory/scripts/memory-sync push"
echo "  the linked command reads the real installation's grant library"
git -C "$vault" remote add origin "$remote"
printf 'touch "$HOME/caller-library-ran"\n' >"$tmp/adorno-github/scripts/_lib.sh"
report="$("$github/run-begin" --workflow workflow:repo:audit --mode report --level L0 --repo example/app | jq -er .id)"
GIT_TRACE="$tmp/linked-trace" "$tmp/adorno-memory/scripts/memory-sync" push >"$tmp/out"
[ ! -e "$HOME/caller-library-ran" ]
jq -e '.pushed == false and (.reason | contains("restricts"))' "$tmp/out" >/dev/null
if grep -q 'built-in: git push ' "$tmp/linked-trace"; then exit 1; fi
[ "$(git -C "$remote" rev-parse HEAD)" = "$upstream" ]
"$github/run-end" "$report" "done" >/dev/null
mv "$tmp/adorno-memory/scripts/memory-sync" "$tmp/old"
echo 'git push' >"$tmp/adorno-memory/scripts/memory-sync"
guard deny "$tmp" "./adorno-memory/scripts/memory-sync pull"
guard deny "$tmp" "./adorno-memory/scripts/memory-sync push"
