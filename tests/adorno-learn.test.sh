#!/usr/bin/env bash
# Tests for src/skills/adorno-learn/scripts. Usage: tests/adorno-learn.test.sh
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/src/skills/adorno-learn/scripts"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home"; mkdir -p "$HOME"
pass=0 fail=0
ok() { pass=$((pass + 1)); printf '  ok   %s\n' "$1"; }
ko() { fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; [ -z "${2:-}" ] || printf '       %s\n' "$2"; }
expect_exit() {
  local code="$1" name="$2"; shift 3
  out="$("$@" 2>"$TMP/err" </dev/null)"; got=$?
  if [ "$got" = "$code" ]; then ok "$name"; else ko "$name" "exit $got, want $code: $(cat "$TMP/err")"; fi
}
expect_jq() { if jq -e "$2" >/dev/null 2>&1 <<<"$out"; then ok "$1"; else ko "$1" "$2 on: $out"; fi; }
note() { "$S/learn-note" --kind code --target engineering-types.md --observation "o" --proposal "p" "$@"; }

echo "learn"
expect_exit 2 "evidence required" -- note --key batch-reads
expect_exit 2 "bad kind" -- "$S/learn-note" --key ab-c --kind food --target x --observation o --proposal p --evidence e
expect_exit 0 "first sighting" -- note --key batch-reads --evidence pr/1
expect_jq "pending, seen once" '.seen == 1 and .status == "pending" and .strength == "inferred"'
expect_exit 0 "not ready after one inferred sighting" -- "$S/learn-list" --ready
expect_jq "ready empty" '. == []'
expect_exit 0 "second sighting" -- note --key batch-reads --evidence pr/2 --evidence pr/1
expect_jq "merged, evidence unique" '.seen == 2 and .evidence == ["pr/1", "pr/2"]'
expect_exit 0 "explicit statement" -- "$S/learn-note" --key no-any --kind code --target engineering-types.md \
  --observation "said: never any" --proposal "No any, ever." --evidence slack/1 --strength explicit
expect_exit 0 "ready list" -- "$S/learn-list" --ready
expect_jq "explicit first, then seen twice" '[.[].key] == ["no-any", "batch-reads"]'
expect_exit 0 "reject" -- "$S/learn-decide" no-any rejected "too strict"
expect_exit 0 "noted again after rejection" -- "$S/learn-note" --key no-any --kind code --target t --observation o \
  --proposal p --evidence slack/2 --strength explicit
expect_jq "stays rejected" '.status == "rejected"'
expect_exit 0 "pending list" -- "$S/learn-list"
expect_jq "rejected not proposed" '[.[].key] == ["batch-reads"]'
expect_exit 0 "all" -- "$S/learn-list" --all
expect_jq "all keys" '(map(.key) | sort) == ["batch-reads", "no-any"]'
expect_exit 3 "unknown key" -- "$S/learn-decide" nope accepted

echo "purge"
F="$HOME/.adorno/learn/candidates.json"
old=2020-01-01T00:00:00Z
near="$(jq -nr 'now - 80 * 86400 | floor | todate')" past="$(jq -nr 'now - 100 * 86400 | floor | todate')"
entry() {  # KEY STATUS STRENGTH SEEN LAST [DECIDED]
  jq -n --arg k "$1" --arg st "$2" --arg sg "$3" --argjson n "$4" --arg l "$5" --arg d "${6:-}" \
    '{key: $k, kind: "code", target: "t", observation: "o", proposal: "p", strength: $sg, evidence: ["e"],
      seen: $n, first: $l, last: $l, status: $st} + (if $d == "" then {} else {decided: $d} end)'
}
{ entry weak-old pending inferred 1 "$old"; entry weak-near pending inferred 1 "$near"
  entry weak-past pending inferred 1 "$past"
  entry seen-twice pending inferred 2 "$old"; entry said-once pending explicit 1 "$old"
  entry was-rejected rejected inferred 1 "$old" "$old"; entry was-accepted accepted inferred 1 "$old" "$old"
  entry later-old later explicit 1 "$old" "$old"; entry later-near later explicit 1 "$old" "$near"
  entry later-past later explicit 1 "$old" "$past"
} | jq -s 'map({(.key): .}) | add' >"$F"
expect_exit 0 "purge" -- "$S/learn-purge"
expect_jq "weak signals past 90 days purged, in full, 80 days kept" \
  '([.purged[].key] | sort) == ["weak-old", "weak-past"] and all(.purged[]; .observation == "o")'
expect_jq "later decided past 90 days listed, 80 days not" \
  '([.stale_later[].key] | sort) == ["later-old", "later-past"]'
expect_jq "cutoff is an ISO date" '.cutoff | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T")'
out="$(cat "$F")"
expect_jq "every other entry kept" '(keys | sort) == ["later-near", "later-old", "later-past", "said-once",
  "seen-twice", "was-accepted", "was-rejected", "weak-near"]'
expect_jq "accepted kept as accepted, later untouched" \
  '.["was-accepted"].status == "accepted" and .["later-past"].status == "later"'
expect_exit 0 "noted again after purge" -- note --key was-rejected --evidence pr/9
expect_jq "rejected survives the purge" '.status == "rejected"'
expect_exit 0 "nothing left to purge" -- "$S/learn-purge"
expect_jq "second run purges nothing" '.purged == []'
cp "$F" "$TMP/before"
expect_exit 2 "purge takes no option" -- "$S/learn-purge" --anything
if cmp -s "$F" "$TMP/before"; then ok "state untouched on usage error"; else ko "state untouched on usage error"; fi
rm -rf "$HOME/.adorno"
expect_exit 0 "purge without state" -- "$S/learn-purge"
expect_jq "empty report with cutoff" '.purged == [] and .stale_later == [] and (.cutoff | type) == "string"'
if [ ! -e "$HOME/.adorno" ]; then ok "nothing created"; else ko "nothing created"; fi

echo "rules"
FIX="$ROOT/tests/fixtures/memory/skills/adorno-profile/references"
cp -R "$FIX" "$TMP/profile-before"
expect_exit 0 "rules of the fixture profile" -- "$S/learn-rules" --dir "$FIX"
expect_jq "file then document order, accents folded, -2 on a duplicate lead, never a clash" '[.[].id] == [
  "engineering-scale#tenant-key-first", "engineering-scale#batch-never-per-item-i-o",
  "personality#opinion-after-the-source", "personality#reproduce-then-isolate-a-bug-without",
  "process#challenge-the-input", "process#proof-before-merge", "process#challenge-the-input-2",
  "process#challenge-the-input-2-2", "process#verifier-d-abord-la-source",
  "process#a-very-long-lead-that-goes-on-and-on-well-past-the-sixty-cha"]'
