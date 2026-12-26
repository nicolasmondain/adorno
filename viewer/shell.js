// The frame around the views: the window bar (the wordmark, the sidebar toggle, back and forward), the rail (Runs,
// Memory, Skills, Compare, then the theme menu at its foot) and the sidebar (the runs: the search, Overview / Needs you,
// the runs by repo); below 720 px, the top bar (the menu opening the sidebar as a drawer, the view's title, the search),
// the bottom tabs (Runs, Needs you, Memory, Theme) in their place and Skills at the drawer's foot. index.html holds their
// markup; this file gives them their icons, their states and the sidebar's list. The views themselves are drawn by
// app.js in the main column.

import { el } from "./dom.js";
import { icon } from "./icons.js";
import { RECENT_DAYS, byRepo, dailyCost, formatUsd, holds, liveness, needsYou, shortDuration, shortName, splitRecent, stateMark } from "./model.js";

const $ = (id) => document.getElementById(id);

// Each [data-icon] gets its icon first: 18 px on a rail button, 16 px elsewhere.
export function placeIcons(root = document) {
  for (const host of root.querySelectorAll("[data-icon]")) host.prepend(icon(host.dataset.icon, host.matches(".app-rail-item, .mobile-tab") ? 18 : 16));
}

const MODE_ICON = { system: "monitor", light: "sun", dark: "moon" };

// The theme menu (a menu button): three menuitemradio, the current choice checked and its icon on the button. Enter,
// Space or ↓ opens it on the current choice; ↑ ↓ Home End move; Enter or Space chooses; Escape closes; the focus goes
// back to the button that opened it: the rail's, or below 720 px the bottom tab "Theme". The choice itself is
// theme.js's (window.viewerTheme).
function themeMenu() {
  const buttons = [$("theme-button"), $("mob-theme")], menu = $("theme-menu");
  let button = buttons[0];
  const items = [...menu.querySelectorAll("[role=menuitemradio]")];
  for (const item of items) {
    const check = icon("check", 16);
    check.classList.add("menu-check");
    item.append(check);
  }
  const sync = () => {
    const choice = window.viewerTheme.chosen();
    for (const item of items) item.setAttribute("aria-checked", String(item.dataset.choice === choice));
    buttons[0].replaceChildren(icon(MODE_ICON[choice], 18));
    buttons[1].replaceChildren(icon(MODE_ICON[choice], 18), "Theme");
  };
  const close = (back) => {
    if (menu.hidden) return;
    menu.hidden = true;
    button.setAttribute("aria-expanded", "false");
    if (back) button.focus();
  };
  const open = (from) => {
    button = from;
    menu.hidden = false;
    button.setAttribute("aria-expanded", "true");
    items.find((item) => item.getAttribute("aria-checked") === "true").focus();
  };
  sync();
  for (const from of buttons) {
    from.addEventListener("click", () => (menu.hidden ? open(from) : close(true)));
    from.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      open(from);
    });
  }
  for (const item of items) {
    item.addEventListener("click", () => {
      window.viewerTheme.choose(item.dataset.choice);
      sync();
      close(true);
    });
  }
  // the menu's keys stay in it: the page's own (← → Home End on a run, Escape on the inspector) never see them
  menu.addEventListener("keydown", (event) => {
    const at = items.indexOf(document.activeElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: items.length - 1 }[event.key];
    if (to !== undefined) items[(to + items.length) % items.length].focus();
    else if (event.key === "Escape") close(true);
    else if (event.key === "Tab") return close(false);
    else return;
    event.preventDefault();
    event.stopPropagation();
  });
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".theme-picker, #mob-theme")) close(false);
  });
}

