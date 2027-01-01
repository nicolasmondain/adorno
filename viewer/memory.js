// The owner's memory, as `GET /api/memory` returns it (bin/kit_serve.py › memory_of), in two tabs: the points waiting for
// /adorno-profile-learn (Inbox), and the rules (Rule health: the rules' health, the rules by use, each profile rule with
// its tag for --review, the memory files); above them a sticky bar with the decisions drafted and "Copy decisions",
// under them the block as it will be copied and the draft; one rule's side panel (its runs, the candidates that landed
// on it, where it is). In the sidebar: the pair Inbox / Rules, the profile files with their rules' health, the most
// cited rules. A repository rule has no triage and no private path. It only reads: no control here changes a rule or
// decides a point, that is done in the command. The triage only fills a draft kept in this browser (triage.js).

import { el } from "./dom.js";
import { icon } from "./icons.js";
import { formatCount } from "./model.js";
import { NAMES_A_RULE, NOTE, VERBS, choose, decisions, entries, line, problem, read, write } from "./triage.js";
import { copyText, panelHeader } from "./ui.js";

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

// What the owner chose for one point or one rule, in the draft only: the verb (set by its control, `set`), the other
// rule when the verb names one, a note when the verb takes one; both shown only then. Each change is saved at once;
// what keeps it out of the decisions block is said under it.
function choice(kind, id, entry, others, save) {
  let verb = entry?.verb || "";
  const said = el("p", { class: "problem", id: `problem-${kind}:${id}`, "aria-live": "polite" });
  const note = el("input", { type: "text", class: "note-field", value: entry?.note || "", "aria-describedby": said.id });
  const noteBox = el("label", { class: "note-box" }, el("span"), " ", note);
  // the other rule's list is made when a verb names one: a profile of a hundred rules would hold ten thousand options
  let rule = null;
  const ruleBox = others && el("label", { class: "of-box" }, "other rule ");
  const sync = () => {
    const takes = Boolean(verb) && NOTE[verb] !== "none";
    noteBox.hidden = !takes;
    noteBox.firstChild.textContent = verb === "rephrase" ? "your wording" : "note (optional)";
    note.required = NOTE[verb] === "required";
    const names = NAMES_A_RULE.has(verb);
    if (ruleBox) ruleBox.hidden = !names;
    if (names && !rule) {
      rule = el("select", { class: "of-rule", "aria-describedby": said.id }, el("option", { value: "", text: "choose a rule" }),
        ...others.map((r) => el("option", { value: r.id, text: r.id, selected: entry?.of === r.id })));
      rule.addEventListener("change", change);
      ruleBox.append(rule);
    }
    const next = verb ? { verb, ...(takes && note.value ? { note: note.value } : {}), ...(names && rule.value ? { of: rule.value } : {}) } : null;
    const why = next ? problem(next) : "";
    said.textContent = why;
    note.setAttribute("aria-invalid", String(Boolean(why) && takes));
    rule?.setAttribute("aria-invalid", String(Boolean(why) && names));
    return next;
  };
  const change = () => save(sync());
  note.addEventListener("input", change);
  sync();
  const set = (v) => {
    verb = v;
    if (!v) {   // cleared: its note and its other rule go with it
      note.value = "";
      if (rule) rule.value = "";
    }
    change();
  };
  return { verb: () => verb, set, said, parts: [ruleBox, noteBox, said] };
}

// A verb's button: its variant and its icon (Accept outline with a check, Reject destructive with an x, Later ghost with a
// clock, Rephrase ghost), all of the same size.
const VERB_LOOK = { accept: ["btn-outline", "check"], reject: ["btn-destructive", "x"], later: ["btn-ghost", "clock"], rephrase: ["btn-ghost", null] };