expect_jq "a bulleted rule: file, line, lead" '.[0] == {id: "engineering-scale#tenant-key-first",
  file: "engineering-scale.md", line: 3, lead: "Tenant key first", fallback: false, accepted: null}'
expect_jq "a numbered rule with a bold lead" '.[2].line == 5 and .[2].lead == "Opinion after the source"
  and .[2].fallback == false'
expect_jq "no bold lead: its first 6 words, marked fallback" '.[3] == {id: "personality#reproduce-then-isolate-a-bug-without",
  file: "personality.md", line: 7, lead: "Reproduce, then isolate: a bug without", fallback: true, accepted: null}'
expect_jq "nested bullets, continuation and blockquote lines are not rules" \
  '[.[] | select(.file == "process.md") | .line] == [6, 9, 10, 11, 12, 13]'
expect_jq "ids well formed and unique, slugs of 60 characters at most" \
  'all(.[].id; test("^[a-z0-9-]+#[a-z0-9-]+$")) and (map(.id) | unique | length) == length
   and all(.[].id; (split("#")[1] | length) <= 60)'
"$S/learn-rules" --dir "$FIX" >"$TMP/rules1" 2>/dev/null
"$S/learn-rules" --dir "$FIX" >"$TMP/rules2" 2>/dev/null
if [ -s "$TMP/rules1" ] && cmp -s "$TMP/rules1" "$TMP/rules2"; then ok "two runs, same bytes"; else ko "two runs, same bytes"; fi
if diff -r "$TMP/profile-before" "$FIX" >/dev/null; then ok "profile untouched"; else ko "profile untouched"; fi
mkdir -p "$TMP/skills"; cp -R "$ROOT/src/skills/adorno-learn" "$TMP/skills/"
expect_exit 3 "no profile installed next to the skill" -- "$TMP/skills/adorno-learn/scripts/learn-rules"
expect_jq "no profile: an empty list" '. == []'
if [ "$(wc -l <"$TMP/err")" -eq 1 ] && grep -q 'adorno-setup.*mode.*profile' "$TMP/err"; then
  ok "no profile: one stderr line naming adorno-setup, mode profile"
else ko "no profile: one stderr line naming adorno-setup, mode profile" "$(cat "$TMP/err")"; fi
mkdir -p "$TMP/skills/adorno-profile"; cp -R "$FIX" "$TMP/skills/adorno-profile/references"
"$TMP/skills/adorno-learn/scripts/learn-rules" >"$TMP/rules3" 2>/dev/null
if [ -s "$TMP/rules1" ] && cmp -s "$TMP/rules1" "$TMP/rules3"; then ok "installed profile found as the sibling skill"
else ko "installed profile found as the sibling skill"; fi
mkdir -p "$TMP/symbols"; printf -- '- ✅ ❌\n- **✅**: a bold lead with no ASCII letter\n- ❌\n' >"$TMP/symbols/x.md"
expect_exit 0 "items with no ASCII letter" -- "$S/learn-rules" --dir "$TMP/symbols"
expect_jq "... still get a valid id; a lead that slugs to nothing falls back to the first words" \
  '[.[] | [.id, .fallback]] == [["x#item", true], ["x#a-bold-lead-with-no", true], ["x#item-2", true]]'
expect_exit 2 "--dir needs a folder" -- "$S/learn-rules" --dir
expect_exit 2 "unknown option" -- "$S/learn-rules" --all
expect_exit 2 "memory.py needs a command" -- python3 "$S/memory.py"
mkdir -p "$TMP/nopy"
expect_exit 1 "python3 missing" -- /usr/bin/env PATH="$TMP/nopy" /bin/bash "$S/learn-rules"
if grep -q 'missing dependency: python3' "$TMP/err"; then ok "python3 missing: said"; else ko "python3 missing: said"; fi
expect_exit 0 "the template profile parses" -- "$S/learn-rules" --dir "$ROOT/local.example/src/skills/adorno-profile/references"
expect_jq "template: ids well formed and unique" \
  'length > 0 and all(.[].id; test("^[a-z0-9-]+#[a-z0-9-]+$")) and (map(.id) | unique | length) == length'

echo "landed, by file"
mkdir -p "$HOME/.adorno/learn"
cand() {  # KEY TARGET STRENGTH SEEN STATUS
  jq -n --arg k "$1" --arg t "$2" --arg sg "$3" --argjson n "$4" --arg st "$5" \
    '{key: $k, kind: "process", target: $t, observation: "o", proposal: "p", strength: $sg, evidence: ["e"],
      seen: $n, first: "2026-01-01T00:00:00Z", last: "2026-01-01T00:00:00Z", status: $st}'
}
{ cand said process.md#method explicit 1 pending; cand thrice engineering-scale.md inferred 3 pending
  cand twice process.md inferred 2 pending; cand once process.md inferred 1 pending
  cand tone voice.md inferred 2 pending; cand put-off process.md explicit 1 later
} | jq -s 'map({(.key): .}) | add' >"$F"
expect_exit 0 "ready list" -- "$S/learn-list" --ready
ready="$out"
expect_jq "ready, explicit first then most seen" '[.[].key] == ["said", "thrice", "twice", "tone"]'
expect_exit 0 "ready, by file" -- "$S/learn-list" --ready --by-file
expect_jq "one entry per file, without its #section, files in the order of their first point" \
  '[.[] | [.file, [.points[].key]]] == [["process.md", ["said", "twice"]], ["engineering-scale.md", ["thrice"]],
   ["voice.md", ["tone"]]]'
if jq -en --argjson g "$out" --argjson r "$ready" '[$g[].points[]] | sort_by(.key) == ($r | sort_by(.key))' >/dev/null
then ok "the points are the candidates of the ready list, whole"
else ko "the points are the candidates of the ready list, whole" "$out"; fi
expect_exit 0 "options in any order" -- "$S/learn-list" --by-file --ready
expect_jq "same grouping" '[.[].file] == ["process.md", "engineering-scale.md", "voice.md"]'
expect_exit 0 "pending, by file" -- "$S/learn-list" --by-file
expect_jq "pending points grouped, later included" \
  '[.[] | [.file, [.points[].key]]] == [["process.md", ["said", "put-off", "twice", "once"]],
   ["engineering-scale.md", ["thrice"]], ["voice.md", ["tone"]]]'
