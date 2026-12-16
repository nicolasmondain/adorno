// The home: what needs the owner, today's figures, then the runs by local day (today open, earlier days collapsed
// with their count), narrowed by the search and the workflow chips. Only the rows of an open day are in the page, so
// a list of thousands of runs stays light.

import { el } from "./dom.js";
import { byDay, dayLabel, dayOf, formatCount, formatDuration, holds, liveness, needsYou, shortName, todayKpis } from "./model.js";

const FOUND_ROWS = 200; // rows a query draws across days, so one that every run holds keeps the page light

// A bar for a share of the day's largest value, then its text. dashed: a silent run's duration.
function measure(value, max, text, dashed = false) {
  const bar = el("span", { class: `meter${dashed ? " dashed" : ""}`, "aria-hidden": "true" }, el("span"));
  bar.firstChild.style.width = `${Math.round((100 * value) / Math.max(1, max))}%`;
  return [bar, el("span", { text })];
}

function row(run, now, max) {
  const state = liveness(run, now) || run.outcome;
  const out = run.tokens.out || 0;
  return el("tr", { "data-run": run.id },
    el("td", {}, el("a", { href: `#run=${encodeURIComponent(run.id)}`, title: run.id, text: shortName(run.workflow) || run.id })),
    el("td", { text: run.repos.join(", ") }),
    el("td", {}, el("time", { datetime: run.start, text: run.start ? new Date(run.start).toTimeString().slice(0, 5) : "" })),
    el("td", { class: "measure" }, ...measure(run.duration_ms, max.duration, formatDuration(run.duration_ms), state === "silent")),
    el("td", {}, el("span", { class: `badge ${run.outcome === "open" ? "open" : ""}`, text: state }),
      run.guard_denied ? el("span", { class: "badge signal guard", title: "guard refusals", text: `${run.guard_denied} refused` }) : null,
      run.bad_lines ? el("span", { class: "badge signal", text: `${run.bad_lines} unreadable` }) : null),
    el("td", { text: String(run.agents) }),
    el("td", { class: "measure" }, ...measure(out, max.out, formatCount(out))));
}

const LINKED = 5; // shortcut: a card links its first 5 runs and counts the rest, link them all once search (slice 1.4) can list a card's runs

// A card of the strip: its count and what it stands for, a hint, then a link to each run (nothing in it acts on a
// run: the server is read only, spec A3).
const NEEDS = {
  stopped: { title: (runs) => [runs.length, `${runs.length === 1 ? "run" : "runs"} stopped or failed`],
    detail: (run) => `${run.outcome} · ${run.last ? run.last.label : "no event"}` },
  silent: { title: (runs) => [runs.length, `open ${runs.length === 1 ? "run" : "runs"} silent for over an hour, no token spent`],
    hint: "End it with run-end <id> stopped, or resume its workflow.",
    detail: (run) => `last event ${new Date(run.last.t).toTimeString().slice(0, 5)}` },
  guard: { title: (runs) => {
    const n = runs.reduce((sum, r) => sum + r.guard_denied, 0);
    return [n, `guard ${n === 1 ? "refusal" : "refusals"} today`];
  },
    detail: (run) => `${run.guard_denied} refused` },
};

function card({ kind, runs }) {
  const { title, hint, detail } = NEEDS[kind];
  const [count, text] = title(runs);
  return el("li", { class: "need", "data-need": kind },
    el("h3", {}, el("span", { class: "need-count", text: String(count) }), " ", text),
    hint ? el("p", { class: "hint", text: hint }) : null,
    el("ul", {}, ...runs.slice(0, LINKED).map((run) => el("li", {},
      el("a", { href: `#run=${encodeURIComponent(run.id)}`, title: run.id, text: shortName(run.workflow) || run.id }),
      " ", el("small", { text: detail(run) })))),
    runs.length > LINKED ? el("p", { class: "hint", text: `and ${runs.length - LINKED} more` }) : null);
}

function strip(runs, now) {
  const needs = needsYou(runs, now);
  return el("section", { class: "needs", "aria-labelledby": "needs-title" },
    el("h2", { id: "needs-title", text: "Needs you" }),
    needs.length
      ? el("ul", { class: "need-cards" }, ...needs.map(card))
      : el("p", { class: "empty", text: "Nothing needs you: no run stopped today or yesterday, none silent, no guard refusal today." }));
}

function band(runs, now) {
  const k = todayKpis(runs, now);
  const figure = (label, value) => el("div", {}, el("dt", { text: label }), el("dd", { text: value }));
  return el("dl", { class: "kpis", "aria-label": "Today" },
    figure("runs today", String(k.runs)),
    figure("done / stopped / open", `${k.done} / ${k.stopped} / ${k.open}`),
    figure("median duration", k.median_ms === null ? "none ended" : formatDuration(k.median_ms)),
    figure("tokens out", formatCount(k.out)));
}

