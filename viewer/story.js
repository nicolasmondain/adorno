// Story mode: the run told phase by phase, from what GET /api/runs/<id> gives (its steps, each event's `step`, the
// files an agent wrote). A minimap of the phases with the guard's refusals, then one section per phase with its time
// range, its events as timestamped lines. Lines are added by chunks, as the text log's are: a long run never freezes
// the page.

import { el } from "./dom.js";
import { formatClock, formatTokens, uOf } from "./model.js";

const CHUNK = 200; // lines added per tick

const range = (start, end) => el("small", { class: "range", text: `${formatClock(start)}–${formatClock(end)}` });

// The sections in the order they start: one per phase, and one per stretch of events that fall in none.
function sectionsOf(run) {
  const phases = new Map(run.steps.map((s) => [s.index, { step: s, start: s.start, events: [] }]));
  const sections = [...phases.values()];
  let outside = null;
  for (const e of run.events) {
    const phase = phases.get(e.step);
    if (phase) {
      phase.events.push(e);
      outside = null;
    } else {
      if (!outside) sections.push((outside = { start: e.t, events: [] }));
      outside.events.push(e);
    }
  }
  return sections.sort((a, b) => a.start - b.start);
}

// onFile(path, line): a file an agent wrote, to show as text in its line.
export function renderStory(root, run, onFile) {
  const lanes = Object.fromEntries(run.lanes.map((l) => [l.id, l]));
  const name = (id) => lanes[id]?.label || id;
  const at = (t) => `${(100 * uOf(run, t)) / Math.max(1, run.time.width)}%`;
  const sections = sectionsOf(run);
  const heads = new Map();

  const minimap = el("div", { class: "minimap", role: "group", "aria-label": "Phases" }, ...run.steps.map((s) => {
    const button = el("button", {
      type: "button", class: "phase", text: s.name || `step ${s.index}`, title: "Go to this phase",
      on: { click: () => heads.get(s.index)?.focus() },
    });
    button.style.left = at(s.start);
    button.style.width = `max(2px, calc(${at(s.end)} - ${at(s.start)}))`;
    return button;
  }), ...run.events.filter((e) => e.type === "guard" && e.d.decision === "deny").map((e) => {
    const mark = el("span", { class: "refusal-mark", title: `guard refusal at ${formatClock(e.t)}` },
      el("span", { class: "sr", text: `guard refusal at ${formatClock(e.t)}` }));
    mark.style.left = at(e.t);
    return mark;
  }));

  const lists = sections.map((section) => {
    const s = section.step;
    const head = el("h3", { tabindex: "-1" }, el("span", { text: s ? s.name || `step ${s.index}` : run.steps.length ? "Outside the phases" : "The run" }),
      " ", s ? range(s.start, s.end) : range(section.events[0].t, section.events[section.events.length - 1].t));
    if (s) heads.set(s.index, head);
    return { section, list: el("ol", { class: "story-lines" }), head };
  });
  root.replaceChildren(...[run.steps.length ? minimap : null,
    ...lists.map(({ list, head }) => el("section", { class: "story-phase" }, head, list))].filter(Boolean));

  const line = (e) => {
    const d = e.d;
    const lane = d.agent ? lanes[`agent:${d.agent.id}`] : lanes[e.from];
    const model = d.model || lane?.model;
    // the files an agent wrote that the server can serve, on its return only
    const wrote = e.type === "agent.return" ? (lane?.wrote || []).filter((w) => w.file) : [];
    const row = el("li", { "data-i": e.i },
      el("time", { text: formatClock(e.t) }),
      el("span", { class: "who", text: e.to ? `${name(e.from)} → ${name(e.to)}` : name(e.from) }),
      el("span", { class: "what", text: e.label }),
      model || e.tokens ? el("p", { class: "meta" },
        model ? el("small", { class: "line-model", text: model }) : null,
        e.tokens ? el("small", { class: "line-tokens", text: formatTokens(e.tokens) }) : null) : null,
      wrote.length ? el("div", { class: "wrote" }, el("ul", {}, ...wrote.map((w) => el("li", {},
        el("button", { class: "file", text: w.path, on: { click: () => onFile(w.file, row) } }))))) : null);
    return row;
  };

  const queue = lists.flatMap(({ section, list }) => section.events.map((e) => [list, e]));
  root.dataset.lines = String(queue.length);
  let next = 0;
  const more = () => {
    if (next >= queue.length || !queue[next][0].isConnected) return; // all in, or drawn again meanwhile
    for (const [list, e] of queue.slice(next, next + CHUNK)) list.append(line(e));
    next += CHUNK;
    if (next < queue.length) setTimeout(more, 0);
  };
  more();
}
