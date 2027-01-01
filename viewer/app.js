// The page: which runs are open, where the playhead is, what the keyboard does. One state, the progress `p` in
// [0, 1] of the replay; everything shown (marks drawn, elapsed time, tokens, current event) is derived from it.

import { el } from "./dom.js";
import { Diagram } from "./diagram.js";
import { FULL_RUN_MS, SPEEDS, cursorAt, formatClock, formatTokens, formatUsd, liveness, needsYou, runTitle, splitRecent, tOf, tokenPrefix, uOf, visible } from "./model.js";
import { renderHome, todayUsage } from "./home.js";
import { renderMemory } from "./memory.js";
import { railCompare, railCurrent, railNeeds, renderRuns, renderUsage, setDrawer, setSidebar, sidebarFor, startShell, statusBar, titleBar } from "./shell.js";
import { renderSkills, skillsBar } from "./skills.js";
import { renderStory } from "./story.js";
import { KEYS, renderDelta, renderLog, renderPanel, renderPicker, renderSummary, showFile, tooltips } from "./ui.js";

const $ = (id) => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const wide = matchMedia("(min-width: 1100px)");   // room for the inspector as a card beside Story and the lanes
const LOG_SCROLL_MS = 200; // while playing, the text log follows the playhead at most this often
const MODES = ["story", "lanes", "log"]; // the switch's tabs, in their order; the hash's `view`
const MEMORY_TABS = { inbox: "Inbox", rules: "Rules" }; // the memory's tabs, in their order, and their name in the title bar

const state = {
  runs: [],        // the list (GET /api/runs)
  now: 0,          // its `now`, in ms: what live, silent and today are told against
  home: { workflow: "", query: "", days: {} }, // the home's chip, its search and the days the reader opened or closed
  side: { needs: false, folded: {}, older: false, // the sidebar: Needs you pressed, the groups folded, the older runs open,
          shown: true, lanes: false },               // and shown or not, on Lanes and on the other views (spec criterion 19)
  find: false,     // ⌘K away from the home: focus the search once the home is drawn
  needs: false,    // the bottom tab "Needs you": bring the home's cards into view once it is drawn
  screen: "",      // what the window shows: "home", "memory", "skills" or the open runs' ids; another one opens at the top
  open: [],        // one run, or two when comparing (GET /api/runs/<id>)
  diagrams: [],
  prefix: null,    // token prefix sums of the first run
  view: "everything",
  speed: 1,
  playing: false,
  p: 1,            // progress of the replay
  index: -1,       // the event of the first run the reader is on
  tab: "story",    // the mode shown: one of MODES
  logRows: [],     // the text log's rows by event index
  logMarked: null, // the row marked current
  logScrolledAt: 0,
  frame: 0,
  before: 0,
  detail: false,   // the inspector shows a selection, not the run
  focusBack: null,
  memoryTab: "inbox", // the memory's tab, kept while the page is open
  memory: null,    // the memory view's { close, show } (renderMemory gives it): Escape closes its rule panel
  draft: null,     // the memory's draft shown in the right panel or not, as the reader left it (null: shown from 1100 px)
};

