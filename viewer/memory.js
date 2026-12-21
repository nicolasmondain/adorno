// The owner's memory, as `GET /api/memory` returns it (bin/kit_serve.py › memory_of): the profile's rules by use, the
// rules never cited over the window, the points waiting for /adorno-profile-learn, the memory files, and one rule's
// side panel (its runs, the candidates that landed on it, where it is). It only reads: no control here changes a rule
// or decides a point, that is done in the command.

import { el } from "./dom.js";
import { formatCount } from "./model.js";

const NEIGHBOURS = 20; // runs and candidates listed in a rule's panel, then "+N more"

const day = (iso) => (iso || "").slice(0, 10);
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Most cited first, then most loaded; equals keep the profile's order (the sort is stable).
export function byUsage(rules) {
  return [...rules].sort((a, b) => b.cited.count - a.cited.count || b.loaded.count - a.loaded.count);
}

// The rule's neighbours in the graph: the candidates that landed on it, then the runs that cited it, NEIGHBOURS at most.
export function around(graph, id) {
  const nodes = new Map(graph.nodes.map((n) => [n.id, n]));
  const all = graph.edges.filter((e) => e.to === `rule:${id}`).map((e) => nodes.get(e.from));
  const shown = [...all.filter((n) => n.kind === "candidate"), ...all.filter((n) => n.kind === "run")].slice(0, NEIGHBOURS);
  return {
    candidates: shown.filter((n) => n.kind === "candidate"),
    runs: shown.filter((n) => n.kind === "run"),
    more: all.length - shown.length,
  };
}

function table(heads, rows) {
  return el("table", { class: "listing" },
    el("thead", {}, el("tr", {}, ...heads.map((t) => el("th", { text: t, scope: "col" })))),
    el("tbody", {}, ...rows));
}

// A waiting point: where it would land, how often and how strongly it was seen, when, what it proposes, and whether
// /adorno-profile-learn would propose it now (`ready`, the server's).
function point(c) {
  return el("li", { class: "point", "data-key": c.key, "data-kind": c.kind },
    el("h4", {}, el("code", { text: c.key })),
    el("p", { class: "route", text: `${c.kind} → ${c.target}` }),
    el("p", { class: "origin", text: c.origin || "agent" }),
    el("p", { class: "proposal", text: c.proposal }),
    el("p", { class: "observation", text: c.observation }),
    el("p", { class: "facts" }, el("span", { class: "badge", text: `seen ${c.seen}×` }), el("span", { class: "badge", text: c.strength }),
      el("span", {}, el("time", { datetime: c.first, text: day(c.first) }), " → ", el("time", { datetime: c.last, text: day(c.last) })),
      c.status === "later" ? el("span", { class: "badge", text: "postponed" }) : null),
    el("p", { class: `readiness${c.ready ? " ready" : ""}`, text: c.ready ? "ready to propose" : "one more sighting" }));
}

// The points waiting for /adorno-profile-learn, ready or not, in the server's order; a kind chip narrows the cards.
function inbox(queue) {
  const items = queue.items;
  const counts = new Map();
  for (const c of items) counts.set(c.kind, (counts.get(c.kind) || 0) + 1);
  const cards = items.map(point);
  const chips = [];
  const narrow = (kind) => {
    for (const b of chips) b.setAttribute("aria-pressed", String(b.dataset.kind === kind));
    for (const c of cards) c.hidden = Boolean(kind) && c.dataset.kind !== kind;
  };
  const chip = (kind, label, n) => {
    const b = el("button", { class: "chip", "data-kind": kind, "aria-pressed": String(!kind), "aria-controls": "memory-points",
      on: { click: () => narrow(kind) } }, label, " ", el("span", { class: "count", text: String(n) }));
    chips.push(b);
    return b;
  };
  return el("section", { class: "inbox", "aria-labelledby": "memory-inbox" },
    el("h3", { id: "memory-inbox", text: `${items.length} ${items.length === 1 ? "point" : "points"} waiting` }),
    el("p", { class: "note", text: "Noted by adorno-learn, not yet in the profile." }),
    items.length === 0 ? el("p", { class: "empty", text: "No point waits: adorno-learn has nothing new to propose." }) : null,
    items.length ? el("div", { class: "chips", role: "group", "aria-label": "Kind" }, chip("", "all", items.length),
      ...[...counts].sort((a, b) => b[1] - a[1]).map(([k, n]) => chip(k, k, n))) : null,
    items.length ? el("ul", { class: "points", id: "memory-points" }, ...cards) : null,
    el("p", { class: "command" }, "Decide them in the command ", el("code", { text: queue.command }), " ",
      el("button", { class: "copy", text: "copy",
        on: { click: (e) => {
          const say = (text) => { e.target.textContent = text; };
          // no clipboard API (an insecure origin) or a refused write: said on the button, never a silent no-op
          if (!navigator.clipboard) return say("copy refused: select the command");
          navigator.clipboard.writeText(queue.command).then(() => say("copied"), () => say("copy refused: select the command"));
        } } })));
}

