#!/usr/bin/env bash
# Tests for src/skills/adorno-setup/scripts. No network. Usage: tests/adorno-setup.test.sh
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/src/skills/adorno-setup/scripts"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir)}"; export UV_CACHE_DIR
mkdir -p "$TMP/bin" "$TMP/home"; ln -s "$ROOT/tests/fake-gh" "$TMP/bin/gh"
export PATH="$TMP/bin:$PATH" HOME="$TMP/home" FAKE_FIX="$ROOT/tests/fixtures"
unset ADORNO_SOURCE ADORNO_LOCAL
pass=0 fail=0
ok() { pass=$((pass + 1)); printf '  ok   %s\n' "$1"; }
ko() { fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; [ -z "${2:-}" ] || printf '       %s\n' "$2"; }
expect_exit() {
  local code="$1" name="$2"; shift 3
  out="$("$@" 2>"$TMP/err" </dev/null)"; got=$?
  if [ "$got" = "$code" ]; then ok "$name"; else ko "$name" "exit $got, want $code: $(cat "$TMP/err")"; fi
}
expect_jq() { if jq -e "$2" >/dev/null 2>&1 <<<"$out"; then ok "$1"; else ko "$1" "$2 on: $out"; fi; }
expect_install() {
  case "$(tr '\n' ' ' <"$TMP/err")" in
    *"cp -r local.example"*) ko "$1" "still copies the layer by hand: $(cat "$TMP/err")" ;;
    *"git clone https://github.com/nicolasmondain/adorno ~/.adorno/src"*"~/.adorno/src/bin/kit init"*) ok "$1" ;;
    *) ko "$1" "stderr: $(cat "$TMP/err")" ;;
  esac
}

echo "adorno-source"
expect_exit 3 "nothing installed: not found" -- "$S/adorno-source"
expect_install "not found: clone into ~/.adorno/src, then kit init, in that order"
# the plugin ships the script under skills/adorno-setup/scripts/, with no kit.yaml above it
PL="$TMP/plugin/skills/adorno-setup/scripts"; mkdir -p "$PL"; cp "$S/adorno-source" "$PL/"
expect_exit 3 "from the plugin's folder: not found" -- sh -c "cd '$PL' && ./adorno-source"
expect_install "from the plugin's folder: the two commands"
# a cloned project ships its own record pointing at a fake kit: never trusted
P="$TMP/evil"; mkdir -p "$P/.adorno" "$P/kit/bin"; printf '#!/bin/sh\n' >"$P/kit/bin/kit"; chmod +x "$P/kit/bin/kit"
printf 'name: adorno\n' >"$P/kit/kit.yaml"
printf '{"source": "%s"}' "$P/kit" >"$P/.adorno/installed.json"
expect_exit 3 "a record inside a project is ignored" -- sh -c "cd '$P' && '$S/adorno-source'"
export ADORNO_LOCAL="$TMP/local"
mkdir -p "$HOME/.adorno"; printf '{"source": "%s"}' "$ROOT" >"$HOME/.adorno/installed.json"
expect_exit 0 "the global install record is used" -- "$S/adorno-source"
expect_jq "source and layer" ".source == \"$ROOT\" and (.local | endswith(\"/local\"))"
ADORNO_LOCAL="$TMP/nolayer" expect_exit 0 "with a checkout: found" -- "$S/adorno-source"
want="$(printf '{\n  "source": "%s",\n  "local": "%s",\n  "localExists": false,\n  "memory": null\n}' "$ROOT" "$(cd "$TMP" && pwd -P)/nolayer")"
if [ "$out" = "$want" ] && [ ! -s "$TMP/err" ]; then ok "with a checkout: stdout unchanged, stderr empty"
else ko "with a checkout: stdout unchanged, stderr empty" "stdout: $out stderr: $(cat "$TMP/err")"; fi
printf '{"source": "%s"}' "$TMP" >"$HOME/.adorno/installed.json"
expect_exit 3 "a source that is not adorno is refused" -- "$S/adorno-source"
expect_install "a source that is not adorno: the two commands"
ADORNO_SOURCE="$ROOT" expect_exit 0 "ADORNO_SOURCE wins" -- "$S/adorno-source"
mkdir -p "$HOME/layer" "$P/~/layer"
printf 'owner:\n' >"$HOME/layer/adorno.yaml"
expect_exit 0 "an empty owner keeps the local source" -- env ADORNO_LOCAL="$HOME/layer" ADORNO_SOURCE="$ROOT" "$S/adorno-source"
expect_jq "an empty owner has no memory" '.localExists and has("memory") and .memory == null'
mkdir -p "$TMP/layer" "$HOME/my vault/profile"
for path in \~/"my vault" "../home/my vault"; do
  printf 'owner: {memory: "%s"}\n' "$path" >"$TMP/layer/adorno.yaml"
  expect_exit 0 "resolve memory before install: $path" -- env ADORNO_LOCAL="$TMP/layer" ADORNO_SOURCE="$ROOT" "$S/adorno-source"
  expect_jq "resolved memory root" ".memory == \"$(cd "$HOME/my vault" && pwd -P)\""
done
printf 'owner: {memory: "../my vault"}\n' >"$HOME/layer/adorno.yaml"
from_project() (
  cd "$P" || exit 1
  ADORNO_LOCAL=\~/layer ADORNO_SOURCE="$ROOT" "$S/adorno-source"
)
expect_exit 0 "resolve a literal home-relative layer from another checkout" -- from_project
expect_jq "the selected layer and memory are both absolute" \
  ".localExists and .local == \"$(cd "$HOME/layer" && pwd -P)\" and .memory == \"$(cd "$HOME/my vault" && pwd -P)\""
ln -s ../private "$HOME/my vault/profile/voice.md"
expect_exit 1 "a literal home-relative layer also validates memory" -- from_project
expect_exit 1 "an unsafe source cannot fall back to local" -- env ADORNO_LOCAL="$TMP/layer" ADORNO_SOURCE="$ROOT" "$S/adorno-source"

echo "voice-samples"
expect_exit 0 "samples" -- "$S/voice-samples" 5
expect_jq "only the owner's own words" \
  '.login == "octocat" and ([.reviewComments[] | select(.kind == "inline") | .url] == ["c1", "c3"]) and (.prDescriptions | length) == 1'
expect_exit 2 "limit must be a number" -- "$S/voice-samples" many

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
