#!/usr/bin/env python3
"""flow — the flow of a run, drawn from its journal, for the conversation only (Python 3 standard library).

Usage: flow.py [RUN] [--until TIME] [--format ascii|mermaid] [--width N]
  RUN: a run id, or the name of its folder under ~/.adorno/runs; by default the run open for this session
  (CLAUDE_CODE_SESSION_ID), else the most recent journal. TIME: HH:MM[:SS] (local time, on or after the run's start)
  or an ISO UTC instant: the flow as it stood then. Without it, the flow up to now, even while the run is open.
  ascii (default): who did what, for the terminal — the agents and the tools they used, then a lane per actor.
  mermaid: the same sequence with no free text at all (no prompt, command, path, step name, repo or URL), only the
  actors, the kinds of exchange, models, tool names and counts, for a diagram pasted into Notion or GitHub.

Reads, never writes: it prints and creates no file. Exit 0, 1 (no journal to read), 2 (wrong usage).
"""
import datetime
import json
import os
import re
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.realpath(__file__))
sys.dont_write_bytecode = True  # no __pycache__ left in an installed skill
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "adorno-journal", "scripts"))
import journal  # noqa: E402  the journal's own reader and run lookup

JOURNAL_FILES = ("events.jsonl", "enriched.jsonl")
TIME = "%Y-%m-%dT%H:%M:%S.%fZ"
TOKEN_KEYS = ("in", "out", "cache_read", "cache_write")
SPAWNING = ("Agent", "Task")      # a tool call that started an agent: drawn as the start, not counted as a tool
COL = 13                           # characters per lane in ascii
STAMP = 10                         # "HH:MM:SS  "
SEVERITY = {"blocker": "🔴", "major": "🟠", "minor": "🟡", "question": "❓"}


class Usage(Exception):
    pass


def fail(message, code):
    print(f"adorno flow: {message}", file=sys.stderr)
    sys.exit(code)


# ── reading ───────────────────────────────────────────────────────────────────────────────────────────────────────

def find_run(name):
    """The journal folder to read: the one asked for, the run open for this session, or the newest journal."""
    root = journal.runs_root()
    if name:
        if re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$", name) and os.path.isfile(os.path.join(root, name, JOURNAL_FILES[0])):
            return os.path.join(root, name)
        for _run, folder in journal.open_runs("", name):
            return folder
        matches = [d for d in listed(root) if d.endswith("-" + name)]
        if matches:
            return matches[0]
        raise LookupError(f"no journal for run {name} under {root}")
    for _run, folder in journal.open_runs(os.environ.get("CLAUDE_CODE_SESSION_ID", "")):
        return folder
    found = listed(root)
    if not found:
        raise LookupError(f"no journal under {root}")
    return found[0]


def listed(root):
    """The journal folders of `root`, newest journal first."""
    try:
        names = os.listdir(root)
    except OSError:
        return []
    out = []
    for name in names:
        path = os.path.join(root, name, JOURNAL_FILES[0])
        if name != "active" and os.path.isfile(path) and not os.path.islink(os.path.join(root, name)):
            out.append((os.path.getmtime(path), os.path.join(root, name)))
    return [p for _m, p in sorted(out, reverse=True)]


def granted(run_id):
    """The run still has an unexpired grant (run-begin wrote it, run-end removes it)."""
    try:
        with open(os.path.join(journal.runs_root(), "active", f"{run_id}.json"), encoding="utf-8") as f:
            return json.load(f).get("expires", 0) > time.time()
    except (OSError, ValueError, AttributeError):
        return False


def instant(text):
    try:
        return datetime.datetime.strptime(text, TIME).replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def read(folder):
    """The run's events from both files, sorted on `t` (stable)."""
    events = []
    for name in JOURNAL_FILES:
        for e in journal.read_events(os.path.join(folder, name)):
            at = instant(e.get("t"))
            if at and isinstance(e.get("type"), str):
                e["_at"] = at
                events.append(e)
    events.sort(key=lambda e: e["_at"])
    return events