async function api(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${response.status} on ${path.split("?")[0]}`);
  return response;
}

function say(text) {
  $("status").textContent = text;
}

// ── which runs ──────────────────────────────────────────────────────────────────────────────────────────────────

function hashRuns() {
  const params = new URLSearchParams(location.hash.slice(1));
  return [params.get("run"), params.get("b")].filter(Boolean);
}

// The mode the hash asks for, else Story (on a narrow window too); Lanes when comparing, which only Lanes draws.
function hashMode() {
  const params = new URLSearchParams(location.hash.slice(1));
  const view = params.get("view");
  return MODES.includes(view) ? view : params.get("b") ? "lanes" : "story";
}

// To the home (no id), one run or two; from a run, in the mode it is shown in.
function go(ids) {
  const params = new URLSearchParams();
  if (ids[0]) params.set("run", ids[0]);
  if (ids[1]) params.set("b", ids[1]);
  if (ids[0] && state.open.length) params.set("view", ids[1] ? "lanes" : state.tab);   // comparing: Lanes, which draws both
  const hash = params.toString();
  if (hash === location.hash.slice(1)) route();
  else location.hash = hash;
}

// Lanes is open: the run's lanes, which take the main's whole width.
const onLanes = () => Boolean(state.open.length) && !$("stage").hidden && state.tab === "lanes";

// The sidebar as the reader left it for what the window shows: Lanes keeps its own choice (folded until shown there),
// the other views theirs (shown until hidden).
function sidebar() {
  setSidebar(onLanes() ? state.side.lanes : state.side.shown);
}

// The window bar's toggle: the choice is kept for Lanes, or for the other views, never both; the lanes take the room.
function chooseSidebar(open) {
  if (onLanes()) state.side.lanes = open;
  else state.side.shown = open;
  sidebar();
  for (const d of state.diagrams) d.schedule();
}

// The title bar and the status bar of what the window shows: "home", "memory" or "skills" (with its data, once read)
// or a run.
function bars(screen, run = null, data = null) {
  sidebar();
  sidebarFor(screen === "memory" ? "memory" : "runs");
  // the title bar's tools: a run's (Compare…, the keys, the inspector's toggle), or on the memory the draft's toggle
  $("run-tools").hidden = !run && screen !== "memory";
  $("run-tools").setAttribute("aria-label", screen === "memory" ? "Memory" : "Run");
  for (const id of ["choose", "help-open"]) $(id).hidden = screen === "memory";
  $("panel-toggle").setAttribute("aria-label", screen === "memory" ? "Draft" : "Inspector");
  $("panel-toggle").dataset.tip = screen === "memory" ? "Show or hide the draft" : "Show or hide the inspector";
  $("tab-strip").hidden = !run;   // a run's tabs: Story, Lanes, Raw log
  $("memory-tabs").hidden = screen !== "memory";   // the memory's: Inbox, Rule health
  if (screen === "home") {
    titleBar(["Runs"], "Today");
    statusBar([`${splitRecent(state.runs, state.now).recent.length} runs · 7 days`], [location.host]);
  } else if (screen === "memory") {
    $("uncompare").hidden = true;
    titleBar(["Memory"], MEMORY_TABS[state.memoryTab]);
    statusBar(data ? [`${data.rules.length} rules · ${data.candidates?.items?.length ?? 0} points`] : [], ["Draft kept in this browser"]);
  } else if (screen === "skills") {
    titleBar(["Skills"], "Imported");
    statusBar(...(data ? skillsBar(data) : [[], []]));
  } else {
    const delegations = run.events.filter((e) => e.type === "agent.spawn").length;
    titleBar([run.repos.join(", ")], runTitle(run), run.branch, run.pr);
    statusBar([run.repos.join(", "), run.branch],
      [`${delegations} delegation${delegations === 1 ? "" : "s"} · ${run.rounds.length} round${run.rounds.length === 1 ? "" : "s"}`,
        run.usd === null || run.usd === undefined ? null : formatUsd(run.usd)]);
    $("uncompare").hidden = state.open.length < 2;
  }
}

// The memory's tab, chosen by its tab strip or the sidebar's pair: the tab selected, the title bar naming it, its panel shown.
function memoryTab(name) {
  state.memoryTab = name;
  for (const tab of Object.keys(MEMORY_TABS)) {
    $(`tab-${tab}`).setAttribute("aria-selected", String(tab === name));
    $(`tab-${tab}`).tabIndex = tab === name ? 0 : -1;
  }
  titleBar(["Memory"], MEMORY_TABS[name]);
  state.memory?.show(name);
}

// The memory's tabs name their panels only while the memory drew them: a failed read draws none.
function memoryPanels(drawn) {
  for (const tab of Object.keys(MEMORY_TABS)) {
    if (drawn) $(`tab-${tab}`).setAttribute("aria-controls", `memory-${tab}-panel`);
    else $(`tab-${tab}`).removeAttribute("aria-controls");
  }
}

// The list a run is compared with, shown or hidden: the title bar's Compare… and the rail's Compare both say which.
function showPicker(open) {
  $("picker").hidden = !open;
  for (const id of ["choose", "rail-compare"]) $(id).setAttribute("aria-expanded", String(open));
}

const togglePicker = () => showPicker($("picker").hidden);

// The list a run is compared with.
function picker() {
  renderPicker($("picker"), state.runs, state.open[0]?.id, {
    onOpen: (id) => go([id]),
    onCompare: (id) => go([state.open[0].id, id]),
  });
}

async function loadRuns() {
  try {
    const list = await (await api("/api/runs")).json();
    state.runs = list.runs;
    state.now = Date.parse(list.now);
    railNeeds(needsYou(state.runs, state.now).length);
    state.home.failed = false;
    side();
    const usage = todayUsage(state.now, state.home);   // the home's cost card reads the same request
    usage.ready.then((report) => {
      if (state.home.cost !== usage) return;
      renderUsage(state.runs, state.now, report);
      if (usage.error) say(`The usage could not be read (${usage.error}).`);
    });
    const live = state.runs.filter((run) => liveness(run, state.now) === "live").length;
    $("running").hidden = !live;   // none live: left out, never "0 runs live"
    $("running").replaceChildren(el("span", { class: "status-dot dot-good pulse", "aria-hidden": "true" }), `${live} run${live === 1 ? "" : "s"} live`);
    say("");
  } catch (error) {
    state.home.failed = true;
    say(`The runs could not be read (${error.message}).`);
  }
}

// The sidebar's runs, the open one marked.
function side() {
  renderRuns(state.runs, state.now, state.side, state.home.query, hashRuns()[0], state.home.failed);
}

async function route() {
  pause();
  side();
  state.detail = false;
  $("run-tools").hidden = true;
  $("tab-strip").hidden = true;
  railCompare(false);
  const params = new URLSearchParams(location.hash.slice(1));
  const onMemory = params.has("memory");   // #memory, or #memory&rule=<id> with that rule's panel open
  // a hash change keeps the window's scroll: the scroll a run left would open the memory or the home part way down
  const ids = hashRuns();
  const onSkills = !onMemory && params.has("skills");
  const screen = onMemory ? "memory" : onSkills ? "skills" : ids.join("&") || "home";
  if (screen !== state.screen) window.scrollTo(0, 0);
  state.screen = screen;
  $("memory").hidden = !onMemory;
  $("skills").hidden = !onSkills;
  $("runs").hidden = true;
  if (onMemory) {
    // the owner's memory, read only (validated in /adorno-profile-learn); no run is open there
    railCurrent("to-memory");
    state.open = [];
    $("stage").hidden = true;
    showPicker(false);
    inspect();
    bars("memory");
    if (params.has("rule")) state.memoryTab = "rules";   // the rule's row is there, to give the focus back to
    memoryTab(state.memoryTab);
    try {
      const memory = await (await api("/api/memory")).json();
      state.memory = renderMemory($("memory"), memory, params.get("rule"),
        { side: $("side-for-memory"), aside: $("panel-in"), onClose: hideDraft, tab: state.memoryTab, onTab: memoryTab });
      memoryPanels(true);
      $("panel").dataset.shows = "draft";
      inspect();
      bars("memory", null, memory);
      say("");
    } catch (error) {
      $("memory").replaceChildren();
      memoryPanels(false);
      delete $("panel").dataset.shows;   // no draft to show either
      inspect();
      say(`The memory could not be read (${error.message}).`);
      return;
    }
    if ($("rule-panel").hidden) $("memory").querySelector("h2").focus();   // else the rule's panel holds the focus
    return;
  }
  if (onSkills) {
    railCurrent("to-skills");
    state.open = [];
    $("stage").hidden = true;
    showPicker(false);
    inspect();
    bars("skills");
    try {
      const skills = await (await api("/api/skills")).json();
      renderSkills($("skills"), skills);
      bars("skills", null, skills);
      say("");
    } catch (error) {
      $("skills").replaceChildren();
      say(`The skills could not be read (${error.message}).`);
      return;
    }
    $("skills").querySelector("h2").focus();
    return;
  }
  railCurrent("to-runs");   // a run is one of the runs: the rail keeps Runs marked
  if (!ids.length) {
    state.open = [];
    $("stage").hidden = true;
    showPicker(false);
    inspect();
    $("runs").hidden = false;
    bars("home");
    renderHome($("runs"), state.runs, state.now, state.home);
    if (state.find) $("search").focus();
    if (state.needs) {   // the bottom tab "Needs you": its cards in view, under the top bar, their heading focused
      const title = $("needs-title");
      title.tabIndex = -1;
      title.scrollIntoView({ block: "start" });
      title.focus({ preventScroll: true });
    }
    state.find = state.needs = false;
    return;
  }
  try {
    state.open = await Promise.all(ids.map(async (id) => (await api(`/api/runs/${encodeURIComponent(id)}`)).json()));
    say("");
  } catch (error) {
    say(`That run could not be read (${error.message}).`);
    return;
  }
  state.p = 1;
  state.index = state.open[0].events.length - 1;
  state.tab = hashMode();
  stage();
}

// ── the stage ───────────────────────────────────────────────────────────────────────────────────────────────────

function stage() {
  const [a, b] = state.open;
  state.prefix = tokenPrefix(a);
  showPicker(false);
  $("stage").hidden = false;
  $("diagrams").replaceChildren();
  $("diagrams").classList.toggle("compare", Boolean(b));
  state.diagrams = state.open.map((run, i) => new Diagram($("diagrams"), run, (indices, lane) => select(indices, i, lane)));
  bars("run", a);
  railCompare(true);
  renderSummary($("summary"), a);
  renderDelta($("delta"), a, b);
  const notes = [];
  if (a.open) notes.push("This run is still open: reload to read what it wrote since.");
  if (a.bad_lines) notes.push(`${a.bad_lines} unreadable line(s) of the journal were skipped.`);
  $("note").textContent = notes.join(" ");
  picker();
  tab(state.tab);
  for (const d of state.diagrams) {
    d.view = state.view;
    d.fit();
  }
  seek(state.p, { index: state.index });
}

// Shows a mode and writes it in the hash, without a hashchange (that would read the run again): a reload reopens it.
function tab(name) {
  state.tab = name;
  $("stage").dataset.tab = name;   // Story in the content column, Lanes and the raw log on the main's width (viewer.css)
  sidebar();
  for (const mode of MODES) {
    $(`tab-${mode}`).setAttribute("aria-selected", String(mode === name));
    $(`tab-${mode}`).tabIndex = mode === name ? 0 : -1;   // one tab in the Tab order; the arrows move along the others
  }
  const params = new URLSearchParams(location.hash.slice(1));
  params.set("view", name);
  history.replaceState(null, "", `#${params}`);
  $("story").hidden = name !== "story";
  $("diagrams").hidden = name !== "lanes";
  $("log").hidden = name !== "log";
  // the replay and the zoom drive the lanes and the raw log: Story has neither
  for (const id of ["playback", "zoom-out", "zoom-fit", "zoom-in"]) $(id).hidden = name === "story";
  inspect();
  if (name === "log") {
    state.logRows = renderLog($("log"), state.open[0], state.view, select);
    state.logMarked = null;
    setTimeout(() => markLog(true), 0);
  } else if (name === "story") {
    renderStory($("story"), state.open[0], (path, line) => openFile(state.open[0], path, line), openMoment, select, openPhase);
  } else {
    for (const d of state.diagrams) d.fit();
    seek(state.p, { index: state.index });
  }
}

