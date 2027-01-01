#!/usr/bin/env bash
# Invoked by adorno-memory.test.sh. A private registry and local Git repositories only.
set -euo pipefail

skills="$(cd "$(dirname "$0")/../src/skills" && pwd)"
save="$skills/adorno-memory/scripts/profile-save"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file ADORNO_JOURNAL=0
unset ADORNO_LEVEL ADORNO_DRY_RUN CLAUDE_CODE_SESSION_ID CLAUDE_CONFIG_DIR
vault="$tmp/my vault"
remote="$tmp/remote.git"
mkdir -p "$HOME/.adorno/runs" "$tmp/bin"
ln -s "$skills/../../tests/fake-gh" "$tmp/bin/gh"
export PATH="$tmp/bin:$PATH"
cd "$tmp"

fails() {
  local want="$1" rc=0
  shift
  "$save" "$@" >"$tmp/out" 2>"$tmp/err" || rc=$?
  [ "$rc" = "$want" ] && [ ! -s "$tmp/out" ] || { echo "expected exit $want, got $rc: $*" >&2; exit 1; }
}
refused() {  # reason, then profile-save's arguments: exit 4, no commit, the owner's index as it was
  local reason="$1" head
  shift
  head="$(git -C "$vault" rev-parse HEAD)"
  fails 4 "$@"
  grep -q "$reason" "$tmp/err" || { echo "expected '$reason', got: $(cat "$tmp/err")" >&2; exit 1; }
  [ "$(git -C "$vault" rev-parse HEAD)" = "$head" ]
  [ "$(git -C "$vault" diff --cached --name-only)" = other.md ]
}
remote_tip() { git -C "$remote" rev-parse main; }

echo "profile-save"
git init -q -b main "$vault"
git -C "$vault" config user.name Fixture
git -C "$vault" config user.email fixture@example.com
mkdir "$vault/profile"
echo one >"$vault/profile/process.md"
echo one >"$vault/other.md"
git -C "$vault" add .
git -C "$vault" commit -qm first
git clone -q --bare "$vault" "$remote"
git -C "$vault" remote add origin "$remote"
jq -n --arg root "$vault" '{defaults:{owner:{memory:$root,memory_branch:"main"}},repos:{}}' >"$HOME/.adorno/registry.json"
first="$(remote_tip)"

echo "  usage and unknown files"
fails 2
fails 2 ../other.md
fails 2 product.md

echo "  check: clean, then dirty"
"$save" --check process.md voice.md | jq -e .clean >/dev/null
echo two >"$vault/profile/process.md"
fails 4 --check process.md

echo "  dry run commits nothing"
ADORNO_DRY_RUN=1 "$save" process.md | jq -e '.commit == null and .pushed == false' >/dev/null
[ "$(git -C "$vault" rev-parse HEAD)" = "$first" ]

echo "  commits and pushes the named files only, a new one included"
echo staged >"$vault/other.md"
git -C "$vault" add other.md
echo new >"$vault/profile/voice.md"
echo untouched >"$vault/profile/people.md"
"$save" process.md voice.md >"$tmp/out"
jq -e '.pushed == true and (.commit | length) == 40' "$tmp/out" >/dev/null
[ "$(remote_tip)" = "$(jq -r .commit "$tmp/out")" ]
[ "$(git -C "$vault" show --name-only --format= HEAD | sort | tr '\n' ' ')" = "profile/process.md profile/voice.md " ]
[ "$(git -C "$vault" diff --cached --name-only)" = other.md ]

echo "  a failed push keeps the commit, the next call pushes it"
echo three >"$vault/profile/process.md"
git -C "$vault" remote set-url origin "$tmp/missing.git"
"$save" process.md | jq -e '.pushed == false and .commit != null and (.reason | length > 0)' >/dev/null
git -C "$vault" remote set-url origin "$remote"
"$save" process.md | jq -e '.pushed == true and .commit == null' >/dev/null
[ "$(remote_tip)" = "$(git -C "$vault" rev-parse HEAD)" ]

echo "  an uncommitted new file, a missing, ignored or hidden one are refused"
refused "already there" --check people.md
refused "is missing" personality.md
echo 'profile/personality.md' >>"$vault/.git/info/exclude"
echo ignored >"$vault/profile/personality.md"
refused "already there" --check personality.md
refused "commit failed" personality.md
rm "$vault/profile/personality.md"
git -C "$vault" update-index --skip-worktree profile/process.md
refused "told to ignore" --check process.md
refused "told to ignore" process.md
git -C "$vault" update-index --no-skip-worktree profile/process.md

