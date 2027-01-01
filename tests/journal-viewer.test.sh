#!/usr/bin/env bash
# Tests for the journal viewer (viewer/): what can be checked without a browser, then a keyboard-driven smoke test in
# Chromium (tests/journal-viewer.smoke.py, Playwright) against `kit serve` and synthetic journals.
# No browser on this machine → the smoke test is SKIPPED, visibly (ADORNO_REQUIRE_BROWSER=1 makes that a failure: CI).
# To get the browser once: uv run --script tests/journal-viewer.smoke.py --install
# Usage: tests/journal-viewer.test.sh   (the screenshot goes to $ADORNO_SCREENSHOT, default a temp file that is removed)
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"; SERVER=""; VSERVER=""; ESERVER=""
stop_server() { for s in $SERVER $VSERVER $ESERVER; do kill "$s" 2>/dev/null; wait "$s" 2>/dev/null; done; }
trap 'stop_server; rm -rf "$TMP"' EXIT
if python3 -c 'import yaml' 2>/dev/null; then KIT=(python3 "$ROOT/bin/kit")
elif command -v uv >/dev/null 2>&1; then KIT=("$ROOT/bin/kit")
else echo "needs python3 with PyYAML, or uv" >&2; exit 1; fi

pass=0 fail=0 skip=0
ok() { pass=$((pass + 1)); printf '  ok   %s\n' "$1"; }
ko() { fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; [ -z "${2:-}" ] || printf '       %s\n' "$2"; }

echo "the viewer's files"
V="$ROOT/viewer"
for f in index.html tokens.css viewer.css app.js model.js diagram.js ui.js dom.js home.js theme.js story.js triage.js icons.js shell.js THIRD_PARTY_NOTICES.md fonts/inter-latin-wght-normal.woff2 fonts/OFL.txt; do
  [ -s "$V/$f" ] && ok "viewer/$f" || ko "viewer/$f is missing"
done
[ -s "$V/memory.js" ] && ok "viewer/memory.js, the memory view" || ko "viewer/memory.js is missing"
[ -s "$V/skills.js" ] && ok "viewer/skills.js, the imported skills" || ko "viewer/skills.js is missing"
found="$(grep -n -E '#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|okl(ch|ab)\(|\bl(ab|ch)\(|\bcolor\(|color-mix\(|light-dark\(' "$V"/viewer.css "$V"/*.js "$V"/index.html | grep -v 'location.hash' || true)"
[ -z "$found" ] && ok "colours are written in tokens.css only" || ko "a colour outside tokens.css" "$found"
found="$(grep -rn -E '(^|[^a-z-])--(bg|ink-soft|accent|accent-tint|signal|surface-2|line|line-strong|on-accent)\b|JetBrains' "$V" || true)"
[ -z "$found" ] && ok "the previous token names and JetBrains Mono are gone" || ko "a previous token name or JetBrains is left" "$found"
# the sources are named in the notices and in the one-line headers of tokens.css and icons.js, nowhere else
found="$(grep -rn -I -i -E 'n8n|werk' "$V" | grep -v -E "^$V/THIRD_PARTY_NOTICES.md:|^$V/(tokens.css|icons.js):1:" || true)"
[ -z "$found" ] && head -n 1 "$V/tokens.css" | grep -q 'n8n-io/werk at commit 210d832 (Apache-2.0)' \
  && head -n 1 "$V/icons.js" | grep -q 'Lucide icons (ISC' \
  && grep -q 'commit `210d832`' "$V/THIRD_PARTY_NOTICES.md" && grep -q '^ISC License' "$V/THIRD_PARTY_NOTICES.md" \
  && grep -q 'Copyright 2016 The Inter Project Authors' "$V/THIRD_PARTY_NOTICES.md" \
  && ok "the copied sources are named in viewer/THIRD_PARTY_NOTICES.md and the two headers only" \
  || ko "a source named outside the notices, or a notice missing" "$found"