expect_exit 2 "unknown option" -- "$S/learn-list" --ready --by-target
expect_exit 2 "two modes" -- "$S/learn-list" --ready --all
cp "$F" "$TMP/before"
expect_exit 2 "--landed with rejected" -- "$S/learn-decide" said rejected --landed process#challenge-the-input
expect_exit 2 "--landed with later" -- "$S/learn-decide" said later "n" --landed process#challenge-the-input
expect_exit 2 "--landed with a file name" -- "$S/learn-decide" said accepted --landed process.md#challenge-the-input
expect_exit 2 "--landed with capitals" -- "$S/learn-decide" said accepted --landed Process#challenge
expect_exit 2 "--landed with two sections" -- "$S/learn-decide" said accepted --landed process#a#b
expect_exit 2 "--landed empty" -- "$S/learn-decide" said accepted --landed ""
expect_exit 2 "--landed without a value" -- "$S/learn-decide" said accepted --landed
expect_exit 2 "one positional argument too many" -- "$S/learn-decide" said accepted note extra
if cmp -s "$F" "$TMP/before"; then ok "state untouched on every refusal"; else ko "state untouched on every refusal"; fi
expect_exit 0 "accepted, with a note, landed on a rule" -- "$S/learn-decide" said accepted "kept short" \
  --landed process#challenge-the-input
expect_jq "printed with key, status, decided and landed" '(keys_unsorted == ["key", "status", "decided", "landed"])
  and .key == "said" and .status == "accepted" and .landed == "process#challenge-the-input"'
out="$(jq '.said' "$F")"
expect_jq "stored: landed and the note" '.landed == "process#challenge-the-input" and .note == "kept short"
  and .status == "accepted"'
expect_exit 0 "rules once a point landed" -- "$S/learn-rules" --dir "$FIX"
expect_jq "the rule it landed in has its acceptance date, the others none" \
  "[.[] | select(.accepted != null) | [.id, .accepted]] == [[\"process#challenge-the-input\", \"$(date -u +%F)\"]]"
expect_exit 0 "landed before the note" -- "$S/learn-decide" tone accepted --landed voice "rewritten"
expect_jq "a bare file stem is accepted" '.landed == "voice"'
out="$(jq '.tone' "$F")"
expect_jq "... and the note still read" '.note == "rewritten"'
expect_exit 0 "accepted without --landed" -- "$S/learn-decide" twice accepted
expect_jq "printed as before: key, status, decided" 'keys_unsorted == ["key", "status", "decided"]'
out="$(jq '.twice' "$F")"
expect_jq "stored as before: no landed key" 'has("landed") | not'
expect_exit 0 "decided again without --landed" -- "$S/learn-decide" said later
out="$(jq '.said' "$F")"
expect_jq "a new decision drops the old landed" '(has("landed") | not) and .status == "later"'

echo "usage"
# the synthetic journals of tests/fixtures/journal/memory-*: run 1 is a review (agent:review:code and agent:adorno),
# run 2 a build (the session and agent:adorno, spawned as adorno:adorno); run 2 cites an id the profile does not have,
# and its merged finding names two reviewers in one string, as review-merge writes it
MEMFIX="$ROOT/tests/fixtures/memory"; M1=memory-20260201T100000-4000-1; M2=memory-20260202T090000-4001-1
RUNS="$TMP/runs"; BAD="$TMP/runs-bad"; mkdir -p "$RUNS" "$BAD"
cp -R "$ROOT/tests/fixtures/journal/$M1" "$ROOT/tests/fixtures/journal/$M2" "$RUNS/"
cp -R "$RUNS/$M1" "$RUNS/$M2" "$BAD/"; printf '{"v":1,"t":\n' >>"$BAD/$M2/events.jsonl"
cp -R "$MEMFIX/projects" "$TMP/projects"
ln -s "$TMP/projects/-synthetic-app" "$TMP/projects/-linked"
ln -s "$TMP/projects/-synthetic-app/memory/feedback.md" "$TMP/projects/-synthetic-lib/memory/linked.md"
mkdir -p "$TMP/bare"; cp -R "$ROOT/src/skills/adorno-learn" "$TMP/bare/"
touch "$TMP/stamp"
usage() { "$S/learn-usage" --runs "$1" --dir "$FIX" --memory "$TMP/projects"; }
expect_exit 0 "usage of the memory journals" -- usage "$RUNS"
expect_jq "the window: two runs, both with rules, first and last instant" '.profile == true and .bad_lines == 0
  and .window == {runs: 2, runs_with_rules: 2, first: "2026-02-01T10:00:00.000Z", last: "2026-02-02T09:00:25.000Z"}'
expect_jq "every rule, in learn-rules order" '[.rules[].id] == [
  "engineering-scale#tenant-key-first", "engineering-scale#batch-never-per-item-i-o",
  "personality#opinion-after-the-source", "personality#reproduce-then-isolate-a-bug-without",
  "process#challenge-the-input", "process#proof-before-merge", "process#challenge-the-input-2",
  "process#challenge-the-input-2-2", "process#verifier-d-abord-la-source",
  "process#a-very-long-lead-that-goes-on-and-on-well-past-the-sixty-cha"]'
expect_jq "a Read of a profile file loads it and each of its rules, once per run and agent (read twice: once); who, on the file only" \
  '(.files[] | select(.name == "process.md") | .loaded) == {count: 2, by: [
     {run: "memory-20260201T100000-4000-1", agent: "agent:adorno"},
     {run: "memory-20260201T100000-4000-1", agent: "agent:review:code"}]}
   and (.rules[] | select(.id == "process#challenge-the-input") | .loaded) == {count: 2}
   and all(.rules[]; .loaded | keys == ["count"])'
expect_jq "agents named by their logical id: adorno:adorno is agent:adorno, the main session is session" \
  '(.files[] | select(.name == "personality.md") | .loaded) == {count: 2, by: [
     {run: "memory-20260202T090000-4001-1", agent: "agent:adorno"}, {run: "memory-20260202T090000-4001-1", agent: "session"}]}
   and (.rules[] | select(.id == "personality#reproduce-then-isolate-a-bug-without") | .loaded) == {count: 2}'
expect_jq "a finding with rules cites once per run and agent across its stages" \
  '(.rules[] | select(.id == "process#proof-before-merge") | .cited) == {count: 2, by: [
     {run: "memory-20260201T100000-4000-1", agent: "agent:adorno"},
     {run: "memory-20260201T100000-4000-1", agent: "agent:review:code"}]}
   and (.rules[] | select(.id == "personality#opinion-after-the-source") | .cited) == {count: 2, by: [
     {run: "memory-20260202T090000-4001-1", agent: "agent:adorno"},
     {run: "memory-20260202T090000-4001-1", agent: "agent:review:api"}]}
   and (.rules[] | select(.id == "engineering-scale#tenant-key-first") | .cited.by)
     == [{run: "memory-20260201T100000-4000-1", agent: "agent:adorno"}]'