function setView(view) {
  state.view = view;
  $("view").value = view;
  for (const d of state.diagrams) d.setView(view);
  if (state.tab === "log") {
    state.logRows = renderLog($("log"), state.open[0], view, select);
    state.logMarked = null;
  }
  seek(state.p, { index: state.index });
}

// ── the playhead ────────────────────────────────────────────────────────────────────────────────────────────────

// p: progress in [0, 1]; index: the event to stand on (default: the last one that happened); follow: scroll to it.
function seek(p, { index, follow = false, announce = false } = {}) {
  const [a] = state.open;
  if (!a) return;
  state.p = Math.min(1, Math.max(0, p));
  const u = state.p * a.time.width;
  state.index = index ?? cursorAt(a, u) - 1;
  state.diagrams.forEach((d, i) => d.setPlayhead(state.p * d.run.time.width, follow, i === 0 ? state.index : undefined));
  $("scrub").value = String(Math.round(state.p * 1000));
  $("clock").textContent = `${formatClock(tOf(a, u))} / ${formatClock(a.duration_ms)}`;
  $("scrub").setAttribute("aria-valuetext", $("clock").textContent);
  $("spent").textContent = formatTokens(state.prefix[Math.max(0, state.index + 1)]);
  $("stage").dataset.state = state.playing ? "playing" : state.p >= 1 ? "ended" : "paused";
  $("stage").dataset.index = String(state.index);
  if (state.tab === "log") markLog(follow);
  if (announce && state.index >= 0) $("live").textContent = a.events[state.index].label;
}

