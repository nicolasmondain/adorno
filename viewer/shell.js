// The frame around the views: the window bar (the wordmark, the sidebar toggle, back and forward), the rail (Runs,
// Memory, Compare) and the sidebar's column. index.html holds their markup; this file gives them their icons and
// their states. The views themselves are drawn by app.js in the main column.

import { icon } from "./icons.js";

const $ = (id) => document.getElementById(id);

// Each [data-icon] gets its icon first: 18 px in the rail, 16 px elsewhere.
export function placeIcons(root = document) {
  for (const host of root.querySelectorAll("[data-icon]")) host.prepend(icon(host.dataset.icon, host.closest(".app-rail") ? 18 : 16));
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
