// The imported skills, as `GET /api/skills` returns them (bin/kitlib/imports.py › skills_status): one table per import,
// what is behind first, in the content column. It only reads: the check and the update are commands, copied from here
// and run in the repo. Each status is a Badge holding its words and its mark, never told by colour alone.

import { el } from "./dom.js";
import { copyText } from "./ui.js";

const LOOK = {   // state: [its words, the Badge's tone], in the order a table lists them
  removed: ["✕ removed upstream", " badge-error"],
  outdated: ["↑ outdated", " badge-warning"],
  new: ["+ new upstream, not imported", ""],
  unknown: ["? unknown", ""],
  current: ["✓ up to date", " badge-success"],
};
const ORDER = Object.keys(LOOK);
const when = (iso) => (iso ? `${iso.slice(0, 16).replace("T", " ")} UTC` : "never");
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function command(said, text) {
  return el("p", { class: "command" }, said, " ", el("code", { text }), " ",
    el("button", { class: "copy btn btn-ghost btn-xs", text: "copy",
      on: { click: (e) => copyText(text, e.target, (b) => { b.textContent = "copy refused: select the command"; }) } }));
}

function table(imp) {
  const rows = [...imp.items].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state));
  const link = imp.compare && el("a", { href: imp.compare, target: "_blank", rel: "noreferrer", text: "upstream diff" });
  return el("section", { "data-import": imp.name, "aria-label": imp.name },
    el("h3", { text: imp.name }),
    el("p", { class: "note" }, `${imp.source} · pinned ${(imp.commit || "").slice(0, 8)}, fetched ${when(imp.fetched)} · checked ${when(imp.checked)}`,
      imp.why || imp.behind ? ` · ${imp.why || imp.behind}` : null, link && " · ", link),
    el("table", { class: "listing" },
      el("thead", {}, el("tr", {}, el("th", { scope: "col", text: "skill" }), el("th", { scope: "col", text: "status" }))),
      el("tbody", {}, ...rows.map((item) => el("tr", { "data-skill": item.id, "data-state": item.state },
        el("td", { text: item.id.replace(/^skill\//, "") }),
        el("td", { class: "state" }, el("span", { class: `badge${LOOK[item.state][1]}`, text: LOOK[item.state][0] })))))));
}

// The status bar's line: how many skills and imports (left), the last check of all (right; none with no import).
export function skillsBar({ imports }) {
  const checked = imports.map((imp) => imp.checked).filter(Boolean).sort().at(-1);
  return [[`${plural(imports.flatMap((imp) => imp.items).length, "skill")} · ${plural(imports.length, "import")}`],
    [imports.length ? (checked ? `last checked ${when(checked)}` : "never checked") : null]];
}

export function renderSkills(root, { imports }) {
  const title = el("h2", { text: "Imported skills", tabindex: "-1" });
  if (!imports.length) {
    root.replaceChildren(title, el("p", { class: "empty", text: "No import in kit.lock: this repo pins no skill from another one." }));
    return;
  }
  const items = imports.flatMap((imp) => imp.items);
  const n = (state) => items.filter((item) => item.state === state).length;
  const tally = [["current", "up to date"], ["outdated", "outdated"], ["removed", "removed upstream"], ["new", "new upstream"], ["unknown", "unknown"]]
    .filter(([state]) => n(state)).map(([state, said]) => `${n(state)} ${said}`).join(" · ");
  root.replaceChildren(
    title,
    el("p", { class: "tally", text: tally }),
    el("p", { class: "note", text: "Each status is as of its import's last check: this page never asks upstream." }),
    command("Check again:", "bin/kit import --check"),
    command("Update, in its own PR:", "bin/kit import --update && bin/kit build"),
    ...imports.map(table));
}
