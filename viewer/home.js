// The home: what needs the owner, today's figures, then the runs by local day (today open, earlier days collapsed
// with their count), narrowed by the search, a "Needs you" card and the workflow chips. Only the rows of an open day
// are in the page, so a list of thousands of runs stays light.

import { el } from "./dom.js";
import { SILENT_DAYS, byDay, dayLabel, dayOf, formatCount, formatDuration, formatUsd, holds, liveness, needsYou, shortName, stateMark, tally, todayKpis } from "./model.js";

const FOUND_ROWS = 200; // rows a query draws across days, so one that every run holds keeps the page light

// A bar for a share of the day's largest value, then its text. dashed: a silent run's duration.
function measure(value, max, text, dashed = false) {
  const bar = el("span", { class: `meter${dashed ? " dashed" : ""}`, "aria-hidden": "true" }, el("span"));
  bar.firstChild.style.width = `${Math.round((100 * value) / Math.max(1, max))}%`;
  return [bar, el("span", { text })];
}

function row(run, now, max) {
  const state = liveness(run, now) || run.outcome;
  const [badge, dot] = stateMark(state);
  const out = run.tokens.out || 0;
  return el("tr", { "data-run": run.id },
    el("td", {}, el("a", { href: `#run=${encodeURIComponent(run.id)}`, title: run.id, text: shortName(run.workflow) || run.id })),
    el("td", { text: run.repos.join(", ") }),
    el("td", {}, el("time", { datetime: run.start, text: run.start ? new Date(run.start).toTimeString().slice(0, 5) : "" })),
    el("td", { class: "measure" }, ...measure(run.duration_ms, max.duration, formatDuration(run.duration_ms), state === "silent")),
    el("td", {}, el("span", { class: `status-dot ${dot}${state === "live" ? " pulse" : ""}`, "aria-hidden": "true" }),
      el("span", { class: `badge badge-status ${badge}`, text: state }),
      run.guard_denied ? el("span", { class: "badge badge-error guard", title: "guard refusals", text: `${run.guard_denied} refused` }) : null,
      run.bad_lines ? el("span", { class: "badge badge-error", text: `${run.bad_lines} unreadable` }) : null),
    el("td", {}, String(run.agents), el("span", { class: "unit", text: run.agents === 1 ? " agent" : " agents" })),
    el("td", { class: "measure" }, ...measure(out, max.out, formatCount(out)), el("span", { class: "unit", text: " out" })));
}

const hhmm = (iso) => new Date(iso).toTimeString().slice(0, 5);
const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;

// A card of the strip: [mono label, title, one sentence] from counts and workflow names, never a list of its runs, so
// the strip's height does not follow their number (spec criterion 4). Nothing in it acts on a run: the server is read
// only (spec A3).
const NEEDS = {
  stopped: (runs) => {
    if (runs.length > 1) return [`${runs.length} stopped or failed · since yesterday`, `${runs.length} runs stopped or failed`, `${tally(runs)}.`];
    const [run] = runs;
    return [`${run.outcome} · ${hhmm(run.start)}`, [shortName(run.workflow) || run.id, run.repos.join(", ")].filter(Boolean).join(" — "),
      `${run.outcome[0].toUpperCase()}${run.outcome.slice(1)} after ${formatDuration(run.duration_ms)}, ${plural(run.agents, "agent")}.`];
  },
  silent: (runs) => [`${runs.length} open, silent for 1 h +`, "Probably abandoned sessions",
    runs.length ? `${tally(runs)}, no token spent.` : `None silent in the last ${SILENT_DAYS} days.`],
  guard: (runs) => {
    const n = plural(runs.reduce((sum, r) => sum + r.guard_denied, 0), "refusal");
    if (runs.length > 1) return ["guard · today", `${n} in ${runs.length} runs`, `${tally(runs)}. Open the moments in each run.`];
    const [run] = runs;
    return ["guard · today", `${n} in ${[shortName(run.workflow) || run.id, ...run.repos.map((r) => `(${r})`)].join(" ")}`,
      "Open the moments in the run."];
  },
};

// A card is a toggle (aria-pressed) narrowing the runs below to its own (spec criterion 5); the silent one also
// carries "+ N older", which widens that list to the silent runs past SILENT_DAYS (criterion 6).
function card(need, view, press, widen) {
  const [label, title, text] = NEEDS[need.kind](need.runs);
  const pressed = view.need === need.kind;
  return el("li", { class: "card need", "data-need": need.kind },
    el("button", { class: "need-press", "aria-pressed": String(pressed), on: { click: () => press(need.kind) } },
      el("span", { class: "need-label", text: label }), el("span", { class: "need-title", text: title }),
      el("span", { class: "need-text", text })),
    need.older?.length
      ? el("button", { class: "older btn btn-outline btn-xs", "aria-pressed": String(pressed && Boolean(view.older)), on: { click: widen },
        text: `+ ${need.older.length} older` })
      : null);
}

