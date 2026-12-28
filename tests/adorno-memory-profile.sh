#!/usr/bin/env bash
# Invoked by adorno-memory.test.sh. A private registry and local Git repositories only.
set -euo pipefail

save="$(cd "$(dirname "$0")/../src/skills/adorno-memory/scripts" && pwd)/profile-save"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file ADORNO_JOURNAL=0
unset ADORNO_LEVEL ADORNO_DRY_RUN CLAUDE_CODE_SESSION_ID CLAUDE_CONFIG_DIR
vault="$tmp/my vault"
remote="$tmp/remote.git"
mkdir -p "$HOME/.adorno"
cd "$tmp"

fails() {
  local want="$1" rc=0
  shift
  "$save" "$@" >"$tmp/out" 2>"$tmp/err" || rc=$?
  [ "$rc" = "$want" ] && [ ! -s "$tmp/out" ] || { echo "expected exit $want, got $rc: $*" >&2; exit 1; }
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

echo "  symlink and wrong branch are refused"
ln -s ../other.md "$vault/profile/owner.md"
fails 4 owner.md
git -C "$vault" checkout -q -b elsewhere
fails 3 process.md
