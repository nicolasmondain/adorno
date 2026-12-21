// The owner's memory, as `GET /api/memory` returns it (bin/kit_serve.py › memory_of): the profile's rules by use, each
// with the candidate it came from, the rules never cited over the window, the points waiting for
// /adorno-profile-learn, the memory files, and the local graph of one rule. It only reads: no control here changes a
// rule or decides a point, that is done in the command.

import { el, svg } from "./dom.js";
import { CHAR_W, formatCount } from "./model.js";

const NEIGHBOURS = 20; // nodes drawn around the selected rule, then "+N more"
const LABEL = 32;      // characters of a node's label, then "…" (the whole label in its title)
const ROW = 28, NODE_H = 22, HEAD = 22, PAD = 8, RAIL = 6, INDENT = 24; // px of the graph

const day = (iso) => (iso || "").slice(0, 10);
const cut = (text) => (text.length > LABEL ? `${text.slice(0, LABEL - 1)}…` : text);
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
    rule: nodes.get(`rule:${id}`),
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

function origin(o) {
  if (!o) return el("span", { class: "empty", text: "none recorded" });
  return el("span", {}, el("code", { text: o.key }), el("br"),
    el("small", { text: [day(o.decided), ...(o.evidence || [])].filter(Boolean).join(" · ") }));
}

// One column, so it fits beside the rules: the candidates, the rule, the runs that cited it, joined by one rail on
// the left (candidate → rule ← run). A run is a link to its replay.
function drawGraph(near) {
  const groups = [["candidates", near.candidates, "candidate"], ["rule", [near.rule], "rule"], ["cited in runs", near.runs, "run"]];
  const w = Math.max(...[near.rule, ...near.candidates, ...near.runs].map((n) => cut(n.label).length)) * CHAR_W + 2 * PAD;
  const box = (n, y, kind) => {
    const parts = [svg("title", { text: n.label }), svg("rect", { x: INDENT, y, width: w, height: NODE_H }),
      svg("text", { x: INDENT + PAD, y: y + NODE_H / 2, text: cut(n.label) })];
    return kind === "run"
      ? svg("a", { class: "g-node run", href: `#${new URLSearchParams({ run: n.id.slice("run:".length) })}` }, ...parts)
      : svg("g", { class: `g-node ${kind}` }, ...parts);
  };
  const marks = [];
  const mids = [];
  let y = 0;
  for (const [title, nodes, kind] of groups) {
    marks.push(svg("text", { class: "g-col", x: INDENT, y: y + HEAD / 2, text: title }));
    y += HEAD;
    if (!nodes.length) marks.push(svg("text", { class: "g-none", x: INDENT + PAD, y: y + NODE_H / 2, text: "none" }));
    for (const n of nodes) {
      marks.push(box(n, y, kind));
      mids.push(y + NODE_H / 2);
      y += ROW;
    }
    if (!nodes.length) y += ROW;
  }
  const edges = mids.length < 2 ? [] : [svg("line", { class: "g-edge", x1: RAIL, y1: mids[0], x2: RAIL, y2: mids.at(-1) }),
    ...mids.map((m) => svg("line", { class: "g-edge", x1: RAIL, y1: m, x2: INDENT, y2: m }))];
  return svg("svg", { class: "graph", width: INDENT + Math.max(w, ...groups.map(([title]) => title.length * CHAR_W)), height: y }, ...edges, ...marks);
}

