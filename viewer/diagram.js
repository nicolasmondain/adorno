// The sequence diagram of one run: a lane per actor, time from left to right (idle time compressed), an arrow per
// exchange. SVG, so every mark can be clicked and described; only the marks near the visible window are in the page,
// and marks too close to tell apart are drawn as one.

import { el, svg } from "./dom.js";
import { CHAR_W, cursorAt, factsLabel, formatDuration, formatTokens, groupLanes, laneHeights, marksFor, tOf, uOf, upperBound } from "./model.js";

const RAIL = 26;  // px, the phase rail above the ruler: the run's marked steps, else the phases the server derived
const RULER = 24; // px above the lanes: the steps of the plan, the labels of the gaps
const GROUP_H = 20; // px, the row that names a group of lanes
const PAD = 12;   // px left and right of the drawing
const PINK = new Set(["guard", "checkpoint", "answer"]);   // the arrows drawn in the attention colour (viewer.css › .halo)

export class Diagram {
  // onSelect(indices, lane): the events of the mark the reader clicked, or the first event of a delegation and its lane
  constructor(parent, run, onSelect) {
    this.run = run;
    this.onSelect = onSelect;
    this.view = "everything";
    this.zoom = 1;
    this.u = run.time.width;
    this.current = -1;
    this.selected = null; // the lane of the delegation the inspector shows, outlined
    this.marks = [];
    this.pending = false;
    // the longest model turn, in drawn time: a turn that started that far left of the window can still cover it
    this.reach = 0;
    for (const e of run.events) if (e.type === "model.turn") this.reach = Math.max(this.reach, uOf(run, e.t + e.dur) - e.u);

    this.heads = el("div", { class: "heads" });
    // kept from one layout to the next, only moved: a zoom leaves the focus on the phase it came from
    this.phases = run.steps.map((step) => el("button", {
      type: "button", class: "phase", text: step.name || `step ${step.index}`, title: "Zoom the lanes to this phase",
      on: { click: () => this.zoomTo(step) },
    }));
    const derived = run.steps.some((s) => s.source === "derived");
    this.rail = this.phases.length ? el("div", { class: `rail${derived ? " derived" : ""}`, role: "group", "aria-label": "Phases" }, ...this.phases) : null;
    this.layers = Object.fromEntries(["bands", "lanes", "gaps", "rounds", "marks", "labels"].map((name) => [name, svg("g", { class: name })]));
    this.playhead = [svg("line", { class: "halo", y1: 0 }), svg("line", { class: "playhead", y1: 0 })];   // its halo under it
    this.canvas = svg("svg", { class: "canvas", "aria-hidden": "true" }, ...Object.values(this.layers), ...this.playhead);
    this.scroll = el("div", {
      class: "scroll", tabindex: "0", role: "group",
      "aria-label": `Sequence diagram of ${run.workflow || run.id}. Arrow keys step through its events; L shows them as a text log.`,
      on: { scroll: () => this.schedule() },
    }, this.rail, this.canvas);
    this.root = el("section", { class: "diagram", "data-run": run.id },
      // the summary above tells the run; its id here only tells two compared diagrams apart (viewer.css)
      el("h2", {}, el("span", { text: run.workflow || "run" }), " ", el("small", { text: run.id })),
      derived ? el("p", { class: "rail-note", text: "Phases derived from the delegations: this run did not mark its steps." }) : null,
      el("div", { class: "card frame" }, this.heads, this.scroll));
    parent.append(this.root);
  }

  x(u) {
    return PAD + u * this.zoom;
  }

  fit() {
    this.setZoom((this.scroll.clientWidth - 2 * PAD) / Math.max(1, this.run.time.width));
  }

  setZoom(zoom) {
    const centre = (this.scroll.scrollLeft + this.scroll.clientWidth / 2 - PAD) / this.zoom;
    this.zoom = Math.min(2, Math.max(1e-7, zoom));
    this.layout();
    this.scroll.scrollLeft = centre * this.zoom + PAD - this.scroll.clientWidth / 2;
    this.draw();
  }

  // The lanes zoomed so the phase fills the visible width, from its start.
  zoomTo(step) {
    const u0 = uOf(this.run, step.start);
    this.zoom = Math.min(2, Math.max(1e-7, this.scroll.clientWidth / Math.max(1, uOf(this.run, step.end) - u0)));
    this.layout();
    this.scroll.scrollLeft = this.x(u0);
    this.draw();
  }

  setView(view) {
    this.view = view;
    this.layout();
    this.draw();
  }

