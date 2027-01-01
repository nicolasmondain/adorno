// Pure functions over a run as `GET /api/runs/<id>` returns it (bin/kit_serve.py › normalize). No DOM here.
// Times: `t` is real milliseconds from the start of the run, `u` drawn milliseconds (idle time compressed by the
// server: run.time.segments is the map between the two).

export const VIEWS = ["everything", "agents", "tokens", "workflow"];
export const SPEEDS = [0.5, 1, 2, 4, 8];
export const LANE_H = 34;        // px, a lane's height outside the tokens view
export const BUCKET = 8;         // px: marks of one lane closer than this are drawn as one
export const NODE_BUDGET = 1500; // SVG nodes drawn for the marks of one diagram, whatever the run's size
export const FULL_RUN_MS = 90000; // at 1×, no run takes longer than this to play
// px: a character of the labels' --size-small (12px) monospace font
export const CHAR_W = 7.2; // shortcut: an estimate of the text's width, measure it (getComputedTextLength) if tokens.css changes that font or size
const TOKEN_KEYS = ["in", "out", "cache_read", "cache_write"];

// First index of `sorted` whose key is greater than `value`.
export function upperBound(sorted, value, key = (x) => x) {
  let lo = 0;
  let hi = sorted.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (key(sorted[mid]) <= value) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function segmentAt(run, field, value) {
  const s = run.time.segments;
  return s[Math.min(s.length - 1, Math.max(0, upperBound(s, value, (x) => x[field]) - 1))];
}

// Real time → drawn time, and back: linear inside a segment, clamped to the run.
export function uOf(run, t) {
  const s = segmentAt(run, "t0", t);
  if (s.t1 === s.t0) return s.u0;
  return s.u0 + ((Math.min(Math.max(t, s.t0), s.t1) - s.t0) * (s.u1 - s.u0)) / (s.t1 - s.t0);
}

export function tOf(run, u) {
  const s = segmentAt(run, "u0", u);
  if (s.u1 === s.u0) return s.t0;
  return s.t0 + ((Math.min(Math.max(u, s.u0), s.u1) - s.u0) * (s.t1 - s.t0)) / (s.u1 - s.u0);
}

// What a view shows: the tool calls in "everything" only (spec criterion 16). The position of an event never depends on
// the view.
export function visible(event, view) {
  return view === "everything" || event.type !== "tool.call";
}

export function sumTokens(tokens) {
  return tokens ? TOKEN_KEYS.reduce((n, k) => n + (tokens[k] || 0), 0) : 0;
}

// prefix[i] = the tokens of events 0..i-1, so the tokens spent at a playhead are one lookup.
export function tokenPrefix(run) {
  const prefix = [{ in: 0, out: 0, cache_read: 0, cache_write: 0 }];
  for (const e of run.events) {
    const last = prefix[prefix.length - 1];
    prefix.push(e.tokens ? Object.fromEntries(TOKEN_KEYS.map((k) => [k, last[k] + (e.tokens[k] || 0)])) : last);
  }
  return prefix;
}

// Number of events that have happened at drawn time u.
export function cursorAt(run, u) {
  return upperBound(run.events, u, (e) => e.u);
}

// The lanes' heights: all the same, except in the tokens view where a lane adds what it spent to that height (a
// head's two lines need it).
export function laneHeights(run, view) {
  const total = sumTokens(run.totals.tokens);
  return run.lanes.map((lane) => {
    if (view !== "tokens" || !total) return LANE_H;
    return LANE_H + Math.round((160 * sumTokens(run.totals.by_lane[lane.id])) / total);
  });
}

// The lane groups, top to bottom (spec A14; `group` as bin/kit_serve.py › lanes_of gives it). Other, the agents of no
// known family, sits with the agents, above System.
const LANE_GROUPS = [["session", "Session"], ["framing", "Framing"], ["build", "Build"], ["review", "Review"],
  ["fix-decide", "Fix & decide"], ["other", "Other"], ["system", "System"]];

// The run's lanes under their group, in that order, a lane's own order kept inside it; a group with no lane is left
// out, a group this list does not know goes to Other.
export function groupLanes(lanes) {
  const groups = LANE_GROUPS.map(([id, label]) => ({ id, label, lanes: [] }));
  const other = groups.find((g) => g.id === "other");
  for (const lane of lanes) (groups.find((g) => g.id === lane.group) || other).lanes.push(lane);
  return groups.filter((g) => g.lanes.length);
}

// An agent bar's label, from what the journal recorded only (spec A15): its fix round, its findings by severity
// (schema.json's order), its self-review's fixed count (a recorded 0 included). No fact, no label: "".
export function factsLabel(facts = {}) {
  const found = facts.findings || {};
  return [
    "round" in facts ? `round ${facts.round}` : null,
    ...["blocker", "major", "minor", "question"].map((s) => (s in found ? `${found[s]} ${s}` : null)),
    "self_review_fixed" in facts ? `self-review fixed ${facts.self_review_fixed}` : null,
  ].filter(Boolean).join(" · ");
}

// Marks that stand for themselves, never merged with their neighbours.
const SINGULAR = new Set(["agent.spawn", "agent.return", "checkpoint", "answer", "guard", "github", "run.begin", "run.end"]);

// The marks to draw for the events run.events[from..to) at a zoom (px per drawn ms): one per event, except the
// marks of one lane that fall in the same bucket of pixels, drawn as one with a count. When that is still more than
// the node budget, the buckets widen and nothing stands for itself any more.
export function marksFor(run, view, from, to, zoom) {
  for (let bucket = BUCKET; ; bucket *= 2) {
    const marks = new Map();
    for (let i = from; i < to; i += 1) {
      const e = run.events[i];
      if (!visible(e, view)) continue;
      const x = e.u * zoom;
      const width = e.type === "model.turn" ? (uOf(run, e.t + e.dur) - e.u) * zoom : 0;
      const kind = e.to !== null && e.to !== e.from ? "arrow" : width >= bucket ? "bar" : "tick";
      const alone = kind === "bar" || (bucket === BUCKET && SINGULAR.has(e.type));
      const slot = alone ? `#${i}` : Math.floor(x / bucket);
      const key = `${kind}|${kind === "arrow" ? e.type : ""}|${e.from}|${e.to}|${slot}`;
      const mark = marks.get(key);
      if (mark) mark.events.push(i);
      else marks.set(key, { kind, type: e.type, from: e.from, to: e.to, x, width, events: [i] });
    }
    // a mark is a group, its title and its shape; an arrow has a tip, and at most a sign and a count
    let nodes = 0;
    for (const mark of marks.values()) nodes += mark.kind === "arrow" ? 6 : 3;
    if (nodes <= NODE_BUDGET || bucket > 1e7) return [...marks.values()];
  }
}

export const LIVE_MS = 3600000; // an open run whose last event is younger than this is live (spec A4, A6)
const DAY_NAME = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" });

// The browser's local day of an instant (an ISO string or ms), "YYYY-MM-DD".
export function dayOf(at) {
  const d = new Date(at);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

// "Today · Wed 16 Dec", "Yesterday · Tue 15 Dec", "Mon 14 Dec"; now in ms.
// shortcut: no year in the label, add it when the runs folder holds runs over a year apart
export function dayLabel(day, now) {
  if (!day) return "No start recorded";
  const yesterday = new Date(now);
  yesterday.setDate(yesterday.getDate() - 1);
  const name = DAY_NAME.format(new Date(`${day}T12:00:00`));
  if (day === dayOf(now)) return `Today · ${name}`;
  return day === dayOf(yesterday) ? `Yesterday · ${name}` : name;
}

// The runs of GET /api/runs (newest first) by local day, in that order: [{day, runs}].
export function byDay(runs) {
  const days = [];
  for (const run of runs) {
    const day = run.start ? dayOf(run.start) : "";
    if (days.at(-1)?.day !== day) days.push({ day, runs: [] });
    days.at(-1).runs.push(run);
  }
  return days;
}

// "live" or "silent" for an open run at now (ms), else null: live, its last event under LIVE_MS old; silent, older
// than that with no token spent. An older open run that spent tokens is neither: it reads "open".
export function liveness(run, now) {
  if (run.outcome !== "open" || !run.last) return null;
  if (now - Date.parse(run.last.t) < LIVE_MS) return "live";
  return sumTokens(run.tokens) === 0 ? "silent" : null;
}

// A run's state (liveness, else its outcome) as its Badge and StatusDot classes (viewer.css); any other is neutral
const STATE_MARK = { live: ["badge-success", "dot-good"], silent: ["badge-warning", "dot-warn"],
  stopped: ["badge-error", "dot-bad"], failed: ["badge-error", "dot-bad"] };
const NEUTRAL = ["", "dot-idle"];
export const stateMark = (state) => STATE_MARK[state] || NEUTRAL;

export const SILENT_DAYS = 7; // the silent card counts the runs whose last event is at most this old; the rest are "older"

// What needs the owner at now (ms), in the strip's order, a kind with no run left out: the runs stopped or failed that
// started today or yesterday, the silent open runs (`runs` within SILENT_DAYS, `older` the others), the runs of today
// the guard refused something to (spec criteria 4, 6).
export function needsYou(runs, now) {
  const yesterday = new Date(now);
  yesterday.setDate(yesterday.getDate() - 1);
  const recent = [dayOf(now), dayOf(yesterday)];
  const silent = runs.filter((r) => liveness(r, now) === "silent");
  const fresh = (r) => now - Date.parse(r.last.t) <= SILENT_DAYS * 86400000;
  return [
    { kind: "stopped", runs: runs.filter((r) => (r.outcome === "stopped" || r.outcome === "failed") && r.start && recent.includes(dayOf(r.start))) },
    { kind: "silent", runs: silent.filter(fresh), older: silent.filter((r) => !fresh(r)) },
    { kind: "guard", runs: runs.filter((r) => r.guard_denied && r.start && dayOf(r.start) === recent[0]) },
  ].filter((need) => need.runs.length || need.older?.length);
}

// "feature:build ×2, issue:fix and 3 more": the workflows of some runs, most frequent first, at most `max` named.
export function tally(runs, max = 3) {
  const counts = new Map();
  for (const run of runs) {
    const name = shortName(run.workflow) || "no workflow";
    counts.set(name, (counts.get(name) || 0) + 1);
  }
  const named = [...counts].sort((a, b) => b[1] - a[1]).map(([w, n]) => (n > 1 ? `${w} ×${n}` : w));
  return named.length > max ? `${named.slice(0, max).join(", ")} and ${named.length - max} more` : named.join(", ");
}

// A workflow's name as a row shows it: workflow:feature:build reads feature:build.
export const shortName = (workflow) => (workflow || "").replace(/^workflow:/, "");

// The home's search (spec A10): a run holds the query, case aside, in its id, workflow (as shortName shows it), a
// repo, an agent's name or its PR (owner/repo#N, or the PR's url).
export function holds(run, query) {
  const q = query.trim().toLowerCase();
  const pr = run.pr ? [`${run.pr.repo}#${run.pr.number}`, run.pr.url] : [];
  return [run.id, shortName(run.workflow), ...run.repos, ...run.agent_names, ...pr].some((text) => (text || "").toLowerCase().includes(q));
}

// Today's figures (spec criterion 7; the cost is GET /api/usage's, read by home.js). stopped holds the failed runs; done, every other ended run (draft,
// ended); the median duration is the ended runs' (an open run's is still growing), null when none has ended.
export function todayKpis(runs, now) {
  const today = runs.filter((r) => r.start && dayOf(r.start) === dayOf(now));
  const stopped = today.filter((r) => r.outcome === "stopped" || r.outcome === "failed").length;
  const open = today.filter((r) => r.outcome === "open").length;
  const ended = today.filter((r) => r.outcome !== "open").map((r) => r.duration_ms).sort((a, b) => a - b);
  const mid = ended.length >> 1;
  return {
    runs: today.length, done: today.length - stopped - open, stopped, open,
    median_ms: ended.length ? (ended.length % 2 ? ended[mid] : (ended[mid - 1] + ended[mid]) / 2) : null,
    out: today.reduce((n, r) => n + (r.tokens.out || 0), 0),
  };
}

export function formatDuration(ms) {
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")} min`;
}

// A duration in the sidebar's few characters: "42 s", "9m", "2h".
export function shortDuration(ms) {
  const s = Math.round(ms / 1000);
  return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)}m` : `${Math.floor(s / 3600)}h`;
}

export const RECENT_DAYS = 7; // the sidebar draws the runs started in these last days; the older ones on demand

// The sidebar's runs (GET /api/runs's, newest first) at now (ms): {recent, older}, a run with no start among the older.
export function splitRecent(runs, now) {
  const since = now - RECENT_DAYS * 86400000;
  const recent = [], older = [];
  for (const run of runs) (run.start && Date.parse(run.start) >= since ? recent : older).push(run);
  return { recent, older };
}

// The cost of the runs of each of the last RECENT_DAYS local days at now (ms), oldest first: the sum of their `usd`
// (GET /api/runs; null when not measured, left out), a run counted on the day it ended.
export function dailyCost(runs, now) {
  const sums = new Map();
  for (let back = RECENT_DAYS - 1; back >= 0; back--) {
    const day = new Date(now);
    day.setDate(day.getDate() - back);
    sums.set(dayOf(day), 0);
  }
  for (const run of runs) {
    const day = run.usd === null || run.usd === undefined ? null : dayOf(run.end || run.start);
    if (sums.has(day)) sums.set(day, sums.get(day) + run.usd);
  }
  return [...sums.values()];
}

// A cost as the page writes it, never "$0.00": "< $0.01" under half a cent.
export const formatUsd = (usd) => (usd < 0.005 ? "< $0.01" : `$${usd.toFixed(2)}`);

// Runs by their first repo, in the order of each repo's newest run: [{repo, runs}], repo "" for the runs with none.
export function byRepo(runs) {
  const groups = new Map();
  for (const run of runs) {
    const repo = run.repos[0] || "";
    if (!groups.has(repo)) groups.set(repo, []);
    groups.get(repo).push(run);
  }
  return [...groups].map(([repo, list]) => ({ repo, runs: list }));
}

export function formatClock(ms) {
  const s = Math.floor(ms / 1000);
  const hours = Math.floor(s / 3600);
  const rest = `${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  return hours ? `${hours}:${rest}` : rest;
}

export function formatCount(n) {
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e4) return `${Math.round(n / 1e3)}k`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}k`;
  return String(n);
}

export function formatTokens(tokens) {
  if (!tokens) return "";
  return `${formatCount(tokens.in)} in · ${formatCount(tokens.out)} out · ${formatCount(tokens.cache_read + tokens.cache_write)} cache`;
}

// What two runs differ by, for the comparison table: [label, a, b] with numbers where a difference means something.
export function compareRows(a, b) {
  const rounds = (r) => r.rounds.length;
  const count = (r, type, test = () => true) => r.events.filter((e) => e.type === type && test(e)).length;
  const agents = (r) => r.lanes.filter((l) => l.kind === "agent").length;
  return [
    ["duration", a.duration_ms, b.duration_ms, formatDuration],
    ["agents", agents(a), agents(b), String],
    ["fix rounds", rounds(a), rounds(b), String],
    ["guard refusals", count(a, "guard", (e) => e.d.decision === "deny"), count(b, "guard", (e) => e.d.decision === "deny"), String],
    ["tokens in", a.totals.tokens.in, b.totals.tokens.in, formatCount],
    ["tokens out", a.totals.tokens.out, b.totals.tokens.out, formatCount],
    ["cache read", a.totals.tokens.cache_read, b.totals.tokens.cache_read, formatCount],
    ["cache write", a.totals.tokens.cache_write, b.totals.tokens.cache_write, formatCount],
  ];
}

const ENDED = { done: "done", draft: "ended as a draft", stopped: "stopped", failed: "failed", ended: "ended", open: "still open" };
const TIMES = { 1: "once", 2: "twice" };

// The run's title (spec criterion 10), from its fields only: same run, same sentence. "<workflow> <how it ended>", then
// how often it was reviewed, then its PR as the server read it (run.pr), "opened" when the run holds an open_pr event;
// a part the journal does not hold is left out.
export function runTitle(run) {
  const rounds = run.story?.reviews?.length || 0;
  const opened = run.events.some((e) => e.type === "github" && e.d.action === "open_pr");
  return [
    [shortName(run.workflow), ENDED[run.outcome] || run.outcome].filter(Boolean).join(" "),
    rounds ? `reviewed ${TIMES[rounds] || `${rounds} times`}` : null,
    run.pr ? `PR #${run.pr.number}${opened ? " opened" : ""}` : null,
  ].filter(Boolean).join(", ");
}
