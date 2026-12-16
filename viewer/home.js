// The home: the runs by local day (today open, earlier days collapsed with their count), narrowed by the workflow
// chips. Only the rows of an open day are in the page, so a list of thousands of runs stays light.

import { el } from "./dom.js";
import { byDay, dayLabel, dayOf, formatCount, formatDuration, liveness } from "./model.js";

const shortName = (workflow) => (workflow || "").replace(/^workflow:/, "");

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
      run.guard_denied ? el("span", { class: "badge open guard", title: "guard refusals", text: `${run.guard_denied} refused` }) : null,
      run.bad_lines ? el("span", { class: "badge open", text: `${run.bad_lines} unreadable` }) : null),
    el("td", { text: String(run.agents) }),
    el("td", { class: "measure" }, ...measure(out, max.out, formatCount(out))));
}

// One day: its toggle, and its rows only while it is open (view.days[day] keeps what the reader chose). The bars
// compare the runs of that day.
function day({ day: key, runs }, now, view) {
  const id = `day-${key || "none"}`;
  const body = el("tbody");
  const table = el("table", { class: "home-runs", id },
    el("thead", {}, el("tr", {}, ...["workflow", "repo", "started", "duration", "outcome", "agents", "tokens out"]
      .map((t) => el("th", { text: t, scope: "col" })))),
    body);
  const toggle = el("button", { class: "day-toggle", "data-day": key, "aria-controls": id },
    dayLabel(key, now), " ", el("span", { class: "count", text: `${runs.length} run${runs.length === 1 ? "" : "s"}` }));
  const show = (open) => {
    view.days[key] = open;
    toggle.setAttribute("aria-expanded", String(open));
    table.hidden = !open;
    if (!open) return body.replaceChildren();
    const max = runs.reduce((m, r) => ({ duration: Math.max(m.duration, r.duration_ms), out: Math.max(m.out, r.tokens.out || 0) }),
      { duration: 0, out: 0 });
    body.replaceChildren(...runs.map((run) => row(run, now, max)));
  };
  toggle.addEventListener("click", () => show(toggle.getAttribute("aria-expanded") !== "true"));
  show(view.days[key] ?? key === dayOf(now));
  return el("section", { class: "day" }, el("h2", {}, toggle), table);
}

// runs: GET /api/runs's list, now: its `now` in ms. view: {workflow, days}, kept by the caller across renders.
export function renderHome(root, runs, now, view) {
  const counts = new Map();
  for (const run of runs) counts.set(run.workflow, (counts.get(run.workflow) || 0) + 1);
  const shown = view.workflow ? runs.filter((run) => run.workflow === view.workflow) : runs;
  const chip = (workflow, label, count) => el("button", {
    class: "chip", "data-workflow": workflow, "aria-pressed": String(view.workflow === workflow),
    on: { click: () => { view.workflow = workflow; renderHome(root, runs, now, view); root.querySelector(`.chip[data-workflow="${CSS.escape(workflow)}"]`).focus(); } },
  }, label, " ", el("span", { class: "count", text: String(count) }));
  root.replaceChildren(
    el("div", { class: "chips", role: "group", "aria-label": "Workflow" },
      chip("", "all", runs.length),
      ...[...counts].filter(([w]) => w).sort((a, b) => b[1] - a[1]).map(([w, n]) => chip(w, shortName(w), n))),
    runs.length === 0
      ? el("p", { class: "empty", text: "No journal yet: a run opened with run-begin writes one under ~/.adorno/runs." })
      : el("div", {}, ...byDay(shown).map((d) => day(d, now, view))));
}