expect_jq "a rule's citers loaded it too (they had it in context, from the summary if not its file), once per run and agent: never more cited than loaded" \
  '(.rules[] | select(.id == "personality#opinion-after-the-source") | .loaded) == {count: 3}
   and (.files[] | select(.name == "personality.md") | .loaded.count) == 2
   and (.rules[] | select(.id == "process#proof-before-merge") | .loaded) == {count: 2}
   and all(.rules[]; .cited.count <= .loaded.count)'
expect_jq "a merged finding cites nothing: the agents credited are the ones that produced or decided it" \
  '[.rules[].cited.by[].agent] | unique == ["agent:adorno", "agent:review:api", "agent:review:code"]'
expect_jq "an id the profile does not have is unknown; the rules nobody cited are flagged, in learn-rules order" \
  '.unknown == ["process#retired-rule"] and .never_cited == ["engineering-scale#batch-never-per-item-i-o",
   "personality#reproduce-then-isolate-a-bug-without", "process#challenge-the-input", "process#challenge-the-input-2",
   "process#challenge-the-input-2-2", "process#verifier-d-abord-la-source",
   "process#a-very-long-lead-that-goes-on-and-on-well-past-the-sixty-cha"]'
expect_jq "memory files: profile, voice, auto-memory; a Read of another file counts nowhere; links not followed" \
  '[.files[] | [.kind, .name, .loaded.count]] == [["profile", "engineering-scale.md", 1], ["profile", "personality.md", 2],
   ["profile", "process.md", 2], ["voice", "voice.md", 1], ["auto-memory", "-synthetic-app/MEMORY.md", 1],
   ["auto-memory", "-synthetic-app/feedback.md", 1], ["auto-memory", "-synthetic-lib/MEMORY.md", 0]]
   and .files[4].loaded.by == [{run: "memory-20260201T100000-4000-1", agent: "agent:adorno"}]'
usage "$RUNS" >"$TMP/usage1" 2>/dev/null; usage "$RUNS" >"$TMP/usage2" 2>/dev/null
if [ -s "$TMP/usage1" ] && cmp -s "$TMP/usage1" "$TMP/usage2"; then ok "two runs, same bytes"; else ko "two runs, same bytes"; fi
expect_exit 0 "a damaged line" -- usage "$BAD"
expect_jq "... is skipped and counted, never fatal" '.bad_lines == 1'
if jq -en --argjson a "$out" --slurpfile b "$TMP/usage1" '($a | del(.bad_lines)) == ($b[0] | del(.bad_lines))' >/dev/null
then ok "... the rest reads the same"; else ko "... the rest reads the same" "$out"; fi
expect_exit 0 "no profile" -- "$S/learn-usage" --runs "$RUNS" --dir "$TMP/none" --memory "$TMP/none"
expect_jq "no profile: no rule, no file, every cited id unknown" '.profile == false and .rules == [] and .files == []
  and .never_cited == [] and .unknown == ["engineering-scale#tenant-key-first", "personality#opinion-after-the-source",
  "process#proof-before-merge", "process#retired-rule"] and .window.runs == 2'
expect_exit 0 "a profile, no journal" -- "$S/learn-usage" --runs "$TMP/none" --dir "$FIX" --memory "$TMP/none"
expect_jq "... every rule listed, none flagged never cited: nothing was counted" \
  '.profile and (.rules | length) == 10 and .window.runs == 0 and .never_cited == []'
expect_exit 0 "nothing installed, no journal: the defaults under HOME" -- "$TMP/bare/adorno-learn/scripts/learn-usage"
expect_jq "... empty lists" '. == {profile: false, window: {runs: 0, runs_with_rules: 0, first: null, last: null},
  bad_lines: 0, rules: [], files: [], unknown: [], never_cited: []}'
expect_exit 2 "--runs needs a folder" -- "$S/learn-usage" --runs
expect_exit 2 "unknown option" -- "$S/learn-usage" --all
expect_exit 1 "python3 missing" -- /usr/bin/env PATH="$TMP/nopy" /bin/bash "$S/learn-usage"
written="$(find "$RUNS" "$BAD" "$FIX" "$MEMFIX" "$TMP/projects" "$HOME" "$TMP/bare" -newer "$TMP/stamp")"
if [ -z "$written" ]; then ok "it wrote nothing: runs, profile, memory, HOME"; else ko "it wrote nothing" "$written"; fi
# the second journal file, an agent type outside adorno's names, entries that are not ids, what is not a run or a memory file
R3="$TMP/runs-more"; mkdir -p "$R3/one" "$R3/active" "$TMP/mem3/p/memory"
ev() { jq -nc --arg t "2026-03-01T10:00:0$1.000Z" '{v: 1, t: $t, run: "r", session: "s", parent: null} + '"$2"; }
{ ev 0 '{actor: "session", type: "agent.spawn", agent: {id: "x", type: "general-purpose"}}'
  ev 1 '{actor: "session", type: "finding", reviewer: "agent:review:code", stage: "produced", severity: "minor",
         title: "t", rules: [1, "process#challenge-the-input", null]}'
} >"$R3/one/events.jsonl"
ev 2 '{actor: "agent:x", type: "tool.call", tool: "Read", input: "/h/.claude/skills/adorno-profile/references/process.md"}' \
  >"$R3/one/enriched.jsonl"
cp "$R3/one/events.jsonl" "$R3/active/"; ln -s "$R3/one" "$R3/linked"
printf 'x\n' >"$TMP/mem3/p/memory/notes.txt"; printf 'x\n' >"$TMP/mem3/p/memory/kept.md"
expect_exit 0 "a run with its enriched journal" -- "$S/learn-usage" --runs "$R3" --dir "$FIX" --memory "$TMP/mem3"
expect_jq "one run: active and a link are not runs" '.window == {runs: 1, runs_with_rules: 1,
  first: "2026-03-01T10:00:00.000Z", last: "2026-03-01T10:00:02.000Z"}'
expect_jq "a Read in enriched.jsonl counts; an agent type outside adorno's names is kept as recorded" \
  '(.rules[] | select(.id == "process#challenge-the-input")) == {id: "process#challenge-the-input",
   loaded: {count: 2}, cited: {count: 1, by: [{run: "one", agent: "agent:review:code"}]}}
   and (.files[] | select(.name == "process.md") | .loaded.by) == [{run: "one", agent: "general-purpose"}]'
