// The frame around the views: the window bar (the wordmark, the sidebar toggle, back and forward), the rail (Runs,
// Memory, Compare, then the theme menu at its foot) and the sidebar's column. index.html holds their markup; this file gives them their icons and
// their states. The views themselves are drawn by app.js in the main column.

import { icon } from "./icons.js";

const $ = (id) => document.getElementById(id);

// Each [data-icon] gets its icon first: 18 px on a rail button, 16 px elsewhere.
export function placeIcons(root = document) {
  for (const host of root.querySelectorAll("[data-icon]")) host.prepend(icon(host.dataset.icon, host.matches(".app-rail-item") ? 18 : 16));
}

const MODE_ICON = { system: "monitor", light: "sun", dark: "moon" };

// The theme menu (a menu button): three menuitemradio, the current choice checked and its icon on the button. Enter,
// Space or ↓ opens it on the current choice; ↑ ↓ Home End move; Enter or Space chooses; Escape closes; the focus goes
// back to the button. The choice itself is theme.js's (window.viewerTheme).
function themeMenu() {
  const button = $("theme-button"), menu = $("theme-menu");
  const items = [...menu.querySelectorAll("[role=menuitemradio]")];
  for (const item of items) {
    const check = icon("check", 16);
    check.classList.add("menu-check");
    item.append(check);
  }
  const sync = () => {
    const choice = window.viewerTheme.chosen();
    for (const item of items) item.setAttribute("aria-checked", String(item.dataset.choice === choice));
    button.replaceChildren(icon(MODE_ICON[choice], 18));
  };
  const close = (back) => {
    if (menu.hidden) return;
    menu.hidden = true;
    button.setAttribute("aria-expanded", "false");
    if (back) button.focus();
  };
  const open = () => {
    menu.hidden = false;
    button.setAttribute("aria-expanded", "true");
    items.find((item) => item.getAttribute("aria-checked") === "true").focus();
  };
  sync();
  button.addEventListener("click", () => (menu.hidden ? open() : close(true)));
  button.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    open();
  });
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
    if (!event.target.closest(".theme-picker")) close(false);
  });
}

// The view the reader is on, marked in the rail: "to-runs", "to-memory".
export function railCurrent(id) {
  for (const item of document.querySelectorAll(".app-rail a.app-rail-item")) {
    if (item.id === id) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
}

// The pink dot on Runs while the home's "Needs you" holds n cards, said in the link's name too (never by colour alone).
export function railNeeds(n) {
  $("to-runs").querySelector(".app-rail-dot").hidden = !n;
  $("to-runs").setAttribute("aria-label", n ? `Runs, ${n} need${n === 1 ? "s" : ""} you` : "Runs");
}

// Compare acts on an open run only; elsewhere it stays in the Tab order, its tooltip saying why it does nothing.
export function railCompare(enabled) {
  const button = $("rail-compare");
  button.setAttribute("aria-disabled", String(!enabled));
  button.dataset.tip = enabled ? "Compare with another run" : "Compare (open a run first)";
}

export function startShell({ onCompare }) {
  placeIcons();
  themeMenu();
  const toggle = $("sidebar-toggle");
  toggle.addEventListener("click", () => {
    const open = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", String(open));
    toggle.dataset.tip = open ? "Hide the sidebar" : "Show the sidebar";
    $("sidebar").hidden = !open;
    document.querySelector(".app").classList.toggle("folded", !open);
  });
  $("go-back").addEventListener("click", () => history.back());
  $("go-forward").addEventListener("click", () => history.forward());
  $("rail-compare").addEventListener("click", () => {
    if ($("rail-compare").getAttribute("aria-disabled") !== "true") onCompare();
  });
}