# the token comparison (tests/journal-viewer.tokens.py), on a synthetic checkout: CI has no copy of the source
SRC="$TMP/source/apps/desktop/src/renderer/src/styles"; mkdir -p "$SRC/themes"
printf ':root {\n  --space-1: 4px;\n}\n' >"$SRC/tokens.css"
printf ":root[data-theme='x'] {\n  --font-mono: ui-monospace,\n    monospace;\n}\n" >"$SRC/themes/n8n.css"
printf ":root[data-theme='x'][data-color-mode='dark'] {\n  --color-ink: #ffffff;\n}\n" >"$SRC/themes/n8n-dark.css"
printf ":root[data-theme='x']:not([data-color-mode='dark']) {\n  --color-ink: oklch(20%% 0 0);\n}\n" >"$SRC/themes/n8n-light.css"
printf ':root { --space-1: 4px; --font-mono: ui-monospace, monospace; --color-ink: #ffffff; --mine: 1px; }\n:root[data-color-mode="light"] { --color-ink: oklch( 20%% 0 0 ); }\n' >"$TMP/same.css"
sed 's/oklch( 20%/oklch( 21%/' "$TMP/same.css" >"$TMP/altered.css"
sed 's/--mine:/--color-mine:/' "$TMP/same.css" >"$TMP/invented.css"
python3 "$ROOT/tests/journal-viewer.tokens.py" "$TMP/source" "$TMP/same.css" >/dev/null \
  && ! python3 "$ROOT/tests/journal-viewer.tokens.py" "$TMP/source" "$TMP/altered.css" >"$TMP/tokens.out" \
  && grep -qx -- '--color-ink · light · oklch( 21% 0 0 ) · oklch(20% 0 0)' "$TMP/tokens.out" \
  && ! python3 "$ROOT/tests/journal-viewer.tokens.py" "$TMP/source" "$TMP/invented.css" >/dev/null \
  && ok "the token comparison passes on equal values, names an altered one and refuses an invented name" \
  || ko "the token comparison script" "$(cat "$TMP/tokens.out" 2>/dev/null)"
found="$(grep -n -E "font-family|font:" "$V"/viewer.css | grep -v 'var(--font' | grep -v 'font: inherit' || true)"
[ -z "$found" ] && ok "fonts are named in tokens.css only" || ko "a font outside tokens.css" "$found"
[ "$(cat "$V"/*.css | grep -c '@font-face')" = 1 ] && grep -q 'url("fonts/inter-latin-wght-normal.woff2")' "$V/tokens.css" \
  && [ "$(head -c 4 "$V/fonts/inter-latin-wght-normal.woff2")" = wOF2 ] && grep -q 'SIL Open Font License, Version 1.1' "$V/fonts/OFL.txt" \
  && ok "one font face, in tokens.css: Inter from viewer/fonts, its OFL-1.1 licence beside it" \
  || ko "the font face, the Inter file or its licence"
found="$(grep -n -E 'https?://' "$V"/*.html "$V"/*.css "$V"/*.js | grep -v 'www.w3.org/2000/svg' || true)"
[ -z "$found" ] && ok "nothing is loaded from elsewhere" || ko "an outside address in the viewer" "$found"
found="$(grep -n -E 'innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(' "$V"/*.js || true)"
[ -z "$found" ] && ok "what a journal holds is never parsed as markup" || ko "markup built from text" "$found"
found="$(grep -n -E '<script(>| [^>]*[^c]>)|<style|\son[a-z]+=|\sstyle=' "$V"/index.html | grep -v -E 'src="(app|theme)\.js"' || true)"
[ -z "$found" ] && ok "no inline script nor style: the content policy holds" || ko "inline script or style" "$found"
found="$(grep -n -i -E '<svg|<img|icon\.svg' "$V"/index.html || true)"
[ -z "$found" ] && grep -q '<link rel="icon" href="data:,">' "$V"/index.html \
  && ok "the page holds no image and no SVG markup, its icon empty data" || ko "an image, SVG markup or an icon in index.html" "$found"