expect_jq "entries that are not strings are no citation; only the .md files of a memory folder are listed" \
  '.unknown == [] and [.files[] | select(.kind == "auto-memory") | .name] == ["p/kept.md"]'
# a panel run: review-merge names the reviewer `<agent>@<model>`, the spawn its logical id; one agent, counted once
R4="$TMP/runs-panel"; mkdir -p "$R4/one"
{ ev 0 '{actor: "session", type: "agent.spawn", agent: {id: "y", type: "adorno-agent-review-code"}}'
  ev 1 '{actor: "agent:y", type: "tool.call", tool: "Read", input: "/h/.claude/skills/adorno-profile/references/process.md"}'
  ev 2 '{actor: "session", type: "finding", reviewer: "agent:review:code@opus", stage: "produced", severity: "minor",
         title: "t", rules: ["process#challenge-the-input"]}'
} >"$R4/one/events.jsonl"
expect_exit 0 "a panel run" -- "$S/learn-usage" --runs "$R4" --dir "$FIX" --memory "$TMP/none"
expect_jq "a panel reviewer is its logical id: loaded once, cited once" \
  '(.rules[] | select(.id == "process#challenge-the-input")) == {id: "process#challenge-the-input",
   loaded: {count: 1}, cited: {count: 1, by: [{run: "one", agent: "agent:review:code"}]}}'
echo "usage of repository rules"
R5="$TMP/runs-recall"; mkdir -p "$R5"
cp -R "$ROOT/tests/fixtures/journal/memory-20260301T090000-4002-1" "$R5/one"
expect_exit 0 "repository rules without an installed profile" -- "$S/learn-usage" --runs "$R5" --dir "$TMP/none" --memory "$TMP/none"
expect_jq "one per logical agent including a decision without a handoff, an uncited rule counted once" \
  '.profile == false and .unknown == [] and .never_cited == ["app/rules#tax"] and .files == [] and .rules == [
    {id:"app/rules#amount",loaded:{count:2},cited:{count:2,by:[{run:"one",agent:"agent:adorno"},{run:"one",agent:"agent:review:tests"}]}},
    {id:"app/rules#tax",loaded:{count:1},cited:{count:0,by:[]}}]'
mkdir "$R5/two"
{ ev 0 '{type:"message",from:"session",to:"agent:review:tests",kind:"memory",rules:["app/rules#amount","app/rules#..","app/decisions#invoice",null]}'
  ev 1 '{type:"message",from:"you",to:"agent:adorno",kind:"memory",rules:["app/rules#fake"]}'
  ev 2 '{type:"finding",stage:"produced",reviewer:"agent:review:tests",rules:["app/rules#amount","/private/rules#note","app/rules#../bad","app/rules#.","app/rules#","app/decisions#invoice","process#retired-rule"]}'
} >"$R5/two/events.jsonl"
expect_exit 0 "both kinds of rules over two runs" -- usage "$R5"
expect_jq "profile order preserved, a new run counts again, malformed IDs and decisions never surfaced" \
  '(.rules | length) == 12 and .rules[-2].id == "app/rules#amount" and .rules[-2].loaded.count == 3
   and .rules[-2].cited.count == 3 and .unknown == ["process#retired-rule"]'
echo "learn-diff"
mkdir -p "$TMP/bin" "$TMP/pr/replies"; ln -s "$ROOT/tests/fake-gh" "$TMP/bin/gh"
cp "$ROOT/tests/fixtures/repos.json" "$HOME/.adorno/registry.json"
export PATH="$TMP/bin:$PATH" FAKE_FIX="$ROOT/tests/fixtures" FAKE_REVIEWS="$TMP/reviews" FAKE_INLINE="$TMP/comments"
unset ADORNO_DRY_RUN
pr=https://github.com/acme/docs/pull/42
draft="$TMP/pr/review-final.json"
jq -n '{comments:[{path:"a",line:10,body:"same"},{path:"a",line:20,body:"same"},
  {path:"b",line:1,body:"also kept"},{path:"a",line:30,body:"Please rename that"},
  {path:"a",line:40,body:"nitpick (non-blocking): typo"}]}' >"$draft"
jq -n --arg pr "$pr" '{pending:true,inline:5,url:($pr+"#pullrequestreview-8")}' >"$TMP/pr/review-posted.json"
jq -n --arg pr "$pr" '[8,9] | map({id:.,state:"COMMENTED",user:{login:"octocat"},html_url:($pr+"#pullrequestreview-"+tostring)})' >"$FAKE_REVIEWS"
jq -n --arg pr "$pr" '
  def comment($id;$p;$l;$b): {user:{login:"octocat"},id:$id,path:$p,line:$l,body:$b,pull_request_review_id:8,
                              html_url:($pr+"#discussion_r"+($id|tostring))};
  [comment(1;"a";13;"same"),comment(2;"a";17;"same"),comment(3;"b";1;"also kept"),
   comment(4;"a";30;"Rename it"),comment(5;"a";44;"Add a test"),(comment(6;"a";40;"private")|.user.login="other")]' >"$FAKE_INLINE"
