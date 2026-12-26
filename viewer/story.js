// Story mode: the run told phase by phase, from what GET /api/runs/<id> gives (its steps, each event's `step`, the
// files an agent wrote, its `story`). A minimap of the phases with the guard's refusals, then one section per phase
// with its time range and its key moments as timestamped lines, a review round and a guard refusal as cards, at most
// MAX_LINES of them, the rest told by one "+ N more" line that opens Lanes on the phase (spec criteria 12, 13);
// above them, the run's outcome, where its time went and the rules it cited, each left out when the journal does
// not hold it (spec A15). A section draws MAX_LINES + 1 lines at most: a long run never draws one line per event.
// All of it under one "Worked for <duration>" line, open, that folds it; the run's cost at its right when it has one.

import { el } from "./dom.js";
import { icon } from "./icons.js";
import { factsLabel, formatClock, formatDuration, formatTokens, formatUsd, uOf } from "./model.js";
import { field } from "./ui.js";

const MAX_LINES = 10; // lines a section shows before its "+ N more"

// A key moment: a delegation, an agent's return, a guard refusal, a PR opening, the run's end. A checkpoint, a tool
// call, a model turn… are counted in "+ N more", and stay in Lanes and the Raw log.
const key = (e) => ["agent.spawn", "agent.return", "run.end"].includes(e.type)
  || (e.type === "guard" && e.d.decision === "deny") || (e.type === "github" && e.d.action === "open_pr");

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

// The boxes above the phases: Outcome (the PR, the findings decided and left, the tokens), "Where the time went",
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
  const box = (cls, title, ...body) => el("section", { class: `card story-box ${cls}` }, el("h2", { text: title }), ...body);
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

const VERDICT = { pass: "badge-success", fix: "badge-warning", block: "badge-error" };   // a verdict's Badge (viewer.css)

// A review round: when, its fix round, its verdict when one was recorded, its findings by severity.
const reviewCard = (r) => el("li", { class: "review-card" },
  el("time", { text: formatClock(r.t) }),
  el("span", { class: "who", text: r.round ? `Review, round ${r.round}` : "Review" }),
  el("span", { class: "what" }, r.verdict ? el("span", { class: `badge verdict ${VERDICT[r.verdict] || ""}`, text: r.verdict }) : null,
    el("span", { class: "found", text: factsLabel({ findings: r.findings }) || "no finding" })));

// onFile(path, line): a file an agent wrote, to show as text in its line; onMoment(i): event i, shown in Lanes;
// onSelect([i]): event i, shown in the inspector beside Story; onPhase({start, end}): Lanes zoomed on that span.
export function renderStory(root, run, onFile, onMoment, onSelect, onPhase) {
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
  const cost = run.usd === null || run.usd === undefined ? null : el("span", { class: "worked-cost", text: formatUsd(run.usd) });
  root.replaceChildren(el("details", { class: "worked", open: true },
    el("summary", {}, `Worked for ${formatDuration(run.duration_ms)}`, icon("chevron-right", 12), cost),
    ...[side(run.story || {}), el("div", { class: "story-main" }, ...[run.steps.length ? minimap : null,
      ...lists.map(({ list, head }) => el("section", { class: "story-phase" }, head, list))].filter(Boolean))].filter(Boolean)));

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

  // a section's key moments and its review cards in time order, MAX_LINES of them, then what else it holds
  for (const { section, list } of lists) {
    const told = section.events.flatMap((e) => [...(cards.get(e.i) || []), ...(key(e) ? [e] : [])]);
    const shown = told.slice(0, MAX_LINES);
    const more = told.length - shown.length + section.events.filter((e) => !key(e)).length;
    const calls = section.events.filter((e) => e.type === "tool.call").length;
    const span = section.step || { start: section.events[0].t, end: section.events[section.events.length - 1].t };
    const text = `+ ${more} more${calls ? ` (${calls} tool call${calls === 1 ? "" : "s"})` : ""}`;
    list.append(...shown.map((item) => (item instanceof Node ? item : line(item))),
      more ? el("li", { class: "more" }, el("button", {
        text, "aria-label": `${text}, in Lanes`, title: "Show this phase in Lanes",   // its name says where it goes
        on: { click: () => onPhase(span) } })) : null);
  }
}