function strip(needs, view, press, widen) {
  return el("section", { class: "needs", "aria-labelledby": "needs-title" },
    el("h2", { id: "needs-title", text: "Needs you" }),
    needs.length
      ? el("ul", { class: "need-cards" }, ...needs.map((need) => card(need, view, press, widen)))
      : el("p", { class: "empty", text: "Nothing needs you: no run stopped today or yesterday, none silent, no guard refusal today." }));
}

function figure(label, value, ...more) {
  return el("div", { class: "card", "data-kpi": label }, el("dt", { text: label }), el("dd", {}, ...value), ...more);
}

// The report's warning (overlapping sessions, unmatched models) folded under its card, a keyboard press away, so the
// row of five stays one card tall.
function costCard(report) {
  return figure("spent today", [formatUsd(report.usd)],
    el("dd", { class: "note" }, "ended runs",
      report.warning ? el("details", {}, el("summary", { text: "a warning" }), report.warning) : null));
}

// The cost of today's ended runs as GET /api/usage reports it (run-end's usage.json; no price table here), asked once
// per list of runs (view.cost, keyed by `now`): the home's card and the sidebar's foot share the one request, and the
// first paint never waits for it (the report reads every journal). `ready` gives the report, or null when the request
// fails or the report has no cost (no run of the day recorded one: usd 0; an unpriced model: usd null): never "$0"
// (spec criterion 7). A failure also sets `error`, said by the caller (spec criterion 37); no cost is not one.
export function todayUsage(now, view) {
  if (view.cost?.now === now) return view.cost;
  const midnight = new Date(now);
  midnight.setHours(0, 0, 0, 0);
  const asked = { now, report: null, error: "" };
  asked.ready = fetch(`/api/usage?since=${midnight.toISOString()}`)
    .then((response) => {
      if (!response.ok) throw new Error(`${response.status} on /api/usage`);
      return response.json();
    })
    .then((report) => (asked.report = report?.usd > 0 ? report : null))
    .catch((error) => {   // left out, the four other cards stand (spec criterion 7)
      asked.error = error.message;
      return null;
    });
  view.cost = asked;
  return asked;
}

// The cost card once the report is in: put in the band when it answers, once, if the home drawn then is of that list.
function spent(root, now, view) {
  const asked = todayUsage(now, view);
  if (!asked.report) {
    asked.ready.then((report) => {
      if (report && view.cost === asked && !root.querySelector('.kpis [data-kpi="spent today"]')) root.querySelector(".kpis")?.append(costCard(report));
    });
  }
  return asked.report;
}

function band(runs, now, cost) {
  const k = todayKpis(runs, now);
  return el("dl", { class: "kpis", "aria-label": "Today" },
    figure("runs today", [String(k.runs)]),
    figure("done / stopped / open", [String(k.done), el("span", { class: "sub", text: ` / ${k.stopped} / ${k.open}` })]),
    figure("median duration", [k.median_ms === null ? "none ended" : formatDuration(k.median_ms)]),
    figure("tokens out", [formatCount(k.out)]),
    cost ? costCard(cost) : null);
}

// One day: its toggle, and its rows only while it is open (view.days[day] keeps what the reader chose). While the list
// is narrowed (a query, a card), every day shown holds a match and opens with its first `limit` rows (none: it stays
// collapsed), a button drawing the rest, without touching view.days: clearing it gives the days back as the reader
// left them. head: what sits on the day's heading line (today's workflow chips). The bars compare the runs of that day.
function day({ day: key, runs }, now, view, narrowed, limit, head) {
  const id = `day-${key || "none"}`;
  const body = el("tbody");
  const table = el("table", { class: "home-runs", id },
    el("thead", {}, el("tr", {}, ...["workflow", "repo", "started", "duration", "outcome", "agents", "tokens out"]
      .map((t) => el("th", { text: t, scope: "col" })))),
    body);
  const toggle = el("button", { class: "day-toggle", "data-day": key, "aria-controls": id },
    dayLabel(key, now), " ", el("span", { class: "count", text: `${runs.length} run${runs.length === 1 ? "" : "s"}` }));
  const show = (open, rows = runs.length) => {
    if (!narrowed) view.days[key] = open;
    toggle.setAttribute("aria-expanded", String(open));
    table.hidden = !open;
    if (!open) return body.replaceChildren();
    const max = runs.reduce((m, r) => ({ duration: Math.max(m.duration, r.duration_ms), out: Math.max(m.out, r.tokens.out || 0) }),
      { duration: 0, out: 0 });
    const more = el("button", { class: "more", text: `Show all ${runs.length} runs of this day`, on: { click: () => { show(true); body.rows[rows].querySelector("a").focus(); } } });
    body.replaceChildren(...runs.slice(0, rows).map((run) => row(run, now, max)),
      ...(rows < runs.length ? [el("tr", {}, el("td", { colspan: 7 }, more))] : []));
  };
  toggle.addEventListener("click", () => show(toggle.getAttribute("aria-expanded") !== "true"));
  if (narrowed) show(limit > 0, limit);
  else show(view.days[key] ?? key === dayOf(now));
  return el("section", { class: `day${key === dayOf(now) ? " today" : ""}` }, el("div", { class: "day-head" }, el("h2", {}, toggle), head), table);
}