// A point's choice: its four verbs as toggle buttons in a labelled group, Accept, Reject and Later held on one row (the
// row wraps after them, never between them); pressing the pressed one clears it.
function pointChoice(c, entry, save) {
  const ch = choice("point", c.key, entry, null, save);
  const press = (verb) => {
    const next = ch.verb() === verb ? "" : verb;
    for (const b of verbs) b.setAttribute("aria-pressed", String(b.value === next));
    ch.set(next);
  };
  const verbs = VERBS.point.map((verb) => {
    const [variant, glyph] = VERB_LOOK[verb];
    return el("button", { type: "button", class: `verb btn btn-sm ${variant}`, value: verb, "aria-pressed": String(entry?.verb === verb),
      on: { click: () => press(verb) } }, glyph ? icon(glyph, 14) : null, verb.charAt(0).toUpperCase() + verb.slice(1));
  });
  return el("div", { class: "triage", "data-kind": "point" },
    el("div", { class: "verbs", role: "group", "aria-label": `Your choice for ${c.key}` }, el("span", { class: "verb-trio" }, ...verbs.slice(0, 3)),
      ...verbs.slice(3)), ...ch.parts);
}

// A rule's tag for --review, in its row of the table: none, or one of the rule verbs.
const TAGS = { "duplicate-of": "duplicate of…", contradicts: "contradicts…", obsolete: "obsolete" };
function ruleTag(r, entry, others, save) {
  const ch = choice("rule", r.id, entry, others, save);
  const tag = el("select", { class: "tag", "aria-label": `Tag ${r.id} for --review`, "aria-describedby": ch.said.id },
    el("option", { value: "", text: "none" }), ...VERBS.rule.map((v) => el("option", { value: v, text: TAGS[v], selected: entry?.verb === v })));
  tag.addEventListener("change", () => ch.set(tag.value));
  return el("div", { class: "triage", "data-kind": "rule" }, tag, ...ch.parts);
}

// A point's title: its key made readable (the journal holds no title).
const titled = (key) => { const t = key.replaceAll("-", " "); return t.charAt(0).toUpperCase() + t.slice(1); };

// A waiting point: where it would land and how it was seen (how often, how strongly, when, whether
// /adorno-profile-learn would propose it now: `ready`, the server's), what it proposes, the owner's choice, and the
// observation folded.
function point(c, decide) {
  return el("li", { class: "card point", "data-key": c.key, "data-kind": c.kind },
    el("p", { class: "line" }, el("span", { class: "route", text: `${c.kind} → ${c.target}` }),
      el("span", { class: "facts" }, `seen ${c.seen}× · ${c.strength} · `, el("time", { datetime: c.first, text: day(c.first) }), " → ",
        el("time", { datetime: c.last, text: day(c.last) }), c.status === "later" ? " · postponed" : "", " · ",
        el("span", { class: `readiness${c.ready ? " ready" : ""}`, text: c.ready ? "ready to propose" : "one more sighting" }))),
    el("h4", {}, titled(c.key), " ", el("code", { text: c.key })),
    el("p", { class: "proposal", text: c.proposal }),
    decide(c),
    el("details", {}, el("summary", { text: "observation" }), el("p", { class: "observation", text: c.observation }),
      el("p", { class: "origin", text: `proposed by ${c.origin || "agent"}` })));
}

const CAP = 20; // points drawn at first, then "Show N more"