  // Everything that does not depend on the scroll position: lanes, lifelines, gaps, rounds, steps.
  layout() {
    const { run } = this;
    const heights = laneHeights(run, this.view);
    const heightOf = Object.fromEntries(run.lanes.map((lane, i) => [lane.id, heights[i]]));
    this.mid = {};
    this.top = {};
    let y = RULER;
    this.heads.replaceChildren(el("div", { class: "ruler" }));
    this.layers.lanes.replaceChildren();
    this.layers.labels.replaceChildren();   // the bars' names, over the marks so the tool calls never hide them
    const width = this.x(run.time.width) + PAD;
    if (this.rail) {
      const name = el("div", { class: "rail-head", text: "Phases" });
      name.style.height = `${RAIL}px`;
      this.heads.prepend(name);
      this.rail.style.width = `${width}px`;
      this.rail.style.height = `${RAIL}px`;
      run.steps.forEach((step, i) => {
        const x0 = this.x(uOf(run, step.start));
        this.phases[i].style.left = `${x0}px`;
        this.phases[i].style.width = `${Math.max(2, this.x(uOf(run, step.end)) - x0)}px`;
      });
    }
    for (const group of groupLanes(run.lanes)) {
      const name = el("h3", { class: "lane-group", text: group.label });
      name.style.height = `${GROUP_H}px`;
      this.heads.append(name);
      this.layers.lanes.append(svg("rect", { class: "group-band", x: 0, y, width, height: GROUP_H }));
      y += GROUP_H;
      for (const lane of group.lanes) {
        const h = heightOf[lane.id];
        this.top[lane.id] = y;
        this.mid[lane.id] = y + h / 2;
        const spent = run.totals.by_lane[lane.id];
        const lived = lane.kind === "agent";
        const facts = lived ? factsLabel(lane.facts) : "";
        // an agent's head is the keyboard's way to its delegation (the bar is on the hidden canvas): one lane, one delegation
        const head = el(lived ? "button" : "div", {
          class: `head ${lane.kind}${lane.orphan ? " orphan" : ""}`, "data-lane": lane.id,
          type: lived ? "button" : null, title: lived ? "Show this delegation in the inspector" : null,
          on: lived ? { click: () => this.pick(lane) } : null,
        },
          el("strong", { text: lane.label }),
          el("small", { text: this.view === "tokens" ? formatTokens(spent) || "no tokens" : lane.model || "" }),
          facts ? el("span", { class: "sr", text: facts }) : null);   // the canvas is hidden from assistive tech
        head.style.height = `${h}px`;
        this.heads.append(head);
        this.layers.lanes.append(svg("line", { class: "lane-rule", x1: 0, x2: width, y1: y + h, y2: y + h }));
        if (lived) this.bar(lane, y, h, facts);
        else {
          this.layers.lanes.append(svg("line", {
            class: `lifeline ${lane.kind}`, "data-lane": lane.id, y1: this.mid[lane.id], y2: this.mid[lane.id], x1: this.x(0), x2: this.x(run.time.width),
          }));
        }
        y += h;
      }
    }
    this.height = y;
    this.canvas.setAttribute("width", width);
    this.canvas.setAttribute("height", y);
    for (const line of this.playhead) line.setAttribute("y2", y);

    // the ruler's labels, steps then gaps, as [start, end] in px: a gap label that would cross one is left out
    const taken = [];
    const steps = this.view === "workflow" ? run.steps : [];
    this.layers.bands.replaceChildren(...steps.flatMap((step, i) => {
      const x0 = this.x(uOf(run, step.start));
      const w = Math.max(2, this.x(uOf(run, step.end)) - x0);
      const text = `${step.index} ${step.name || ""}`;
      // a label stops a character before the next step's: cut with an ellipsis, whole in its title
      const fit = i + 1 < steps.length ? Math.floor((this.x(uOf(run, steps[i + 1].start)) - x0) / CHAR_W) - 1 : Infinity;
      const label = text.length <= fit ? text : fit > 1 ? `${text.slice(0, fit - 1)}…` : "";
      taken.push([x0 + 4, x0 + 4 + (label.length + 1) * CHAR_W]);
      return [
        svg("rect", { class: "step", x: x0, y: 2, width: w, height: y - 4 }),
        label ? svg("text", { class: "step-label", x: x0 + 4, y: 14, text: label }, label === text ? null : svg("title", { text })) : null,
      ].filter(Boolean);
    }));

    this.layers.gaps.replaceChildren(...run.time.segments.filter((s) => s.gap).flatMap((s) => {
      const text = `// ${formatDuration(s.t1 - s.t0)}`;
      const x = this.x((s.u0 + s.u1) / 2);
      const half = (text.length * CHAR_W) / 2;
      const gap = svg("rect", { class: "gap", x: this.x(s.u0), y: RULER, width: (s.u1 - s.u0) * this.zoom, height: y - RULER }, svg("title", { text }));
      if (taken.some(([a, b]) => x - half < b && a < x + half + CHAR_W)) return [gap];
      taken.push([x - half, x + half + CHAR_W]);
      return [gap, svg("text", { class: "gap-label", x, y: RULER - 6, "text-anchor": "middle", text })];
    }));

    const agents = run.lanes.filter((l) => l.kind === "agent").map((l) => l.id);
    this.layers.rounds.replaceChildren(...run.rounds.flatMap((round) => {
      const lanes = round.lanes.length ? round.lanes : agents;
      if (!lanes.length) return [];
      const top = Math.min(...lanes.map((id) => this.top[id]));
      const bottom = Math.max(...lanes.map((id) => 2 * this.mid[id] - this.top[id]));
      const x0 = this.x(uOf(run, round.start));
      const box = { x: x0, y: top + 2, width: Math.max(2, this.x(uOf(run, round.end)) - x0), height: bottom - top - 4 };
      const last = round.round >= round.cap;   // drawn in the attention colour, over its halo
      return [
        last ? svg("rect", { class: "halo", ...box }) : null,
        svg("rect", { class: `round${last ? " last" : ""}`, ...box }),
        svg("text", { class: "round-label", x: x0 + 4, y: top - 3, text: `round ${round.round} / ${round.cap}` }),
      ].filter(Boolean);
    }));
  }