echo "the journals"
RUNS="$TMP/runs"; FIX="$ROOT/tests/fixtures/journal"
F1=feature-build-20260101T100000-1000-1; F2=pr-review-20260101T120000-1001-2; F3=broken-20260101T130000-1002-3; F4=facts-20260101T150000-1003-4
LARGE=feature-build-20260102T090000-2000-9
mkdir -p "$RUNS/$LARGE"
for d in "$F1" "$F2" "$F3" "$F4"; do
  cp -R "$FIX/$d" "$RUNS/$d"
  for f in "$RUNS/$d"/*.jsonl; do sed -e "s|__RUNS__|$RUNS|g" -e "s|__ROOT__|$TMP|g" "$f" >"$f.tmp" && mv "$f.tmp" "$f"; done
done
# the memory view's data: journals citing profile and repository rules, the candidates next to the runs folder (as in ~/.adorno),
# the fixture profile (its voice next to it) and auto-memory, read in place: the server writes nothing
MEMFIX="$ROOT/tests/fixtures/memory"
cp -R "$FIX"/memory-* "$RUNS/"
mkdir -p "$TMP/learn" && cp "$MEMFIX/learn/candidates.json" "$TMP/learn/"
python3 "$FIX/gen-large.py" 10000 >"$RUNS/$LARGE/events.jsonl"
# three runs dated from now (open and live, open and silent, stopped): what the home tells from the clock
RECENT=()
while IFS= read -r d; do RECENT+=("$d"); done < <(python3 "$FIX/gen-recent.py" "$RUNS")
for d in "${RECENT[@]}"; do
  python3 "$ROOT/src/skills/adorno-journal/scripts/journal.py" validate "$RUNS/$d/events.jsonl" >"$TMP/invalid" 2>&1 \
    && ok "a run dated from now, valid against the schema ($d)" || ko "the run $d is not valid" "$(head -3 "$TMP/invalid")"
done
[ "$(wc -l <"$RUNS/$LARGE/events.jsonl")" -gt 9000 ] && ok "a large synthetic journal (thousands of events, 30 agents)" || ko "large journal"
python3 "$ROOT/src/skills/adorno-journal/scripts/journal.py" validate "$RUNS/$LARGE/events.jsonl" >"$TMP/invalid" 2>&1 \
  && ok "... valid against the schema" || ko "the large journal is not valid" "$(head -3 "$TMP/invalid")"

"${KIT[@]}" serve --port 0 --runs "$RUNS" --profile "$MEMFIX/skills/adorno-profile/references" --memory "$MEMFIX/projects" \
  >"$TMP/url" 2>"$TMP/serve.err" & SERVER=$!
tries=0; until [ -s "$TMP/url" ] || [ "$tries" -ge 300 ]; do tries=$((tries + 1)); sleep 0.1; done
URL="$(head -n 1 "$TMP/url" | sed 's|/$||')"
[ -n "$URL" ] && ok "kit serve serves the viewer" || ko "kit serve did not start" "$(cat "$TMP/serve.err")"
[ "$(curl -s -o /dev/null -w '%{http_code}' "$URL/")" = 200 ] && [ "$(curl -s -o /dev/null -w '%{http_code}' "$URL/app.js")" = 200 ] \
  && ok "the page and its scripts are there" || ko "the viewer is not served"
[ "$(curl -s -o /dev/null -w '%{http_code}' "$URL/memory.js")" = 200 ] && [ "$(curl -s "$URL/api/memory" | jq '.profile and (.rules | length) > 0')" = true ] \
  && ok "the memory view and the fixture profile are served" || ko "the memory view or its data is not served"
[ "$(curl -s -o /dev/null -w '%{http_code}' "$URL/skills.js")" = 200 ] && [ "$(curl -s "$URL/api/skills" | jq '(.imports | length) > 0')" = true ] \
  && ok "the skills view and the imports of kit.lock are served" || ko "the skills view or its data is not served"
start="$(python3 -c 'import time; print(int(time.time() * 1000))')"
curl -s "$URL/api/runs/$LARGE" -o "$TMP/large.json"
took=$(( $(python3 -c 'import time; print(int(time.time() * 1000))') - start ))
[ "$(jq '.events | length' "$TMP/large.json")" -gt 9000 ] && ok "the large run is normalized (${took} ms)" || ko "large run not read"

echo "the big volume, on its own server (the counts above unchanged)"
VRUNS="$TMP/volume/runs"; mkdir -p "$VRUNS"
VOL="$(python3 "$FIX/gen-volume.py" "$VRUNS")"
BIG="$(jq -r .big <<<"$VOL")"
python3 "$ROOT/src/skills/adorno-journal/scripts/journal.py" validate "$VRUNS"/*/events.jsonl >"$TMP/invalid" 2>&1 \
  && ok "every generated journal is valid against the schema" || ko "a generated journal is not valid" "$(head -3 "$TMP/invalid")"