// The points waiting for /adorno-profile-learn: the ready ones first (else the server's order), CAP drawn, then
// "Show N more" for the rest; a kind chip, or a profile file (the sidebar's: byFile), narrows before the cap. Only the
// drawn cards are in the page. Returns the section and byFile(file).
function inbox(queue, decide) {
  const items = queue.items;
  const ordered = [...items.filter((c) => c.ready), ...items.filter((c) => !c.ready)];
  const counts = new Map();
  for (const c of items) counts.set(c.kind, (counts.get(c.kind) || 0) + 1);
  const list = el("ul", { class: "points", id: "memory-points" });
  const more = el("button", { type: "button", class: "show-more btn btn-outline btn-sm", "aria-controls": "memory-points" });
  let kind = "", file = "";
  const draw = (all) => {
    const of = ordered.filter((c) => (!kind || c.kind === kind) && (!file || c.target.split("#")[0] === file));
    const shown = all ? of : of.slice(0, CAP);
    list.replaceChildren(...shown.map((c) => point(c, decide)));
    more.hidden = shown.length === of.length;
    more.textContent = `Show ${of.length - shown.length} more`;
  };
  more.addEventListener("click", () => {
    draw(true);
    list.children[CAP].querySelector("button").focus();   // the button is gone: the focus goes to the first card it drew
  });
  draw(false);
  const chips = [];
  const narrow = (k) => {
    kind = k;
    for (const b of chips) b.setAttribute("aria-pressed", String(b.dataset.kind === k));
    draw(false);
  };
  const chip = (k, label, n) => {
    const b = el("button", { class: "chip", "data-kind": k, "aria-pressed": String(!k), "aria-controls": "memory-points",
      on: { click: () => narrow(k) } }, label, " ", el("span", { class: "count", text: String(n) }));
    chips.push(b);
    return b;
  };
  const byFile = (f) => {
    file = f;
    draw(false);
  };
  return [el("section", { class: "inbox", "aria-labelledby": "memory-inbox" },
    el("h3", { id: "memory-inbox", text: `${items.length} ${items.length === 1 ? "point" : "points"} waiting` }),
    el("p", { class: "note", text: "Noted by adorno-learn, not yet in the profile." }),
    items.length === 0 ? el("p", { class: "empty", text: "No point waits: adorno-learn has nothing new to propose." }) : null,
    items.length ? el("div", { class: "chips", role: "group", "aria-label": "Kind" }, chip("", "all", items.length),
      ...[...counts].sort((a, b) => b[1] - a[1]).map(([k, n]) => chip(k, k, n))) : null,
    items.length ? list : null,
    items.length ? more : null,
    el("p", { class: "command" }, "Decide them in the command ", el("code", { text: queue.command }), " ",
      el("button", { class: "copy btn btn-ghost btn-xs", text: "copy",
        on: { click: (e) => copyText(queue.command, e.target, (b) => { b.textContent = "copy refused: select the command"; }) } }))), byFile];
}

// A rule's state over the window: cited, loaded (its file was loaded) but not cited, or not loaded at all.
const STATES = [["cited", "cited"], ["loaded", "loaded, not cited"], ["unloaded", "not loaded"]];
const stateOf = (r) => (r.cited.count ? STATES[0] : r.loaded.count ? STATES[1] : STATES[2]);

// How the rules are used: the tally, the "measure still filling" box while some counted runs recorded no
// citation, one square per rule grouped by profile file or repository, and the legend. Never-cited rules are told, never judged:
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
    el("ul", { class: "legend", "aria-label": "Legend" }, ...STATES.map(([state, said]) =>
      el("li", {}, el("span", { class: `sq ${state}`, "aria-hidden": "true" }), said))),
    ...[...Map.groupBy(rules, (r) => r.file ?? r.id.split("#")[0])].map(([file, of]) => el("div", { class: "rule-file", "data-file": file },
      el("h4", {}, el("code", { text: file }), " ", el("small", { text: plural(of.length, "rule") })),
      el("ul", { class: "squares" }, ...of.map(square)))),
    w.runs_with_rules < w.runs ? el("p", { class: "filling", text: `Measure still filling: citations recorded in ${w.runs_with_rules} of ${plural(w.runs, "run")}. `
      + "\u201cNever cited\u201d means \u201cnot measured yet\u201d for most rules." }) : null);
}

const TOP = 3; // the most cited rules the sidebar lists

