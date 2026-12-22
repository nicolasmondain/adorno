// Story mode: the run told phase by phase, from what GET /api/runs/<id> gives (its steps, each event's `step`, the
// files an agent wrote, its `story`). A minimap of the phases with the guard's refusals, then one section per phase
// with its time range, its events as timestamped lines, a review round and a guard refusal as cards; beside them, the
// run's outcome, where its time went and the rules it cited, each left out when the journal does not hold it (spec
// A15). Lines are added by chunks, as the text log's are: a long run never freezes the page.

import { el } from "./dom.js";
import { factsLabel, formatClock, formatTokens, uOf } from "./model.js";
import { field } from "./ui.js";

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

// The column beside the story: Outcome (the PR, the findings decided and left, the tokens), "Where the time went",
// "Rules cited" (each a link to the rule in the memory view). A part the story does not hold is left out.
function side(story) {
  const { pr, findings = {}, tokens } = story.outcome || {};
  const facts = (found) => factsLabel({ findings: found }) || "none";
  const outcome = [
    pr ? [el("dt", { text: "PR" }),
      el("dd", {}, pr.url ? el("a", { href: pr.url, rel: "noreferrer", text: `${pr.repo}#${pr.number}` }) : `${pr.repo}#${pr.number}`)] : null,
    findings.decided ? field("findings decided", facts(findings.decided)) : null,
    findings.left ? field("findings left", facts(findings.left)) : null,
    field("tokens", formatTokens(tokens)),
  ].filter(Boolean).map((pair) => el("div", {}, ...pair));
  const box = (cls, title, ...body) => el("section", { class: `card story-box ${cls}` }, el("h3", { text: title }), ...body);
  const parts = [
    outcome.length ? box("outcome", "Outcome", el("dl", {}, ...outcome)) : null,
    story.time_share ? box("time-share", "Where the time went", el("ol", {}, ...story.time_share.map((s) => {
      const share = `${Math.round(100 * s.share)}%`;
      const bar = el("span", { class: "meter", "aria-hidden": "true" }, el("span"));
      bar.firstChild.style.width = share;
      return el("li", {}, el("span", { class: "who", text: s.agent }), bar, el("span", { class: "share", text: share }));
    }))) : null,
    story.rules_cited ? box("rules-cited", "Rules cited", el("ul", {}, ...story.rules_cited.map((id) => el("li", {},
      el("a", { href: `#memory&${new URLSearchParams({ rule: id })}` }, el("code", { text: id })))))) : null,
  ].filter(Boolean);
  return parts.length ? el("aside", { class: "story-side", "aria-label": "The run at a glance" }, ...parts) : null;
}

// A review round: when, its fix round, its verdict when one was recorded, its findings by severity.
const reviewCard = (r) => el("li", { class: "review-card" },
  el("time", { text: formatClock(r.t) }),
  el("span", { class: "who", text: r.round ? `Review, round ${r.round}` : "Review" }),
  el("span", { class: "what" }, r.verdict ? el("span", { class: "badge verdict", text: r.verdict }) : null,
    el("span", { class: "found", text: factsLabel({ findings: r.findings }) || "no finding" })));

// onFile(path, line): a file an agent wrote, to show as text in its line; onMoment(i): event i, shown in Lanes;
// onSelect([i]): event i, shown in the inspector beside Story.
export function renderStory(root, run, onFile, onMoment, onSelect) {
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
  }), // shortcut: one tick per refusal, uncapped; bucket them by pixel as marksFor does once a run holds
  // more than 200 refusals
  ...run.events.filter((e) => e.type === "guard" && e.d.decision === "deny").map((e) => {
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
  root.replaceChildren(...[side(run.story || {}), el("div", { class: "story-main" }, ...[run.steps.length ? minimap : null,
    ...lists.map(({ list, head }) => el("section", { class: "story-phase" }, head, list))].filter(Boolean))].filter(Boolean));

  // each review round goes before the first event at or after its time
  const cards = new Map();
  let r = 0;
  const reviews = run.story?.reviews || [];
  for (const e of run.events) {
    for (; r < reviews.length && reviews[r].t <= e.t; r++) cards.set(e.i, [...(cards.get(e.i) || []), reviewCard(reviews[r])]);
  }

  const line = (e) => {
    const d = e.d;
    const lane = d.agent ? lanes[`agent:${d.agent.id}`] : lanes[e.from];
    const model = d.model || lane?.model;
    // the files an agent wrote that the server can serve, on its return only
    const wrote = e.type === "agent.return" ? (lane?.wrote || []).filter((w) => w.file) : [];
    const refused = e.type === "guard" && d.decision === "deny";
    const row = el("li", { "data-i": e.i, class: refused ? "refusal-card" : null },
      el("button", { class: "line", on: { click: () => onSelect([e.i]) } },
        el("time", { text: formatClock(e.t) }),
        el("span", { class: "who", text: e.to ? `${name(e.from)} → ${name(e.to)}` : name(e.from) }),
        el("span", { class: "what", text: e.label })),
      model || e.tokens ? el("p", { class: "meta" },
        model ? el("small", { class: "line-model", text: model }) : null,
        e.tokens ? el("small", { class: "line-tokens", text: formatTokens(e.tokens) }) : null) : null,
      wrote.length ? el("div", { class: "wrote" }, el("ul", {}, ...wrote.map((w) => el("li", {},
        el("button", { class: "file", text: w.path, on: { click: () => onFile(w.file, row) } }))))) : null,
      refused ? el("dl", {}, ...[field("command", d.command), field("reason", d.reason)].filter(Boolean).flat()) : null,
      refused ? el("p", { class: "moment" }, el("button", { text: "Open this moment", on: { click: () => onMoment(e.i) } })) : null);
    return row;
  };

  const queue = lists.flatMap(({ section, list }) => section.events.map((e) => [list, e]));
  root.dataset.lines = String(queue.length);
  let next = 0;
  const more = () => {
    if (next >= queue.length || !queue[next][0].isConnected) return; // all in, or drawn again meanwhile
    for (const [list, e] of queue.slice(next, next + CHUNK)) list.append(...(cards.get(e.i) || []), line(e));
    next += CHUNK;
    if (next < queue.length) setTimeout(more, 0);
  };
  more();
}
