#!/usr/bin/env bash
# Tests for the adorno-flow skill's script: the flow of a run drawn from a synthetic journal copied into a throwaway
# home. Usage: tests/adorno-flow.test.sh
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FLOW="$ROOT/src/skills/adorno-flow/scripts/flow.py"
FIX="$ROOT/tests/fixtures/journal"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home"; RUNS="$HOME/.adorno/runs"; mkdir -p "$RUNS/active"
export TZ=UTC
unset CLAUDE_CODE_SESSION_ID
caches="$(find "$ROOT/src/skills" -name __pycache__ | wc -l)"   # other suites may leave some

pass=0 fail=0
ok() { pass=$((pass + 1)); printf '  ok   %s\n' "$1"; }
ko() { fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; [ -z "${2:-}" ] || printf '       %s\n' "$2"; }
# run CODE NAME -- ARGS… — the script's exit code; its stdout in $out
run() {
  local code="$1" name="$2"; shift 3
  out="$("$FLOW" "$@" 2>"$TMP/err" </dev/null)"; got=$?
  if [ "$got" = "$code" ]; then ok "$name"; else ko "$name" "exit $got, want $code: $(tail -c 300 "$TMP/err")"; fi
}
has() { if grep -qF -- "$2" <<<"$out"; then ok "$1"; else ko "$1" "no '$2' in: $(head -c 600 <<<"$out")"; fi; }
lacks() { if grep -qF -- "$2" <<<"$out"; then ko "$1" "'$2' found"; else ok "$1"; fi; }

FB=feature-build-20260101T100000-1000-1
cp -R "$FIX/$FB" "$RUNS/"
J="$RUNS/$FB/events.jsonl"
# what the shared fixture does not hold: a permission refused, a review verdict, a compaction summarizer, a
# self-review whose name is free text
cat >>"$J" <<'EOF'
{"v":1,"t":"2026-01-01T10:13:52.000Z","run":"20260101T100000-1000-1","session":"sess-fixture","actor":"session","parent":null,"type":"self-review","name":"pushed acme/app with ghp_x","fixed":2}
{"v":1,"t":"2026-01-01T10:14:21.000Z","run":"20260101T100000-1000-1","session":"sess-fixture","actor":"session","parent":null,"type":"permission","decision":"deny","tool":"mcp__slack__send_message","input":"{\"channel_id\": \"C0123ABC\", \"text\": \"…\"}","reason":"auto mode"}
{"v":1,"t":"2026-01-01T10:14:38.000Z","run":"20260101T100000-1000-1","session":"sess-fixture","actor":"scripts","parent":null,"type":"message","from":"scripts","to":"session","kind":"verdict","excerpt":"fix","hash":"1717171717171717171717171717171717171717171717171717171717171717","chars":3}
{"v":1,"t":"2026-01-01T10:16:00.000Z","run":"20260101T100000-1000-1","session":"sess-fixture","actor":"agent:asum","parent":"session","type":"agent.return","agent":{"id":"asum","type":""},"excerpt":"<analysis> summary","hash":"1818181818181818181818181818181818181818181818181818181818181818","chars":18}
EOF

echo "ascii"
run 0 "draws a run named by its folder" -- "$FB" --width 260
has "the header: workflow, mode, level, repo, outcome" "workflow:feature:build · draft · L2 · acme/app"
has "the header says how the run ended" "ended: ended"
has "each agent kind is listed with its count" "review:code"
has "the agents' tools are listed" "Read×"
# shellcheck disable=SC1111
has "the owner's prompt" "✍ prompt: “Add pagination to the teams list, 50 per page.”"
has "a question to the owner, and the answer" "❓ question: Validate the plan (2 slices)?"
has "the owner's answer" "✍ answer: Yes"
has "a permission Claude Code asked" "🔐 permission asked: Bash git push origin feat/teams-pagination"
has "a permission auto mode refused, by tool" "🔐 permission denied: slack:send_message"
has "a guard refusal" "🛡 guard refused: gh pr comment 7"
has "an agent starts on its lane" "▶ start core:planner #1"
has "an agent returns with its tools" "◀ core:planner #1 returns"
has "a step of the plan" "step 1 · plan"
has "a fix round" "↻ fix round 1/2"
has "a review verdict, with the merged severities" "⚖ review verdict"
has "a self-review" "self-review agent:feat:back: 1 fixed"
has "a write to GitHub" "⇪"
has "the lanes are drawn" "├"
has "a compaction summarizer is a mark, not an agent" "context compacted"
lacks "a compaction summarizer has no lane" "agent #"
run 0 "a run id finds its folder" -- 20260101T100000-1000-1
has "the same run" "workflow:feature:build"
run 0 "without a run, the most recent journal" --
has "the newest journal" "workflow:feature:build"