compare_review() { "$S/learn-diff" review acme/docs#42 "$draft"; }
cp "$F" "$TMP/pre-diff"
ADORNO_DRY_RUN=1 expect_exit 0 "dry run" -- compare_review
expect_jq "preview one point per change" '(.candidates|length)==3 and all(.candidates[];.origin=="learn-diff")'
cmp -s "$F" "$TMP/pre-diff" && ok "preview writes nothing" || ko "preview wrote state"
expect_exit 0 "compare the matching submitted review" -- compare_review
expect_jq "inclusive ±3, one rewrite, no third-party text" '(.kept|length)==3 and [.dropped[].line]==[40]
  and [.added[].line]==[44] and [.reworded[]|[.before,.after]]==[["Please rename that","Rename it"]] and (tostring|contains("private")|not)'

expect_exit 0 "list candidates with their origin" -- "$S/learn-list" --all
expect_jq "three linked inferred principles" 'map(select(.origin=="learn-diff")) | length==3 and
  (map(.kind)|sort)==["code","process","voice"] and all(.[];.strength=="inferred" and .seen==1
  and (.evidence[0]|startswith("https://github.com/acme/docs/pull/42#")))'
cp "$F" "$TMP/post-diff"
expect_exit 0 "compare again" -- compare_review
expect_jq "no reinforcement on replay" '.candidates==[]'
cmp -s "$F" "$TMP/post-diff" && ok "identical candidate state" || ko "replay wrote state"
cp "$FAKE_INLINE" "$TMP/submitted"
printf '[]\n' >"$FAKE_INLINE"
jq '.inline=0|.folded=true' "$TMP/pr/review-posted.json" >"$TMP/folded"
mv "$TMP/pr/review-posted.json" "$TMP/posted"
cp "$TMP/folded" "$TMP/pr/review-posted.json"
expect_exit 0 "422 fold" -- compare_review
expect_jq "no inline drops when every comment was folded" '.dropped==[] and .candidates==[]'
mv "$TMP/posted" "$TMP/pr/review-posted.json"
printf '{}\n' >"$FAKE_INLINE"
expect_exit 1 "incomplete GitHub page fails closed" -- compare_review
cp "$TMP/submitted" "$FAKE_INLINE"
expect_exit 0 "writer deduplicates an observation even after a stale read" -- note --key stale-read --learn-diff "$pr#discussion_r4" --evidence "$pr#discussion_r4"
cmp -s "$F" "$TMP/post-diff" && ok "no duplicate after stale read" || ko "stale read changed the queue"
for field in user.login pull_request_review_id; do
  jq "del(.[2].$field)" "$TMP/submitted" >"$FAKE_INLINE"
  expect_exit 1 "reject a comment missing $field on a later page" -- compare_review
  cmp -s "$F" "$TMP/post-diff" && ok "missing $field leaves no candidate" || ko "missing $field wrote state"
done

jq '.comments |= .[:2] | .comments[1].line=13' "$draft" >"$TMP/overlap"
mv "$TMP/overlap" "$draft"
jq '.inline=2 | .folded=false' "$TMP/folded" >"$TMP/pr/review-posted.json"
jq '.[:2] | .[0].line=12 | .[1].line=16 | reverse' "$TMP/submitted" >"$FAKE_INLINE"
expect_exit 0 "overlapping windows for identical texts, submitted out of order" -- compare_review
expect_jq "10 and 13 pair with 12 and 16 without extra changes" '
  [.kept[].line]==[12,16] and .dropped==[] and .added==[] and .reworded==[] and .candidates==[]'
cmp -s "$F" "$TMP/post-diff" && ok "no spurious observations" || ko "matching repeated texts wrote state"
jq '.[:2] | .[1].line=16' "$TMP/submitted" >"$FAKE_INLINE"
expect_exit 0 "exact match competes with two compatible pairs" -- compare_review
expect_jq "10 and 13 pair with 13 and 16" '
  [.kept[].line]==[13,16] and .dropped==[] and .added==[] and .reworded==[] and .candidates==[]'
jq '.[:2] | .[1].line=16 | .[1].body="Changed"' "$TMP/submitted" >"$FAKE_INLINE"
ADORNO_DRY_RUN=1 expect_exit 0 "one unchanged text and one rewrite" -- compare_review
expect_jq "keep both pairs when the unchanged count ties" '
  [.kept[].line]==[13] and [.reworded[].line]==[16] and .dropped==[] and .added==[]'
jq '.[:1]' "$TMP/submitted" >"$FAKE_INLINE"
ADORNO_DRY_RUN=1 expect_exit 0 "only the second identical comment survives" -- compare_review
expect_jq "keep the exact line and remove the earlier draft" '
  [.kept[].line]==[13] and [.dropped[].line]==[10] and .added==[] and .reworded==[]'
jq '.comments[0].body="Add tests" | .comments[1].body="Typo in name"' "$draft" >"$TMP/rewrites"
mv "$TMP/rewrites" "$draft"
jq '.[:1] | .[0].body="Please fix the typo"' "$TMP/submitted" >"$FAKE_INLINE"
ADORNO_DRY_RUN=1 expect_exit 0 "only the second comment survives, rewritten" -- compare_review
expect_jq "rewrite the exact-line draft and preserve the dropped evidence" '
  [.reworded[] | [.line,.before,.after]]==[[13,"Typo in name","Please fix the typo"]]
  and [.dropped[] | [.line,.body]]==[[10,"Add tests"]] and .added==[] and .kept==[]'
jq '.[:2] | .[0].line=10 | .[0].body="Typo in name" | .[1].line=13 | .[1].body="Add tests"' "$TMP/submitted" >"$FAKE_INLINE"
expect_exit 0 "two nearby drafts exchange places" -- compare_review
expect_jq "unchanged text wins over distance without reusing a submission" '
  ([.kept[].id] | sort)==[1,2] and .dropped==[] and .added==[] and .reworded==[] and .candidates==[]'
printf '[]\n' >"$FAKE_REVIEWS"
expect_exit 0 "no review" -- compare_review
expect_jq "no assumed drops when missing" '.=={submitted:false}'
printf '[{"user":{"login":"octocat"},"state":"PENDING","html_url":"%s#pullrequestreview-8"}]\n' "$pr" >"$FAKE_REVIEWS"
expect_exit 0 "pending review" -- compare_review
expect_jq "no assumed drops when pending" '.=={submitted:false}'
cmp -s "$F" "$TMP/post-diff" && ok "no state change" || ko "missing review wrote state"

echo "learn-diff replies"
export FAKE_CONVERSATION="$TMP/conversation"
replies="$TMP/pr/replies"
printf 'Long reply\n' >"$replies/T1.md"; printf 'Unsent\n' >"$replies/T2.md"; printf 'Posted\n' >"$replies/C1.md"
jq -n --arg pr "$pr" '{repo:"acme/docs",pr:{number:42},threads:[
  {id:"T1",comments:[{url:($pr+"#discussion_r123"),createdAt:"2026-03-01T10:00:00Z",body:"private"}]}]}' >"$TMP/pr/feedback.json"
jq -n --arg pr "$pr" '{C1:($pr+"#issuecomment-456")}' >"$replies/posted.json"
jq -n --arg pr "$pr" '[{user:{login:"octocat"},id:456,html_url:($pr+"#issuecomment-456"),body:"Posted"}]' >"$FAKE_CONVERSATION"
jq -n --arg pr "$pr" 'def reply($id;$date;$who): {id:$id,user:{login:$who},html_url:($pr+"#discussion_r"+($id|tostring)),
  in_reply_to_id:123,created_at:$date,body:"Short"}; [reply(321;"2026-03-01T10:01:00Z";"octocat"),
  reply(322;"2026-03-01T10:02:00Z";"other"),reply(11;"2026-02-01T10:00:00Z";"octocat")]' >"$FAKE_INLINE"