// The current row of the text log: its mark moves only when the event does, and while playing the log scrolls at
// most every LOG_SCROLL_MS (a scroll lays the whole list out).
function markLog(follow) {
  const row = state.logRows[state.index];
  if (row !== state.logMarked) {
    state.logMarked?.removeAttribute("aria-current");
    row?.setAttribute("aria-current", "true");
    state.logMarked = row; // undefined while its chunk is not added: tried again at the next seek
  }
  const now = performance.now();
  if (follow && row && (!state.playing || now - state.logScrolledAt >= LOG_SCROLL_MS)) {
    row.scrollIntoView({ block: "nearest" });
    state.logScrolledAt = now;
  }
}

function tick(now) {
  const [a] = state.open;
  const elapsed = now - state.before;
  state.before = now;
  // at 1×, drawn time passes as real time does, faster for a run longer than FULL_RUN_MS
  const rate = Math.max(1, a.time.width / FULL_RUN_MS) * state.speed;
  const p = state.p + (elapsed * rate) / Math.max(1, a.time.width);
  if (p >= 1) {
    state.playing = false;
    $("play").textContent = "Play";
    seek(1, { follow: true, announce: true });
    return;
  }
  seek(p, { follow: true });
  state.frame = requestAnimationFrame(tick);
}

function play() {
  if (!state.open.length || state.playing) return;
  if (calm.matches) {   // no animation asked for: playing is stepping, from the start once past what the view shows
    if (!state.open[0].events.slice(state.index + 1).some((e) => visible(e, state.view))) seek(0, { index: -1 });
    step(1);
    return;
  }
  if (state.p >= 1) seek(0);
  state.playing = true;
  $("play").textContent = "Pause";
  state.before = performance.now();
  $("stage").dataset.state = "playing";
  state.frame = requestAnimationFrame(tick);
}

