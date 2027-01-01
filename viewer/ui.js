// Everything around the diagram: the run's summary, the list of runs to compare with, the text log, the detail panel,
// the comparison table. Each function fills an element from data and calls back; none keeps state.

import { el } from "./dom.js";
import { icon } from "./icons.js";
import { compareRows, dayOf, factsLabel, formatClock, formatCount, formatDuration, formatTokens, runTitle, stateMark, visible } from "./model.js";

const LOG_CHUNK = 200; // rows of the text log added per tick, so a long run never freezes the page

// The run's head, above every mode (spec criteria 10, 11): "start → end · id", its title sentence (model.js › runTitle),
// then five figures — duration, agents, tokens out, guard refusals (the signal above 0), its PR (left out when it
// names none), each as GET /api/runs/<id> gives it.
export function renderSummary(root, run) {
  const clock = (d) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const at = (d, withDay) => el("time", { datetime: d.toISOString(), text: withDay ? `${dayOf(d)} ${clock(d)}` : clock(d) });
  const start = run.t0 ? new Date(run.t0) : null;
  const end = start && new Date(start.getTime() + run.duration_ms);
  const figure = (name, value, cls) => el("div", { class: cls }, el("dt", { text: name }), el("dd", {}, value));
  root.replaceChildren(
    el("div", { class: "title" },
      el("p", { class: "when" }, ...(start ? [at(start, true), " → ", at(end, dayOf(end) !== dayOf(start)), " · "] : []), el("code", { text: run.id })),
      el("h1", { text: runTitle(run) })),
    el("dl", { class: "figures" },
      figure("duration", formatClock(run.duration_ms)),
      figure("agents", String(run.lanes.filter((l) => l.kind === "agent").length)),
      figure("tokens out", formatCount(run.totals.tokens.out)),
      figure("guard refusals", String(run.guard_denied), run.guard_denied ? "signal" : null),
      run.pr ? figure("PR", el("a", { href: run.pr.url, text: `${run.pr.repo}#${run.pr.number}` })) : null));
}

// The runs a run can be compared with (the home is home.js), one row each. onOpen(id), onCompare(id).
// shortcut: every run is listed, not narrowed, though a folder of a thousand runs outgrows a screenful; narrow it with
// holds() in PR 2 (feat/viewer-run-lanes), where comparison moves to Lanes
export function renderPicker(root, runs, compareWith, handlers) {
  root.replaceChildren(el("h2", { id: "picker-title", class: "picker-title", text: "Compare with another run" }),
    el("table", { class: "runs" },
      el("thead", {}, el("tr", {}, ...["run", "repos", "started", "lasted", "outcome", "agents", "tokens", el("span", { class: "sr", text: "compare" })].map((t) => el("th", { scope: "col" }, t)))),
      el("tbody", {}, ...runs.map((run) => el("tr", { "data-run": run.id },
        el("td", {}, el("button", { class: "open", text: run.workflow || run.id, title: run.id, on: { click: () => handlers.onOpen(run.id) } })),
        el("td", { text: run.repos.join(", ") }),
        el("td", { text: (run.start || "").replace("T", " ").slice(0, 16) }),
        el("td", { text: formatDuration(run.duration_ms) }),
        el("td", {}, el("span", { class: `badge badge-status ${stateMark(run.outcome)[0]}`, text: run.outcome }),
          run.bad_lines ? el("span", { class: "badge badge-error", text: `${run.bad_lines} unreadable` }) : null),
        el("td", { text: String(run.agents) }),
        el("td", { text: formatTokens(run.tokens) }),
        el("td", {}, compareWith && compareWith !== run.id
          ? el("button", { class: "compare btn btn-outline btn-xs", on: { click: () => handlers.onCompare(run.id) } }, icon("git-compare", 12), "compare")
          : null))))));
}

// The same events as the diagram, as text: one row per event, a button that opens its detail. Returns the rows by
// event index (filled as the chunks are added), so the current one is found without querying the page.
export function renderLog(root, run, view, onSelect) {
  const list = el("ol", { class: "log-rows" });
  root.replaceChildren(list);
  const names = Object.fromEntries(run.lanes.map((l) => [l.id, l.label]));
  const rows = run.events.filter((e) => visible(e, view));
  root.dataset.rows = String(rows.length);
  const byIndex = [];
  let next = 0;
  const more = () => {
    if (!list.isConnected) return;
    list.append(...rows.slice(next, next + LOG_CHUNK).map((e) => {
      byIndex[e.i] = el("li", { "data-i": e.i },
        el("button", { on: { click: () => onSelect([e.i]) } },
          el("time", { text: formatClock(e.t) }),
          el("span", { class: "who", text: e.to ? `${names[e.from] || e.from} → ${names[e.to] || e.to}` : names[e.from] || e.from }),
          el("span", { class: "what", text: e.label })));
      return byIndex[e.i];
    }));
    next += LOG_CHUNK;
    if (next < rows.length) setTimeout(more, 0);
  };
  more();
  return byIndex;
}

