// The colour mode, set before the first paint (a classic script in <head>, not a module: a module runs after the page
// is drawn, and the page would flash). Three choices: system (follows the OS, live), light, dark; nothing stored, or
// anything else, reads as dark, whatever the OS says. <html data-color-mode> always holds the resolved mode, light or
// dark; the choice stays in localStorage and is never sent.
const THEME_KEY = "adorno-viewer-theme";
const root = document.documentElement;
const systemLight = matchMedia("(prefers-color-scheme: light)");

function chosen() {
  const stored = localStorage.getItem(THEME_KEY);
  return stored === "system" || stored === "light" ? stored : "dark";
}

function applyMode() {
  const choice = chosen();
  const mode = choice === "system" ? (systemLight.matches ? "light" : "dark") : choice;
  root.dataset.colorMode = mode;
  const button = document.getElementById("theme");
  if (button) button.setAttribute("aria-pressed", String(mode === "light"));
}

// shortcut: no fallback when the browser denies storage (getItem throws, the page stays dark and the button inert),
// upgrade if the viewer is ever opened where storage is blocked
applyMode();
systemLight.addEventListener("change", applyMode);   // changes the page only when the choice is system

document.addEventListener("DOMContentLoaded", () => {
  applyMode(); // the button exists now: give it the state set above
  document.getElementById("theme").addEventListener("click", () => {
    localStorage.setItem(THEME_KEY, root.dataset.colorMode === "light" ? "dark" : "light");
    applyMode();
  });
});