// A rule's state over the window: cited, loaded (its file was loaded) but not cited, or not loaded at all.
const STATES = [["cited", "cited"], ["loaded", "loaded, not cited"], ["unloaded", "not loaded"]];
const stateOf = (r) => (r.cited.count ? STATES[0] : r.loaded.count ? STATES[1] : STATES[2]);

// How the profile's rules are used: the tally, the "measure still filling" box while some counted runs recorded no
// citation, one square per rule grouped by profile file, and the legend. Never-cited rules are told, never judged:
// no control, sort or filter of their own here: a square, like any, only opens its rule's panel.
function health(rules, w, opener) {
  const square = (r) => {
    const [state, said] = stateOf(r);
    return el("li", {}, opener(el("button", { class: `sq ${state}`, "data-rule": r.id, title: `${r.lead} (${r.id}): ${said}` },
      el("span", { class: "sr", text: `${r.lead}: ${said}` }))));
  };
  return el("section", { class: "health", "aria-labelledby": "memory-health" },
    el("h3", { id: "memory-health", text: "Rule health" }),
    el("p", { class: "tally", text: `${plural(rules.length, "rule")} · ${rules.filter((r) => r.cited.count).length} cited` }),
    w.runs_with_rules < w.runs ? el("p", { class: "filling", text: `Measure still filling: citations recorded in ${w.runs_with_rules} of ${plural(w.runs, "run")}. `
      + "\u201cNever cited\u201d means \u201cnot measured yet\u201d for most rules." }) : null,
    el("ul", { class: "legend", "aria-label": "Legend" }, ...STATES.map(([state, said]) =>
      el("li", {}, el("span", { class: `sq ${state}`, "aria-hidden": "true" }), said))),
    ...[...Map.groupBy(rules, (r) => r.file)].map(([file, of]) => el("div", { class: "rule-file", "data-file": file },
      el("h4", {}, el("code", { text: file }), " ", el("small", { text: plural(of.length, "rule") })),
      el("ul", { class: "squares" }, ...of.map(square)))));
}

// A rule's side panel: the runs that cited it (each a link to its replay), the candidates that landed on it, and where
// it is in the profile. Facts only: a rule no run cited is told so, never judged.
function rulePanel(memory, r, onClose) {
  const near = around(memory.graph, r.id);
  const list = (cls, items, none) => (items.length ? el("ul", { class: cls }, ...items) : el("p", { class: "note", text: none }));
  return [
    el("header", {}, el("h2", { text: r.lead, tabindex: "-1" }),
      el("button", { class: "close", text: "close", "aria-label": "Close the rule", on: { click: onClose } })),
    el("p", { class: "label" }, el("code", { text: r.id }), ` · cited ${r.cited.count}, loaded ${r.loaded.count}`),
    el("h3", { text: "Cited in runs" }),
    list("rule-runs", near.runs.map((n) => el("li", {}, el("a", { href: `#${new URLSearchParams({ run: n.id.slice("run:".length) })}`, text: n.label }))),
      `No run cited it over the ${plural(memory.window.runs, "run")} counted.`),
    near.more ? el("p", { class: "note more", text: `+${near.more} more` }) : null,
    el("h3", { text: "Candidates that landed on it" }),
    list("rule-candidates", near.candidates.map((n) => el("li", {}, el("code", { text: n.label }))), "None recorded."),
    el("h3", { text: "Where it is" }),
    el("p", {}, el("code", { class: "rule-at", text: `${r.file}:${r.line}` })),
  ].filter(Boolean);
}

