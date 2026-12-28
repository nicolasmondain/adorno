#!/usr/bin/env bash
# Tests for `bin/kit serve` (bin/kit_serve.py): the read-only server of the run journals, against synthetic journals
# copied into a throwaway folder. Needs curl. Usage: tests/kit-serve.test.sh
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"; SERVERS=""
stop_servers() { local p; for p in $SERVERS; do kill "$p" 2>/dev/null; wait "$p" 2>/dev/null; done; }
trap 'stop_servers; rm -rf "$TMP"' EXIT
# python3 with PyYAML runs bin/kit directly; else uv, keeping its real cache (as tests/kit.test.sh)
if python3 -c 'import yaml' 2>/dev/null; then KIT=(python3 "$ROOT/bin/kit")
elif command -v uv >/dev/null 2>&1; then KIT=("$ROOT/bin/kit")
else echo "needs python3 with PyYAML, or uv" >&2; exit 1; fi
command -v curl >/dev/null 2>&1 || { echo "needs curl" >&2; exit 1; }

pass=0 fail=0
ok() { pass=$((pass + 1)); printf '  ok   %s\n' "$1"; }
ko() { fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; [ -z "${2:-}" ] || printf '       %s\n' "$2"; }
expect_exit() {
  local code="$1" name="$2"; shift 3
  out="$("$@" 2>"$TMP/err" </dev/null)"; got=$?
  if [ "$got" = "$code" ]; then ok "$name"; else ko "$name" "exit $got, want $code: $(tail -c 300 "$TMP/err")"; fi
}
expect_jq() { if jq -e "$2" >/dev/null 2>&1 <<<"$out"; then ok "$1"; else ko "$1" "$2 on: $(head -c 400 <<<"$out")"; fi; }
# get PATH [curl options…] — the request as written (no path clean-up); status in $code, body in $out, headers in $TMP/head
get() {
  local path="$1"; shift; : >"$TMP/body"   # a dropped connection leaves no previous answer to read
  code="$(curl -s --path-as-is -o "$TMP/body" -D "$TMP/head" -w '%{http_code}' "$@" "$URL$path")"
  out="$(cat "$TMP/body")"
}
status() { get "$2" "${@:3}"; if [ "$code" = "$1" ]; then ok "$1 · $2"; else ko "$1 · $2" "got $code: $(head -c 200 <<<"$out")"; fi; }
header() { grep -i "^$1:" "$TMP/head" | tr -d '\r' | sed 's/^[^:]*: *//'; }
# the content policy every answer carries, word for word (bin/kit_serve.py › CSP): loosened, it fails here
CSP="default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
# wait_url FILE — the URL a server printed when it started listening
wait_url() {
  local tries=0
  until [ -s "$1" ] || [ "$tries" -ge 300 ]; do tries=$((tries + 1)); sleep 0.1; done
  head -n 1 "$1" | sed 's|/$||'
}