export function field(name, value) {
  return value === undefined || value === null || value === "" ? null : [el("dt", { text: name }), el("dd", { text: String(value) })];
}

// `text` on the clipboard and "copied" on `button`; no clipboard API (an insecure origin) or a refused write calls
// refused(button), never a silent no-op. Resolves to whether it copied.
export function copyText(text, button, refused) {
  if (!navigator.clipboard) return Promise.resolve(refused(button));
  return navigator.clipboard.writeText(text).then(() => { button.textContent = "copied"; return true; }, () => refused(button));
}

function copyable(name, value) {
  if (!value) return null;
  return [el("dt", { text: name }), el("dd", {}, el("code", { text: value }), " ",
    el("button", { class: "copy btn btn-ghost btn-xs", text: "copy",
      on: { click: (e) => copyText(value, e.target, (b) => { b.textContent = `copy refused: select the ${name}`; }) } }))];
}

function tokensTable(tokens) {
  return el("table", { class: "tokens" }, el("tbody", {},
    ...[["in", tokens.in], ["out", tokens.out], ["cache read", tokens.cache_read], ["cache write", tokens.cache_write]]
      .map(([name, n]) => el("tr", {}, el("th", { text: name, scope: "row" }), el("td", { text: formatCount(n || 0) })))));
}

// A run's event types that carry an icon in the inspector's list of events; the others go without.
const EVENT_ICON = { "tool.call": "terminal", "agent.return": "check", guard: "shield-alert", finding: "circle-alert" };

// The PanelHeader of a right panel (the inspector, the memory's draft): its title (the h2 that takes the focus), a
// count, and the close action when there is one (onClose, named closeName).
export function panelHeader(title, count, onClose, closeName = "Close the inspector") {
  return el("header", { class: "panel-header" }, el("div", { class: "panel-header-row" },
    el("div", { class: "panel-header-name" }, el("h2", { class: "panel-header-title", text: title, tabindex: "-1" }),
      count ? el("span", { class: "panel-header-count", text: count }) : null),
    onClose ? el("div", { class: "panel-header-actions" }, el("button", {
      type: "button", class: "panel-action", "aria-label": closeName, "data-tip": "Close", on: { click: onClose },
    }, icon("x", 14))) : null));
}

// "Events" and their count, then one row each (its icon, what happened, when), a button that shows it: onPick([i]).
// shortcut: every event of the delegation is listed, no window; window the list when one delegation holds thousands
function eventList(run, indices, onPick) {
  return el("section", { class: "panel-events" },
    el("div", { class: "panel-header-row" }, el("h3", { text: "Events" }),
      el("span", { class: "panel-header-count", text: String(indices.length) })),
    el("ol", {}, ...indices.map((i) => {
      const e = run.events[i];
      return el("li", {}, el("button", { type: "button", on: { click: () => onPick([i]) } },
        EVENT_ICON[e.type] ? icon(EVENT_ICON[e.type], 14) : el("span"),
        el("span", { class: "event-what", text: e.label }), el("time", { text: formatClock(e.t) })));
    })));
}