// One day: its toggle, and its rows only while it is open (view.days[day] keeps what the reader chose). While a
// query is set, every day shown holds a match and opens with its first `limit` rows (none: it stays collapsed), a
// button drawing the rest, without touching view.days: clearing the query gives the days back as the reader left
// them. The bars compare the runs of that day.
function day({ day: key, runs }, now, view, limit = runs.length) {
  const id = `day-${key || "none"}`;
  const body = el("tbody");
  const table = el("table", { class: "home-runs", id },
    el("thead", {}, el("tr", {}, ...["workflow", "repo", "started", "duration", "outcome", "agents", "tokens out"]
      .map((t) => el("th", { text: t, scope: "col" })))),
    body);
  const toggle = el("button", { class: "day-toggle", "data-day": key, "aria-controls": id },
    dayLabel(key, now), " ", el("span", { class: "count", text: `${runs.length} run${runs.length === 1 ? "" : "s"}` }));
  const show = (open, rows = runs.length) => {
    if (!view.query) view.days[key] = open;
    toggle.setAttribute("aria-expanded", String(open));
    table.hidden = !open;
    if (!open) return body.replaceChildren();
    const max = runs.reduce((m, r) => ({ duration: Math.max(m.duration, r.duration_ms), out: Math.max(m.out, r.tokens.out || 0) }),
      { duration: 0, out: 0 });
    const more = el("button", { class: "more", text: `Show all ${runs.length} runs of this day`, on: { click: () => { show(true); body.rows[rows].querySelector("a").focus(); } } });
    body.replaceChildren(...runs.slice(0, rows).map((run) => row(run, now, max)),
      rows < runs.length ? el("tr", {}, el("td", { colspan: 7 }, more)) : null);
  };
  toggle.addEventListener("click", () => show(toggle.getAttribute("aria-expanded") !== "true"));
  if (view.query) show(limit > 0, limit);
  else show(view.days[key] ?? key === dayOf(now));
  return el("section", { class: "day" }, el("h2", {}, toggle), table);
}

// runs: GET /api/runs's list, now: its `now` in ms. view: {workflow, query, days}, kept by the caller across renders.
// Typing redraws the days only, so the field keeps its focus and caret.
export function renderHome(root, runs, now, view) {
  const counts = new Map();
  for (const run of runs) counts.set(run.workflow, (counts.get(run.workflow) || 0) + 1);
  const chip = (workflow, label, count) => el("button", {
    class: "chip", "data-workflow": workflow, "aria-pressed": String(view.workflow === workflow),
    on: { click: () => { view.workflow = workflow; renderHome(root, runs, now, view); root.querySelector(`.chip[data-workflow="${CSS.escape(workflow)}"]`).focus(); } },
  }, label, " ", el("span", { class: "count", text: String(count) }));
  const days = el("div");
  const found = el("output", { class: "count", for: "search" });
  const list = () => {
    const shown = runs.filter((run) => (!view.workflow || run.workflow === view.workflow) && (!view.query || holds(run, view.query)));
    found.textContent = view.query ? `${shown.length} of ${runs.length} runs` : "";
    let left = FOUND_ROWS;
    days.replaceChildren(...(view.query && !shown.length
      ? [el("p", { class: "empty", text: "No run's id, workflow, repo, agent or PR holds that text." })]
      : byDay(shown).map((d) => {
        const limit = Math.min(left, d.runs.length);
        left -= limit;
        return day(d, now, view, limit);
      })));
  };
  list();
  root.replaceChildren(
    ...(runs.length ? [strip(runs, now), band(runs, now)] : []),
    el("div", { class: "search", role: "search" },
      el("input", { type: "search", id: "search", value: view.query || null, autocomplete: "off",
        placeholder: "Find a run, a PR, an agent, a repo…", "aria-label": "Find a run, a PR, an agent, a repo",
        "aria-keyshortcuts": "Control+K Meta+K", on: { input: (e) => { view.query = e.target.value.trim(); list(); } } }),
      el("kbd", { "aria-hidden": "true", text: "⌘K" }), found),
    el("div", { class: "chips", role: "group", "aria-label": "Workflow" },
      chip("", "all", runs.length),
      ...[...counts].filter(([w]) => w).sort((a, b) => b[1] - a[1]).map(([w, n]) => chip(w, shortName(w), n))),
    runs.length === 0
      ? el("p", { class: "empty", text: "No journal yet: a run opened with run-begin writes one under ~/.adorno/runs." })
      : days);
}