  // A delegation (spec criterion 15): one bar on its agent's lane, from its spawn to its return (the server ends it with
  // the recording when it never returned), the agent's name inside, then its recorded facts while they fit (cut with
  // an ellipsis, whole in its title). A click, or its lane's head, shows the delegation in the inspector.
  bar(lane, top, h, facts) {
    const { run } = this;
    const x0 = this.x(uOf(run, lane.start));
    const w = Math.max(2, this.x(uOf(run, lane.end)) - x0);
    const text = facts ? `${lane.label} · ${facts}` : lane.label;
    const fit = Math.floor((w - 8) / CHAR_W);
    const label = text.length <= fit ? text : fit > 1 ? `${text.slice(0, fit - 1)}…` : "";
    this.layers.lanes.append(svg("g", { class: `delegation${lane.id === this.selected ? " selected" : ""}`, "data-lane": lane.id, on: { click: () => this.pick(lane) } },
      svg("title", { text }), svg("rect", { class: "agent-bar", x: x0, y: top + 3, width: w, height: h - 6 })));
    if (label) this.layers.labels.append(svg("text", { class: "bar-label", "data-lane": lane.id, x: x0 + 4, y: this.mid[lane.id] + 4, text: label }));
  }

  // The delegation the inspector shows (a lane id), outlined; null: none.
  select(laneId) {
    this.selected = laneId;
    for (const g of this.layers.lanes.querySelectorAll(".delegation")) g.classList.toggle("selected", g.dataset.lane === laneId);
  }

  // A delegation in the inspector: its spawn, else (an agent seen without it) the first event that names its lane.
  pick(lane) {
    const { run } = this;
    const named = (e) => `agent:${e.d.agent?.id}` === lane.id;
    const spawn = run.events.findIndex((e) => e.type === "agent.spawn" && named(e));
    this.onSelect([spawn >= 0 ? spawn : run.events.findIndex((e) => e.from === lane.id || named(e))], lane.id);
  }

  schedule() {
    if (this.pending) return;
    this.pending = true;
    requestAnimationFrame(() => {
      this.pending = false;
      this.draw();
    });
  }

  // The marks of the events in view, plus one screen on each side, plus the model turns that started earlier.
  draw() {
    const { run } = this;
    const span = this.scroll.clientWidth || 800;
    const first = upperBound(run.events, (this.scroll.scrollLeft - span - PAD) / this.zoom - this.reach - 1, (e) => e.u);
    const last = upperBound(run.events, (this.scroll.scrollLeft + 2 * span - PAD) / this.zoom, (e) => e.u);
    this.marks = marksFor(run, this.view, first, last, this.zoom).map((mark) => ({ ...mark, node: this.node(mark) }));
    this.layers.marks.replaceChildren(...this.marks.map((m) => m.node));
    this.paint();
  }