// The inspector: the run when nothing is selected (indices empty), a delegation when its bar was clicked (laneId, with
// its first event in indices), else what the reader selected: one event, or the events one mark stands for. Each under
// its PanelHeader: its title, "#i / n" (the delegation among the run's, by start; the event among the run's), close.
// onClose(), onPick(indices), onFile(path), onLog(index) (absent: no "Text log" link).
export function renderPanel(root, run, indices, handlers, laneId = null) {
  const lanes = Object.fromEntries(run.lanes.map((l) => [l.id, l]));
  const files = run.files.length ? el("section", { class: "files" }, el("h3", { text: "Files of the run" }),
    el("ul", {}, ...run.files.map((f) => el("li", {}, el("button", { class: "file", text: f.path, on: { click: () => handlers.onFile(f.path) } })))))
    : null;
  const view = el("pre", { class: "file-view", hidden: true });
  const lane = lanes[laneId];
  // what an agent wrote (the server reads it from its own Write and Edit calls): a file of the run as a button
  const wroteList = (wrote) => (wrote.length ? el("section", { class: "wrote" }, el("h3", { text: "What it wrote" }),
    el("ul", {}, ...wrote.map((w) => el("li", {}, w.file
      ? el("button", { class: "file", text: w.path, on: { click: () => handlers.onFile(w.file) } }) : el("code", { text: w.path })))))
    : null);
  if (lane) {
    const first = run.events[indices[0]];
    const named = (e) => e.from === lane.id || e.to === lane.id || `agent:${e.d.agent?.id}` === lane.id;
    const returned = run.events.some((e) => e.type === "agent.return" && `agent:${e.d.agent?.id}` === lane.id);
    const delegations = run.lanes.filter((l) => l.kind === "agent").sort((a, b) => a.start - b.start);
    root.replaceChildren(panelHeader(lane.label, `#${delegations.indexOf(lane) + 1} / ${delegations.length}`, handlers.onClose),
      el("div", { class: "panel-body" }, ...[
        el("p", { class: "label", text: lane.orphan ? `${lane.label}, seen without its spawn` : first.label }),
        handlers.onLog ? el("p", {}, el("button", { text: "Text log at this moment", on: { click: () => handlers.onLog(first.i) } })) : null,
        el("dl", {}, ...[field("delegation", `${formatClock(lane.start)} → ${returned ? formatClock(lane.end) : "end of the recording, no return"}`),
          field("lasted", formatDuration(lane.end - lane.start)), field("agent", [lane.agent, lane.instance].filter(Boolean).join(" · ")),
          field("model", lane.model), field("facts", factsLabel(lane.facts))].filter(Boolean).flat()),
        wroteList(lane.wrote), files, view].filter(Boolean)),
      eventList(run, run.events.filter(named).map((e) => e.i), handlers.onPick));
    return;
  }
  if (!indices.length) {
    root.replaceChildren(panelHeader("This run", null, handlers.onClose), el("div", { class: "panel-body" }, ...[
      el("p", { class: "hint", text: "Select a bar or a mark, or press Enter on the current event, to see its detail here." }),
      el("dl", {}, ...[field("workflow", run.workflow), field("mode", run.mode), field("level", run.level),
        field("repos", run.repos.join(", "))].filter(Boolean).flat()),
      files, view].filter(Boolean)));
    return;
  }
  const e = indices.length > 1 ? null : run.events[indices[0]];
  if (!e) {
    root.replaceChildren(panelHeader(`${indices.length} events`, null, handlers.onClose), eventList(run, indices, handlers.onPick));
    return;
  }
  const d = e.d;
  const about = d.agent ? lanes[`agent:${d.agent.id}`] : lanes[e.from];
  // a guard refusal: its command and reason in a box of their own, out of the list below
  const refused = e.type === "guard" && d.decision === "deny";
  const rows = [
    field("when", `${formatClock(e.t)} after the start${e.dur ? `, lasted ${formatDuration(e.dur)}` : ""}`),
    field("who", e.to ? `${lanes[e.from]?.label || e.from} → ${lanes[e.to]?.label || e.to}` : lanes[e.from]?.label || e.from),
    field("agent", d.agent ? [d.agent.type, d.agent.id].filter(Boolean).join(" · ") : null),
    field("model", d.model || about?.model),
    field("tool", d.tool), field("input", d.input), field("script", d.script), field("arguments", d.args?.join(" ")),
    field("exit code", d.exit), field("failed", d.error ? "yes" : null),
    field("level asked", d.level), field("action", d.action), field("dry run", d.dry_run === undefined ? null : d.dry_run ? "yes" : "no"),
    field("decision", d.decision), field("reason", refused ? null : d.reason), field("command", refused ? null : d.command),
    field("question", d.question), field("answer", d.answer), field("answered by", d.by),
    field("severity", d.severity), field("finding", d.title), field("stage", d.stage), field("reviewer", d.reviewer), field("rules", d.rules?.join(", ")),
    field("at", d.file && d.line ? `${d.file}:${d.line}` : null),
    field("target", d.target), field("url", d.url), field("kind", d.kind), field("source", d.source), field("stop reason", d.stop),
    field("thinking", d.thinking_tokens !== undefined || d.thinking_ms ? `${formatCount(d.thinking_tokens || 0)} tokens, ${formatDuration(d.thinking_ms || 0)}` : null),
    field("text", d.excerpt), field("length", d.chars ? `${d.chars} characters` : null),
    copyable("hash", d.hash), copyable("transcript", d.ref?.file || d.transcript), field("transcript line", d.ref?.id),
  ].filter(Boolean).flat();
  // the files an agent wrote (the server reads them from its own Write and Edit calls), on its return only
  const wrote = e.type === "agent.return" ? about?.wrote || [] : [];
  root.replaceChildren(panelHeader(e.type, `#${e.i + 1} / ${run.events.length}`, handlers.onClose), el("div", { class: "panel-body" }, ...[
    el("p", { class: "label", text: e.label }),
    refused ? el("section", { class: "refusal" }, el("h3", { text: "Refused by the guard" }),
      el("dl", {}, ...[field("command", d.command), field("reason", d.reason)].filter(Boolean).flat())) : null,
    handlers.onLog ? el("p", {}, el("button", { text: "Text log at this moment", on: { click: () => handlers.onLog(e.i) } })) : null,
    el("dl", {}, ...rows),
    e.tokens ? tokensTable(e.tokens) : null,
    d.reasoning ? el("details", {}, el("summary", { text: "reasoning" }), el("pre", { text: d.reasoning })) : null,
    wroteList(wrote),
    files,
    view].filter(Boolean)));
}