// The memory's sidebar: the pair Inbox · N / Rules · N (onTab(tab)); the profile files, each its rule count and a strip of
// one cell per rule in its state (the health tab's three, said in the button's name), a toggle that narrows the view to
// that file (narrow(file)); the TOP most cited rules with their counts, each opening its panel. Returns its parts and
// the pair's buttons.
// shortcut: one cell per rule in a 230 px strip, the cells past about 70 rules in a file are clipped; draw the strip as
// proportions when a profile file holds that many
function sidebar(memory, profile, opener, onTab, narrow) {
  const pair = [["inbox", `Inbox · ${memory.candidates.items.length}`, "circle-alert"], ["rules", `Rules · ${memory.rules.length}`, "library"]]
    .map(([tab, text, glyph]) => el("button", { type: "button", "data-tab": tab, "aria-pressed": "false", "aria-controls": `memory-${tab}-panel`,
      on: { click: () => onTab(tab) } }, icon(glyph, 14), text));
  const files = [...Map.groupBy(profile.rules, (r) => r.file)].map(([file, of]) => el("li", {}, el("button", {
    type: "button", class: "side-file", "data-file": file, "aria-pressed": "false", on: { click: () => narrow(file) },
  }, el("span", { class: "side-file-row" }, icon("file", 14), el("span", { class: "side-label", text: file }),
    // the name is the visible text, the count said in words: "<file>, N rules, M cited"
    el("span", { class: "side-time", text: String(of.length), "aria-hidden": "true" }),
    el("span", { class: "sr", text: `, ${plural(of.length, "rule")}, ${of.filter((r) => r.cited.count).length} cited` })),
  el("span", { class: "health-strip", "aria-hidden": "true" }, ...of.map((r) => el("i", { class: stateOf(r)[0] }))))));
  const top = byUsage(memory.rules).filter((r) => r.cited.count).slice(0, TOP);
  return [[
    el("div", { class: "side-duo", role: "group", "aria-label": "Show" }, ...pair),
    el("div", { class: "side-list" },
      files.length ? el("h3", { class: "side-eyebrow", text: "Profile files" }) : null,
      files.length ? el("ul", { class: "side-files" }, ...files) : null,
      top.length ? el("h3", { class: "side-eyebrow", text: "Most cited" }) : null,
      top.length ? el("ul", { class: "side-files" }, ...top.map((r) => el("li", {}, opener(el("button", {
        type: "button", class: "side-rule", "data-rule": r.id,
      }, el("span", { class: "side-label", text: r.lead }), el("span", { class: "side-time", text: `${r.cited.count}×`, "aria-hidden": "true" }),
      el("span", { class: "sr", text: `, cited ${r.cited.count} times` })))))) : null),
  ].filter(Boolean), pair];
}

// A rule's side panel: the runs that cited it (each a link to its replay), the candidates that landed on it, and where
// it is in the profile. Facts only: a rule no run cited is told so, never judged. Its tag is chosen in the table.
function rulePanel(memory, r, onClose) {
  const near = around(memory.graph, r.id);
  const list = (cls, items, none) => (items.length ? el("ul", { class: cls }, ...items) : el("p", { class: "note", text: none }));
  return [
    el("header", {}, el("h2", { text: r.lead, tabindex: "-1" }),
      el("button", { class: "close", text: "close", "aria-label": "Close the rule", on: { click: onClose } })),
    el("p", { class: "label" }, r.kind === "repository" ? "Repository rule" : el("code", { text: r.id }),
      ` · cited ${r.cited.count}, loaded ${r.loaded.count}`),
    el("h3", { text: "Cited in runs" }),
    list("rule-runs", near.runs.map((n) => el("li", {}, el("a", { href: `#${new URLSearchParams({ run: n.id.slice("run:".length) })}`, text: n.label }))),
      `No run cited it over the ${plural(memory.window.runs, "run")} counted.`),
    near.more ? el("p", { class: "note more", text: `+${near.more} more` }) : null,
    r.kind === "repository" ? null : el("h3", { text: "Candidates that landed on it" }),
    r.kind === "repository" ? null : list("rule-candidates", near.candidates.map((n) => el("li", {}, el("code", { text: n.label }))), "None recorded."),
    r.kind === "repository" ? null : el("h3", { text: "Where it is" }),
    r.kind === "repository" ? null : el("p", {}, el("code", { class: "rule-at", text: `${r.file}:${r.line}` })),
  ].filter(Boolean);
}