function pause() {
  if (!state.playing) return;
  state.playing = false;
  cancelAnimationFrame(state.frame);
  $("play").textContent = "Play";
  seek(state.p, { follow: true, announce: true }); // the log scrolled at most every LOG_SCROLL_MS while playing
}

// To the previous or next event the view shows.
function step(direction) {
  const [a] = state.open;
  if (!a) return;
  pause();
  let i = state.index + direction;
  while (i >= 0 && i < a.events.length && !visible(a.events[i], state.view)) i += direction;
  if (i < 0) seek(0, { index: -1, follow: true });
  else if (i < a.events.length) seek(a.events[i].u / Math.max(1, a.time.width), { index: i, follow: true, announce: true });
}

// To the previous or next start of a step or of a round.
function jump(direction) {
  const [a] = state.open;
  if (!a) return;
  pause();
  const u = state.p * a.time.width;
  const starts = [...new Set([...a.steps, ...a.rounds].map((s) => uOf(a, s.start)))].sort((x, y) => x - y);
  const target = direction > 0 ? starts.find((s) => s > u + 0.5) : starts.reverse().find((s) => s < u - 0.5);
  if (target !== undefined) seek(target / Math.max(1, a.time.width), { follow: true, announce: true });
}

function zoom(factor) {
  for (const d of state.diagrams) {
    if (factor) d.setZoom(d.zoom * factor);
    else d.fit();
  }
  seek(state.p, { index: state.index, follow: true });
}

async function reload() {
  const [a] = state.open;
  await loadRuns();
  if (!a) return;
  const at = tOf(a, state.p * a.time.width);
  pause();
  try {
    state.open = await Promise.all(state.open.map(async (run) => (await api(`/api/runs/${encodeURIComponent(run.id)}`)).json()));
  } catch (error) {
    say(`The run could not be read again (${error.message}).`);
    return;
  }
  const fresh = state.open[0];
  state.p = fresh.time.width ? uOf(fresh, Math.min(at, fresh.duration_ms)) / fresh.time.width : 1;
  state.index = cursorAt(fresh, state.p * fresh.time.width) - 1;
  stage();
  say("Read again.");
}