// A file of the run, as text, in the panel.
export function showFile(root, path, text) {
  const view = root.querySelector(".file-view");
  if (!view) return;
  let shown = text;
  if (path.endsWith(".json")) {
    try { shown = JSON.stringify(JSON.parse(text), null, 2); } catch { /* not JSON after all: as it is */ }
  }
  view.textContent = `${path}\n\n${shown}`;
  view.hidden = false;
  view.scrollIntoView({ block: "nearest" });
}

// Two runs side by side: what differs, as numbers.
export function renderDelta(root, a, b) {
  if (!b) {
    root.replaceChildren();
    return;
  }
  root.replaceChildren(el("div", { class: "card delta-card" }, el("table", { class: "delta" },
    el("thead", {}, el("tr", {}, ...[el("span", { class: "sr", text: "measure" }), a.workflow || a.id, b.workflow || b.id, "difference"].map((t) => el("th", { scope: "col" }, t)))),
    el("tbody", {}, ...compareRows(a, b).map(([name, x, y, format]) => el("tr", {},
      el("th", { text: name, scope: "row" }), el("td", { text: format(x) }), el("td", { text: format(y) }),
      el("td", { text: x === y ? "=" : `${y > x ? "+" : "−"}${format(Math.abs(y - x))}` })))))));
}

export const KEYS = [
  ["Space", "play or pause"], ["← →", "previous or next event"], ["Home End", "start, end"], ["< >", "slower, faster"],
  ["+ − 0", "zoom in, out, fit"], ["1 2 3 4", "views: everything, agents only, tokens, workflow"],
  ["[ ]", "previous or next step or round"], ["Enter", "detail of the current event"], ["Esc", "close the detail, else hide the inspector"],
  ["L", "lanes or raw log"], ["R", "reload the run"], ["⌘K Ctrl+K", "find a run, on the home"], ["?", "this help"],
];

// The Tooltip of every control with a data-tip (viewer.css › .tooltip): one element, shown above the control (below
// when there is no room) on hover and on keyboard focus, described by it while shown; leaving, blurring, pressing the
// control or Escape hides it, and that Escape does nothing else (app.js › keyboard).
export function tooltips() {
  const tip = el("div", { class: "tooltip", id: "tooltip", role: "tooltip", hidden: true });
  document.body.append(tip);
  let owner = null;
  const hide = () => {
    if (!owner) return;
    owner.removeAttribute("aria-describedby");
    owner = null;
    tip.hidden = true;
  };
  const show = (target) => {
    if (owner === target) return;
    hide();
    owner = target;
    tip.textContent = target.dataset.tip;
    tip.hidden = false;
    target.setAttribute("aria-describedby", tip.id);
    const at = target.getBoundingClientRect(), size = tip.getBoundingClientRect(), gap = 6, edge = 8;
    const above = at.top - gap - size.height;
    tip.style.top = `${above >= edge ? above : at.bottom + gap}px`;
    tip.style.left = `${Math.min(Math.max(edge, at.left + (at.width - size.width) / 2), innerWidth - size.width - edge)}px`;
  };
  const tipped = (event) => event.target.closest?.("[data-tip]");
  document.addEventListener("pointerover", (event) => { const t = tipped(event); if (t) show(t); });
  document.addEventListener("pointerout", (event) => { if (owner && tipped(event) === owner && !owner.contains(event.relatedTarget)) hide(); });
  document.addEventListener("focusin", (event) => { const t = tipped(event); if (t && t.matches(":focus-visible")) show(t); });
  document.addEventListener("focusout", (event) => { if (tipped(event) === owner) hide(); });
  document.addEventListener("click", hide);
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") hide(); });
}