def until_of(text, events):
    """The instant TIME names: ISO UTC as is; HH:MM[:SS] in local time, on the run's first day or the next one."""
    if not text:
        return None
    if instant(text):
        return instant(text)
    try:
        exact = datetime.datetime.strptime(text.replace("Z", ""), "%Y-%m-%dT%H:%M:%S")
        return exact.replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        pass
    m = re.match(r"^([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$", text)
    if not m:
        raise Usage(f"--until: HH:MM, HH:MM:SS or an ISO UTC instant, not {text}")
    start = events[0]["_at"].astimezone() if events else datetime.datetime.now().astimezone()
    at = start.replace(hour=int(m[1]), minute=int(m[2]), second=int(m[3] or 0), microsecond=0)
    if at < start.replace(microsecond=0):
        at += datetime.timedelta(days=1)
    return at.astimezone(datetime.timezone.utc)


# ── the model of a flow ───────────────────────────────────────────────────────────────────────────────────────────

def pretty(agent_type):
    """adorno-agent-review-code → review:code; any other type as it is."""
    t = agent_type or "agent"
    if t.startswith("adorno-agent-"):
        return t[len("adorno-agent-"):].replace("-", ":", 1)
    return t


def model_short(model):
    return re.sub(r"^claude-", "", model or "") or "?"


def clock(at):
    return at.astimezone().strftime("%H:%M:%S")