// ── the detail ──────────────────────────────────────────────────────────────────────────────────────────────────

// The inspector, the right panel (spec criterion 20). From 1100 px it is a column beside the content: beside the lanes
// it shows the run until something is selected, beside Story and the raw log only once something is; on a narrower
// window it opens on a selection over the content, under the title bar (its toggle in reach), and closes with it.
function inspect() {
  if (!$("memory").hidden) {   // the memory's draft, once drawn in the panel
    $("panel").hidden = $("panel").dataset.shows !== "draft" || !(state.draft ?? wide.matches);
    place();
    return;
  }
  if (!state.detail) {
    for (const d of state.diagrams) d.select(null);
    const shown = Boolean(state.open.length) && !$("stage").hidden && state.tab === "lanes" && wide.matches;
    if (shown) fillPanel([], 0);
    $("panel").hidden = !shown;
  }
  place();
}

// Where the inspector sits: docked beside the content, or over it.
function place() {
  const shown = !$("panel").hidden;
  $("panel-toggle").setAttribute("aria-expanded", String(shown));
  const docked = shown && wide.matches;
  $("panel").classList.toggle("docked", docked);
  document.body.classList.toggle("with-panel", shown && !docked);
}

function fillPanel(indices, which, lane = null) {
  const run = state.open[which];
  renderPanel($("panel-in"), run, indices, {
    onClose: indices.length ? closePanel : hidePanel,   // the run's summary has nothing to give back: it hides
    onPick: (picked) => select(picked, which),
    onFile: (path) => openFile(run, path, $("panel-in")),
    onLog: which === 0 ? atThisMoment : null,   // the raw log shows the first run only
  }, lane);
  $("panel").dataset.shows = lane ? "delegation" : indices.length ? "event" : "run";
}

// A file of the run, as text, in `root` (the inspector, or a line of Story, which gets a place for it).
async function openFile(run, path, root) {
  if (!root.querySelector(".file-view")) root.append(el("pre", { class: "file-view", hidden: true }));
  try {
    showFile(root, path, await (await api(`/api/runs/${encodeURIComponent(run.id)}/file?path=${encodeURIComponent(path)}`)).text());
  } catch (error) {
    say(`That file could not be read (${error.message}).`);
  }
}

// indices: events of the run `which` (0, or 1 for the run compared with): one event, or those one mark stands for;
// lane: the agent lane of a delegation's bar, indices then holding its first event.
function select(indices, which = 0, lane = null) {
  const run = state.open[which];
  if (!run || !indices.length) return;
  if (!state.detail) state.focusBack = document.activeElement;
  state.detail = true;
  if (which === 0 && indices.length === 1) seek(run.events[indices[0]].u / Math.max(1, run.time.width), { index: indices[0] });
  fillPanel(indices, which, lane);
  state.diagrams.forEach((d, i) => d.select(i === which ? lane : null));   // a delegation's bar outlined, an event's none
  $("panel").hidden = false;
  place();
  $("panel").querySelector("h2").focus();
}

// The memory's draft hidden, by its close button or Escape: the focus on the title bar's toggle, which shows it again.
function hideDraft() {
  state.draft = false;
  inspect();
  $("panel-toggle").focus();
}

// The title bar's toggle: the inspector shown (the run, or what is selected) or hidden, until the view changes; on the
// memory, its draft, kept so for the page.
function togglePanel() {
  if (!$("memory").hidden) {
    state.draft = $("panel").hidden;
    inspect();
    return;
  }
  if ($("panel").hidden) {
    if (!state.detail) fillPanel([], 0);
    $("panel").hidden = false;
  } else {
    state.detail = false;
    $("panel").hidden = true;
    for (const d of state.diagrams) d.select(null);
  }
  place();
}

// The run's summary closed by its button or Escape: hidden as by the title bar's toggle; a focus that was in it goes to
// that toggle, one elsewhere stays where it is.
function hidePanel() {
  const inside = $("panel").contains(document.activeElement);
  togglePanel();
  if (inside) $("panel-toggle").focus();
}