expect_exit 0 "thread reply after the draft and exact conversation URL" -- "$S/learn-diff" replies acme/docs#42 "$replies"
expect_jq "resolved threads count, unsent drafts and old comments do not" '
  [.kept[].id] == [456] and [.reworded[] | [.id,.before,.after]] == [[321,"Long reply","Short"]]
  and .dropped == [] and .added == [] and (tostring|contains("private")|not)'

expect_exit 0 "one principle across distinct posted comments" -- "$S/learn-list" --ready
expect_jq "two shortened texts share a voice key" '[.[] | select(.origin=="learn-diff" and .kind=="voice")|.seen]==[2]'

printf '%s\n' '{"repo":"acme/docs","pr":{"number":41}}' >"$TMP/pr/feedback.json"
expect_exit 1 "refuses feedback from another PR" -- "$S/learn-diff" replies acme/docs#42 "$replies"

echo "learn-diff repo memory"
vault="$TMP/vault"
git init -q -b memory "$vault"
git -C "$vault" config user.email fixture@example.com
git -C "$vault" config user.name Fixture
mkdir -p "$vault/repos/docs"
radar="$vault/repos/docs/review-radar.md"
printf -- '- [ ]\302\240Check rounding. (seen: 2)\n\n## Occurrences\n### 2026-03-10 %s#discussion_r90' "$pr" >"$radar"
git -C "$vault" add repos
git -C "$vault" commit -qm base
jq --arg vault "$vault" '.defaults.owner={memory:$vault,memory_branch:"memory",memory_push:false}' \
  "$ROOT/tests/fixtures/repos.json" >"$HOME/.adorno/registry.json"
export ADORNO_JOURNAL=0
ghs="$ROOT/src/skills/adorno-github/scripts"
active="$("$ghs/run-begin" --workflow workflow:review:requested --mode pending --level L3 --repo acme/docs | jq -er .id)"
echo '{"comments":[]}' >"$draft"
jq '.inline=0' "$TMP/folded" >"$TMP/pr/review-posted.json"
jq -n --arg pr "$pr" '[{id:8,state:"COMMENTED",user:{login:"octocat"},html_url:($pr+"#pullrequestreview-8")}]' >"$FAKE_REVIEWS"
jq --arg pr "$pr" '.[0:2] | .[0].body="Check rounding." | .[1].body="Another test case."
  | map(.html_url=($pr+"#discussion_r9"+(.id|tostring)))' "$TMP/submitted" >"$FAKE_INLINE"
cp "$radar" "$TMP/radar-before"
radar_id() { (cd "$vault" && "$ROOT/src/skills/adorno-memory/scripts/repo-check" acme/docs --diff HEAD) | jq -er '.[0].id'; }
before_id="$(radar_id)"
echo edit >>"$radar"
expect_exit 4 "dirty repository note refuses the sighting" -- compare_review
expect_exit 0 "profile captured independently" -- "$S/learn-list" --all
expect_jq "both profile signals survived refusal" '[.[] | .evidence[] | select(test("#discussion_r9[12]$"))] | length == 2'
cp "$TMP/radar-before" "$radar"
second="$("$ghs/run-begin" --workflow workflow:pr:watch --mode auto --level L3 --repo acme/docs | jq -er .id)"
expect_exit 0 "retry with the chosen overlapping run" -- "$S/learn-diff" --run "$active" review Acme/DOCS#42 "$draft"
expect_exit 0 "close unrelated run" -- "$ghs/run-end" "$second" "done"
expect_jq "unrelated run received no sighting" 'has("memory") | not'
expect_exit 0 "replay repository review signals" -- compare_review
cp "$FAKE_INLINE" "$TMP/current-review"
jq '.[0:1] | .[0].html_url |= sub("91$";"90")' "$TMP/current-review" >"$FAKE_INLINE"
expect_exit 0 "replay the first unterminated occurrence" -- compare_review
[ "$before_id" = "$(radar_id)" ] && ok "radar ID survives increment and replay" || ko "radar ID changed"
cp "$TMP/current-review" "$FAKE_INLINE"
expect_exit 0 "only repo candidates" -- "$S/learn-list" --repo acme/docs
expect_jq "one radar suggestion with its path" 'map([.repo_kind,.proposal,.seen,.paths])==[["radar","Another test case.",1,["a"]]]'
if grep -q 'Check rounding. (seen: 3)$' "$radar" && [ "$(git -C "$vault" rev-list --count HEAD)" = 2 ] \
    && [ "$(grep -c '^### .*discussion_r9[01]$' "$radar")" = 2 ]; then
  ok "only one commit for a matched line"
else ko "wrong radar count or commits"; fi
jq -n --arg pr "$pr" '{repo:"acme/docs",viewer:"octocat",pr:{number:42,mine:true,crossRepository:false},
  threads:[{id:"F1",path:"src/price",comments:[{author:"reviewer",body:"Validate inputs.",url:($pr+"#discussion_r11")}]}],
  conversation:[{author:"octocat",body:"Mine",url:($pr+"#issuecomment-2")} ]}' >"$TMP/pr/feedback.json"
expect_exit 0 "received feedback and own comments" -- "$S/learn-diff" replies acme/docs#42 "$replies"
expect_exit 0 "replay received feedback" -- "$S/learn-diff" replies acme/docs#42 "$replies"
expect_exit 0 "feedback queue" -- "$S/learn-list" --repo acme/docs
expect_jq "only incoming feedback is a candidate" 'map(select(.repo_kind=="feedback")|[.proposal,.from,.seen])==[["Validate inputs.","reviewer",1]]'
cp "$F" "$TMP/repo-diff"
jq '.pr.mine=false | .threads[0].comments[0].url+="not-mine"' "$TMP/pr/feedback.json" >"$TMP/foreign"
mv "$TMP/foreign" "$TMP/pr/feedback.json"
expect_exit 0 "feedback on a colleague's PR" -- "$S/learn-diff" replies acme/docs#42 "$replies"
cmp -s "$F" "$TMP/repo-diff" && ok "no feedback learned from another author's PR" || ko "foreign feedback queued"
expect_exit 0 "end the trusted learn-diff run" -- "$ghs/run-end" "$active" "done"
expect_jq "disabled memory push is reported" '.memory.pushed == false and (.memory.reason|contains("disabled"))'