// runs: GET /api/runs's list, now: its `now` in ms. view: {workflow, query, days, need, older, cost, failed}, kept by the
// caller across renders. The search field is the sidebar's (app.js): it sets view.query and draws the home again.
export function renderHome(root, runs, now, view) {
  const needs = needsYou(runs, now);
  const need = needs.find((n) => n.kind === view.need);
  if (!need) view.need = "";   // none pressed, or its kind has no run any more
  const only = need && new Set([...need.runs, ...(view.older ? need.older || [] : [])]);
  // back: where the focus goes when `focus` is not in the page (a pressed card that leaves no row)
  const draw = (focus, back) => {
    renderHome(root, runs, now, view);
    (root.querySelector(focus) || (back && root.querySelector(back)))?.focus();
  };
  const press = (kind) => {
    view.need = view.need === kind ? "" : kind;
    view.older = false;
    const pressed = `.need[data-need="${kind}"] .need-press`;
    draw(view.need ? "tr[data-run] a" : pressed, pressed);
  };
  const widen = () => {
    view.older = !(view.need === "silent" && view.older);
    view.need = "silent";
    const older = '.need[data-need="silent"] .older';
    draw(view.older ? "tr[data-run] a" : older, older);
  };
  // the chips count today's runs (spec criterion 8) and narrow every day shown; a chosen workflow with no run today
  // keeps its chip, at 0, so it can be let go
  const today = runs.filter((run) => run.start && dayOf(run.start) === dayOf(now));
  const counts = new Map(view.workflow ? [[view.workflow, 0]] : []);
  for (const run of today) counts.set(run.workflow, (counts.get(run.workflow) || 0) + 1);
  const chip = (workflow, label, count) => el("button", {
    class: "chip", "data-workflow": workflow, "aria-pressed": String(view.workflow === workflow),
    on: { click: () => { view.workflow = workflow; draw(`.chip[data-workflow="${CSS.escape(workflow)}"]`); } },
  }, label, " ", el("span", { class: "count", text: String(count) }));
  const found = el("span", { class: "count found" });
  // The count is said by one live region that stays in the page while the rest of the home is redrawn under it: a
  // region put in the page with its text already set is not announced (WCAG 4.1.3).
  const live = root.querySelector(":scope > output.sr") || el("output", { class: "sr", for: "search" });
  if (live.parentNode !== root) root.replaceChildren(live);
  const put = (...nodes) => {
    while (live.nextSibling) live.nextSibling.remove();
    live.after(...nodes);
    live.textContent = found.textContent;
  };
  const chips = el("div", { class: "chips", role: "group", "aria-label": "Workflow" },
    chip("", "all", today.length),
    ...[...counts].filter(([w]) => w).sort((a, b) => b[1] - a[1]).map(([w, n]) => chip(w, shortName(w), n)), found);
  if (!runs.length) {   // a failed read is not an empty folder: the status bar says why
    put(...(view.failed ? [el("p", { class: "empty", text: "The runs could not be read: none to show." })]
      : [chips, el("p", { class: "empty", text: "No journal yet: a run opened with run-begin writes one under ~/.adorno/runs." })]));
    return;
  }
  const narrowed = Boolean(view.query || only);
  const shown = runs.filter((run) => (!view.workflow || run.workflow === view.workflow) && (!only || only.has(run))
    && (!view.query || holds(run, view.query)));
  found.textContent = narrowed ? `${shown.length} of ${runs.length} runs` : "";
  let left = FOUND_ROWS;
  const days = byDay(shown).map((d) => {
    const limit = Math.min(left, d.runs.length);
    left -= limit;
    return day(d, now, view, narrowed, limit, d.day === dayOf(now) ? chips : null);
  });
  put(strip(needs, view, press, widen), band(runs, now, spent(root, now, view)),
    ...(days.some((d) => d.contains(chips)) ? [] : [chips]),
    ...(narrowed && !shown.length ? [el("p", { class: "empty", text: view.query
      ? "No run's id, workflow, repo, agent or PR holds that text."
      : view.workflow ? "None of this card's runs is of that workflow."
      // the one card that can hold no run: the silent one with older runs only (needsYou)
      : `None silent in the last ${SILENT_DAYS} days: + ${need.older.length} older shows the rest.` })] : days));
}