function closePanel() {
  if (!state.detail) return;
  state.detail = false;
  inspect();
  (state.focusBack?.isConnected ? state.focusBack : state.diagrams[0]?.scroll)?.focus();
}

// "Text log at this moment": the raw log on the row of event i (every event shown if the view hid it), focused once its
// chunk is in; the detail stays open, and closing it comes back to that row.
function atThisMoment(i) {
  const run = state.open[0];
  if (!visible(run.events[i], state.view)) setView("everything");
  tab("log");
  seek(run.events[i].u / Math.max(1, run.time.width), { index: i });
  const rows = state.logRows;
  const land = () => {
    if (state.logRows !== rows || state.tab !== "log") return;   // drawn again or left meanwhile
    if (!rows[i]) {
      setTimeout(land, 0);
      return;
    }
    markLog(true);
    state.focusBack = rows[i].querySelector("button");
    state.focusBack.focus();
  };
  land();
}

// "Open this moment", from a card of Story: Lanes on event i, the playhead on it and the inspector showing it; closing
// the inspector gives the focus to the lanes.
function openMoment(i) {
  const run = state.open[0];
  tab("lanes");
  seek(run.events[i].u / Math.max(1, run.time.width), { index: i, follow: true });
  select([i]);
  state.focusBack = state.diagrams[0].scroll;
}

// "+ N more" in Story: Lanes zoomed on that phase (spec criterion 13), the focus on the lanes.
function openPhase(span) {
  tab("lanes");
  state.diagrams[0].zoomTo(span);
  state.diagrams[0].scroll.focus();
}

// ── controls ────────────────────────────────────────────────────────────────────────────────────────────────────

function setSpeed(speed) {
  state.speed = speed;
  $("speed").value = String(speed);
}

function keyboard(event) {
  // ⌘K / Ctrl+K: the sidebar's search, on the home, from any view
  if ((event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "k") {
    event.preventDefault();
    if ($("runs").hidden) {
      state.find = true;
      go([]);
    } else $("search").focus();
    return;
  }
  const typing = event.target.closest("input, select, textarea, dialog");
  if (event.key === "Escape") {
    // one Escape, one thing: a tooltip it dismisses (ui.js, WCAG 1.4.13), the shortcuts' dialog it closes and the
    // search it clears (a text still in it at keydown) take it alone. Else, from any other field too, on a run: the
    // selection's detail first, then the run's summary; on the memory: the rule's panel first, then the draft
    if (!$("tooltip").hidden || event.target.closest("dialog") || (event.target.type === "search" && event.target.value)) return;
    if ($("memory").hidden) {
      if (state.detail) closePanel();
      else if (!$("panel").hidden) hidePanel();
    } else if (!state.memory?.close() && !$("panel").hidden) hideDraft();
    return;
  }
  if (typing || event.metaKey || event.ctrlKey || event.altKey || !state.open.length) return;
  // on the switch, the arrows, Home and End move between its tabs and show the one they land on
  if (event.target.matches("[role=tab]")) {
    const at = MODES.indexOf(state.tab);
    const to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: MODES.length - 1 }[event.key];
    if (to !== undefined) {
      event.preventDefault();
      const mode = MODES[(to + MODES.length) % MODES.length];
      tab(mode);
      $(`tab-${mode}`).focus();
      return;
    }
  }
  // Story replays nothing: of the run's keys, only L, R and ? act there
  if (state.tab === "story" && !["l", "L", "r", "R", "?"].includes(event.key)) return;
  // what activates itself on Enter or Space (a button, a link, a disclosure) keeps those keys
  const onControl = event.target.closest("button, a[href], summary, [role=tab]");
  const speedAt = SPEEDS.indexOf(state.speed);
  const actions = {
    " ": () => (onControl ? null : state.playing ? pause() : play()),
    ArrowRight: () => step(1),
    ArrowLeft: () => step(-1),
    Home: () => { pause(); seek(0, { index: -1, follow: true }); },
    End: () => { pause(); seek(1, { follow: true, announce: true }); },
    ">": () => setSpeed(SPEEDS[Math.min(SPEEDS.length - 1, speedAt + 1)]),
    "<": () => setSpeed(SPEEDS[Math.max(0, speedAt - 1)]),
    "+": () => zoom(1.5),
    "=": () => zoom(1.5),
    "-": () => zoom(1 / 1.5),
    0: () => zoom(0),
    1: () => setView("everything"),
    2: () => setView("agents"),
    3: () => setView("tokens"),
    4: () => setView("workflow"),
    "[": () => jump(-1),
    "]": () => jump(1),
    Enter: () => (onControl || state.index < 0 ? null : select([state.index])),
    l: () => tab(state.tab === "log" ? "lanes" : "log"),
    r: () => reload(),
    "?": () => $("help").showModal(),
  };
  const action = actions[event.key] || actions[event.key.toLowerCase()];
  if (!action) return;
  if (action() !== null) event.preventDefault();
}