// The draft's head and its copy: the decisions drafted and their tally by verb and rule tags; "Copy decisions", the
// block for /adorno-profile-learn on the clipboard, what was left out said next to it, the button disabled, with why,
// when no choice is valid. A refused copy selects the block in the preview, never a silent no-op.
function bar({ text, count, stale, problems, kept }, block) {
  const left = [problems && `${problems} with a problem`, stale && `${stale} stale`].filter(Boolean);
  const said = el("span", { class: "note", id: "decisions-said",
    text: !count ? "Nothing to copy: no valid choice yet." : left.length ? `Left out of the copy: ${left.join(", ")}.` : "" });
  // there before any copy, so its change is announced; visually hidden, the button already shows the same words
  const result = el("span", { class: "copy-result sr", role: "status" });
  const told = (b, words) => { b.textContent = words; result.textContent = words; };
  const refused = (b) => {
    told(b, "copy refused: select the block");
    block.focus();
    block.select();
  };
  const copy = el("button", { type: "button", class: "copy btn", text: "Copy decisions", disabled: !count, "aria-describedby": said.id,
    on: { click: (e) => copyText(text, e.target, refused).then((ok) => ok && told(e.target, "copied")) } });
  const n = (verb) => kept.filter((e) => e.entry.verb === verb).length;
  const tags = kept.filter((e) => e.kind === "rule").length;
  return {
    tally: [el("strong", { class: "drafted", text: `${count} ${count === 1 ? "decision" : "decisions"} drafted` }),
      el("span", { class: "by-verb", text: [...VERBS.point.map((v) => `${n(v)} ${v}`), plural(tags, "rule tag")].join(" · ") })],
    copy: [copy, " ", said, " ", result],
  };
}

// "Copied for the command": the block "Copy decisions" copies, read-only (a field, so the keyboard selects the block
// alone: select-all in a <pre> takes the whole page), or what to do while there is none.
function preview(text, count, block) {
  block.value = text;
  block.rows = count + 1;
  block.hidden = !count;
  return [el("label", { for: block.id, id: "memory-preview", text: "Copied for the command" }), block,
    count ? null : el("p", { class: "empty", text: "Nothing yet: choose for a point, or tag a rule in the table." })];
}

