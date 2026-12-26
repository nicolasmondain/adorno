// The imported skills, as `GET /api/skills` returns them (bin/kitlib/imports.py › skills_status): one table per import,
// what is behind first. It only reads: the check and the update are commands, copied from here and run in the repo.

import { el } from "./dom.js";
import { copyText } from "./ui.js";

const LABELS = { removed: "✕ removed upstream", outdated: "↑ outdated", new: "+ new upstream, not imported", unknown: "? unknown", current: "✓ up to date" };
const ORDER = Object.keys(LABELS);
const when = (iso) => (iso ? `${iso.slice(0, 16).replace("T", " ")} UTC` : "never");

function command(said, text) {
  return el("p", { class: "command" }, said, " ", el("code", { text }), " ",
    el("button", { class: "copy", text: "copy",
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
        el("td", { text: item.id.replace(/^skill\//, "") }), el("td", { class: "state", text: LABELS[item.state] }))))));
}

export function renderSkills(root, { imports }) {
  const items = imports.flatMap((imp) => imp.items);
  const n = (state) => items.filter((item) => item.state === state).length;
  const tally = [["current", "up to date"], ["outdated", "outdated"], ["removed", "removed upstream"], ["new", "new upstream"], ["unknown", "unknown"]]
    .filter(([state]) => n(state)).map(([state, said]) => `${n(state)} ${said}`).join(" · ");
  root.replaceChildren(
    el("h2", { text: "Imported skills", tabindex: "-1" }),
    el("p", { class: "tally", text: tally || "No import in kit.lock." }),
    el("p", { class: "note", text: "Each status is as of its import's last check: this page never asks upstream." }),
    command("Check again:", "bin/kit import --check"),
    command("Update, in its own PR:", "bin/kit import --update && bin/kit build"),
    ...imports.map(table));
}