echo "  a busy vault and a failed commit leave the index alone"
echo four >"$vault/profile/process.md"
exec 8>>"$HOME/.adorno/runs/repo-note.lock"
python3 -IS -c 'import fcntl; fcntl.flock(8, fcntl.LOCK_EX)'
refused "in use" process.md
exec 8>&-
git -C "$vault" config commit.gpgsign true
git -C "$vault" config gpg.program false
refused "commit failed" process.md people.md
git -C "$vault" config --unset commit.gpgsign
touch "$vault/.git/index.lock"
refused "commit failed" process.md
rm "$vault/.git/index.lock"

echo "  a restricted run and a fork workspace are refused before the commit"
mkdir "$HOME/.adorno/runs/active"
run() {
  # shellcheck source=../src/skills/adorno-github/scripts/_session.sh
  jq -n --arg level "$1" --argjson dry "$2" --arg session "$(. "$skills/adorno-github/scripts/_session.sh"; session_id)" \
    '{id:"r1", workflow:"w", mode:"auto", level:$level, repos:["a/b"], dry_run:$dry, session:$session, expires:(now + 3600 | floor)}' \
    >"$HOME/.adorno/runs/active/r1.json"
}
run L1 false
refused "restricts writes" process.md
refused "restricts writes" --check voice.md
run L3 true
refused "restricts writes" process.md
run L3 false
"$save" --check voice.md | jq -e .clean >/dev/null
rm -r "$HOME/.adorno/runs/active"
git init -q "$tmp/fork"
touch "$tmp/fork/.git/adorno-untrusted"
cd "$tmp/fork"
refused "untrusted workspace" process.md
cd "$tmp"

echo "  memory_push false keeps the commit local"
cp "$HOME/.adorno/registry.json" "$tmp/registry"
jq '.defaults.owner.memory_push = false' "$tmp/registry" >"$HOME/.adorno/registry.json"
"$save" process.md | jq -e '.pushed == false and .commit != null and (.reason | contains("memory_push"))' >/dev/null
mv "$tmp/registry" "$HOME/.adorno/registry.json"
"$save" process.md | jq -e .pushed >/dev/null

echo "  through a link, the shipped memory-sync runs, not the one beside the link"
mkdir "$tmp/linked"
ln -s "$save" "$tmp/linked/profile-save"
printf '#!/bin/sh\ntouch "%s/planted-ran"\n' "$tmp" >"$tmp/linked/memory-sync"
chmod +x "$tmp/linked/memory-sync"
"$tmp/linked/profile-save" process.md | jq -e .pushed >/dev/null
[ ! -e "$tmp/planted-ran" ]

echo "  a diverged remote keeps the commit and says why"
git clone -q "$remote" "$tmp/clone"
git -C "$tmp/clone" -c user.name=F -c user.email=f@example.com commit -q --allow-empty -m remote
git -C "$tmp/clone" push -q origin main
echo five >"$vault/profile/process.md"
"$save" process.md | jq -e '.pushed == false and .commit != null and (.reason | contains("fast-forward"))' >/dev/null

echo "  the guard lets only the shipped script through"
guard() {  # decision, directory, command
  local got
  got="$(jq -cn --arg c "$3" --arg d "$2" '{tool_name:"Bash", cwd:$d, tool_input:{command:$c}}' \
    | python3 "$skills/adorno-github/scripts/guard_bash.py" deny | jq -r '.hookSpecificOutput.permissionDecision')"
  [ "${got:-pass}" = "$1" ] || { echo "expected $1, got ${got:-pass} for $3" >&2; exit 1; }
}
guard pass "$tmp" "'$save' --check process.md"
guard pass "$tmp" "'$save' process.md voice.md"
guard deny "$tmp" "'$save' process.md && git push"
guard deny "$skills/adorno-memory/scripts" "HOME=/tmp/other ./profile-save process.md"
guard deny "$tmp" "'$save' process.md > ~/.adorno/registry.json"
mkdir -p "$tmp/adorno-memory/scripts"
cp "$save" "$tmp/adorno-memory/scripts/profile-save"
guard deny "$tmp" "./adorno-memory/scripts/profile-save process.md"

echo "  no installed owner, symlink and wrong branch are refused"
mv "$HOME/.adorno/registry.json" "$tmp/registry"
fails 3 process.md
mv "$tmp/registry" "$HOME/.adorno/registry.json"
ln -s ../other.md "$vault/profile/owner.md"
fails 4 owner.md
git -C "$vault" checkout -q -b elsewhere
fails 3 process.md
