// Lucide icons (ISC, Lucide Icons and Contributors; see THIRD_PARTY_NOTICES.md), stroked by n8n-io/werk's rule at 210d832.
// The viewer's icon set, drawn as data: each icon is its list of SVG shapes, [tag, attributes], built with
// createElementNS (dom.js › svg), never parsed from markup.
import { svg } from "./dom.js";

const SHAPES = {
  "book-open": [["path", {d: "M12 7v14"}], ["path", {d: "M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"}]],
  "bot": [["path", {d: "M12 8V4H8"}], ["rect", {width: "16", height: "12", x: "4", y: "8", rx: "2"}], ["path", {d: "M2 14h2M20 14h2M15 13v2M9 13v2"}]],
  "chart-gantt": [["path", {d: "M3 3v16a2 2 0 0 0 2 2h16"}], ["path", {d: "M7 6h4M9 11h8M12 16h7"}]],
  "check": [["path", {d: "M20 6 9 17l-5-5"}]],
  "chevron-down": [["path", {d: "m6 9 6 6 6-6"}]],
  "chevron-left": [["path", {d: "m15 18-6-6 6-6"}]],
  "chevron-right": [["path", {d: "m9 18 6-6-6-6"}]],
  "circle-alert": [["circle", {cx: "12", cy: "12", r: "10"}], ["path", {d: "M12 8v4M12 16h.01"}]],
  "circle-help": [["circle", {cx: "12", cy: "12", r: "10"}], ["path", {d: "M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"}], ["path", {d: "M12 17h.01"}]],
  "circle-pause": [["circle", {cx: "12", cy: "12", r: "10"}], ["path", {d: "M10 15V9M14 15V9"}]],
  "clock": [["circle", {cx: "12", cy: "12", r: "10"}], ["path", {d: "M12 6v6l4 2"}]],
  "copy": [["rect", {width: "14", height: "14", x: "8", y: "8", rx: "2"}], ["path", {d: "M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"}]],
  "dollar-sign": [["path", {d: "M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"}]],
  "file": [["path", {d: "M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"}], ["path", {d: "M14 2v4a2 2 0 0 0 2 2h4"}]],
  "folder": [["path", {d: "M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"}]],
  "git-branch": [["path", {d: "M6 3v12"}], ["circle", {cx: "18", cy: "6", r: "3"}], ["circle", {cx: "6", cy: "18", r: "3"}], ["path", {d: "M18 9a9 9 0 0 1-9 9"}]],
  "git-compare": [["circle", {cx: "18", cy: "18", r: "3"}], ["circle", {cx: "6", cy: "6", r: "3"}], ["path", {d: "M13 6h3a2 2 0 0 1 2 2v7"}], ["path", {d: "M11 18H8a2 2 0 0 1-2-2V9"}]],
  "git-pull-request": [["circle", {cx: "18", cy: "18", r: "3"}], ["circle", {cx: "6", cy: "6", r: "3"}], ["path", {d: "M13 6h3a2 2 0 0 1 2 2v7"}], ["path", {d: "M6 9v12"}]],
  "history": [["path", {d: "M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"}], ["path", {d: "M3 3v5h5"}], ["path", {d: "M12 7v5l4 2"}]],
  "library": [["path", {d: "m16 6 4 14"}], ["path", {d: "M12 6v14"}], ["path", {d: "M8 8v12"}], ["path", {d: "M4 4v16"}]],
  "menu": [["path", {d: "M4 5h16M4 12h16M4 19h16"}]],
  "minus": [["path", {d: "M5 12h14"}]],
  "monitor": [["rect", {width: "20", height: "14", x: "2", y: "3", rx: "2"}], ["path", {d: "M8 21h8M12 17v4"}]],
  "moon": [["path", {d: "M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6 0 0 0 8.268 8.268c.344-.215.825-.004.803.401"}]],
  "package": [["path", {d: "M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z"}], ["path", {d: "M12 22V12"}], ["polyline", {points: "3.29 7 12 12 20.71 7"}], ["path", {d: "m7.5 4.27 9 5.15"}]],
  "panel-left": [["rect", {width: "18", height: "18", x: "3", y: "3", rx: "2"}], ["path", {d: "M9 3v18"}]],
  "panel-right": [["rect", {width: "18", height: "18", x: "3", y: "3", rx: "2"}], ["path", {d: "M15 3v18"}]],
  "play": [["path", {d: "M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z"}]],
  "plus": [["path", {d: "M5 12h14"}], ["path", {d: "M12 5v14"}]],
  "search": [["circle", {cx: "11", cy: "11", r: "8"}], ["path", {d: "m21 21-4.34-4.34"}]],
  "shield-alert": [["path", {d: "M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"}], ["path", {d: "M12 8v4M12 16h.01"}]],
  "sun": [["circle", {cx: "12", cy: "12", r: "4"}], ["path", {d: "M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"}]],
  "terminal": [["path", {d: "M12 19h8"}], ["path", {d: "m4 17 6-6-6-6"}]],
  "x": [["path", {d: "M18 6 6 18M6 6l12 12"}]],
};

export const ICONS = Object.keys(SHAPES);

// The stroke is in viewBox units: it thins as the icon shrinks, so below 18 px it grows and never draws under 1.5 px
// (2 at 18 px and above, 2.25 at 16, 3 at 12).
const strokeFor = (size) => Math.max(2, (1.5 * 24) / size);

// icon("search", 16) → an <svg> for a button or a label to hold; hidden from assistive technology, so what holds it
// carries the name.
export function icon(name, size = 16) {
  const shapes = SHAPES[name];
  if (!shapes) throw new Error(`no icon named ${name}`);
  return svg("svg", {
    class: "icon", width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor",
    "stroke-width": strokeFor(size), "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true",
    focusable: "false",
  }, ...shapes.map(([tag, attributes]) => svg(tag, attributes)));
}