// Fills `root` from the memory, `rule`'s panel open if the profile holds it. A rule's square or row opens its panel and
// the hash names it (#memory&rule=<id>, as Story's "Rules cited" links); closing it gives the focus back to its opener.
// Returns the closing, for Escape.
export function renderMemory(root, memory, rule) {
  const w = memory.window;
  const never = new Set(memory.never_cited);
  const rules = byUsage(memory.rules);
  const counted = w.runs
    ? `Counted over ${plural(w.runs, "run")} from ${day(w.first)} to ${day(w.last)}, ${w.runs_with_rules} with citations; a count is one per run and agent.`
    : "No run journal yet: nothing is counted.";
  const panel = el("aside", { id: "rule-panel", "aria-label": "Rule", hidden: true });
  const openers = [];
  let back = null;

  const close = () => {
    if (panel.hidden) return;
    panel.hidden = true;
    for (const b of openers) b.setAttribute("aria-expanded", "false");
    history.replaceState(null, "", "#memory");
    back?.focus();
  };
  const open = (r, from) => {
    back = from;
    panel.dataset.rule = r.id;
    panel.replaceChildren(...rulePanel(memory, r, close));
    panel.hidden = false;
    for (const b of openers) b.setAttribute("aria-expanded", String(b.dataset.rule === r.id));
    history.replaceState(null, "", `#memory&${new URLSearchParams({ rule: r.id })}`);
    panel.querySelector("h2").focus();
  };
  const byId = new Map(rules.map((r) => [r.id, r]));
  const opener = (b) => {
    openers.push(b);
    b.setAttribute("aria-expanded", "false");
    b.setAttribute("aria-controls", "rule-panel");
    b.addEventListener("click", () => open(byId.get(b.dataset.rule), b));
    return b;
  };

  const rows = rules.map((r) => {
    const pick = opener(el("button", { class: "pick", text: r.lead, "data-rule": r.id }));
    return el("tr", { "data-rule": r.id },
      el("td", {}, pick, el("br"), el("code", { text: r.id }), " ", el("small", { text: `${r.file}:${r.line}` })),
      el("td", {}, String(r.cited.count),
        never.has(r.id) ? el("span", { class: "badge open flag", text: `never cited in ${plural(w.runs, "run")}` }) : null),
      el("td", { text: String(r.loaded.count) }),
      el("td", { text: r.loaded.count ? `${Math.round((100 * r.cited.count) / r.loaded.count)}%` : "\u2013" }));
  });

  root.replaceChildren(
    el("h2", { text: "Memory", tabindex: "-1" }),
    el("p", { class: "note" }, `Read only. ${counted}`,
      memory.bad_lines ? ` ${memory.bad_lines} unreadable line(s) of the journals were skipped.` : ""),
    inbox(memory.candidates),
    rules.length ? health(memory.rules, w, opener) : null,
    el("section", { "aria-labelledby": "memory-rules" },
      el("h3", { id: "memory-rules", text: "Most cited" }),
      !memory.profile ? el("p", { class: "empty", text: "No profile found where kit serve reads it (--profile): set one up with /adorno-setup profile." })
        : rules.length === 0 ? el("p", { class: "empty", text: "The profile holds no rule." })
          : table(["rule", "cited", "loaded", "ratio"], rows),
      memory.unknown.length ? el("p", { class: "note" }, "Cited, but no longer in the profile (a reworded lead changes its id): ",
        ...memory.unknown.flatMap((id, i) => [i ? ", " : "", el("code", { text: id })])) : null),
    el("section", { "aria-labelledby": "memory-files" },
      el("h3", { id: "memory-files", text: "Memory files" }),
      memory.files.length === 0 ? el("p", { class: "empty", text: "No profile, voice or auto-memory file found." }) : null,
      ...[...Map.groupBy(memory.files, (f) => f.kind)].map(([kind, of]) => el("div", { class: "file-kind" },
        el("h4", {}, kind, " ", el("span", { class: "count", text: String(of.length) })),
        table(["file", "size", "changed", "loaded"], of.map((f) => el("tr", { "data-kind": f.kind },
          el("td", {}, el("code", { text: f.name })), el("td", { text: `${formatCount(f.size)} B` }),
          el("td", { text: day(f.modified) }), el("td", { text: String(f.loaded.count) }))))))),
    panel);
  if (byId.has(rule)) open(byId.get(rule), rows.find((row) => row.dataset.rule === rule).querySelector(".pick"));
  return close;
}
