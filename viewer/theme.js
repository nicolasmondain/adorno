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
  root.dataset.colorMode = choice === "system" ? (systemLight.matches ? "light" : "dark") : choice;
}

// shortcut: no fallback when the browser denies storage (getItem throws, the page stays dark and the menu inert),
// upgrade if the viewer is ever opened where storage is blocked
applyMode();
systemLight.addEventListener("change", applyMode);   // changes the page only when the choice is system

// The rail's theme menu (shell.js) reads and sets the choice here, the one place that knows its key and its values.
window.viewerTheme = {
  chosen,
  choose(choice) {
    localStorage.setItem(THEME_KEY, choice);
    applyMode();
  },
};