def length(ms):
    s = max(0, int(ms // 1000))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m{s % 60:02d}"
    return f"{s // 3600}h{s % 3600 // 60:02d}"


def amount(n):
    if not n:
        return "—"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.0f}k"
    return str(n)


def tools_line(counter, limit=6):
    parts = [f"{tool}×{n}" for tool, n in counter.most_common(limit)]
    rest = sum(counter.values()) - sum(n for _t, n in counter.most_common(limit))
    return " ".join(parts) + (f" +{rest}" if rest else "")


def tool_name(e):
    """A tool's name as it reads: mcp__notion__notion-fetch → notion:notion-fetch."""
    name = str(e.get("tool") or "?")
    m = re.match(r"^mcp__(?:claude_ai_|plugin_[a-z0-9]+_)?([^_]+(?:_[^_]+)*?)__(.+)$", name)
    return f"{m[1]}:{m[2]}" if m else name


def oneline(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def agent_of(e):
    about = e.get("agent")
    return f"agent:{about['id']}" if isinstance(about, dict) and isinstance(about.get("id"), str) else None


def build(events):
    """{head, agents, rows}: the run's header, each agent instance, and what the flow draws, in order. A row is
    {at, kind, src, dst, text, safe}: `text` for the terminal, `safe` with no free text (mermaid); src and dst are
    lanes ("you", "session", "github" or an agent's lane); a mark has no dst, a separator no src."""
    begin = next((e for e in events if e["type"] == "run.begin"), {})
    end = next((e for e in events if e["type"] == "run.end"), None)
    agents, order = {}, []

    def agent(lane, about=None):
        a = agents.get(lane)
        if not a:
            a = agents[lane] = {"lane": lane, "type": None, "model": None, "start": None, "end": None,
                                "tools": Counter(), "tokens": 0, "models": Counter()}
            order.append(lane)
        if about and about.get("type") and not a["type"]:
            a["type"] = about["type"]
        return a

    # first pass: who the agents are, their model, their tools and tokens
    for e in events:
        actor = e.get("actor") if isinstance(e.get("actor"), str) else "session"
        named = agent_of(e)
        if named:
            a = agent(named, e["agent"])
            a["model"] = a["model"] or e.get("model")
            if e["type"] == "agent.spawn":
                a["start"] = e["_at"]
            if e["type"] == "agent.return":
                a["end"] = e["_at"]
        if actor.startswith("agent:"):
            a = agent(actor)
            a["start"] = a["start"] or e["_at"]
            if e["type"] == "tool.call" and e.get("tool") not in SPAWNING:
                a["tools"][tool_name(e)] += 1
            if e["type"] == "model.turn":
                a["models"][str(e.get("model"))] += 1
                a["tokens"] += sum(v for k, v in (e.get("tokens") or {}).items() if k in TOKEN_KEYS and isinstance(v, int))
    for lane_id in list(order):
        a = agents[lane_id]
        if not a["type"] and not any(e["type"] == "agent.spawn" and agent_of(e) == lane_id for e in events):
            # neither started by the session nor typed: Claude Code's own summarizer when a context is compacted
            del agents[lane_id]
            order.remove(lane_id)
            continue
        a["model"] = a["model"] or (a["models"].most_common(1)[0][0] if a["models"] else None)
        a["label"] = pretty(a["type"])

    rows, pending, findings = [], Counter(), Counter()
    session_tools, session_tokens = Counter(), 0
    instance = Counter()

    def row(e, kind, src, dst, text, safe):
        if pending and src == "session":  # what the session did before it acted, on one line
            flush(e["_at"])
        if rows and rows[-1]["kind"] == kind == "mark" and rows[-1]["text"] == text:
            return  # two summarizers of the same compaction
        rows.append({"at": e["_at"], "kind": kind, "src": src, "dst": dst, "text": text, "safe": safe})

    def flush(at):
        rows.append({"at": at, "kind": "tools", "src": "session", "dst": None, "text": tools_line(pending),
                     "safe": tools_line(pending)})
        pending.clear()

    def lane(actor):
        return actor if actor in agents or actor in ("you", "session") else "session"

    for e in events:
        kind = e["type"]
        actor = lane(e.get("actor") if isinstance(e.get("actor"), str) else "session")
        if kind == "agent.return" and agent_of(e) not in agents:
            row(e, "mark", "session", None, "context compacted", "context compacted")
        elif kind == "tool.call" and e.get("tool") not in SPAWNING:
            if actor == "session":
                pending[tool_name(e)] += 1
                session_tools[tool_name(e)] += 1
        elif kind == "model.turn" and actor == "session":
            session_tokens += sum(v for k, v in (e.get("tokens") or {}).items() if k in TOKEN_KEYS and isinstance(v, int))
        elif kind == "message" and e.get("kind") == "prompt" and e.get("from") == "you":
            row(e, "prompt", "you", "session", f"✍ prompt: “{oneline(e.get('excerpt'), 70)}”", "prompt")
        elif kind == "message" and e.get("kind") == "reply" and e.get("to") == "you":
            row(e, "reply", "session", "you", f"reply: {oneline(e.get('excerpt'), 60)}", "reply")
        elif kind == "message" and e.get("kind") == "verdict":
            counts = " ".join(f"{SEVERITY[s]}{n}" for s, n in findings.items() if n) or "clean"
            row(e, "verdict", actor, None, f"⚖ review verdict {counts}: {oneline(e.get('excerpt'), 40)}",
                f"review verdict {counts}")
            findings.clear()
        elif kind == "finding" and e.get("stage") == "merged" and e.get("severity") in SEVERITY:
            findings[e["severity"]] += 1
        elif kind == "checkpoint":
            row(e, "question", actor, "you", f"❓ question: {oneline(e.get('question'), 60)}", "question to you")
            if e.get("answer") is not None:
                done = e["_at"] + datetime.timedelta(milliseconds=e.get("dur") or 0)
                rows.append({"at": done, "kind": "answer", "src": "you", "dst": actor,
                             "text": f"✍ answer: {oneline(e.get('answer'), 60)}", "safe": "answer"})
        elif kind == "permission":
            what = "denied" if e.get("decision") == "deny" else "asked"
            row(e, "permission", actor, None, f"🔐 permission {what}: {tool_name(e)} {oneline(e.get('input'), 50)}",
                f"permission {what}: {tool_name(e)}")
        elif kind == "guard":
            what = "refused" if e.get("decision") == "deny" else "asks you"
            row(e, "guard", actor, None, f"🛡 guard {what}: {oneline(e.get('command'), 50)}", f"guard {what}")
        elif kind == "agent.spawn" and agent_of(e) in agents:
            a = agents[agent_of(e)]
            instance[a["label"]] += 1
            a["n"] = instance[a["label"]]
            row(e, "spawn", actor, a["lane"], f"▶ start {a['label']} #{a['n']} ({model_short(a['model'])})",
                f"start ({model_short(a['model'])})")
        elif kind == "agent.return" and agent_of(e) in agents:
            a = agents[agent_of(e)]
            took = length((a["end"] - a["start"]).total_seconds() * 1000) if a["start"] and a["end"] else "?"
            used = tools_line(a["tools"]) or "no tool"
            row(e, "return", a["lane"], "session", f"◀ {a['label']} #{a.get('n', '?')} returns · {took} · {used}" + (f" · {amount(a['tokens'])} tok" if a["tokens"] else ""),
                f"returns · {took} · {used}")
        elif kind == "step.begin":
            row(e, "step", None, None, f"step {e.get('index')} · {oneline(e.get('name'), 50)}", f"step {e.get('index')}")
        elif kind == "loop":
            row(e, "round", None, None, f"↻ fix round {e.get('round')}/{e.get('cap')} · {oneline(e.get('reason'), 40)}",
                f"fix round {e.get('round')}/{e.get('cap')}")
        elif kind == "self-review":
            name = e.get("name")  # free text from run-mark: mermaid keeps it only when it is an agent id
            known = f" {name}" if isinstance(name, str) and re.fullmatch(r"agent:[a-z]+(:[a-z0-9-]+)?", name) else ""
            row(e, "mark", actor, None, f"✔ self-review {name}: {e.get('fixed')} fixed",
                f"self-review{known}: {e.get('fixed')} fixed")
        elif kind == "github":
            row(e, "github", actor, "github", f"⇪ {e.get('action')} {oneline(e.get('target'), 40)}", str(e.get("action")))
        elif kind == "session" and e.get("kind") == "compact":
            row(e, "mark", "session", None, "context compacted", "context compacted")
        elif kind == "run.end":
            row(e, "end", "session", None, f"■ run ends: {e.get('outcome')}", f"run ends: {e.get('outcome')}")
    if pending:
        flush(events[-1]["_at"])
    for lane_id in order:  # an agent still running, or whose return the hooks missed (the run has ended)
        a = agents[lane_id]
        if a["end"] is None:
            state = "no return recorded" if end else "still running"
            rows.append({"at": events[-1]["_at"], "kind": "running", "src": lane_id, "dst": None,
                         "text": f"… {a['label']} {state} · {tools_line(a['tools']) or 'no tool yet'}",
                         "safe": f"{state} · {tools_line(a['tools']) or 'no tool yet'}"})
    rows.sort(key=lambda r: r["at"])
    head = {"workflow": begin.get("workflow") or "?", "mode": begin.get("mode"), "level": begin.get("level"),
            "repos": begin.get("repos") or [], "start": events[0]["_at"] if events else None,
            "last": events[-1]["_at"] if events else None, "outcome": (end.get("outcome") or "ended") if end else None,
            "session_tools": session_tools, "session_tokens": session_tokens,
            "open": bool(end is None and begin.get("run") and granted(begin["run"]))}
    return {"head": head, "agents": [agents[k] for k in order], "rows": rows}


def lanes_of(flow):
    """The lanes, left to right: you, the session, one per agent type (its instances share it), GitHub."""
    out, seen = ["you", "session"], {}
    for a in flow["agents"]:
        seen.setdefault(a["label"], []).append(a["lane"])
    out += list(seen)
    if any(r["dst"] == "github" for r in flow["rows"]):
        out.append("github")
    where = {lane: lane for lane in out}
    for label, instances in seen.items():
        for lane_id in instances:
            where[lane_id] = label
    return out, where


# ── ascii ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def ascii_out(flow, width, until):
    h, lines = flow["head"], []
    span = length((h["last"] - h["start"]).total_seconds() * 1000) if h["start"] else "0s"
    state = (f"ended: {h['outcome']}" if h["outcome"] else "running then" if until
             else "still open" if h["open"] else "never closed (its grant expired)")
    lines.append(f"{h['workflow']} · {h['mode']} · {h['level']} · {', '.join(h['repos'])} · "
                 f"{clock(h['start']) if h['start'] else '?'} → {clock(h['last']) if h['last'] else '?'} ({span}) · {state}"
                 + (f" · as of {clock(until)}" if until else ""))
    counts = Counter(r["kind"] for r in flow["rows"])
    lines.append(f"you stepped in: {counts['prompt']} prompt(s), {counts['answer']} answer(s) · "
                 f"permissions: {counts['permission']} · guard: {counts['guard']}")
    lines.append("")
    kinds = {}
    for a in flow["agents"]:
        k = kinds.setdefault(a["label"], {"n": 0, "running": 0, "ms": 0, "tokens": 0, "tools": Counter(), "models": Counter()})
        k["n"] += 1
        k["tokens"] += a["tokens"]
        k["tools"].update(a["tools"])
        k["models"][model_short(a["model"])] += 1
        if a["start"] and a["end"]:
            k["ms"] += (a["end"] - a["start"]).total_seconds() * 1000
        else:
            k["running"] += 1
    name_w = max([len(k) for k in kinds] + [len("session")])
    model_w = max([len(m) for k in kinds.values() for m in k["models"]] + [5])
    lines.append(f"Agents: {len(flow['agents'])} started, {len(kinds)} kinds (time is the sum of their instances)")
    lines.append(f"  {'session':<{name_w}}  {'':>4}  {'':<{model_w}}  {'':>7}  {amount(h['session_tokens']):>6} tok  "
                 f"{tools_line(h['session_tools'], 8) or '—'}")
    for label, k in kinds.items():
        took = length(k["ms"]) + ("+" if k["running"] else "")
        lines.append(f"  {label:<{name_w}}  {'×' + str(k['n']):>4}  {', '.join(k['models']):<{model_w}}  {took:>7}  "
                     f"{amount(k['tokens']):>6} tok  {tools_line(k['tools'], 8) or '—'}")
    lines.append("")

    lanes, where = lanes_of(flow)
    col = max(9, min(COL, 3 + max(len(part) for lane in lanes for part in lane.split(":"))))
    if STAMP + col * len(lanes) + 30 > width:
        lines.append("(too many lanes for the width: one line per exchange)")
        for r in flow["rows"]:
            src = where.get(r["src"], r["src"]) if r["src"] else ""
            dst = where.get(r["dst"], r["dst"]) if r["dst"] else ""
            who = f"{src} → {dst}" if src and dst else src or "──"
            lines.append(f"{clock(r['at'])}  {oneline(who, 32):<32}  {r['text']}")
        return "\n".join(lines)

    center = {lane: STAMP + col * i + col // 2 for i, lane in enumerate(lanes)}
    drawing = STAMP + col * len(lanes)
    room = max(20, width - drawing - 2)
    top, bottom = [" "] * drawing, [" "] * drawing
    for lane in lanes:
        fam, _, spec = lane.partition(":") if ":" in lane else ("", "", {"you": "you", "session": "session",
                                                                         "github": "GitHub"}.get(lane, lane))
        for text, line in ((fam, top), (spec, bottom)):
            text = text[:col - 1]
            start = center[lane] - len(text) // 2
            line[start:start + len(text)] = list(text)
    lines += ["".join(top).rstrip(), "".join(bottom).rstrip()]

    alive = Counter()
    first = {a["lane"]: a["start"] for a in flow["agents"]}
    for r in flow["rows"]:
        for a in flow["agents"]:  # an agent's lane is drawn while one of its instances lives
            if first.get(a["lane"]) and first[a["lane"]] <= r["at"] and not a.get("_on") and not a.get("_off"):
                a["_on"] = True
                alive[a["label"]] += 1
        line = [" "] * drawing
        line[:STAMP] = list(f"{clock(r['at']):<{STAMP}}")
        for lane in lanes:
            if lane in ("you", "session", "github") or alive[lane] > 0:
                line[center[lane]] = "│"
        src = where.get(r["src"], r["src"]) if r["src"] else None
        dst = where.get(r["dst"], r["dst"]) if r["dst"] else None
        if r["kind"] in ("step", "round"):
            fill = "═" if r["kind"] == "step" else "┄"
            label = f" {r['text']} "
            for i in range(STAMP, drawing):
                line[i] = fill
            line[STAMP + 1:STAMP + 1 + len(label)] = list(label[:drawing - STAMP - 1])
            lines.append("".join(line).rstrip())
            continue
        if src in center and dst in center and src != dst:
            a, b = center[src], center[dst]
            lo, hi = min(a, b), max(a, b)
            for i in range(lo + 1, hi):
                line[i] = "─"
            line[a] = "├" if b > a else "┤"
            line[b - 1 if b > a else b + 1] = "▶" if b > a else "◀"
        elif src in center:
            line[center[src]] = {"permission": "◆", "guard": "◆", "verdict": "●", "tools": "·", "running": "┆",
                                 "end": "■"}.get(r["kind"], "○")
        text = r["text"] if r["kind"] != "tools" else f"session used {r['text']}"
        lines.append("".join(line).rstrip().ljust(drawing) + "  " + oneline(text, room))
        if r["kind"] == "return":
            for a in flow["agents"]:
                if a["lane"] == r["src"] and a.get("_on") and not a.get("_off"):
                    a["_off"] = True
                    alive[a["label"]] -= 1
    lines.append("")
    lines.append("▶ start / ◀ return · ✍ you stepped in · ❓ question · ◆ 🔐 permission · ◆ 🛡 guard · ● verdict · "
                 "═ step · ┄ fix round")
    return "\n".join(lines)


# ── mermaid ───────────────────────────────────────────────────────────────────────────────────────────────────────

def safe(text):
    """Mermaid's own syntax out of a label: `;` ends a statement, `#` opens an entity."""
    return re.sub(r"[;#<>{}\"`]", "", str(text))


def mermaid_out(flow):
    lanes, where = lanes_of(flow)
    ident = {lane: f"L{i}" for i, lane in enumerate(lanes)}
    out = ["sequenceDiagram", f"    title {safe(flow['head']['workflow'])}"]
    for lane in lanes:
        out.append(f"    participant {ident[lane]} as {safe({'github': 'GitHub'}.get(lane, lane))}")
    for r in flow["rows"]:
        src = ident.get(where.get(r["src"], r["src"])) if r["src"] else None
        dst = ident.get(where.get(r["dst"], r["dst"])) if r["dst"] else None
        label = safe(r["safe"])
        if r["kind"] in ("step", "round"):
            out.append(f"    Note over {ident['you']},{ident[lanes[-1]]}: {label}")
        elif src and dst and src != dst:
            arrow = "-->>" if r["kind"] in ("return", "reply", "answer") else "->>"
            out.append(f"    {src}{arrow}{dst}: {label}")
        elif src:
            if r["kind"] == "tools":
                label = "used " + label
            out.append(f"    Note over {src}: {label}")
    return "\n".join(out)


def main(argv):
    options = {"--until": None, "--format": "ascii", "--width": "160"}
    positional = []
    while argv:
        arg = argv.pop(0)
        if arg in ("-h", "--help"):
            print(__doc__.strip())
            return 0
        if arg in options:
            if not argv:
                raise Usage(f"{arg} takes a value")
            options[arg] = argv.pop(0)
        elif arg.startswith("-"):
            raise Usage(f"unknown option {arg}")
        else:
            positional.append(arg)
    if len(positional) > 1 or options["--format"] not in ("ascii", "mermaid") or not options["--width"].isdigit():
        raise Usage("usage: flow.py [RUN] [--until TIME] [--format ascii|mermaid] [--width N]")
    try:
        folder = find_run(positional[0] if positional else None)
    except LookupError as e:
        fail(str(e), 1)
    events = read(folder)
    until = until_of(options["--until"], events)
    if until:
        events = [e for e in events if e["_at"] <= until]
    if not events:
        fail(f"nothing recorded in {os.path.basename(folder)}" + (" by then" if until else ""), 1)
    flow = build(events)
    print(mermaid_out(flow) if options["--format"] == "mermaid" else ascii_out(flow, int(options["--width"]), until))
    return 0


if __name__ == "__main__":
    import signal
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # `flow | head` ends quietly
    try:
        sys.exit(main(sys.argv[1:]))
    except Usage as e:
        fail(str(e), 2)