[ "$(wc -l <"$VRUNS/$BIG/events.jsonl")" -eq 600 ] && ok "one run of 600 events" || ko "the big run is not 600 events"
"${KIT[@]}" serve --port 0 --runs "$VRUNS" --profile "$MEMFIX/skills/adorno-profile/references" --memory "$MEMFIX/projects" \
  >"$TMP/vurl" 2>"$TMP/vserve.err" & VSERVER=$!
tries=0; until [ -s "$TMP/vurl" ] || [ "$tries" -ge 300 ]; do tries=$((tries + 1)); sleep 0.1; done
VURL="$(head -n 1 "$TMP/vurl" | sed 's|/$||')"
curl -s "$VURL/api/runs" >"$TMP/vruns.json"
# silent as viewer/model.js › liveness tells it: open, no token, its last event an hour old or more
jq -e --argjson want "$VOL" '(.now | sub("\\.[0-9]+Z$"; "Z") | fromdate) as $now
  | [.runs[] | select(.outcome == "open" and ([.tokens[]] | add) == 0)
     | ($now - (.last.t | sub("\\.[0-9]+Z$"; "Z") | fromdate)) | select(. >= 3600)] as $silent
  | (.runs | length) == $want.runs and $want.runs >= 150
    and ($silent | length) == $want.silent and $want.silent > 100
    and ([$silent[] | select(. > 7 * 86400)] | length) == $want.silent_older and $want.silent_older > 0
    and ([.runs[].guard_denied] | add) == $want.refusals_today and $want.refusals_today == 150' "$TMP/vruns.json" >/dev/null \
  && ok "the server lists $(jq '.runs | length' "$TMP/vruns.json") runs, over 100 silent (some past 7 days), 150 guard refusals today" \
  || ko "the volume's runs are not what gen-volume.py wrote" "$VOL"
jq -e --argjson want "$VOL" '(.candidates.items | length) == $want.points and $want.points >= 90
  and ([.candidates.items[] | select(.ready)] | length) == $want.ready and $want.ready > 0' <(curl -s "$VURL/api/memory") >/dev/null \
  && ok "... $(jq .points <<<"$VOL") learn points waiting, $(jq .ready <<<"$VOL") of them ready" || ko "the volume's learn points are not served" "$VOL"
jq -e --argjson want "$VOL" '.runs == $want.usage_runs and .usd == $want.usd_today' <(curl -s "$VURL/api/usage") >/dev/null \
  && ok "... and the usage of $(jq .usage_runs <<<"$VOL") ended runs of today" || ko "the volume's usage is not summed" "$VOL"
jq -e --argjson want "$VOL" '[.runs[] | select(.usd != null)] | length == $want.usage_runs and all(.end != null)
  and (map(.usd) | add) == $want.usd_today' "$TMP/vruns.json" >/dev/null \
  && ok "... the same sum from the cost of each of these runs" || ko "the runs' costs do not add up to the usage report" "$VOL"
[ "$(sed -n 's/^# dependencies = //p' "$ROOT/tests/journal-viewer.smoke.py")" = "$(sed -n 's/^# dependencies = //p' "$ROOT/tests/journal-viewer.capture.py")" ] \
  && ok "the capture script pins the smoke test's Playwright" || ko "the capture script's Playwright pin differs from the smoke test's"

echo "in a browser"
SHOT="${ADORNO_SCREENSHOT:-$TMP/viewer.png}"
if command -v uv >/dev/null 2>&1; then
  uv run --offline --script "$ROOT/tests/journal-viewer.smoke.py" "$URL" "$F1" "$F2" "$LARGE" "${RECENT[0]}" "${RECENT[1]}" "${RECENT[2]}" "$SHOT" >"$TMP/smoke.out" 2>"$TMP/smoke.err"; rc=$?
  cat "$TMP/smoke.out"
  # uv could not even start the script (Playwright is not in its cache, and nothing is downloaded here): no browser.
  # Any other failure, a script that crashes before its first check included, is a failure.
  if [ "$rc" != 0 ] && [ "$rc" != 77 ] && grep -q 'No solution found when resolving script dependencies' "$TMP/smoke.err"; then rc=77; fi