// The view the reader is on, marked in the rail, the bottom tabs and the drawer's views: "to-runs", "to-memory", "to-skills".
export function railCurrent(id) {
  for (const item of document.querySelectorAll(".app-rail a.app-rail-item, .mobile-tabs a, .side-views a")) {
    if (item.id === id || item.dataset.for === id) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
}

// The pink dot on Runs (below 720 px on the tab "Needs you") while the home's "Needs you" holds n cards, said in the
// name too (never by colour alone).
export function railNeeds(n) {
  $("to-runs").querySelector(".app-rail-dot").hidden = !n;
  $("to-runs").setAttribute("aria-label", n ? `Runs, ${n} need${n === 1 ? "s" : ""} you` : "Runs");
  $("mob-needs").querySelector(".app-rail-dot").hidden = !n;
  $("mob-needs").setAttribute("aria-label", n ? `Needs you, ${n}` : "Needs you");
}

// Compare acts on an open run only; elsewhere it stays in the Tab order, its tooltip saying why it does nothing.
export function railCompare(enabled) {
  const button = $("rail-compare");
  button.setAttribute("aria-disabled", String(!enabled));
  button.dataset.tip = enabled ? "Compare with another run" : "Compare (open a run first)";
}

// A run of the sidebar: its StatusDot, its label (the workflow, its PR), its duration or "live"; the state in words for
// assistive technology, the dot being hidden from it.
function sideRun(run, now, selected) {
  const live = liveness(run, now);
  const state = live || run.outcome;
  return el("li", {}, el("a", {
    class: "side-run", href: `#run=${encodeURIComponent(run.id)}`, "data-run": run.id, title: run.id, "aria-current": run.id === selected ? "page" : null,
  }, el("span", { class: `status-dot ${stateMark(state)[1]}${live === "live" ? " pulse" : ""}`, "aria-hidden": "true" }),
  el("span", { class: "side-label", text: `${shortName(run.workflow) || run.id}${run.pr ? ` #${run.pr.number}` : ""}` }),
  el("span", { class: "sr", text: `, ${state}, ` }),
  el("span", { class: "side-time", text: live === "live" ? "live" : shortDuration(run.duration_ms) })));
}

// The runs by repo, each group a disclosure; side.folded[key] keeps the ones the reader folded.
function repoGroups(runs, now, side, selected, prefix) {
  return el("ul", { class: "side-groups" }, ...byRepo(runs).map(({ repo, runs: list }, i) => {
    const key = `${prefix}${repo}`, id = `side-${prefix}${i}`;
    const items = el("ul", { class: "side-runs", id, hidden: Boolean(side.folded[key]) }, ...list.map((run) => sideRun(run, now, selected)));
    const head = el("button", { type: "button", class: "side-group", "aria-expanded": String(!side.folded[key]), "aria-controls": id },
      icon("folder", 14), el("span", { text: repo || "no repo" }), icon("chevron-down", 12));
    head.addEventListener("click", () => {
      side.folded[key] = !side.folded[key];
      head.setAttribute("aria-expanded", String(!side.folded[key]));
      items.hidden = side.folded[key];
    });
    return el("li", {}, head, items);
  }));
}

// The sidebar's runs (GET /api/runs's, newest first) at now (ms): Overview, or Needs you (the runs of the home's cards,
// as many cards as it counts); the search's query narrows them too. The runs of the last RECENT_DAYS days by repo, the
// older ones folded under "Older · N", drawn only once opened. side: {needs, folded, older}, kept by the caller;
// selected: the open run's id; failed: the list could not be read (no run is then not an empty folder).
// shortcut: every run of the recent days is drawn, no cap, window the list when a week holds thousands of runs
export function renderRuns(runs, now, side, query, selected, failed = false) {
  const needs = needsYou(runs, now);
  $("side-needs-n").textContent = String(needs.length);
  $("side-all").setAttribute("aria-pressed", String(!side.needs));
  $("side-needs").setAttribute("aria-pressed", String(side.needs));
  const waiting = side.needs && new Set(needs.flatMap((need) => need.runs));
  const { recent, older } = splitRecent(runs.filter((run) => (!waiting || waiting.has(run)) && (!query || holds(run, query))), now);
  const parts = [recent.length ? repoGroups(recent, now, side, selected, "")
    : el("p", { class: "empty", text: !runs.length ? (failed ? "The runs could not be read." : "No run yet.") : side.needs ? "Nothing needs you."
      : query ? "No run holds that text." : `No run in the last ${RECENT_DAYS} days.` })];
  if (older.length) {
    const box = el("div", { id: "side-older", hidden: !side.older });
    const toggle = el("button", { type: "button", class: "side-older", "aria-expanded": String(side.older), "aria-controls": "side-older" },
      `Older · ${older.length}`, icon("chevron-right", 12));
    const fill = () => box.replaceChildren(repoGroups(older, now, side, selected, "older:"));
    if (side.older) fill();
    toggle.addEventListener("click", () => {
      side.older = !side.older;
      toggle.setAttribute("aria-expanded", String(side.older));
      box.hidden = !side.older;
      if (side.older && !box.firstChild) fill();
    });
    parts.push(toggle, box);
  }
  $("side-runs").replaceChildren(...parts);
}

// The sidebar's foot: "Usage", a bar per day of the last RECENT_DAYS (each day's cost against the largest one) and
// "$X today", X the report of GET /api/usage the home's card reads. No report (the request failed, no cost today):
// the foot is left out, never "$0".
export function renderUsage(runs, now, report) {
  $("side-usage").hidden = !report;
  if (!report) return;
  const days = dailyCost(runs, now);
  const top = Math.max(...days);
  $("side-bars").replaceChildren(...days.map((usd) => {
    const bar = el("i");
    bar.style.height = `${top ? (100 * usd) / top : 0}%`;
    return bar;
  }));
  $("side-spent").textContent = `${formatUsd(report.usd)} today`;
}

// The title bar: the crumbs before the title (muted, "/" between), the title, then on a run its branch chip after the
// repo and its PR badge after the title, each left out when the journal does not hold it.
export function titleBar(before, title, branch = null, pr = null) {
  const parts = before.filter(Boolean).map((text) => el("span", { class: "crumb", text }));
  if (branch) parts.splice(1, 0, el("span", { class: "branch-chip" }, icon("git-branch", 12), branch));
  if (parts.length) parts.push(el("span", { class: "crumb", "aria-hidden": "true", text: "/" }));
  parts.push(el("span", { class: "crumb-title", text: title }));
  if (pr) parts.push(el("a", { class: "badge", href: pr.url, target: "_blank", rel: "noopener noreferrer", title: `${pr.repo}#${pr.number}` },
    icon("git-pull-request", 12), `#${pr.number}`));
  $("crumbs").replaceChildren(...parts);
  $("bar-title").textContent = title;   // the top bar's, below 720 px
}

// The status bar: where (left) and what (right), a part left out when unknown. Never a path of this machine.
export function statusBar(where, what) {
  $("status-where").replaceChildren(...where.filter(Boolean).map((text) => el("span", { text })));
  $("status-what").replaceChildren(...what.filter(Boolean).map((text) => el("span", { text })));
}

// The sidebar of a view: the runs' (the search, Overview / Needs you, the runs, the usage), or the memory's (memory.js
// fills it), under its title.
export function sidebarFor(view) {
  $("side-title").textContent = view === "memory" ? "Memory" : "Runs";
  $("side-for-runs").hidden = view === "memory";
  $("side-for-memory").hidden = view !== "memory";
}

// The sidebar shown, or folded: the rail stays, and the window bar shrinks to its buttons (viewer.css › .folded).
export function setSidebar(open) {
  const toggle = $("sidebar-toggle");
  toggle.setAttribute("aria-expanded", String(open));
  toggle.dataset.tip = open ? "Hide the sidebar" : "Show the sidebar";
  document.querySelector(".app").classList.toggle("folded", !open);
}

const narrow = matchMedia("(max-width: 720px)");
const drawerTargets = () => [...$("sidebar").querySelectorAll("a[href], button, input, select, summary")].filter((e) => e.checkVisibility());

// Below 720 px, the sidebar as a drawer over a scrim (open) or out of the page, the menu button saying which. Opened,
// the focus goes to its first target and stays in it; closed, back on the menu button (refocus false: what was chosen
// in it takes the focus).
export function setDrawer(open, refocus = true) {
  const app = document.querySelector(".app"), was = app.classList.contains("drawer-open");
  $("menu-open").setAttribute("aria-expanded", String(open));
  app.classList.toggle("drawer-open", open);
  $("scrim").hidden = !open;
  if (open && !was) drawerTargets()[0]?.focus();
  if (!open && was && refocus) $("menu-open").focus();
}

// The drawer's keys: Tab and Shift+Tab go round its targets, Escape closes it; it closes too on the scrim, on a run
// chosen in it (a link), on a rule opened from it (whose panel takes the focus), and once the window is wide again.
function drawer() {
  $("scrim").addEventListener("click", () => setDrawer(false));
  $("sidebar").addEventListener("keydown", (event) => {
    if (!document.querySelector(".app.drawer-open")) return;
    if (event.key === "Escape") {
      event.stopPropagation();
      setDrawer(false);
    } else if (event.key === "Tab") {
      const targets = drawerTargets(), edge = event.shiftKey ? targets[0] : targets.at(-1);
      if (document.activeElement !== edge) return;
      event.preventDefault();
      (event.shiftKey ? targets.at(-1) : targets[0]).focus();
    }
  });
  $("sidebar").addEventListener("click", (event) => {
    if (event.target.closest("a[href]")) setDrawer(false);
    else if (event.target.closest(".side-rule")) setDrawer(false, false);
  });
  narrow.addEventListener("change", () => narrow.matches || setDrawer(false, false));
}

// onCompare(): the rail's Compare, on a run; onSidebar(open): the window bar's toggle, asking for the sidebar shown or not.
export function startShell({ onCompare, onSidebar }) {
  placeIcons();
  themeMenu();
  drawer();
  const toggle = $("sidebar-toggle");
  toggle.addEventListener("click", () => onSidebar(toggle.getAttribute("aria-expanded") !== "true"));
  $("menu-open").addEventListener("click", () => setDrawer($("menu-open").getAttribute("aria-expanded") !== "true"));
  $("go-back").addEventListener("click", () => history.back());
  $("go-forward").addEventListener("click", () => history.forward());
  $("rail-compare").addEventListener("click", () => {
    if ($("rail-compare").getAttribute("aria-disabled") !== "true") onCompare();
  });
}