// Fills `root` from the memory, on its tab (`tab`: "inbox" or "rules"), `rule`'s panel open if the profile holds it;
// `side` (the sidebar's memory part) and `aside` (the right panel, for the draft under its PanelHeader, which onClose()
// closes) when given, else the draft goes under the tabs. onTab(tab): the sidebar's pair asking for a tab. A rule's
// square, row or sidebar entry opens its panel and the hash names it (#memory&rule=<id>, as Story's "Rules cited"
// links); closing it gives the focus back to its opener. Returns { close, show }: close() closes the rule's panel, for
// Escape, and says whether one was open; show(tab), the tab shown.
export function renderMemory(root, memory, rule, { side = null, aside = null, onClose = null, tab = "inbox", onTab = () => {} } = {}) {
  const w = memory.window;
  const never = new Set(memory.never_cited);
  const rules = byUsage(memory.rules);
  const profile = { ...memory, rules: memory.rules.filter((r) => r.kind !== "repository") };
  const counted = w.runs
    ? `Counted over ${plural(w.runs, "run")} from ${day(w.first)} to ${day(w.last)}, ${w.runs_with_rules} with citations; a count is one per run and agent.`
    : "No run journal yet: nothing is counted.";
  const panel = el("aside", { id: "rule-panel", "aria-label": "Rule", hidden: true });
  const openers = [];
  let back = null;

  // the triage draft: read once here, saved at each change, listed with what is stale (triage.js)
  // shortcut: two tabs on the memory each save their own copy, the last change wins; upgrade (a `storage` event) if
  // the owner triages in two tabs at once
  let { draft, error } = read(localStorage);
  const box = el("section", { class: "draft", "aria-labelledby": "memory-draft" });
  const shown = el("section", { class: "preview", "aria-labelledby": "memory-preview" });
  const block = el("textarea", { class: "decisions", id: "decisions-block", readonly: true });
  // the draft, as the right panel shows it: the tally, the choices, the block, its copy, that nothing is written here
  const tally = el("div", { class: "decide-tally" });
  const copyRow = el("div", { class: "decisions-copy" });
  const decided = el("div", { class: "decide-bar", role: "region", "aria-label": "Your decisions" }, tally, box, shown, copyRow,
    el("p", { class: "said", text: "Nothing is written here: the command shows each diff, then applies." }));
  const head = panelHeader("Draft", "0 decisions", onClose, "Close the draft");
  const save = (kind, id) => (entry) => {
    draft = choose(draft, kind, id, entry);
    error = write(localStorage, draft);
    showDraft();
  };
  const forget = (kind, id) => {
    save(kind, id)(null);
    if (kind === "rule" && tags.has(id)) tags.get(id).replaceChildren(tagOf(byId.get(id)));   // a tag naming a gone rule
    box.querySelector("h3").focus();   // its button is gone with its line
  };
  const showDraft = () => {
    const made = decisions(draft, profile);
    const parts = bar(made, block);
    tally.replaceChildren(...parts.tally);
    copyRow.replaceChildren(...parts.copy);
    head.querySelector(".panel-header-count").textContent = `${made.count} ${made.count === 1 ? "decision" : "decisions"}`;
    shown.replaceChildren(...preview(made.text, made.count, block).filter(Boolean));
    const all = entries(draft, profile);
    box.replaceChildren(...[
      el("h3", { id: "memory-draft", tabindex: "-1", text: `Your draft: ${plural(all.length, "choice")}` }),
      el("p", { class: "note", text: "Kept in this browser only, never sent: /adorno-profile-learn decides. With two tabs open, the last change wins." }),
      error ? el("p", { class: "problem", text: error }) : null,
      all.length ? el("ul", { class: "draft-entries" }, ...all.map(({ kind, id, entry, stale }) => {
        const why = problem(entry, id);
        return el("li", { "data-kind": kind, "data-id": id, class: stale ? "stale" : null },
          icon(VERB_LOOK[entry.verb]?.[1] || "file", 14), el("code", { text: line(kind, id, entry) }),   // the verb's mark, else a file
          stale ? el("span", { class: "badge badge-error", text: "stale" }) : null,
          stale ? ` ${stale} `
            : why ? el("span", { class: "problem", text: ` ${why}` }) : null,
          stale ? el("button", { type: "button", class: "clear", text: "clear", "aria-label": `Clear the stale ${kind} ${id}`,
            on: { click: () => forget(kind, id) } }) : null);
      })) : null,
    ].filter(Boolean));
  };
  showDraft();

  const close = () => {
    if (panel.hidden) return false;
    panel.hidden = true;
    for (const b of openers) b.setAttribute("aria-expanded", "false");
    history.replaceState(null, "", "#memory");
    back?.focus();
    return true;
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

  const tagOf = (r) => ruleTag(r, draft.rules[r.id], profile.rules.filter((o) => o.id !== r.id), save("rule", r.id));
  const tags = new Map(rules.map((r) => [r.id, el("td", { class: "tag" }, r.kind === "repository" ? "\u2013" : tagOf(r))]));
  const rows = rules.map((r) => {
    const pick = opener(el("button", { class: "pick", text: r.lead, "data-rule": r.id }));
    // the flag under the rule's name, not beside its count: the counts' columns stay narrow, the rules keep the room
    return el("tr", { "data-rule": r.id },
      el("td", {}, pick, never.has(r.id) ? el("span", { class: "badge badge-attention flag", text: `never cited in ${plural(w.runs, "run")}` }) : null,
        ...(r.file ? [el("br"), el("code", { text: r.id }), " ", el("small", { text: `${r.file}:${r.line}` })] : [])),
      el("td", { text: String(r.cited.count) }),
      el("td", { text: String(r.loaded.count) }),
      el("td", { text: r.loaded.count ? `${Math.round((100 * r.cited.count) / r.loaded.count)}%` : "\u2013" }),
      tags.get(r.id));
  });

  const [inboxBox, byFile] = inbox(memory.candidates, (c) => pointChoice(c, draft.points[c.key], save("point", c.key)));
  const inboxPanel = el("div", { id: "memory-inbox-panel", role: "tabpanel", "aria-labelledby": "tab-inbox" }, inboxBox);
  const rulesPanel = el("div", { id: "memory-rules-panel", role: "tabpanel", "aria-labelledby": "tab-rules" },
    rules.length ? health(memory.rules, w, opener) : null,
    el("section", { "aria-labelledby": "memory-rules" },
      el("h3", { id: "memory-rules", text: "Rules by use" }),
      !memory.profile ? el("p", { class: "empty", text: "No profile found where kit serve reads it (--profile): set one up with /adorno-setup profile." }) : null,
      rules.length ? table(["rule", "cited", "loaded", "ratio", "tag for --review"], rows)
        : memory.profile && el("p", { class: "empty", text: "The profile holds no rule." }),
      memory.unknown.length ? el("p", { class: "note" }, "Cited, but no longer in the profile (a reworded lead changes its id): ",
        ...memory.unknown.flatMap((id, i) => [i ? ", " : "", el("code", { text: id })])) : null),
    el("section", { "aria-labelledby": "memory-files" },
      el("h3", { id: "memory-files", text: "Memory files" }),
      memory.files.length === 0 ? el("p", { class: "empty", text: "No profile, voice or auto-memory file found." }) : null,
      ...[...Map.groupBy(memory.files, (f) => f.kind)].map(([kind, of]) => el("div", { class: "file-kind" },
        el("h4", {}, kind, " ", el("span", { class: "count", text: String(of.length) })),
        table(["file", "size", "changed", "loaded"], of.map((f) => el("tr", { "data-kind": f.kind },
          el("td", {}, el("code", { text: f.name })), el("td", { text: `${formatCount(f.size)} B` }),
          el("td", { text: day(f.modified) }), el("td", { text: String(f.loaded.count) }))))))));

  // the sidebar's file narrows the inbox (a point landing in that file), the health's groups and the table's rows;
  // pressing the pressed one gives everything back
  let narrowed = "";
  const narrow = (file) => {
    narrowed = narrowed === file ? "" : file;
    for (const b of side?.querySelectorAll(".side-file") || []) b.setAttribute("aria-pressed", String(b.dataset.file === narrowed));
    byFile(narrowed);
    for (const g of rulesPanel.querySelectorAll(".rule-file")) g.hidden = Boolean(narrowed) && g.dataset.file !== narrowed;
    for (const row of rows) row.hidden = Boolean(narrowed) && byId.get(row.dataset.rule).file !== narrowed;
  };
  const [sideParts, pair] = sidebar(memory, profile, opener, onTab, narrow);
  side?.replaceChildren(...sideParts);
  const show = (name) => {
    inboxPanel.hidden = name !== "inbox";
    rulesPanel.hidden = name !== "rules";
    for (const b of pair) b.setAttribute("aria-pressed", String(b.dataset.tab === name));
  };
  show(tab);

  root.replaceChildren(...[
    el("h2", { text: "Memory", tabindex: "-1" }),
    el("p", { class: "note" }, `Read only. ${counted}`,
      memory.bad_lines ? ` ${memory.bad_lines} unreadable line(s) of the journals were skipped.` : ""),
    aside ? null : decided, inboxPanel, rulesPanel, panel].filter(Boolean));
  aside?.replaceChildren(head, el("div", { class: "panel-body" }, decided));
  if (byId.has(rule)) open(byId.get(rule), rows.find((row) => row.dataset.rule === rule).querySelector(".pick"));
  return { close, show };
}