// Fills `root` from the memory, `rule` selected if the profile holds it (else the most used); selecting a rule
// redraws its graph, nothing else changes.
export function renderMemory(root, memory, rule) {
  const w = memory.window;
  const never = new Set(memory.never_cited);
  const rules = byUsage(memory.rules);
  const counted = w.runs
    ? `Counted over ${plural(w.runs, "run")} from ${day(w.first)} to ${day(w.last)}, ${w.runs_with_rules} with citations; a count is one per run and agent.`
    : "No run journal yet: nothing is counted.";
  const graph = el("div", { class: "graph-frame" });
  const caption = el("p", { class: "note", "aria-live": "polite" });
  const more = el("p", { class: "note" });
  const picks = [];

  const select = (id) => {
    for (const b of picks) b.setAttribute("aria-pressed", String(b.dataset.rule === id));
    const near = around(memory.graph, id);
    graph.replaceChildren(drawGraph(near));
    caption.textContent = `${near.rule.label}: ${plural(near.candidates.length, "candidate")} landed on it, cited in ${plural(near.runs.length, "run")}.`;
    more.textContent = near.more ? `+${near.more} more` : "";
  };

  const rows = rules.map((r) => {
    const pick = el("button", { class: "pick", text: r.lead, "data-rule": r.id, "aria-pressed": "false", "aria-controls": "memory-graph", on: { click: () => select(r.id) } });
    picks.push(pick);
    return el("tr", { "data-rule": r.id },
      el("td", {}, pick, el("br"), el("code", { text: r.id }), " ", el("small", { text: `${r.file}:${r.line}` })),
      el("td", {}, String(r.cited.count),
        never.has(r.id) ? el("span", { class: "badge open flag", text: `never cited in ${plural(w.runs, "run")}` }) : null),
      el("td", { text: String(r.loaded.count) }),
      el("td", {}, origin(r.origin)));
  });

  const queue = memory.candidates;
  root.replaceChildren(
    el("h2", { text: "Memory", tabindex: "-1" }),
    el("p", { class: "note" }, `Read only. ${counted}`,
      memory.bad_lines ? ` ${memory.bad_lines} unreadable line(s) of the journals were skipped.` : ""),
    el("div", { class: "memory-grid" },
      el("section", { "aria-labelledby": "memory-rules" },
        el("h3", { id: "memory-rules", text: "Rules, most used first" }),
        !memory.profile ? el("p", { class: "empty", text: "No profile found where kit serve reads it (--profile): set one up with /adorno-setup profile." })
          : rules.length === 0 ? el("p", { class: "empty", text: "The profile holds no rule." })
            : table(["rule", "cited", "loaded", "came from"], rows),
        memory.unknown.length ? el("p", { class: "note" }, "Cited, but no longer in the profile (a reworded lead changes its id): ",
          ...memory.unknown.flatMap((id, i) => [i ? ", " : "", el("code", { text: id })])) : null),
      rules.length ? el("section", { id: "memory-graph", "aria-labelledby": "memory-graph-title" },
        el("h3", { id: "memory-graph-title", text: "Where the rule comes from, who cited it" }), caption, graph, more) : null),
    el("section", { "aria-labelledby": "memory-queue" },
      el("h3", { id: "memory-queue", text: "Ready to validate" }),
      el("p", {}, "These points wait for your decision in a session: ", el("code", { text: queue.command }), "."),
      queue.items.length === 0 ? el("p", { class: "empty", text: "No point is ready." })
        : table(["point", "origin", "target", "proposal", "seen"], queue.items.map((c) => el("tr", { "data-key": c.key },
          el("td", {}, el("code", { text: c.key })), el("td", { text: c.origin || "agent" }),
          el("td", { text: c.target }), el("td", { text: c.proposal }),
          el("td", {}, `${c.seen}× · ${c.strength}`, el("br"), el("small", { text: (c.evidence || []).join(", ") })))))),
    el("section", { "aria-labelledby": "memory-files" },
      el("h3", { id: "memory-files", text: "Memory files" }),
      memory.files.length === 0 ? el("p", { class: "empty", text: "No profile, voice or auto-memory file found." })
        : table(["kind", "file", "size", "changed", "loaded"], memory.files.map((f) => el("tr", { "data-kind": f.kind },
          el("td", { text: f.kind }), el("td", {}, el("code", { text: f.name })), el("td", { text: `${formatCount(f.size)} B` }),
          el("td", { text: day(f.modified) }), el("td", { text: String(f.loaded.count) }))))));
  if (rules.length) select(rules.some((r) => r.id === rule) ? rule : rules[0].id);
}
