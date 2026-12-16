// The theme, set before the first paint (a classic script in <head>, not a module: a module runs after the page is
// drawn, and the page would flash). Dark unless the reader chose light on this machine, whatever the OS says; the
// choice stays in localStorage and is never sent.
const THEME_KEY = "adorno-viewer-theme";
const root = document.documentElement;

function setTheme(theme) {
  if (theme === "light") root.dataset.theme = "light";
  else delete root.dataset.theme;
  const button = document.getElementById("theme");
  if (button) button.setAttribute("aria-pressed", String(theme === "light"));
}

setTheme(localStorage.getItem(THEME_KEY));

document.addEventListener("DOMContentLoaded", () => {
  setTheme(localStorage.getItem(THEME_KEY));
  document.getElementById("theme").addEventListener("click", () => {
    const next = root.dataset.theme === "light" ? "dark" : "light";
    localStorage.setItem(THEME_KEY, next);
    setTheme(next);
  });
});