repo_note="$ROOT/src/skills/adorno-memory/scripts/repo-note"
radar_key="$(jq -er '.[]|select(.repo_kind=="radar")|.key' "$F")"
decision="$("$ghs/run-begin" --workflow workflow:repo:learn --mode auto --level L2 --repo acme/docs | jq -er .id)"
expect_exit 0 "approve the radar proposal" -- "$repo_note" apply "$radar_key"
"$ghs/run-end" "$decision" "done" >/dev/null
active="$("$ghs/run-begin" --workflow workflow:review:requested --mode pending --level L3 --repo acme/docs | jq -er .id)"
tip="$(git -C "$vault" rev-parse HEAD)"
expect_exit 0 "replay after acceptance" -- compare_review
workspace="$HOME/.adorno/workspaces/acme__docs/pr-42"
git init -q "$workspace"
touch "$workspace/.git/adorno-untrusted"
jq 'map(.html_url+="new")' "$FAKE_INLINE" >"$TMP/from-fork"
mv "$TMP/from-fork" "$FAKE_INLINE"
expect_exit 0 "prior fork workspace despite a trusted cwd" -- compare_review
mv "$workspace" "$TMP/cleaned-workspace"
for cross in true null; do
  jq --arg suffix "$cross" 'map(.html_url+=$suffix)' "$TMP/current-review" >"$FAKE_INLINE"
  FAKE_CROSS="$cross" expect_exit 0 "preserve comparison after workspace cleanup (cross=$cross)" -- compare_review
  expect_jq "profile signals preserved" '.added|length==2'
  expect_exit 0 "profile after cleanup" -- "$S/learn-list" --all
  expect_jq "both signals recorded on the profile" "[.[]|.evidence[]|select(endswith(\"$cross\"))]|length==2"
done
[ "$tip" = "$(git -C "$vault" rev-parse HEAD)" ] && ok "no replay or untrusted increment" || ko "unexpected radar write"
: >"$TMP/trace"
GIT_TRACE="$TMP/trace" expect_exit 0 "end without new sightings" -- "$ghs/run-end" "$active" "done"
expect_jq "no receipt and no attempted sync" 'has("memory") | not'
if grep -q 'built-in: git push ' "$TMP/trace"; then ko "unexpected push"; else ok "no push for forks"; fi

echo "one point, by key"
cp "$MEMFIX/learn/candidates.json" "$F"
expect_exit 0 "a pending point that is ready" -- "$S/learn-list" --key batch-reads
if jq -e --slurpfile c "$F" '. == [$c[0]["batch-reads"]]' >/dev/null 2>&1 <<<"$out"
then ok "that point alone, whole, in an array"; else ko "that point alone, whole, in an array" "$out"; fi
expect_exit 0 "a pending point not ready yet" -- "$S/learn-list" --key rare-idea
expect_jq "listed all the same" '[.[].key] == ["rare-idea"]'
expect_exit 0 "a point put off" -- "$S/learn-list" --key later-thing
expect_jq "listed" '[.[].key] == ["later-thing"]'
expect_exit 0 "a decided point" -- "$S/learn-list" --key tenant-filter
expect_jq "decided: empty" '. == []'
expect_exit 0 "an unknown key" -- "$S/learn-list" --key nope
expect_jq "unknown: empty" '. == []'
expect_exit 0 "a ready point, by file (the workflow's call)" -- "$S/learn-list" --key batch-reads --by-file
if jq -e --slurpfile c "$F" '. == [{file: "engineering-scale.md", points: [$c[0]["batch-reads"]]}]' >/dev/null 2>&1 <<<"$out"
then ok "that point alone under its file"; else ko "that point alone under its file" "$out"; fi
expect_exit 0 "a point not ready yet, by file" -- "$S/learn-list" --key rare-idea --by-file
expect_jq "that point alone under its file" '[.[] | [.file, [.points[].key]]] == [["product.md", ["rare-idea"]]]'
expect_exit 0 "a decided point, by file" -- "$S/learn-list" --key tenant-filter --by-file
expect_jq "decided, by file: empty" '. == []'
expect_exit 2 "--key with an empty value" -- "$S/learn-list" --key ''
expect_exit 2 "--key with --ready" -- "$S/learn-list" --key batch-reads --ready
expect_exit 2 "--all then --key" -- "$S/learn-list" --all --key batch-reads
expect_exit 2 "--key without a value" -- "$S/learn-list" --key
if grep -q 'usage' "$TMP/err"; then ok "usage said on stderr"; else ko "usage said on stderr" "$(cat "$TMP/err")"; fi
expect_exit 2 "--key followed by an option" -- "$S/learn-list" --key --by-file
rm "$F"
expect_exit 2 "usage checked before the candidates file" -- "$S/learn-list" --key

echo "the pinned decisions block"
D="$MEMFIX/decisions.txt"
if [ "$(head -n 1 "$D")" = "adorno-decisions v1" ]; then ok "versioned first line"; else ko "versioned first line"; fi
cp "$MEMFIX/learn/candidates.json" "$F"
"$S/learn-rules" --dir "$MEMFIX/skills/adorno-profile/references" | jq -r '.[].id' >"$TMP/ids"
bad=""
while read -r what id verb rest; do
  case "$what $verb" in
    "point accept"|"point reject:"|"point later:"|"point rephrase:")
      [ "$("$S/learn-list" --key "$id" | jq length)" = 1 ] || bad="$bad $id" ;;
    "rule duplicate-of"|"rule contradicts")
      grep -qx "$id" "$TMP/ids" && grep -qx "$rest" "$TMP/ids" || bad="$bad $id" ;;
    "rule obsolete:") grep -qx "$id" "$TMP/ids" || bad="$bad $id" ;;
    *) bad="$bad [$what $id $verb]" ;;
  esac
done < <(tail -n +2 "$D")
if [ -z "$bad" ]; then ok "every line: a known kind, an open point or a profile rule"; else ko "every line known" "$bad"; fi
kinds="$(tail -n +2 "$D" | awk '{print $1 " " $3}' | sort -u | tr '\n' ',')"
want="point accept,point later:,point reject:,point rephrase:,rule contradicts,rule duplicate-of,rule obsolete:,"
if [ "$kinds" = "$want" ]; then ok "each decision kind once at least"; else ko "each decision kind" "$kinds"; fi
missing=""
while IFS= read -r line; do
  grep -qxF -- "$line" "$ROOT/src/workflows/profile/learn.md" || missing="$missing [$line]"
done <"$D"
if [ -z "$missing" ]; then ok "every fixture line is in profile:learn's example"; else ko "fixture in learn.md" "$missing"; fi
if grep -rlF 'adorno-decisions' "$S" >"$TMP/readers"; then ko "no script reads a decisions block" "$(cat "$TMP/readers")"
else ok "no script reads a decisions block"; fi
echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