function start() {
  $("speed").replaceChildren(...SPEEDS.map((s) => el("option", { value: String(s), text: `${s}×`, selected: s === 1 || null })));
  $("keys").replaceChildren(...KEYS.flatMap(([key, does]) => [el("dt", { text: key }), el("dd", { text: does })]));
  for (const home of [$("home"), $("to-runs")]) home.addEventListener("click", (event) => { event.preventDefault(); go([]); });
  $("play").addEventListener("click", () => (state.playing ? pause() : play()));
  $("back").addEventListener("click", () => step(-1));
  $("forward").addEventListener("click", () => step(1));
  $("speed").addEventListener("change", (event) => setSpeed(Number(event.target.value)));
  $("scrub").addEventListener("input", (event) => { pause(); seek(Number(event.target.value) / 1000, { follow: true }); });
  $("view").addEventListener("change", (event) => setView(event.target.value));
  $("zoom-in").addEventListener("click", () => zoom(1.5));
  $("zoom-out").addEventListener("click", () => zoom(1 / 1.5));
  $("zoom-fit").addEventListener("click", () => zoom(0));
  for (const mode of MODES) $(`tab-${mode}`).addEventListener("click", () => tab(mode));
  for (const name of Object.keys(MEMORY_TABS)) $(`tab-${name}`).addEventListener("click", () => memoryTab(name));
  // on the memory's tabs, the arrows, Home and End move between them and show the one they land on
  $("memory-tabs").addEventListener("keydown", (event) => {
    const names = Object.keys(MEMORY_TABS);
    const at = names.indexOf(state.memoryTab);
    const to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: names.length - 1 }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    const name = names[(to + names.length) % names.length];
    memoryTab(name);
    $(`tab-${name}`).focus();
  });
  $("reload").addEventListener("click", reload);
  $("choose").addEventListener("click", togglePicker);
  $("uncompare").addEventListener("click", () => go([state.open[0].id]));
  $("help-open").addEventListener("click", () => $("help").showModal());
  $("panel-toggle").addEventListener("click", togglePanel);
  $("mob-needs").addEventListener("click", () => {
    state.needs = true;
    go([]);
  });
  // the top bar's search: the sidebar open on its field, from the home if the view's sidebar has none
  $("search-open").addEventListener("click", () => {
    setDrawer(true);
    if ($("side-for-runs").hidden) {
      state.find = true;
      go([]);
    } else $("search").focus();
  });
  for (const [id, needs] of [["side-all", false], ["side-needs", true]]) {
    $(id).addEventListener("click", () => {
      state.side.needs = needs;
      side();
    });
  }
  // the sidebar's search narrows the home and the sidebar; typed from another view, it shows the home with that query
  $("search").addEventListener("input", (event) => {
    state.home.query = event.target.value.trim();
    side();
    if ($("runs").hidden) go([]);
    else renderHome($("runs"), state.runs, state.now, state.home);   // the field is the sidebar's: it keeps its focus
  });
  $("help-close").addEventListener("click", () => $("help").close());
  document.addEventListener("keydown", keyboard);
  startShell({ onCompare: togglePicker, onSidebar: chooseSidebar });
  tooltips();
  window.addEventListener("hashchange", route);
  window.addEventListener("resize", () => state.diagrams.forEach((d) => d.schedule()));
  wide.addEventListener("change", inspect);
  loadRuns().then(route);
}

start();