echo "until"
run 0 "--until HH:MM: the flow as it stood then" -- "$FB" --until 10:01
has "it says when" "as of 10:01:00"
has "what happened before is drawn" "✍ prompt"
lacks "what happened after is not" "↻ fix round"
has "a run seen before its end was running then" "running then"
OPEN=feature-build-20260102T100000-1001-1   # the same run cut short, as a journal still being written
mkdir -p "$RUNS/$OPEN"; head -n 30 "$J" | sed 's/20260101T100000-1000-1/20260102T100000-1001-1/g' >"$RUNS/$OPEN/events.jsonl"
run 0 "a run without its end and without a grant" -- "$OPEN"
has "it is said never closed" "never closed (its grant expired)"
printf '{"id":"20260102T100000-1001-1","expires":%s}' "$(( $(date +%s) + 3600 ))" >"$RUNS/active/20260102T100000-1001-1.json"
run 0 "the same run, still granted" -- "$OPEN"
has "a run still granted is open" "still open"
has "an agent alive now is still running" "still running"
rm -f "$RUNS/active/20260102T100000-1001-1.json"; rm -rf "${RUNS:?}/$OPEN"
ENDED=feature-build-20260103T100000-1002-1   # the run ended, one agent's return missed by the hooks
mkdir -p "$RUNS/$ENDED"
grep -v '"actor":"agent:a-rerev-2","parent":"session","type":"agent.return"' "$J" \
  | sed 's/20260101T100000-1000-1/20260103T100000-1002-1/g' >"$RUNS/$ENDED/events.jsonl"
run 0 "an ended run with an agent whose return was missed" -- "$ENDED"
has "its agent has no return recorded" "review:code no return recorded"
lacks "it is not said still running" "still running"
run 0 "the same run, cut before its end" -- "$ENDED" --until 10:17:00
has "then, the agent was still running" "still running"
run 0 "the same run in mermaid" -- "$ENDED" --format mermaid
has "mermaid says no return recorded" "no return recorded"
rm -rf "${RUNS:?}/$ENDED"
run 0 "--until an ISO instant" -- "$FB" --until 2026-01-01T10:00:05.000Z
lacks "nothing after it" "▶ start core"
run 1 "nothing recorded by then" -- "$FB" --until 2025-12-31T00:00:00.000Z

echo "narrow terminal"
run 0 "too many lanes for the width: one line per exchange" -- "$FB" --width 60
has "it says why" "one line per exchange"
has "an exchange names both ends" "session → core:planner"

echo "mermaid"
run 0 "a mermaid diagram" -- "$FB" --format mermaid
has "a sequence diagram" "sequenceDiagram"
has "a participant per agent kind" "as review:code"
has "a start, with its model" "->>"
has "a permission, by tool name only" "permission asked: Bash"
has "the owner's prompt, as a kind" ": prompt"
for secret in "Add pagination" "git push" "feat/teams" "acme/app" "Validate the plan" "gh pr comment" "/synthetic" \
              "plan" "50 per page" "C0123ABC" "Yes"; do
  [ "$secret" = "plan" ] && { grep -q "step [0-9]*$" <<<"$out" && ok "a step is its number" || ko "step without its number"; continue; }
  lacks "no free text in mermaid: $secret" "$secret"
done
grep -E ':.*[;#]' <<<"$out" | grep -v '^ *%%' >/dev/null && ko "a label holds mermaid syntax" || ok "no ; or # inside a label"
has "a self-review with an agent id keeps it" "self-review agent:feat:back: 1 fixed"
has "a self-review with free text drops it" "self-review: 2 fixed"
lacks "no free text in mermaid: a self-review name" "ghp_x"
# every line is one of the shapes the script emits, its label made of known tokens only
odd="$(python3 -c '
import re, sys
TOOL = r"[A-Za-z0-9_-]+(:[A-Za-z0-9_-]+)?"
TOOLS = rf"{TOOL}×[0-9]+( {TOOL}×[0-9]+)*( \+[0-9]+)?"
LABEL = "|".join([
    r"prompt|reply|answer|question to you|context compacted|step [0-9]+|fix round [0-9]+/[0-9]+",
    r"start \([a-z0-9.?-]+\)", r"guard (refused|asks you)", rf"permission (asked|denied): {TOOL}",
    rf"returns · (\?|[0-9]+(s|m[0-9]{{2}}|h[0-9]{{2}})) · (no tool|{TOOLS})",
    rf"(still running|no return recorded) · (no tool yet|{TOOLS})", rf"used {TOOLS}",
    r"review verdict (clean|[🔴🟠🟡❓][0-9]+( [🔴🟠🟡❓][0-9]+)*)",
    r"self-review( agent:[a-z]+(:[a-z0-9-]+)?)?: [0-9]+ fixed", r"run ends: [a-z]+", r"[a-z_]+"])
SHAPES = [r"sequenceDiagram", r"    title workflow:[a-z]+:[a-z-]+",
          r"    participant L[0-9]+ as [A-Za-z]+(:[a-z0-9-]+)?",
          rf"    L[0-9]+-?->>L[0-9]+: ({LABEL})", rf"    Note over L[0-9]+(,L[0-9]+)?: ({LABEL})"]
for line in sys.stdin.read().splitlines():
    if not any(re.fullmatch(s, line) for s in SHAPES):
        print(line)
' <<<"$out")"
[ -z "$odd" ] && ok "every mermaid line is a known shape with known tokens" || ko "a mermaid line out of its shapes" "$odd"

echo "usage"
run 2 "an unknown format" -- "$FB" --format svg
run 2 "an --until that does not read" -- "$FB" --until noon
run 2 "an unknown option" -- --colour
run 1 "a run that does not exist" -- nope
before="$(find "$HOME" -type f | wc -l)"; "$FLOW" "$FB" >/dev/null 2>&1; "$FLOW" "$FB" --format mermaid >/dev/null 2>&1
[ "$(find "$HOME" -type f | wc -l)" = "$before" ] && ok "it writes no file" || ko "a file was written"
[ "$(find "$ROOT/src/skills" -name __pycache__ | wc -l)" = "$caches" ] && ok "no bytecode cache left in the skills" \
  || ko "__pycache__ left in src/skills"

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
