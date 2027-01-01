// The triage draft of the memory view: the owner's choice for each waiting point and each rule, kept in this browser
// only (one localStorage entry, never sent) until it goes into /adorno-profile-learn, which alone decides.
// Pure helpers: a draft is a plain object, { points: { <key>: entry }, rules: { <id>: entry } }, an entry
// { verb, note?, of? }; the page hands the storage in.

export const DRAFT_KEY = "adorno-viewer-triage";

// The verbs of the decisions block (src/workflows/profile/learn.md › Decisions block), and the note each takes.
export const VERBS = { point: ["accept", "reject", "later", "rephrase"], rule: ["duplicate-of", "contradicts", "obsolete"] };
export const NOTE = { accept: "none", reject: "optional", later: "optional", rephrase: "required",
  "duplicate-of": "none", contradicts: "none", obsolete: "optional" };
export const NAMES_A_RULE = new Set(["duplicate-of", "contradicts"]);

const KINDS = { point: "points", rule: "rules" };
// A key (learn-note's slug rule) and a rule id (learn-rules), as the block's grammar takes them.
const ID = { point: /^[a-z0-9][a-z0-9-]{2,60}$/, rule: /^[a-z0-9-]+#[a-z0-9-]+$/ };
export const empty = () => ({ points: {}, rules: {} });

const isEntry = (kind, e) => e && VERBS[kind].includes(e.verb)
  && ["undefined", "string"].includes(typeof e.note) && ["undefined", "string"].includes(typeof e.of);
const isMap = (m) => m && typeof m === "object" && !Array.isArray(m);

// The stored draft, or an empty one and why: never a silent reset.
export function read(storage) {
  let text;
  try {
    text = storage.getItem(DRAFT_KEY);
  } catch (error) {
    return { draft: empty(), error: `This browser keeps no draft here (${error.message}).` };
  }
  if (text === null) return { draft: empty(), error: "" };
  try {
    const d = JSON.parse(text);
    if (isMap(d) && isMap(d.points) && isMap(d.rules)
        && Object.values(d.points).every((e) => isEntry("point", e)) && Object.values(d.rules).every((e) => isEntry("rule", e))) {
      return { draft: { points: d.points, rules: d.rules }, error: "" };
    }
  } catch { /* told below */ }
  return { draft: empty(), error: "The saved draft could not be read: it starts empty, and the next choice replaces it." };
}

// Saves the draft; returns why it could not, or "".
export function write(storage, draft) {
  try {
    storage.setItem(DRAFT_KEY, JSON.stringify(draft));
    return "";
  } catch (error) {
    return `The draft was not saved (${error.message}).`;
  }
}

// A new draft with `id`'s choice set to `entry`, or cleared when `entry` is null.
export function choose(draft, kind, id, entry) {
  const of = { ...draft[KINDS[kind]] };
  if (entry) of[id] = entry;
  else delete of[id];
  return { ...draft, [KINDS[kind]]: of };
}

// What keeps `id`'s entry out of the block, in words, or "" (the grammar of learn.md).
export function problem(entry, id) {
  const note = entry.note || "";
  if (NOTE[entry.verb] === "required" && !note.trim()) return `${entry.verb} needs a note`;
  if (note && NOTE[entry.verb] === "none") return `${entry.verb} takes no note`;
  if (note && !note.trim()) return "a note is not only spaces";
  if (note.startsWith("--")) return "a note does not start with --";
  if (/[\r\n\u0085\u2028\u2029]/.test(note)) return "a note is one line";   // the line breaks a reader splits on, not only CR and LF
  if (NAMES_A_RULE.has(entry.verb) && !entry.of) return "choose the other rule";
  if (!NAMES_A_RULE.has(entry.verb) && entry.of) return `${entry.verb} names no other rule`;
  if (entry.of && entry.of === id) return "choose another rule than itself";
  if (entry.of && !ID.rule.test(entry.of)) return "not a rule id the block can carry";
  const kind = VERBS.point.includes(entry.verb) ? "point" : "rule";
  if (id !== undefined && !ID[kind].test(id)) return `not a ${kind === "point" ? "key" : "rule id"} the block can carry`;
  return "";
}

// The entry as a line of the decisions block.
export function line(kind, id, entry) {
  return `${kind} ${id} ${entry.verb}${entry.of ? ` ${entry.of}` : ""}${entry.note ? `: ${entry.note}` : ""}`;
}

// Every entry of the draft, points then rules, each by key, with why it is stale ("" when it is not): a point no
// longer waiting, a rule no longer in the profile, or a tag naming such a rule (A25).
export function entries(draft, memory) {
  const waiting = new Set(memory.candidates.items.map((c) => c.key));
  const rules = new Set(memory.rules.map((r) => r.id));
  const sorted = (m) => Object.entries(m).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  return [
    ...sorted(draft.points).map(([id, entry]) => ({ kind: "point", id, entry, stale: waiting.has(id) ? "" : "no longer waiting" })),
    ...sorted(draft.rules).map(([id, entry]) => ({ kind: "rule", id, entry,
      stale: !rules.has(id) ? "no longer in the profile" : entry.of && !rules.has(entry.of) ? `${entry.of} is no longer in the profile` : "" })),
  ];
}

// The decisions block "Copy decisions" puts on the clipboard (learn.md › Decisions block): `adorno-decisions v1`, then
// one line per valid choice, LF on each, the last too. Stale entries and entries with a problem are left out (counted);
// only keys, ids, verbs and notes, never a point's observation or proposal. Order: the points in the server's order (the
// inbox draws the ready ones first: display only), then the rules in the profile's order, so the text does not depend on the order the choices were made in.
// `kept`: the entries of its lines, in that order.
export function decisions(draft, memory) {
  const all = entries(draft, memory);
  const live = all.filter((e) => !e.stale);
  const valid = new Map(live.filter((e) => !problem(e.entry, e.id)).map((e) => [`${e.kind} ${e.id}`, e]));
  const order = [...memory.candidates.items.map((c) => `point ${c.key}`), ...memory.rules.map((r) => `rule ${r.id}`)];
  const kept = order.filter((k) => valid.has(k)).map((k) => valid.get(k));
  const lines = kept.map((e) => line(e.kind, e.id, e.entry));
  return { text: lines.length ? `adorno-decisions v1\n${lines.map((l) => `${l}\n`).join("")}` : "", count: lines.length,
    stale: all.length - live.length, problems: live.length - valid.size, kept };
}
