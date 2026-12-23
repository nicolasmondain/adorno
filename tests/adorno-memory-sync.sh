#!/usr/bin/env bash
# Invoked by adorno-memory.test.sh. A private registry and local Git repositories only.
set -euo pipefail

skills="$(cd "$(dirname "$0")/../src/skills" && pwd)"
sync="$skills/adorno-memory/scripts/memory-sync"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file
mkdir -p "$HOME/.adorno"
registry="$HOME/.adorno/registry.json"
vault="$tmp/my vault"
source_repo="$tmp/source"
remote="$tmp/remote.git"
branch=notes/team

configure() {
  jq -n --arg root "$1" --arg branch "${2:-$branch}" \
    '{defaults:{owner:{memory:$root, memory_branch:$branch}}}' >"$registry"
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

echo third >"$source_repo/note.md"
git -C "$source_repo" commit -qam third
git -C "$remote" fetch -q "$source_repo" "$branch:$branch"
echo local >"$vault/note.md"
git -C "$vault" -c user.name=Fixture -c user.email=fixture@example.com commit -qam local
tip="$(git -C "$vault" rev-parse HEAD)"
local_only "diverged history"
git -C "$vault" remote set-url origin "$tmp/unavailable"
local_only "unavailable origin"
git -C "$vault" remote remove origin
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
guard deny "$tmp" "$sync pull extra"
guard deny "$tmp" "$sync pull && git push"

# Install-by-link points both files back to one trusted tree. A lookalike is not trusted.
mkdir -p "$tmp/adorno-github/scripts" "$tmp/adorno-memory/scripts"
ln -s "$hook" "$tmp/adorno-github/scripts/guard_bash.py"
ln -s "$sync" "$tmp/adorno-memory/scripts/memory-sync"
hook="$tmp/adorno-github/scripts/guard_bash.py"
guard allow "$tmp" "./adorno-memory/scripts/memory-sync pull"
mv "$tmp/adorno-memory/scripts/memory-sync" "$tmp/old"
echo 'git push' >"$tmp/adorno-memory/scripts/memory-sync"
guard deny "$tmp" "./adorno-memory/scripts/memory-sync pull"