# the synthetic journals, as ~/.adorno/runs would hold them: next to the grants, a run without journal and a link
RUNS="$TMP/runs"; FIX="$ROOT/tests/fixtures/journal"
mkdir -p "$RUNS/active" "$RUNS/no-journal-20260101T090000-1-1" "$TMP/elsewhere"
for d in feature-build-20260101T100000-1000-1 pr-review-20260101T120000-1001-2 broken-20260101T130000-1002-3; do
  cp -R "$FIX/$d" "$RUNS/$d"
  for f in "$RUNS/$d"/*.jsonl; do sed -e "s|__RUNS__|$RUNS|g" -e "s|__ROOT__|$TMP|g" "$f" >"$f.tmp" && mv "$f.tmp" "$f"; done
done
echo '{"id": "x"}' >"$RUNS/active/x.json"; echo '{}' >"$RUNS/active/events.jsonl"
echo 'not a journal' >"$RUNS/no-journal-20260101T090000-1-1/notes.md"
cp -R "$RUNS/broken-20260101T130000-1002-3" "$TMP/elsewhere/linked"; ln -s "$TMP/elsewhere/linked" "$RUNS/linked-20260101T140000-1-1"
WS="$TMP/workspaces/acme__app/pr-7/.agent-run/review-1"; mkdir -p "$WS/reviews"
echo '{"verdict": "fix"}' >"$WS/reviews/merged.json"; echo '{"verdict": "pass"}' >"$WS/reviews/code.json"
F1=feature-build-20260101T100000-1000-1; F2=pr-review-20260101T120000-1001-2; F3=broken-20260101T130000-1002-3
echo 'top secret' >"$TMP/elsewhere/secret.md"; ln -s "$TMP/elsewhere/secret.md" "$RUNS/$F1/leak.md"
echo '<script>1</script>' >"$RUNS/$F1/page.html"; mkdir "$RUNS/$F1/folder.md"
head -c 2200000 /dev/zero >"$RUNS/$F1/huge.log"
touch "$TMP/stamp"; sleep 1

echo "start"
expect_exit 2 "port 8000 is refused" -- "${KIT[@]}" serve --port 8000 --runs "$RUNS"
expect_exit 2 "there is no --host: the server listens on this machine only" -- "${KIT[@]}" serve --host 0.0.0.0 --runs "$RUNS"
"${KIT[@]}" serve --port 0 --runs "$RUNS" >"$TMP/url" 2>"$TMP/serve.err" & SERVERS="$SERVERS $!"
URL="$(wait_url "$TMP/url")"; PORT="${URL##*:}"
case "$URL" in http://127.0.0.1:[0-9]*) ok "prints the address it listens on" ;; *) ko "no address printed" "$(cat "$TMP/serve.err")" ;; esac
expect_exit 1 "a port already taken is said, not worked around" -- "${KIT[@]}" serve --port "$PORT" --runs "$RUNS"
bound="$(python3 - "$PORT" <<'EOF'
import socket, sys
port = int(sys.argv[1])
probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    probe.connect(("192.0.2.1", 9))   # no packet is sent: only asks which address would be used
    address = probe.getsockname()[0]
except OSError:
    address = "127.0.0.1"
if address.startswith("127."):
    print("skip"); sys.exit()
try:
    socket.create_connection((address, port), timeout=3).close()
    print("reachable on " + address)
except OSError:
    print("refused")
EOF
)"
case "$bound" in
  refused) ok "not reachable through the machine's network address" ;;
  skip) printf '  SKIP not reachable through the network address (this machine has none)\n' ;;
  *) ko "listens beyond 127.0.0.1" "$bound" ;;
esac

echo "list"
status 200 /api/runs
expect_jq "the runs that have a journal, newest first; not the grants, a run without journal, a linked folder" \
  '[.runs[].id] == ["'"$F3"'", "'"$F2"'", "'"$F1"'"]'
expect_jq "a run: what it was, how long, what it cost" \
  '.runs[2] | .run == "20260101T100000-1000-1" and .workflow == "workflow:feature:build" and .mode == "draft" and .level == "L2" and .repos == ["acme/app"]
   and .start == "2026-01-01T10:00:00.000Z" and .end == "2026-01-01T10:17:10.100Z" and .duration_ms == 1030100 and .outcome == "ended"
   and .agents == 9 and .events == 87 and .bad_lines == 0 and .tokens == {"in": 32900, "out": 5930, "cache_read": 39300, "cache_write": 51800} and .size > 0'
expect_jq "a run still open, its transcripts' turns counted with the rest" \
  '.runs[1] | .outcome == "open" and .end == null and .agents == 3 and .events == 13 and .tokens.in == 2500'
expect_jq "a damaged journal is listed, its unreadable lines counted" '.runs[0] | .bad_lines == 1 and .events == 2 and .workflow == null and .outcome == "open"'
expect_jq "the server's own instant, in UTC: what is live or silent is told when drawn, never cached in a summary" \
  '(.now | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\\.[0-9]{3}Z$")) and ((.now | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601) - now | fabs) < 60
   and all(.runs[]; has("now") | not)'
expect_jq "what the home needs of a run: its last event before run.end, the guard's refusals (not its questions), its agents by name, no PR for a branch push" \
  '.runs[2] | .last == {t: "2026-01-01T10:17:09.000Z", label: "main session to You: reply"} and .guard_denied == 1 and .pr == null
   and .agent_names == ["core-planner", "feat-back", "fix-patch", "review-code", "review-ponytail", "review-security"]'
expect_jq "... an agent without a recorded type has no name, the last event reads as in the run view" \
  '.runs[1] | .last == {t: "2026-01-01T12:00:40.000Z", label: "review-code returns"} and .guard_denied == 0 and .pr == null
   and .agent_names == ["review-code", "review-security"]'
expect_jq "... a run without agents" '.runs[0] | .agent_names == [] and .guard_denied == 0 and .pr == null and .last.t == "2026-01-01T13:00:05.000Z"'
printf '%s\n' '{"v":1,"t":"2026-01-01T13:00:09.000Z","run":"20260101T130000-1002-3","session":"sess-f3","actor":"session","parent":null,"type":"github","action":"ready_pr","target":"acme/app#7"}' >>"$RUNS/$F3/events.jsonl"
get /api/runs; expect_jq "a journal that grew is read again" '.runs[0].events == 3'
expect_jq "... the PR its GitHub event names" \
  '.runs[0] | .pr == {repo: "acme/app", number: 7, url: "https://github.com/acme/app/pull/7"} and .last == {t: "2026-01-01T13:00:09.000Z", label: "GitHub ready_pr: acme/app#7"}'
printf '%s\n' '{"v":1,"t":"2026-01-01T13:00:10.000Z","run":"20260101T130000-1002-3","session":"sess-f3","actor":[],"parent":null,"type":"tool.call","tool":"Bash"}' >>"$RUNS/$F3/events.jsonl"
status 200 /api/runs
expect_jq "... and an event whose actor is not a name counts as unreadable, the list still served" \
  '.runs[0] | .bad_lines == 2 and .events == 3 and .last.t == "2026-01-01T13:00:09.000Z"'
mkdir -p "$TMP/bare/empty" "$TMP/bare/ended"; : >"$TMP/bare/empty/events.jsonl"
printf '%s\n' '{"v":1,"t":"2026-01-01T09:00:00.000Z","run":"20260101T090000-1-1","session":"s","actor":"session","parent":null,"type":"run.end","outcome":"stopped"}' \
  >"$TMP/bare/ended/events.jsonl"
out="$(python3 -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import kit_serve
print(json.dumps([kit_serve.summarize(n, sys.argv[2] + "/" + n) for n in ("empty", "ended")]))' "$ROOT/bin" "$TMP/bare")"
expect_jq "a run with nothing to tell last (an empty journal, or run.end alone) has no last event, no refusal, no agent" \
  'map([.last, .guard_denied, .agent_names, .outcome]) == [[null, 0, [], "open"], [null, 0, [], "stopped"]]'

got="$(python3 -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import kit_serve
gh = lambda **f: dict(type="github", **f)
print(json.dumps([kit_serve.pr_of(e) for e in (
    [gh(action="open_pr", target="acme/app@feat/x", url="https://github.com/acme/app/pull/12")],
    [gh(action="review", target="acme/app#3", url="https://github.com/acme/app/pull/3#pullrequestreview-9"), gh(action="ready_pr", target="acme/lib#40")],
    [gh(action="push", target="acme/app@feat/x"), gh(action="ci_rerun", target="acme/app run 77"), {"type": "tool.call", "url": "https://github.com/acme/app/pull/5"}],
    [gh(action="review", url="https://github.com/ac\"me/app/pull/6"), gh(action="review", url="https://github.com/acme/a?p=1/pull/6"), gh(action="ready_pr", target="acme/<b>#8")])]))' "$ROOT/bin")"
[ "$got" = '[{"repo": "acme/app", "number": 12, "url": "https://github.com/acme/app/pull/12"}, {"repo": "acme/lib", "number": 40, "url": "https://github.com/acme/lib/pull/40"}, null, null]' ] \
  && ok "a PR from its URL or its target, the last one named; a branch push, a CI rerun, another event or an owner/repo GitHub could not name names none" || ko "the PR of a run" "$got"
got="$(python3 -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import kit_serve
gh = lambda **f: dict(type="github", **f)
print(json.dumps([kit_serve.branch_of(e) for e in (
    [gh(action="push", target="acme/app@feat/x"), gh(action="open_pr", target="acme/app@fix/y-2", url="https://github.com/acme/app/pull/12"), gh(action="ready_pr", target="acme/app#12")],
    [gh(action="review", target="acme/app#3"), gh(action="ci_rerun", target="acme/app run 77"), {"type": "tool.call", "target": "acme/app@feat/z"}],
    [gh(action="push", target="acme/app@feat/a b"), gh(action="push", target="acme/<b>@feat/c"), gh(action="push", target="acme/app@")])]))' "$ROOT/bin")"
[ "$got" = '["fix/y-2", null, null]' ] \
  && ok "a branch from an owner/repo@branch target, the last one named; a PR, a CI rerun, another event or a target git could not name names none" || ko "the branch of a run" "$got"

echo "a run's branch and cost"
status 200 /api/runs
expect_jq "the branch its GitHub events name; none without an owner/repo@branch target" \
  '[.runs[].branch] == [null, null, "feat/teams-pagination"]'
expect_jq "no usage.json: no cost, never 0" '[.runs[].usd] == [null, null, null]'
status 200 "/api/runs/$F1"
expect_jq "... one run has them too" '.branch == "feat/teams-pagination" and .usd == null'
status 200 "/api/runs/$F2"
expect_jq "... and a run without a branch" '.branch == null and .usd == null'
priced='{"source":"claude-code","session":"sess-fixture","started":"2026-01-01T10:00:00Z","ended":"2026-01-01T10:17:10Z",
  "session_usage":{"messages":2,"models":{"claude-sonnet-5-5":{"input":10,"cache_write":0,"cache_read":0,"output":5,"total":15,"usd":0.75}}},
  "agents":[],"totals":{"agents":0,"messages":2,"usd":0.75,"models":{}},"unpriced":[]}'
echo "$priced" >"$RUNS/$F1/usage.json"   # after the journal's last write: the list's cached summary must not hide it
status 200 /api/runs
expect_jq "a usage.json that lands after the journal: its cost, priced as /api/usage prices it" '[.runs[].usd] == [null, null, 0.75]'
listed="$out"; status 200 /api/usage
jq -en --argjson runs "$listed" --argjson usage "$out" '($runs.runs | map(.usd // 0) | add) == $usage.usd and $usage.runs == 1' >/dev/null \
  && ok "... the runs' costs add up to the usage report's" || ko "a run's cost differs from the usage report" "$(head -c 300 <<<"$out")"
status 200 "/api/runs/$F1"
expect_jq "... one run has it too" '.usd == 0.75'
jq '.unpriced = ["acme-model"]' <<<"$priced" >"$RUNS/$F1/usage.json"
status 200 /api/runs
expect_jq "an unpriced model: no cost, never 0" '.runs[2].usd == null'
echo '{"source":"unavailable","session":"sess-fixture","started":"2026-01-01T10:00:00Z"}' >"$RUNS/$F1/usage.json"
status 200 /api/runs
expect_jq "usage not measured: no cost" '.runs[2].usd == null'
echo '{"totals":{"usd":1}}' >"$RUNS/$F1/usage.json"
status 200 /api/runs
expect_jq "a usage.json that does not read: the runs still served, no cost" '[.runs[].usd] == [null, null, null] and .runs[2].branch == "feat/teams-pagination"'
grep -q 'kit serve: usage: invalid usage.json' "$TMP/serve.err" && ok "... and the cause in the server's log" || ko "a usage.json that does not read is not logged" "$(cat "$TMP/serve.err")"
rm "$RUNS/$F1/usage.json"

echo "read"
status 200 "/api/runs/$F1"
expect_jq "events in order, numbered, in milliseconds from the start" \
  '.t0 == "2026-01-01T10:00:00.000Z" and .duration_ms == 1030100 and (.events | length) == 80 and ([.events[].i] == [range(0; 80)])
   and ([.events[].t] | . == sort) and ([.events[].u] | . == sort) and .open == false and .outcome == "ended"'
expect_jq "lanes: you, the session, each agent in spawn order, scripts, the guard, GitHub" \
  '[.lanes[].id] == ["you", "session", "agent:a-plan", "agent:a-build", "agent:a-rev-code", "agent:a-rev-sec", "agent:a-rev-pony",
                     "agent:a-fix-1", "agent:a-rerev-1", "agent:a-fix-2", "agent:a-rerev-2", "scripts", "guard", "github"]'
expect_jq "an agent's lane: what it is, its model (from its Agent call), when it lived" \
  '.lanes[2] | .label == "core-planner" and .agent == "adorno-agent-core-planner" and .instance == "a-plan" and .parent == "session"
   and .model == "claude-fable-5-1" and (has("tier") | not) and .start == 9000 and .end == 60000 and .orphan == false'
expect_jq "what each agent wrote, from its own Write and Edit calls: once each, in order, openable when the run's folders hold it" \
  '(.lanes | map(select(.kind == "agent") | {key: .instance, value: .wrote}) | from_entries) as $w
   | $w["a-plan"] == [{"path": "'"$RUNS/$F1"'/plan.md", "file": "plan.md"}]
   and $w["a-rev-sec"] == [{"path": "'"$RUNS/$F1"'/reviews/security.json", "file": "reviews/security.json"}]
   and $w["a-rev-code"] == [{"path": "'"$RUNS/$F1"'/reviews/code.json", "file": null}]
   and $w["a-build"] == [{"path": "/synthetic/app/src/teams/list.ts", "file": null}]
   and ([.lanes[] | select(.kind != "agent") | has("wrote")] | any | not)'
expect_jq "an agent's return no longer carries a file" 'all(.events[] | select(.type == "agent.return"); (.d | has("file") | not) and (.label | endswith(" returns")))'
expect_jq "the session's model is the one of its turns" '.lanes[1].model == "claude-sonnet-5-5"'
expect_jq "every arrow goes from a lane to a lane" \
  '([.lanes[].id]) as $l | all(.events[]; (.from | IN($l[])) and (.to == null or (.to | IN($l[]))))'
expect_jq "who talks to whom: a spawn, a return, a script, a refusal, a write, a question and its answer" \
  'any(.events[]; .type == "agent.spawn" and .from == "session" and .to == "agent:a-plan")
   and any(.events[]; .type == "agent.return" and .from == "agent:a-plan" and .to == "session")
   and any(.events[]; .type == "script.call" and .from == "session" and .to == "scripts" and .d.script == "pr-open" and .d.exit == 5)
   and any(.events[]; .type == "guard" and .from == "agent:a-rev-sec" and .to == "guard" and .d.decision == "deny")
   and any(.events[]; .type == "github" and .to == "github")
   and any(.events[]; .type == "checkpoint" and .from == "session" and .to == "you" and .t == 61000)
   and any(.events[]; .type == "answer" and .from == "you" and .to == "session" and .t == 781000 and .d.answer == "Yes")'
expect_jq "each event has a sentence to read" 'all(.events[]; (.label | type) == "string" and (.label | length) > 3)
   and any(.events[]; .label == "main session starts core-planner") and any(.events[]; .label == "guard deny: gh pr comment 7 --body looks-fine")'
expect_jq "the plan's steps, as the session marked them" \
  '[.steps[] | [.index, .name, .source]] == [[1, "plan", "journal"], [2, "build", "journal"], [3, "review", "journal"]] and .steps[0].start == 8000 and .steps[0].end == 60500'
expect_jq "the fix rounds, with their cap and the agents started inside" \
  '[.rounds[] | [.round, .cap, .lanes]] == [[1, 2, ["agent:a-fix-1", "agent:a-rerev-1"]], [2, 2, ["agent:a-fix-2", "agent:a-rerev-2"]]]
   and .rounds[0].start == 879000 and .rounds[0].end == 949000 and .rounds[1].end == 1019000 and .rounds[0].reason == "1 major"'
expect_jq "steps and rounds are not marks of their own" 'all(.events[]; .type != "loop" and (.type | startswith("step.") | not)) and .totals.counts.loop == 2'
expect_jq "a self-review is a mark of the session, counted, read with its agent and its count" \
  '.totals.counts["self-review"] == 1
   and any(.events[]; .type == "self-review" and .from == "session" and .to == null and .label == "agent:feat:back self-review: 1 fixed")'
expect_jq "each agent lane's recorded facts: its fix round, its produced findings by severity, its self-review; none recorded, no key" \
  '[.lanes[] | select(.kind == "agent") | [.instance, .facts]] == [["a-plan", {}], ["a-build", {"self_review_fixed": 1}],
     ["a-rev-code", {"findings": {"major": 1}}], ["a-rev-sec", {"findings": {"major": 1}}], ["a-rev-pony", {"findings": {"minor": 1}}],
     ["a-fix-1", {"round": 1}], ["a-rerev-1", {"round": 1}], ["a-fix-2", {"round": 2}], ["a-rerev-2", {"round": 2}]]
   and ([.lanes[] | select(.kind != "agent") | has("facts")] | any | not)'
expect_jq "tokens: per lane and per model, adding up to the total" \
  '.totals.tokens == {"in": 32900, "out": 5930, "cache_read": 39300, "cache_write": 51800}
   and ([.totals.by_lane[].in] | add) == 32900 and ([.totals.by_model[].out] | add) == 5930 and (.totals.by_model | keys | length) == 3
   and .totals.by_lane.session.in == 2800 and .totals.by_lane["agent:a-plan"].cache_read == 9200'
expect_jq "waiting for the owner is idle time: 12 minutes drawn as 5 seconds, marked as a gap" \
  '.time.gap_ms == 5000 and any(.time.segments[]; .gap and .t0 == 61000 and .t1 == 782000 and (.u1 - .u0) == 5000)'
expect_jq "the time map is continuous and increasing, activity keeps its length" \
  '.time.segments as $s | all(range(1; $s | length); $s[.].t0 == $s[. - 1].t1 and $s[.].u0 == $s[. - 1].u1)
   and all($s[]; .gap or (.u1 - .u0) == (.t1 - .t0) or (.t1 - .t0) <= 5000) and $s[-1].t1 == 1030100 and .time.width == $s[-1].u1 and .time.width < 1030100'
expect_jq "the files of the run that can be opened" '[.files[].path] | sort == ["plan.md", "reviews/security.json", "status.md"]'
out="$(python3 -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import kit_serve
print(json.dumps(kit_serve.normalize("facts", sys.argv[2])))' "$ROOT/bin" "$FIX/facts-20260101T150000-1003-4")"
expect_jq "a finding or a self-review goes to the last lane of its agent started before it, a panel run's only on its model (@opus, a second run @opus-2: claude-opus-…; @sonnet with no sonnet lane, a runner @astra: none); merged findings are not counted; a recorded 0 stays" \
  '[.lanes[] | select(.kind == "agent") | [.instance, .facts]] == [["a-fix", {"self_review_fixed": 2}],
     ["a-rev", {"findings": {"major": 2, "minor": 1}}], ["a-fix-2", {"round": 1, "self_review_fixed": 0}], ["a-rerev", {"round": 1, "findings": {"minor": 1, "major": 1}}]]'
expect_jq "story: each review with its fix round, its merged verdict and its merged findings by severity" \
  '.story.reviews == [{t: 41100, verdict: "fix", findings: {major: 2}}, {t: 66100, round: 1, verdict: "block", findings: {blocker: 1, major: 1, minor: 1}}]'
expect_jq "... the outcome: the PR, the findings agent:adorno decided, those the last review left, the tokens" \
  '.story.outcome == {pr: {repo: "acme/app", number: 21, url: "https://github.com/acme/app/pull/21"},
     findings: {decided: {major: 2, minor: 1}, left: {blocker: 1, major: 1, minor: 1}}, tokens: {in: 2000, out: 450, cache_read: 4000, cache_write: 500}}'
expect_jq "... the rule ids its produced and decided findings cite" \
  '.story.rules_cited == ["engineering-scale#tenant-key-first", "personality#opinion-after-the-source", "process#proof-before-merge"]'
mkdir -p "$TMP/verdicts"
python3 - "$TMP/verdicts/events.jsonl" <<'PY'
import json, sys
def ev(t, **f): return dict(v=1, t=f"2026-01-01T09:00:0{t}.000Z", run="20260101T090000-1-1", session="s", actor="session", parent=None, **f)
verdict = lambda t, text: ev(t, type="message", excerpt=text, hash="0" * 64, chars=len(text), **{"from": "scripts", "to": "session", "kind": "verdict"})
open(sys.argv[1], "w").writelines(json.dumps(e) + "\n" for e in (verdict(1, "pass (1 review): no finding"), verdict(2, "[REDACTED] (2 reviews)")))
PY
out="$(python3 -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import kit_serve
print(json.dumps(kit_serve.normalize("verdicts", sys.argv[2])))' "$ROOT/bin" "$TMP/verdicts")"
expect_jq "a verdict alone is a review with no finding; one that does not read as pass, fix or block has no verdict; no agent, no turn: no share, no tokens" \
  '.story == {reviews: [{t: 0, verdict: "pass", findings: {}}, {t: 1000, findings: {}}], outcome: {findings: {left: {}}}}'
mkdir -p "$TMP/rounds"
python3 - "$TMP/rounds/events.jsonl" <<'PY'
import json, sys
def ev(t, **f): return dict(v=1, t=f"2026-01-01T09:00:0{t}.000Z", run="20260101T090000-1-1", session="s", actor="session", parent=None, **f)
verdict = lambda t: ev(t, type="message", excerpt="fix (1 review)", hash="0" * 64, chars=14, **{"from": "scripts", "to": "session", "kind": "verdict"})
open(sys.argv[1], "w").writelines(json.dumps(e) + "\n" for e in (verdict(1), ev(2, type="loop", round=1, cap=2), verdict(3), verdict(4)))
PY
out="$(python3 -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import kit_serve
print(json.dumps(kit_serve.normalize("rounds", sys.argv[2])))' "$ROOT/bin" "$TMP/rounds")"
expect_jq "a fix round is the round of the review that follows it only, not of every later one" \
  '[.story.reviews[] | .round] == [null, 1, null]'
out="$(python3 -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import kit_serve
print(json.dumps(kit_serve.step_index([{"index": 1, "start": 0, "end": 100}, {"index": 2, "start": 10, "end": 20}], [5, 15, 50, 200])))' "$ROOT/bin")"
expect_jq "a time in a step inside another is the inner one, and back in the outer once it ends; after both, none" '. == [1, 2, 1, null]'
status 200 "/api/runs/$F1"
expect_jq "each event names the step it happened in, the latest started that holds it; outside every step, no key" \
  '.steps as $s | all(.events[]; .t as $t | [$s[] | select(.start <= $t and $t <= .end)] as $in
     | if has("step") then ($in | max_by(.start).index) == .step else $in == [] end)
   and ([.events[] | select(has("step")) | .step] | unique) == [1, 2, 3] and any(.events[]; has("step") | not)'
expect_jq "story: a review without a recorded verdict has none; a review followed by a fix round left nothing known" \
  '.story.reviews == [{t: 877100, findings: {major: 1, minor: 1, question: 1}}, {t: 926100, round: 1, findings: {minor: 1}}]
   and .story.outcome == {tokens: .totals.tokens} and (.story | has("rules_cited") | not)'
expect_jq "... where the time went: each agent's share of the agents' time, the largest first, adding up to it" \
  '([.lanes[] | select(.kind == "agent") | .end - .start] | add) as $all | .story.time_share as $ts
   | ([$ts[].ms] | add) == $all and (([$ts[].share] | add) - 1 | fabs) < 1e-9 and ([$ts[].ms] | . == (sort | reverse))
   and ([$ts[].agent] | sort) == ["core-planner", "feat-back", "fix-patch", "review-code", "review-ponytail", "review-security"]
   and ($ts[] | select(.agent == "review-code") | .ms) == ([.lanes[] | select(.label == "review-code") | .end - .start] | add)'
status 200 "/api/runs/$F2"
expect_jq "an open run: both files read together, an agent without spawn kept apart, one still running" \
  '.open and (.events | length) == 13 and ([.lanes[] | select(.kind == "agent") | [.id, .orphan]] == [["agent:r1", false], ["agent:r2", false], ["agent:zz", true]])
   and (.lanes[] | select(.id == "agent:r1") | .model == "claude-opus-5-5" and .end == 40000) and (.lanes[] | select(.id == "agent:r2") | .end == .start + 34000)'
expect_jq "without marked steps, phases are derived from the delegations and say so" '(.steps | length) == 1 and .steps[0].source == "derived" and .rounds == []'
expect_jq "the files of its .agent-run folder" '[.files[].path] == ["reviews/code.json", "reviews/merged.json"]'
expect_jq "a file an agent wrote in the run's .agent-run folder can be opened" \
  '(.lanes[] | select(.id == "agent:r1") | .wrote) == [{"path": "'"$TMP"'/workspaces/acme__app/pr-7/.agent-run/review-1/reviews/code.json", "file": "reviews/code.json"}]
   and all(.lanes[] | select(.id == "agent:r2" or .id == "agent:zz"); .wrote == [])'
printf '%s\n' '{"v":1,"t":"2026-01-01T12:00:39.500Z","run":"20260101T120000-1001-2","session":"sess-f2","actor":"agent:r1","parent":"session","type":"tool.call","tool":"Edit","input":"'"$TMP"'/workspaces/acme__app/pr-7/src/failed.ts","dur":3,"error":true,"excerpt":"old_string not found","hash":"0000000000000000000000000000000000000000000000000000000000000000","chars":20}' >>"$RUNS/$F2/events.jsonl"
get "/api/runs/$F2"
expect_jq "a failed Edit is not a file the agent wrote" \
  '(.events | length) == 14 and ([.lanes[] | select(.id == "agent:r1") | .wrote[].path] == ["'"$TMP"'/workspaces/acme__app/pr-7/.agent-run/review-1/reviews/code.json"])'
status 200 "/api/runs/$F3"
expect_jq "a damaged journal still reads: what is unknown is kept as a mark" \
  '.bad_lines == 2 and .workflow == null and any(.events[]; .type == "future.thing" and .from == "session" and .to == null)'
# phases and lane groups (A13, A14 of the viewer's design)
status 200 "/api/runs/$F1"
expect_jq "a marked run keeps its steps; each lane has the group of its role" \
  '(.steps | map(.source) | unique) == ["journal"] and ([.lanes[] | [.id, .group]] == [["you", "session"], ["session", "session"],
     ["agent:a-plan", "framing"], ["agent:a-build", "build"], ["agent:a-rev-code", "review"], ["agent:a-rev-sec", "review"],
     ["agent:a-rev-pony", "review"], ["agent:a-fix-1", "fix-decide"], ["agent:a-rerev-1", "review"], ["agent:a-fix-2", "fix-decide"],
     ["agent:a-rerev-2", "review"], ["scripts", "system"], ["guard", "system"], ["github", "system"]])'
expect_jq "the run says its PR and its guard refusals, as the list does" '.pr == null and .guard_denied == 1'
status 200 "/api/runs/$F2"
expect_jq "an agent of no known type is in the group other; its phases are those with evidence" \
  '(.lanes[] | select(.id == "agent:zz") | .group) == "other" and [.steps[] | [.index, .name, .source, .start, .end]] == [[1, "Review", "derived", 5000, 40000]]'
mkdir -p "$TMP/unmarked"
python3 - "$RUNS/$F1/events.jsonl" "$TMP/unmarked/events.jsonl" <<'PY'
import json, sys
events = [e for e in map(json.loads, open(sys.argv[1])) if not e["type"].startswith("step.")]
def ev(t, **f): return dict(v=1, t=f"2026-01-01T10:{t}.000Z", run="20260101T100000-1000-1", session="sess-fixture", parent=None, **f)
events += [ev("16:40", actor="session", type="agent.spawn", agent={"id": "a-dec", "type": "adorno"}),
           ev("16:45", actor="session", type="agent.spawn", agent={"id": "a-gp", "type": "general-purpose"}),
           ev("16:46", actor="agent:a-gp", type="agent.return", agent={"id": "a-gp", "type": "general-purpose"}),
           ev("16:50", actor="agent:a-dec", type="agent.return", agent={"id": "a-dec", "type": "adorno"}),
           ev("17:06", actor="session", type="github", action="ready_pr", target="acme/app#12")]
events.sort(key=lambda e: e["t"])
open(sys.argv[2], "w").write("".join(json.dumps(e) + "\n" for e in events))
PY
out="$(python3 -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import kit_serve
print(json.dumps(kit_serve.normalize("unmarked", sys.argv[2])))' "$ROOT/bin" "$TMP/unmarked")"
expect_jq "an unmarked run: the phases of its agents' families in order, derived, Ship for the GitHub writes after the last agent" \
  '[.steps[] | [.index, .name, .source, .start, .end]] == [[1, "Frame", "derived", 9000, 60000], [2, "Build", "derived", 783000, 831000],
     [3, "Review", "derived", 837000, 994000], [4, "Fix", "derived", 880000, 969000], [5, "Decide", "derived", 1000000, 1010000],
     [6, "Ship", "derived", 1023000, 1026000]]'
expect_jq "... agent:adorno decides, an unknown type is other" \
  '([.lanes[] | select(.id == "agent:a-dec" or .id == "agent:a-gp") | .group]) == ["fix-decide", "other"] and .pr.number == 12'
got="$(python3 -B -c 'import json, sys; sys.path.insert(0, sys.argv[1]); import kit_serve
print(json.dumps(kit_serve.phases_of([{"id": "b", "agent": "adorno:adorno-agent-fix-patch", "start": 5}, {"id": "x", "agent": None, "start": 9}])))' "$ROOT/bin")"
[ "$got" = '{"b": "Build"}' ] && ok "without a review agent a committing family builds, a plugin type included; no type, no phase" || ko "phases without review" "$got"
status 200 "/api/runs/$F3"
expect_jq "a run without agents: its GitHub writes are Ship" '[.steps[] | [.name, .source]] == [["Ship", "derived"]] and .pr.number == 7'

for bad in nope active .. %2e%2e "$F1/../$F2" linked-20260101T140000-1-1 no-journal-20260101T090000-1-1; do status 404 "/api/runs/$bad"; done

echo "file"
status 200 "/api/runs/$F1/file?path=plan.md"
[ "$(header content-type)" = "text/plain; charset=utf-8" ] && [ "$(header x-content-type-options)" = "nosniff" ] && grep -q "paginate the teams list" "$TMP/body" \
  && ok "a file of the run, as plain text" || ko "plan.md" "$(header content-type)"
status 200 "/api/runs/$F1/file?path=reviews/security.json"
[ "$(header content-type)" = "application/json; charset=utf-8" ] && ok "json as json" || ko "json content type"
status 200 "/api/runs/$F2/file?path=reviews/merged.json"
for bad in "path=../$F2/events.jsonl" "path=..%2f$F2%2fevents.jsonl" "path=reviews/../../$F2/events.jsonl" "path=$RUNS/$F1/plan.md" "path=" "path=plan.md%00.md" \
           "path=leak.md" "path=page.html" "path=folder.md" "path=missing.md" "x=1"; do
  status 404 "/api/runs/$F1/file?$bad"
done
get "/api/runs/$F1/file?path=leak.md"
grep -q "top secret" "$TMP/body" && ko "a link leaving the run folder was followed" || ok "a link leaving the run folder is not followed"
status 413 "/api/runs/$F1/file?path=huge.log"
sed "s|/.agent-run/review-1|/review-1|" "$RUNS/$F2/events.jsonl" >"$RUNS/$F2/events.tmp" && mv "$RUNS/$F2/events.tmp" "$RUNS/$F2/events.jsonl"
mkdir -p "$TMP/workspaces/acme__app/pr-7/review-1/reviews"; echo '{}' >"$TMP/workspaces/acme__app/pr-7/review-1/reviews/merged.json"
status 404 "/api/runs/$F2/file?path=reviews/merged.json"
get "/api/runs/$F2"; expect_jq "a run folder that is not an .agent-run folder is never read" '.files == [] and (.lanes[] | select(.id == "agent:r1") | .wrote[0].file) == null'

echo "requests"
status 403 /api/runs -H "Host: evil.test"
status 403 /api/runs -H "Host: 127.0.0.1:1"
status 200 /api/runs -H "Host: localhost:$PORT"
status 200 /fonts/inter-latin-wght-normal.woff2; [ "$(header content-type)" = "font/woff2" ] && cmp -s "$TMP/body" "$ROOT/viewer/fonts/inter-latin-wght-normal.woff2" \
  && ok "the viewer's Inter, served from viewer/fonts as font/woff2" || ko "the Inter font's type or body"
for verb in POST PUT DELETE PATCH OPTIONS; do
  for p in /api/runs "/api/runs/$F1" "/api/runs/$F1/file?path=plan.md" / /fonts/inter-latin-wght-normal.woff2; do status 405 "$p" -X "$verb"; done
done
get /api/runs -H "Origin: http://evil.test"
[ -z "$(header access-control-allow-origin)" ] && ok "no CORS header, whoever asks" || ko "CORS header sent"
[ "$(header cache-control)" = "no-store" ] && [ "$(header referrer-policy)" = "no-referrer" ] && [ "$(header content-security-policy)" = "$CSP" ] \
  && ok "nothing is cached, nothing leaks through a referrer, nothing loads from elsewhere" || ko "response headers"
got="$(curl -s --head -o /dev/null -w '%{http_code} %{size_download}' "$URL/api/runs")"
[ "$got" = "200 0" ] && ok "HEAD answers without a body" || ko "HEAD" "$got"
status 404 "/api/runs/$F1/nope"
status 404 /../bin/kit
status 404 /api
get "/api/runs/$F1/file?path=../x.md"; grep -q "x.md" "$TMP/body" && ko "an error echoes what was asked" || ok "an error never echoes what was asked"

echo "the viewer's files"
mkdir -p "$TMP/viewer/fonts"; echo '<!doctype html><title>t</title>' >"$TMP/viewer/index.html"; echo 'body{}' >"$TMP/viewer/a.css"
echo 'export {}' >"$TMP/viewer/app.js"; echo 'x' >"$TMP/viewer/fonts/f.woff2"; echo 'hidden' >"$TMP/viewer/.env"
ln -s "$TMP/elsewhere/secret.md" "$TMP/viewer/linked.txt"
python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import kit_serve; sys.exit(kit_serve.serve(0, sys.argv[2], sys.argv[3]))' \
  "$ROOT/bin" "$RUNS" "$TMP/viewer" >"$TMP/url2" 2>"$TMP/serve2.err" & SERVERS="$SERVERS $!"
URL="$(wait_url "$TMP/url2")"
status 200 /; [ "$(header content-type)" = "text/html; charset=utf-8" ] && [ "$(header content-security-policy)" = "$CSP" ] \
  && ok "the page, with a policy that loads nothing from elsewhere" || ko "index headers"
status 200 /index.html
status 200 /a.css; [ "$(header content-type)" = "text/css; charset=utf-8" ] && ok "css" || ko "css type"
status 200 /app.js; [ "$(header content-type)" = "text/javascript; charset=utf-8" ] && ok "javascript" || ko "js type"
status 200 /fonts/f.woff2; [ "$(header content-type)" = "font/woff2" ] && ok "fonts" || ko "font type"
status 404 /icon.svg; status 404 /favicon.ico   # no icon: the page declares an empty one
for bad in /.env /linked.txt /fonts /fonts/ /../runs/$F1/plan.md /%2e%2e/bin/kit /index.html/ /nope.js; do status 404 "$bad"; done

echo "a run with many idle gaps"
# thousands of the session's tool calls, a silence above GAP_MS every other one: as many segments in the time map
GAPS="$TMP/runs-gaps"; G=gaps-20260103T000000-3000-1; mkdir -p "$GAPS/$G"
python3 - "$GAPS/$G/events.jsonl" <<'EOF'
import json, sys
from datetime import datetime, timedelta, timezone
t0, run = datetime(2026, 1, 3, tzinfo=timezone.utc), "20260103T000000-3000-1"
def event(ms, kind, **fields):
    t = (t0 + timedelta(milliseconds=ms)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    return {"v": 1, "t": t, "run": run, "session": "sess-g", "actor": "session", "parent": None, "type": kind, **fields}
out, ms = [event(0, "run.begin", workflow="workflow:test:gaps", mode="auto", level="L1", repos=["acme/app"], dir="/synthetic")], 0
for i in range(10000):
    ms += 6000 if i % 2 == 0 else 50
    out.append(event(ms, "tool.call", tool="Read", input=f"src/f{i % 40}.ts", dur=20))
out.append(event(ms + 100, "run.end", workflow="workflow:test:gaps", outcome="done"))
with open(sys.argv[1], "w") as f:
    f.writelines(json.dumps(e, separators=(",", ":")) + "\n" for e in out)
EOF
"${KIT[@]}" serve --port 0 --runs "$GAPS" >"$TMP/url3" 2>"$TMP/serve3.err" & SERVERS="$SERVERS $!"
URL="$(wait_url "$TMP/url3")"
took="$(curl -s -o "$TMP/body" -w '%{time_total}' "$URL/api/runs/$G")"; out="$(cat "$TMP/body")"
expect_jq "10 002 events, 10 000 segments or more" '(.events | length) == 10002 and (.time.segments | length) >= 10000 and ([.events[].u] | . == sort)'
python3 -c 'import sys; sys.exit(float(sys.argv[1]) >= 5)' "$took" && ok "... read in ${took}s (the walk over the segments is linear)" || ko "a run with many gaps is slow to read" "${took}s"

echo "a finding's rules"
# the memory journals, in a runs folder of their own: the counts of the three journals above stay as they are
MEM="$TMP/runs-memory"; M1="memory-20260201T100000-4000-1"; M2="memory-20260202T090000-4001-1"; mkdir -p "$MEM"
cp -R "$FIX/$M1" "$FIX/$M2" "$MEM/"
echo '{"source":"unavailable","session":"private-session","started":"2026-02-01T10:00:00Z"}' >"$MEM/$M1/usage.json"
"${KIT[@]}" serve --port 0 --runs "$MEM" >"$TMP/url4" 2>"$TMP/serve4.err" & SERVERS="$SERVERS $!"
URL="$(wait_url "$TMP/url4")"
status 200 /api/usage
expect_jq "unavailable usage, no session identifier exposed" '.runs == 1 and .usd == null and (tostring | contains("private-session") | not)'
cli="$("$ROOT/src/skills/adorno-github/scripts/run-usage" report --runs "$MEM")"
jq -en --argjson cli "$cli" --argjson api "$out" '$cli == $api' >/dev/null && ok "same report as CLI" || ko "usage differs"
status 200 "/api/usage?runs=/elsewhere"
expect_jq "the request cannot change the root" '.runs == 1'
status 403 /api/usage -H 'Host: bad.invalid'
for damage in '.source = "unavailable"' '.source = "error"' 'del(.session_usage)'; do
  jq "$damage" "$ROOT/tests/fixtures/review-analysis/run/usage.json" >"$MEM/$M1/usage.json"
  status 500 /api/usage
  expect_jq "contradictory or incomplete measurement: $damage" '. == {"error":"could not read"}'
done
echo '{"totals":{"usd":1},"session_usage":{"messages":0,"models":{}},"agents":[{"type":"private-agent","usd":1,
  "tokens":{"input":0,"cache_read":0,"cache_write":0,"output":1}}]}' >"$MEM/$M1/usage.json"
status 500 /api/usage
expect_jq "incomplete agent yields a generic error" '. == {"error":"could not read"}'
mv "$MEM/$M1/usage.json" "$TMP/rejected"
failed="$TMP/.agent-run/failure"; mkdir -p "$MEM/failed" "$failed"
jq -cn --arg dir "$failed" '{type:"run.begin",session:"fixture",t:"2026-01-01T12:00:00.152Z",dir:$dir},
  {type:"run.end",outcome:"stopped"}' >"$MEM/failed/events.jsonl"
echo '{"source":"error","error":"private detail","started":"2026-01-01T12:00:00Z","ended":"2026-01-01T12:10:00Z",
  "summary":"usage not recorded (run-usage failed)","overlap":false}' >"$failed/usage.json"
status 200 /api/usage
expect_jq "count an external collection error without exposing the failure detail" \
  '.runs == 1 and .outcomes.stopped == {runs:1, usd:null} and .usd == null and .session.usd == null
   and (.warning | contains("no measured usage")) and (tostring | contains("private detail") | not)'
# a window on the report: two runs with a usage, one on 2026-01-01, one on 2026-02-01
echo '{"source":"unavailable","session":"s","started":"2026-02-01T10:00:00Z"}' >"$MEM/$M1/usage.json"
status 200 "/api/usage?since=2026-02-01T00:00:00Z"
cli="$("$ROOT/src/skills/adorno-github/scripts/run-usage" report --runs "$MEM" --since 2026-02-01T00:00:00Z)"
jq -en --argjson cli "$cli" --argjson api "$out" '$cli == $api and $api.runs == 1' >/dev/null \
  && ok "since: only the runs started in the window, the CLI's report" || ko "since window" "$(head -c 300 <<<"$out")"
status 200 "/api/usage?until=2026-01-31T00:00:00Z"
expect_jq "until: the earlier run only" '.runs == 1 and .window == {since: null, until: "2026-01-31T00:00:00Z"}'
status 200 "/api/usage?since=2026-01-01T00:00:00.000Z&until=2026-12-31T00:00:00Z"
expect_jq "both bounds, milliseconds accepted" '.runs == 2'
got="$(curl -s -I -o /dev/null -w '%{http_code}' "$URL/api/usage?since=2026-02-01T00:00:00Z")"
[ "$got" = "200" ] && ok "HEAD with a window" || ko "HEAD with a window" "$got"
for bad in "since=2026-02-01" "since=" "since=2026-02-01T00:00:00%2B01:00" "until=yesterday" \
  "since=2026-02-01T00:00:00Z&since=2026-03-01T00:00:00Z" "since=2026-03-01T00:00:00Z&until=2026-02-01T00:00:00Z"; do
  status 400 "/api/usage?$bad"
  expect_jq "... says what it expects: $bad" '.error | test("since|until")'
done
for verb in POST PUT DELETE PATCH; do status 405 "/api/usage?since=2026-02-01T00:00:00Z" -X "$verb"; done
rm "$MEM/$M1/usage.json"
status 200 "/api/runs/$M1"
expect_jq "a finding keeps the profile rules it names, at every stage; one that names none has no rules key" \
  '[.events[] | select(.type == "finding") | [.d.stage, .d.rules]]
     == [["produced", ["process#proof-before-merge"]], ["produced", null], ["merged", ["process#proof-before-merge"]], ["merged", null],
         ["decided", ["engineering-scale#tenant-key-first", "process#proof-before-merge"]], ["decided", null]]
   and ([.events[] | select(.type == "finding" and .d.rules == null) | .d | has("rules")] | any | not)'
expect_jq "agent:adorno's decision reads as a decided finding" \
  'any(.events[]; .type == "finding" and .from == "session" and .label == "major finding (decided): The new cursor has no test")'
status 200 "/api/runs/$M2"
expect_jq "an id the profile no longer has is shown as recorded" \
  '[.events[] | select(.type == "finding" and .d.stage == "decided") | .d.rules] == [["personality#opinion-after-the-source", "process#retired-rule"]]'

echo "the owner's memory"
# as ~/.adorno and ~/.claude hold it: the memory journals, the candidates next to the runs folder, the fixture profile
# (its voice.md next to it), a copy of the auto-memory with a link inside
MH="$TMP/memory-home/.adorno"; MEMFIX="$ROOT/tests/fixtures/memory"; MP="$MEMFIX/skills/adorno-profile/references"
MM="$TMP/memory-projects"; L="$ROOT/src/skills/adorno-learn/scripts"; mkdir -p "$MH/runs" "$MH/learn"
cp -R "$FIX/$M1" "$FIX/$M2" "$MH/runs/"; cp "$MEMFIX/learn/candidates.json" "$MH/learn/"
HOME="$TMP/memory-home" "$L/learn-note" --kind repo --target example/app --key repo-sample \
  --observation observed --proposal "Keep repo proposals out of the profile." --evidence https://example.org/1 >/dev/null
cp -R "$MEMFIX/projects" "$MM"; ln -s "$MM/-synthetic-app/memory/feedback.md" "$MM/-synthetic-lib/memory/linked.md"
touch "$TMP/stamp-memory"; sleep 1
mkdir -p "$TMP/no-check"   # a home where no `kit import --check` ran
env HOME="$TMP/no-check" "${KIT[@]}" serve --port 0 --runs "$MH/runs" --profile "$MP" --memory "$MM" >"$TMP/url5" 2>"$TMP/serve5.err" & SERVERS="$SERVERS $!"
URL="$(wait_url "$TMP/url5")"
status 200 /api/memory
expect_jq "the rules: where they are, how they are used" \
  '.profile and (.rules | length) == 10 and all(.rules[]; keys == ["accepted", "cited", "fallback", "file", "id", "lead", "line", "loaded"])
   and (.rules[] | select(.id == "process#proof-before-merge")
        | .cited.count == 2 and .loaded.count == 2 and .file == "process.md" and .lead == "Proof before merge")'
expect_jq "never cited, with the window it is counted over" \
  '.window == {runs: 2, runs_with_rules: 2, first: "2026-02-01T10:00:00.000Z", last: "2026-02-02T09:00:25.000Z"}
   and (.never_cited | index("engineering-scale#batch-never-per-item-i-o")) != null and .unknown == ["process#retired-rule"]'
expect_jq "every waiting point (pending, later), with the command that validates them: explicit first, then most seen, ties in file order" \
  '.candidates.command == "/adorno-profile-learn"
   and [.candidates.items[] | [.key, .ready]] == [["later-thing", false], ["no-any", true], ["batch-reads", true], ["page-size", true],
     ["cursor-tests", true], ["rare-idea", false]]'
expect_jq "the memory files, with their size and date; a link under the memory folder is not followed" \
  '[.files[] | [.kind, .name]] == [["profile", "engineering-scale.md"], ["profile", "personality.md"], ["profile", "process.md"],
     ["voice", "voice.md"], ["auto-memory", "-synthetic-app/MEMORY.md"], ["auto-memory", "-synthetic-app/feedback.md"],
     ["auto-memory", "-synthetic-lib/MEMORY.md"]]
   and all(.files[]; .size > 0 and (.modified | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z$")))'
expect_jq "the graph: every rule, the candidates that landed on one, the runs that cited one" \
  '([.graph.nodes[] | select(.kind == "rule")] | length) == 10
   and ([.graph.nodes[] | select(.kind != "rule") | .id] | sort) == ["candidate:proof-manual", "candidate:proof-tests", "candidate:tenant-filter",
     "run:memory-20260201T100000-4000-1", "run:memory-20260202T090000-4001-1"]
   and (.graph.nodes[] | select(.id == "rule:process#proof-before-merge") | .label == "Proof before merge")
   and (.graph.edges | sort_by(.from, .to)) == [
     {from: "candidate:proof-manual", to: "rule:process#proof-before-merge"}, {from: "candidate:proof-tests", to: "rule:process#proof-before-merge"},
     {from: "candidate:tenant-filter", to: "rule:engineering-scale#tenant-key-first"},
     {from: "run:memory-20260201T100000-4000-1", to: "rule:engineering-scale#tenant-key-first"},
     {from: "run:memory-20260201T100000-4000-1", to: "rule:process#proof-before-merge"},
     {from: "run:memory-20260202T090000-4001-1", to: "rule:personality#opinion-after-the-source"}]'
HOME="$TMP/memory-home" "$L/learn-rules" --dir "$MP" >"$TMP/rules.json"; "$L/learn-usage" --runs "$MH/runs" --dir "$MP" --memory "$MM" >"$TMP/usage.json"
HOME="$TMP/memory-home" "$L/learn-list" >"$TMP/waiting.json"; HOME="$TMP/memory-home" "$L/learn-list" --ready >"$TMP/ready.json"
jq -en --argjson a "$out" --slurpfile r "$TMP/rules.json" --slurpfile u "$TMP/usage.json" --slurpfile w "$TMP/waiting.json" --slurpfile q "$TMP/ready.json" \
  '[$a.rules[] | {id, file, line, lead, fallback, accepted}] == $r[0] and any($r[0][]; .accepted != null) and ($a.candidates.items | map(del(.ready))) == $w[0]
   and ($a.candidates.items | map(select(.ready == true) | del(.ready))) == $q[0] and all($a.candidates.items[]; .ready | type == "boolean")
   and ($a | del(.candidates, .graph) | .rules |= map({id, loaded, cited}) | .files |= map(del(.size, .modified))) == $u[0]' >/dev/null \
  && ok "the same rules as learn-rules, the same usage as learn-usage, the same points as learn-list, ready exactly as learn-list --ready" \
  || ko "the memory differs from the scripts" "$(head -c 300 <<<"$out")"
memory="$out"
for m in "$M1" "$M2"; do
  get "/api/runs/$m"
  jq -en --argjson a "$memory" --arg m "$m" --argjson r "$out" \
    '($r.story.rules_cited | length) > 0 and ($r.story.rules_cited - $a.unknown) == ([$a.rules[] | select(any(.cited.by[]; .run == $m)) | .id] | sort)' >/dev/null \
    && ok "the rules a run cites are the ones /api/memory counts for it, an id the profile no longer has as recorded: $m" \
    || ko "the rules cited differ from /api/memory: $m" "$(jq -c .story.rules_cited <<<"$out")"
done
jq -e '.story.rules_cited | index("process#retired-rule")' <<<"$out" >/dev/null && ok "... the retired id is among the second run's" || ko "the retired id is not cited"
out="$memory"
status 403 /api/memory -H "Host: evil.test"
for verb in POST PUT DELETE PATCH; do status 405 /api/memory -X "$verb"; done
status 404 /api/memory/x
status 200 /api/skills
expect_jq "the imports of kit.lock and their skills, unknown while no check ran in this home" \
  '(.imports | length) > 0 and all(.imports[]; .why == "never checked" and (.items | length) > 0 and all(.items[]; .state == "unknown"))'
status 403 /api/skills -H "Host: evil.test"
status 405 /api/skills -X POST
get "/api/memory?q=zq-probe"
[ "$code" = 200 ] && ! grep -q "zq-probe" "$TMP/body" && [ "$(header cache-control)" = "no-store" ] && [ "$(header x-content-type-options)" = "nosniff" ] \
  && [ "$(header content-security-policy)" = "$CSP" ] && ok "the usual headers, and nothing asked is echoed" || ko "memory headers"
written="$(find "$MH" "$MEMFIX" "$MM" -newer "$TMP/stamp-memory")"
[ -z "$written" ] && ok "it wrote nothing: runs, candidates, profile, memory" || ko "the server wrote" "$written"
M3="memory-20260301T090000-4002-1"
cp -R "$FIX/$M3" "$MH/runs/"
printf '%s\n' '{"memory":"/private/vault","applied":[{"text":"PRIVATE_NOTE"}]}' >"$MH/runs/$M3/memory-adorno.json"
status 200 /api/memory
expect_jq "repository rules and profile rules coexist, with only IDs from the journal" \
  '(.rules | length) == 12 and .rules[-2].id == "app/rules#amount" and .rules[-2].lead == "app/rules#amount"
   and .rules[-1].id == "app/rules#tax" and .rules[-1].loaded.count == 1 and .rules[-1].cited.count == 0
   and any(.graph.edges[]; .from == "run:memory-20260301T090000-4002-1" and .to == "rule:app/rules#amount")
   and (tostring | test("PRIVATE_NOTE|/private/vault") | not)'
"$L/learn-usage" --runs "$MH/runs" --dir "$MP" --memory "$MM" >"$TMP/usage.json"
jq -e --slurpfile usage "$TMP/usage.json" '(.rules | map({id, loaded, cited})) == $usage[0].rules' <<<"$out" >/dev/null \
  && ok "all rule counts agree with the CLI" || ko "different counts for repository rules"
printf '{' >"$MH/learn/candidates.json"
status 500 /api/memory; expect_jq "a candidates file that does not parse is said, never served as an empty queue" '.error == "could not read"'
printf '[]' >"$MH/learn/candidates.json"
status 500 /api/memory; expect_jq "a candidates file of the wrong shape: the same answer, never a dropped connection" '.error == "could not read"'
grep -q "^kit serve: /api/memory: candidates.json: not an object of objects$" "$TMP/serve5.err" \
  && ok "... and its cause on the server's stderr" || ko "the server dropped the cause of its 500" "$(cat "$TMP/serve5.err")"
for seen in '"2"' null true; do
  printf '{"k": {"key": "k", "status": "later", "seen": %s}}' "$seen" >"$MH/learn/candidates.json"
  status 500 /api/memory; expect_jq "a waiting point whose seen is $seen, not a count: the same answer, never a dropped connection" '.error == "could not read"'
done
"${KIT[@]}" serve --port 0 --runs "$TMP/nothing/runs" --profile "$TMP/nothing/profile" --memory "$TMP/nothing/projects" >"$TMP/url6" 2>"$TMP/serve6.err" &
SERVERS="$SERVERS $!"; URL="$(wait_url "$TMP/url6")"
status 200 /api/memory
expect_jq "no runs, no candidates, no profile, no memory folder: empty parts" \
  '. == {profile: false, window: {runs: 0, runs_with_rules: 0, first: null, last: null}, bad_lines: 0, rules: [], files: [], unknown: [],
         never_cited: [], candidates: {command: "/adorno-profile-learn", items: []}, graph: {nodes: [], edges: []}}'
mkdir -p "$TMP/nothing/runs"
cp -R "$FIX/$M3" "$TMP/nothing/runs/"
status 200 /api/memory
expect_jq "a journal alone suffices for repository rules" \
  '.profile == false and [.rules[].id] == ["app/rules#amount","app/rules#tax"] and .rules[0].cited.count == 2'
# ten large synthetic journals, served in process with the journal scan counted: one line on stderr per journal read
LARGE="$TMP/runs-large"; mkdir -p "$LARGE/large-20260102T090000-2000-0"
python3 "$FIX/gen-large.py" 10000 >"$LARGE/large-20260102T090000-2000-0/events.jsonl"
for n in 1 2 3 4 5 6 7 8 9; do cp -R "$LARGE/large-20260102T090000-2000-0" "$LARGE/large-20260102T090000-2000-$n"; done
python3 -B -c '
import sys
sys.path.insert(0, sys.argv[1])
import kit_serve
scan, read = kit_serve.mem.scan_run, kit_serve.read_journal
def scanned(folder):
    print("scan", folder, file=sys.stderr, flush=True)
    return scan(folder)
def counted(folder):
    print("read", folder, file=sys.stderr, flush=True)
    return read(folder)
kit_serve.mem.scan_run, kit_serve.read_journal = scanned, counted
sys.exit(kit_serve.serve(0, sys.argv[2], sys.argv[3]))' "$ROOT/bin" "$LARGE" "$TMP/viewer" >"$TMP/url7" 2>"$TMP/scans" & SERVERS="$SERVERS $!"
scans() { grep -c "^$1 " "$TMP/scans"; }
URL="$(wait_url "$TMP/url7")"
got="$(curl -s -o "$TMP/body" -w '%{http_code} %{time_total}' "$URL/api/memory")"; out="$(cat "$TMP/body")"; took="${got#* }"
expect_jq "started without a profile nor a memory folder: those parts are empty" '.window.runs == 10 and .profile == false and .files == [] and .rules == []'
[ "${got%% *}" = 200 ] && python3 -c 'import sys; sys.exit(float(sys.argv[1]) >= 5)' "$took" && ok "... ten journals of 10 000 events read in ${took}s" || ko "the memory is slow to compute" "${took}s"
get /api/memory
[ "$(scans scan)" = 10 ] && ok "a second request reads no unchanged journal again" || ko "journals read again" "$(scans scan)"
got="$(curl -s -o "$TMP/body" -w '%{http_code} %{time_total}' "$URL/api/runs")"; out="$(cat "$TMP/body")"; took="${got#* }"
expect_jq "the list of the ten journals, each with what the home needs" \
  '(.runs | length) == 10 and ([.runs[].events] | unique | length) == 1 and all(.runs[]; .events > 9000 and (.last.t | type) == "string" and (.agent_names | length) == 2 and (.guard_denied | type) == "number")'
[ "${got%% *}" = 200 ] && python3 -c 'import sys; sys.exit(float(sys.argv[1]) >= 5)' "$took" && ok "... listed in ${took}s" || ko "the list is slow to compute" "${took}s"
get /api/runs
[ "$(scans read)" = 10 ] && ok "... a second list reads no unchanged journal again" || ko "journals read again for the list" "$(scans read)"
printf '%s\n' '{"v":1,"t":"2026-01-02T12:00:00.000Z","run":"20260102T090000-2000-9","session":"sess-large","actor":"session","parent":null,"type":"tool.call","tool":"Read","input":"a"}' \
  >>"$LARGE/large-20260102T090000-2000-3/events.jsonl"
get /api/memory
[ "$(scans scan)" = 11 ] && ok "... and only the journal that grew" || ko "journals read after an append" "$(scans scan)"
get /api/runs
[ "$(scans read)" = 11 ] && expect_jq "... the same for the list" '[.runs[].events] | sort | .[9] == .[0] + 1 and .[8] == .[0]' \
  || ko "journals read again for the list after an append" "$(scans read)"
got="$(curl -s -o "$TMP/body" -w '%{http_code} %{time_total}' "$URL/api/runs/large-20260102T090000-2000-0")"; out="$(cat "$TMP/body")"; took="${got#* }"
expect_jq "one of them, with its story: each event in its step, where the time went" \
  '([.events[] | select(has("step"))] | length) > 9000 and ([.story.time_share[].agent] | sort) == ["feat-back", "review-code"]'
[ "${got%% *}" = 200 ] && python3 -c 'import sys; sys.exit(float(sys.argv[1]) >= 5)' "$took" && ok "... read in ${took}s" || ko "a large run is slow to read" "${took}s"

echo "read-only"
# what the test itself wrote: F2's and F3's events, F1's usage.json (added then removed, its folder's time with it)
[ -z "$(find "$RUNS" -newer "$TMP/stamp" ! -path "$RUNS/$F3/events.jsonl" ! -path "$RUNS/$F2/events.jsonl" ! -path "$RUNS/$F2" ! -path "$RUNS/$F3" ! -path "$RUNS/$F1")" ] \
  && ok "the server wrote nothing in the runs folder" || ko "the server wrote in the runs folder" "$(find "$RUNS" -newer "$TMP/stamp" | head -5)"
grep -q 'ThreadingHTTPServer(("127.0.0.1", port)' "$ROOT/bin/kit_serve.py" && ! grep -q '0\.0\.0\.0' "$ROOT/bin/kit_serve.py" \
  && ok "the address it binds is written once, and it is 127.0.0.1" || ko "bind address"
[ -z "$(find "$ROOT/bin" -name __pycache__)" ] && ok "no bytecode cache left in bin/" || ko "bin/__pycache__ left behind"

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