  node(mark) {
    const { run } = this;
    const event = run.events[mark.events[0]];
    const n = mark.events.length;
    const x = PAD + mark.x;
    const y1 = this.mid[mark.from];
    const shapes = [];
    // a refusal is never hidden by a merge: the whole mark takes the signal, with its cross
    const refused = mark.type === "guard" && mark.events.some((i) => run.events[i].d.decision === "deny");
    if (mark.kind === "arrow") {
      const y2 = this.mid[mark.to];
      const dir = y2 > y1 ? 1 : -1;
      const line = { x1: x, x2: x, y1, y2: y2 - dir * 6 };
      if (PINK.has(mark.type)) shapes.push(svg("line", { class: "halo", ...line }));
      shapes.push(
        svg("line", { class: "shaft", ...line, pathLength: 1 }),
        svg("polygon", { class: "tip", points: `${x},${y2} ${x - 4},${y2 - dir * 7} ${x + 4},${y2 - dir * 7}` }));
      if (mark.type === "checkpoint") shapes.push(svg("circle", { class: "disc", cx: x, cy: y2, r: 5 }));
      if (mark.type === "guard") {
        shapes.push(refused
          ? svg("path", { class: "cross", d: `M${x - 5},${y2 - 5} L${x + 5},${y2 + 5} M${x + 5},${y2 - 5} L${x - 5},${y2 + 5}` })
          : svg("circle", { class: "ring", cx: x, cy: y2, r: 5 }));
      }
      if (n > 1) shapes.push(svg("text", { class: "count", x: x + 6, y: (y1 + y2) / 2, text: String(n) }));
    } else if (mark.kind === "bar") {
      shapes.push(svg("rect", { class: "turn", x, y: y1 - 4, width: Math.max(2, mark.width), height: 8 }));
    } else if (n > 1) {
      const tall = Math.min(22, 6 + 4 * Math.log2(n));
      shapes.push(svg("rect", { class: "many", x: x - 2, y: y1 - tall / 2, width: 5, height: tall }));
    } else if (mark.type === "tool.call") {
      shapes.push(svg("circle", { class: event.d.error ? "tool failed" : "tool", cx: x, cy: y1, r: 3 }));
    } else if (mark.type === "finding") {
      shapes.push(svg("polygon", { class: `finding ${event.d.severity || ""}`, points: `${x},${y1 - 5} ${x + 5},${y1} ${x},${y1 + 5} ${x - 5},${y1}` }));
    } else if (mark.type === "message") {
      shapes.push(svg("rect", { class: "said", x: x - 3, y: y1 - 3, width: 6, height: 6 }));
    } else {
      shapes.push(svg("line", { class: "tick-line", x1: x, x2: x, y1: y1 - 7, y2: y1 + 7 }));
    }
    return svg("g", {
      class: `mark ${mark.kind} t-${mark.type.replace(/\./g, "-")}${refused ? " refused" : ""}`, "data-i": mark.events[0], "data-n": n,
      on: { click: () => this.onSelect(mark.events) },
    }, svg("title", { text: n > 1 ? `${n} events, first: ${event.label}` : event.label }), ...shapes);
  }

  // What changes with the playhead: which marks are drawn, where the line is, which lanes are alive.
  paint() {
    const { run } = this;
    const x = this.x(this.u);
    for (const line of this.playhead) {
      line.setAttribute("x1", x);
      line.setAttribute("x2", x);
    }
    for (const mark of this.marks) {
      mark.node.classList.toggle("drawn", mark.events[0] <= this.current);
      mark.node.classList.toggle("current", mark.events.includes(this.current));
    }
    const t = tOf(run, this.u);
    const speaking = this.current >= 0 ? run.events[this.current].from : null;
    for (const head of this.heads.querySelectorAll(".head")) {
      const lane = run.lanes.find((l) => l.id === head.dataset.lane);
      head.classList.toggle("active", lane.id === speaking || (lane.kind === "agent" && lane.start <= t && t <= lane.end));
    }
  }

  // u: drawn time of the playhead; follow: keep it in view (while playing or stepping); current: the event the
  // reader is on, when several share that instant (default: the last one that happened).
  setPlayhead(u, follow, current) {
    this.u = Math.min(this.run.time.width, Math.max(0, u));
    this.current = current ?? cursorAt(this.run, this.u) - 1;
    if (follow) {
      const x = this.x(this.u) - this.scroll.scrollLeft;
      if (x < 40 || x > this.scroll.clientWidth - 40) this.scroll.scrollLeft = this.x(this.u) - this.scroll.clientWidth * 0.3;
    }
    this.paint();
  }
}