else
  rc=77; echo "uv is not installed" >"$TMP/smoke.err"
fi
case "$rc" in
  0) ok "the browser smoke test passed (screenshot: $SHOT)" ;;
  77)
    if [ "${ADORNO_REQUIRE_BROWSER:-0}" = 1 ]; then
      ko "no browser, and ADORNO_REQUIRE_BROWSER=1" "$(tail -n 3 "$TMP/smoke.err")"
    else
      skip=1
      printf '  SKIP the browser smoke test: no Playwright browser here (%s)\n' "$(tail -n 1 "$TMP/smoke.err")"
      printf '       run once: uv run --script tests/journal-viewer.smoke.py --install\n'
      [ -z "${GITHUB_ACTIONS:-}" ] || echo "::warning title=viewer smoke test skipped::no Playwright browser on this runner: the viewer was not opened in a browser"
    fi ;;
  *) ko "the browser smoke test failed" "$(tail -n 12 "$TMP/smoke.err")" ;;
esac
if [ "$rc" = 0 ]; then   # a browser is here: the volume at 1440x1000, then its captures
  uv run --offline --script "$ROOT/tests/journal-viewer.smoke.py" --volume "$VURL" "$BIG" >"$TMP/volume.out" 2>"$TMP/volume.err" \
    && ok "the volume smoke test passed ($(tail -n 1 "$TMP/volume.out"))" || ko "the volume smoke test failed" "$(grep FAIL "$TMP/volume.out"; tail -n 5 "$TMP/volume.err")"
  # the empty and error states: an empty runs folder and no profile on their own server, the failing requests and the
  # unknown or broken run on the first one
  mkdir -p "$TMP/empty/runs"
  "${KIT[@]}" serve --port 0 --runs "$TMP/empty/runs" --profile "$TMP/empty/no-profile" --memory "$TMP/empty/no-memory" \
    >"$TMP/eurl" 2>"$TMP/eserve.err" & ESERVER=$!
  tries=0; until [ -s "$TMP/eurl" ] || [ "$tries" -ge 300 ]; do tries=$((tries + 1)); sleep 0.1; done
  EURL="$(head -n 1 "$TMP/eurl" | sed 's|/$||')"
  uv run --offline --script "$ROOT/tests/journal-viewer.smoke.py" --states "$URL" "$EURL" "$F3" >"$TMP/states.out" 2>"$TMP/states.err" \
    && ok "the empty and error states, in dark and light ($(tail -n 1 "$TMP/states.out"))" \
    || ko "the empty and error states" "$(grep -A1 FAIL "$TMP/states.out"; tail -n 5 "$TMP/states.err")"
  # a mockup for the home in both modes and one for Story in light only: those three get their side-by-side twin
  mkdir -p "$TMP/mocks" && cp "$SHOT" "$TMP/mocks/home.png" && cp "$SHOT" "$TMP/mocks/story-light.png"
  uv run --offline --script "$ROOT/tests/journal-viewer.capture.py" "$VURL" "$BIG" "$TMP/mocks" "$TMP/captures" >"$TMP/capture.out" 2>"$TMP/capture.err"
  (cd "$TMP/captures" 2>/dev/null && LC_ALL=C ls) >"$TMP/captured"
  [ "$(tr '\n' ' ' <"$TMP/captured")" = "home-dark-vs-mock.png home-dark.png home-light-vs-mock.png home-light.png lanes-dark.png lanes-light.png memory-dark.png memory-light.png mobile-dark.png mobile-light.png skills-dark.png skills-light.png story-dark.png story-light-vs-mock.png story-light.png " ] \
    && ok "the capture script writes home, Story, Lanes, memory, the skills and the mobile home in dark and light, each beside its mockup when given" \
    || ko "the captures are not the ones expected" "$(tr '\n' ' ' <"$TMP/captured"; tail -n 3 "$TMP/capture.err")"
fi

echo
echo "$pass passed, $fail failed$([ "$skip" = 0 ] || echo ", 1 skipped")"
[ "$fail" -eq 0 ]
