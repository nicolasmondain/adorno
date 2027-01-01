"""kit serve — the local, read-only server of the run journals and of their viewer (standard library only, and
`adorno-learn/scripts/memory.py`, the one implementation of the rule ids, the run selection and the memory usage).

Journals are private: the server listens on 127.0.0.1 only, answers GET and HEAD only, checks the Host header (a
page of another site cannot reach it through DNS rebinding), sends no CORS header, never writes anything and never
serves a file outside a run's own folders. It does every computation a reader could get silently wrong (order,
lanes, totals, the compression of idle time); the viewer only draws.

  GET /api/runs                  every journal under the runs folder, newest first (its last event before run.end, guard
                                 refusals, agent names, PR, branch, cost), and the server's `now`
  GET /api/runs/<id>             one run, normalized: lanes with their group and recorded facts, events with from/to
                                 and a label and the step it falls in, rounds, steps (marked, or phases derived from
                                 the agents' families), totals, PR, branch, cost, guard refusals, and its story: reviews (round,
                                 verdict, findings by severity), outcome, time share per agent, rule ids cited
  GET /api/runs/<id>/file?path=  a text file of the run's folder, or of its `dir` when that is an .agent-run folder
  GET /api/memory                the owner's memory: profile and repository rules with their usage, the waiting
                                 points (each ready or not), the memory files, the graph rule ← candidate, run (validated in /adorno-profile-learn)
  GET /api/usage?since=&until=   the same aggregate cost report as run-usage report for this server's runs folder;
                                 since / until (optional, ISO UTC like run-usage's) keep the runs started in between
  GET /api/skills                the imports of kit.lock and their skills, each up to date or not as of the last
                                 `kit import --check` (the server itself never asks upstream)
  GET /…                         the viewer's own files
"""
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

sys.dont_write_bytecode = True   # loading memory.py must leave no __pycache__ in a skill that ships


def skill_script(skill, name):
    spec = importlib.util.spec_from_file_location("adorno_" + name, os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "src", "skills", skill, "scripts", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mem = skill_script("adorno-learn", "memory")
usage = skill_script("adorno-github", "usage_report")

JOURNAL_FILES = mem.JOURNAL_FILES
GAP_MS = 5000          # a silence longer than this is drawn this wide
FILE_TYPES = (".md", ".json", ".jsonl", ".yaml", ".yml", ".txt", ".diff", ".patch", ".log")
FILE_MAX = 2 * 1024 * 1024
FILES_LISTED, FILES_DEPTH = 200, 3
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}
CSP = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
TOKEN_KEYS = ("in", "out", "cache_read", "cache_write")
COMMON = ("v", "t", "run", "session", "actor", "parent", "type", "dur")
TIME = "%Y-%m-%dT%H:%M:%S.%fZ"


# ── reading ───────────────────────────────────────────────────────────────────────────────────────────────────────

def stamp(folder):
    """What changes when a journal does: size and time of its files (append-only, or rewritten whole)."""
    out = []
    for name in JOURNAL_FILES:
        try:
            st = os.stat(os.path.join(folder, name))
            out.append((st.st_size, st.st_mtime_ns))
        except OSError:
            out.append(None)
    return tuple(out)


def read_journal(folder):
    """(events sorted on `t`, number of lines that could not be read) of a run: both files together."""
    events, bad = [], 0
    for name in JOURNAL_FILES:
        path = os.path.join(folder, name)
        if not os.path.isfile(path) or os.path.islink(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    event = json.loads(line)
                    datetime.strptime(event["t"], TIME)
                    if not isinstance(event.get("type"), str):
                        raise ValueError("no type")
                    if not isinstance(event.get("actor"), (str, type(None))):
                        raise ValueError("actor is not a name")
                except (ValueError, KeyError, TypeError):
                    bad += 1
                    continue
                events.append(event)
    events.sort(key=lambda e: e["t"])   # stable: lines of the same instant keep their order
    return events, bad


def ms_between(start, end):
    return (datetime.strptime(end, TIME) - datetime.strptime(start, TIME)) // timedelta(milliseconds=1)


def tokens_of(event):
    got = event.get("tokens") if event.get("type") == "model.turn" else None
    if not isinstance(got, dict):
        return None
    return {k: got[k] if isinstance(got.get(k), int) else 0 for k in TOKEN_KEYS}


def add_tokens(total, more):
    for k in TOKEN_KEYS:
        total[k] = total.get(k, 0) + more[k]
    return total


def duration_of(event):
    return event["dur"] if isinstance(event.get("dur"), int) and event["dur"] > 0 else 0


def agent_id(event):
    """The lane an event's `agent` names (`agent:<id>`), or None."""
    about = event.get("agent")
    return f"agent:{about['id']}" if isinstance(about, dict) and isinstance(about.get("id"), str) else None


def head(events):
    """What the run says about itself: its run.begin and run.end, and its bounds."""
    begin = next((e for e in events if e["type"] == "run.begin"), {})
    end = next((e for e in events if e["type"] == "run.end"), None)
    first = events[0]["t"] if events else None
    last = max((ms_between(first, e["t"]) + duration_of(e) for e in events), default=0)
    return begin, end, first, last


REPO = r"([A-Za-z0-9-]+/[A-Za-z0-9._-]+)"   # owner/repo in the characters GitHub allows
PR_URL = re.compile(rf"^https://github\.com/{REPO}/pull/(\d+)(?!\d)")
PR_TARGET = re.compile(rf"^{REPO}#(\d+)(?!\d)")
BRANCH_TARGET = re.compile(rf"^{REPO}@([A-Za-z0-9._/-]+)$")   # owner/repo@branch, as git-push and pr-push record it


def pr_of(events):
    """The PR a run's `github` events name (`owner/repo#N` as target, or a pull URL), or None: a branch push names none."""
    found = None
    for e in events:
        if e["type"] == "github":
            m = PR_URL.match(str(e.get("url") or "")) or PR_TARGET.match(str(e.get("target") or ""))
            if m:   # shortcut: one PR per run, the last one named; a list when a run handling several (review:requested) needs it
                found = {"repo": m.group(1), "number": int(m.group(2)),
                         "url": f"https://github.com/{m.group(1)}/pull/{m.group(2)}"}
    return found


def branch_of(events):
    """The branch a run's `github` events name last (an `owner/repo@branch` target), or None."""
    found = None
    for e in events:
        m = e["type"] == "github" and BRANCH_TARGET.match(str(e.get("target") or ""))
        if m:
            found = m.group(2)
    return found


def guard_denied(events):
    return sum(1 for e in events if e["type"] == "guard" and e.get("decision") == "deny")


def summarize(name, folder):
    """A run in the list. Nothing in it depends on the time it is read (the cache keeps it while the journal does
    not change): the list's `now` says what live or silent means."""
    events, bad = read_journal(folder)
    begin, end, first, last = head(events)
    tokens = {k: 0 for k in TOKEN_KEYS}
    types = {}
    for e in events:
        got = tokens_of(e)
        if got:
            add_tokens(tokens, got)
        about = e.get("agent")
        if agent_id(e) and isinstance(about.get("type"), str):
            types.setdefault(agent_id(e), about["type"])
    agents = {a for e in events for a in (agent_id(e), e.get("actor")) if isinstance(a, str) and a.startswith("agent:")}
    names = dict({a: short(types.get(a)) for a in agents}, you="You", session="main session")   # as lanes_of names them
    size = sum(s[0] for s in stamp(folder) if s)
    return {"id": name, "run": begin.get("run") or (events[0].get("run") if events else None),
            "workflow": begin.get("workflow"), "mode": begin.get("mode"), "level": begin.get("level"),
            "repos": begin.get("repos") or [], "start": first, "end": end["t"] if end else None, "duration_ms": last,
            "outcome": (end.get("outcome") or "ended") if end else "open", "agents": len(agents), "events": len(events),
            "bad_lines": bad, "tokens": tokens, "size": size,
            # what happened last, run.end aside: what a stopped run was doing when it stopped
            "last": next(({"t": e["t"], "label": label_of(e, names)} for e in reversed(events) if e["type"] != "run.end"), None),
            "guard_denied": guard_denied(events), "agent_names": sorted({short(t) for t in types.values()}), "pr": pr_of(events),
            "branch": branch_of(events)}


# ── one run, normalized ───────────────────────────────────────────────────────────────────────────────────────────

def short(agent_type):
    return re.sub(r"^adorno-agent-", "", agent_type or "") or "agent"


# A13 and A14 of the viewer's design: an agent's phase from its family, and the lane group of each phase
COMMIT_TYPES = ("feat", "fix", "perf", "refactor", "test", "docs", "style", "build", "ci", "chore", "revert")
PHASES = ("Frame", "Build", "Fix", "Review", "Decide", "Ship")
FAMILY_PHASES = {"core": "Frame", "review": "Review", "adorno": "Decide"}   # the committing families: Build or Fix
GROUPS = {"Frame": "framing", "Build": "build", "Fix": "fix-decide", "Review": "review", "Decide": "fix-decide"}


def phases_of(agents):
    """{lane id: phase} of agent lanes, from the family of their recorded type (memory.py's `agent_name`): core →
    Frame, a committing family → Build, or Fix when started after the run's first review agent, review → Review,
    agent:adorno → Decide. A type of no known family has no phase."""
    family = {a["id"]: (re.match(r"^agent:([a-z]+)", mem.agent_name(a["agent"] or "")) or [None, None])[1] for a in agents}
    first_review = min((a["start"] for a in agents if family[a["id"]] == "review"), default=None)
    out = {}
    for a in agents:
        f = family[a["id"]]
        if f in COMMIT_TYPES:
            out[a["id"]] = "Fix" if first_review is not None and a["start"] > first_review else "Build"
        elif f in FAMILY_PHASES:
            out[a["id"]] = FAMILY_PHASES[f]
    return out


WRITING_TOOLS = ("Write", "Edit", "NotebookEdit")   # a tool call whose `input` is the path of a file it wrote


def servable(roots, path):
    """The path the file endpoint takes for a file a tool call wrote (its absolute path, as recorded), or None: a
    relative path says nothing of where it is, and a file outside the run's folders, gone, or of another type is
    never served."""
    if not isinstance(path, str) or not os.path.isabs(path):
        return None
    real = os.path.realpath(path)
    for root in roots:
        if os.path.commonpath([root, real]) == root and real != root:
            rel = os.path.relpath(real, root)
            return rel if resolve_file(roots, rel) == real else None
    return None


def lanes_of(events, t0, last, roots):
    """The lanes, top to bottom: you, the main session, each agent instance in spawn order, scripts, the guard,
    GitHub. An agent seen without its spawn (hooks missed it, the run opened late) still gets a lane, marked orphan;
    one that never returned (still running, or its return missed) lives until the end of what was recorded. An
    agent's `wrote`: the files its own Write, Edit and NotebookEdit calls name (a failed one wrote nothing), once
    each, in order, with the path the file endpoint takes for them (`file`, None when it cannot serve it)."""
    agents, models, written = {}, {}, {}
    for e in events:
        at = ms_between(t0, e["t"])
        actor = e.get("actor")
        if e["type"] == "model.turn" and isinstance(e.get("model"), str):
            models.setdefault(actor, {}).setdefault(e["model"], 0)
            models[actor][e["model"]] += 1
        for lane in {a for a in (agent_id(e), actor) if isinstance(a, str) and a.startswith("agent:")}:
            a = agents.setdefault(lane, {"id": lane, "kind": "agent", "instance": lane[len("agent:"):], "parent": "session",
                                         "agent": None, "model": None, "start": at, "end": None, "orphan": True,
                                         "wrote": []})
            about = e.get("agent") if lane == agent_id(e) else None
            if about and about.get("type") and not a["agent"]:
                a["agent"] = about["type"]
            if e["type"] == "agent.spawn" and about:
                a["orphan"], a["start"] = False, at
            if e["type"] == "agent.return" and about:
                a["end"] = at
            if about:  # the Agent tool call names the model the instance runs on
                a["model"] = a["model"] or e.get("model")
            if (lane == actor and e["type"] == "tool.call" and e.get("tool") in WRITING_TOOLS and not e.get("error")
                    and isinstance(e.get("input"), str) and e["input"] not in written.setdefault(lane, {""})):
                written[lane].add(e["input"])
                a["wrote"].append({"path": e["input"], "file": servable(roots, e["input"])})

    def usual(actor):
        seen = models.get(actor) or {}
        return max(seen, key=seen.get) if seen else None

    out = [{"id": "you", "kind": "you", "label": "You", "group": "session"},
           {"id": "session", "kind": "session", "label": "main session", "model": usual("session"), "group": "session"}]
    spawned = sorted(agents.values(), key=lambda a: (a["start"], a["id"]))
    phases = phases_of(spawned)
    for a in spawned:
        a["end"] = a["end"] if a["end"] is not None else last
        a["model"] = a["model"] or usual(a["id"])
        a["label"] = short(a["agent"])
        a["group"] = GROUPS.get(phases.get(a["id"]), "other")
        out.append(a)
    return out + [{"id": "scripts", "kind": "scripts", "label": "scripts", "group": "system"},
                  {"id": "guard", "kind": "guard", "label": "guard", "group": "system"},
                  {"id": "github", "kind": "github", "label": "GitHub", "group": "system"}]


def label_of(e, names):
    """One sentence a person can read: the text log's line, and what a screen reader says for the mark."""
    kind, who = e["type"], names.get(e.get("actor"), str(e.get("actor")))
    if kind == "run.begin":
        return f"run begins: {e.get('workflow')} ({e.get('mode')}, {e.get('level')})"
    if kind == "run.end":
        return f"run ends: {e.get('outcome')}"
    if kind == "agent.spawn":
        return f"{who} starts {names.get(agent_id(e), 'an agent')}"
    if kind == "agent.return":
        return f"{who} returns"
    if kind == "model.turn":
        got = tokens_of(e) or {}
        return f"{who}: {e.get('model')} responds ({got.get('in', 0)} in, {got.get('out', 0)} out)"
    if kind == "tool.call":
        return f"{who}: {e.get('tool')} {e.get('input') or ''}".rstrip() + (" (failed)" if e.get("error") else "")
    if kind == "script.call":
        return f"{who} runs {e.get('script')} (exit {e.get('exit')})"
    if kind == "guard":
        return f"guard {e.get('decision')}: {e.get('command')}"
    if kind == "permission":
        return f"{who}: permission {'asked' if e.get('decision') == 'ask' else 'denied'} for {e.get('tool')} {e.get('input') or ''}".rstrip()
    if kind == "message":
        return f"{names.get(e.get('from'), e.get('from'))} to {names.get(e.get('to'), e.get('to'))}: {e.get('kind')}"
    if kind == "checkpoint":
        return f"question to you: {e.get('question')}"
    if kind == "finding":
        return f"{e.get('severity')} finding ({e.get('stage')}): {e.get('title')}"
    if kind == "github":
        return f"GitHub {e.get('action')}: {e.get('target')}"
    if kind == "session":
        return f"session {e.get('kind')}"
    if kind == "self-review":
        return f"{e.get('name')} self-review: {e.get('fixed')} fixed"
    return kind


def ends_of(e, lanes):
    """(from, to) of an event: an arrow between two lanes, or a mark on one lane (to: None)."""
    kind, actor = e["type"], e.get("actor") if e.get("actor") in lanes else "session"
    if kind == "agent.spawn" and agent_id(e) in lanes:
        return actor, agent_id(e)
    if kind == "agent.return":
        return actor, "session"
    if kind in ("script.call", "guard", "github"):
        return actor, {"script.call": "scripts"}.get(kind, kind)
    if kind == "checkpoint":
        return actor, "you"
    if kind == "message" and e.get("from") in lanes and e.get("to") in lanes:
        return e["from"], e["to"]
    return actor, None


def time_map(spans, width):
    """The compression of idle time: [{t0, t1, u0, u1, gap}], a piecewise-linear, increasing map from real time to
    drawn time. Activity keeps its length; a silence longer than GAP_MS is drawn GAP_MS wide."""
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    segments, t, u = [], 0, 0
    for start, end in merged + [[width, width]]:
        if start > t:
            drawn = min(start - t, GAP_MS)
            segments.append({"t0": t, "t1": start, "u0": u, "u1": u + drawn, "gap": start - t > GAP_MS})
            u += drawn
        if end > start:
            segments.append({"t0": start, "t1": end, "u0": u, "u1": u + end - start, "gap": False})
            u += end - start
        t = max(t, end)
    return segments or [{"t0": 0, "t1": 0, "u0": 0, "u1": 0, "gap": False}]


def drawn(segments, times):
    """The drawn instant of each of `times`, sorted: one forward walk over the segments (contiguous, in order), never
    a scan per instant (a run with many idle gaps has as many segments as events)."""
    out, k, last = [], 0, len(segments) - 1
    for t in times:
        while k < last and segments[k]["t1"] < t:
            k += 1
        s = segments[k]
        if not s["t0"] <= t <= s["t1"]:
            out.append(segments[-1]["u1"])
        elif s["t1"] == s["t0"]:
            out.append(s["u0"])
        else:
            out.append(s["u0"] + (t - s["t0"]) * (s["u1"] - s["u0"]) // (s["t1"] - s["t0"]))
    return out


def steps_of(events, lanes, t0, last):
    """The steps of the run's plan, when the session marked them (source: journal). Otherwise the phases derived from
    the agents' families (source: derived, `phases_of`), plus Ship for the GitHub writes after the last agent ended;
    each from its first evidence to its last, in order of start, and a phase with no evidence is not one."""
    marked = {}
    for e in events:
        if e["type"] in ("step.begin", "step.end") and isinstance(e.get("index"), int):
            step = marked.setdefault(e["index"], {"index": e["index"], "name": e.get("name"), "start": None, "end": None,
                                                  "source": "journal"})
            step["start" if e["type"] == "step.begin" else "end"] = ms_between(t0, e["t"])
    if marked:
        steps = sorted(marked.values(), key=lambda s: s["index"])
        for s in steps:
            s["start"] = s["start"] if s["start"] is not None else 0
            s["end"] = s["end"] if s["end"] is not None else last
        return steps
    agents = [l for l in lanes if l["kind"] == "agent"]
    spans = {}   # shortcut: one span per phase, from its first evidence to its last (Review spans the fix rounds); split into runs of contiguous evidence when the rail needs it
    phases = phases_of(agents)
    for a in agents:
        if a["id"] in phases:
            spans.setdefault(phases[a["id"]], []).append((a["start"], a["end"]))
    after = max((a["end"] for a in agents), default=0)
    for e in events:
        at = ms_between(t0, e["t"])
        if e["type"] == "github" and at >= after:
            spans.setdefault("Ship", []).append((at, at + duration_of(e)))
    order = sorted(spans, key=lambda p: (min(s for s, _ in spans[p]), PHASES.index(p)))
    return [{"index": i, "name": p, "start": min(s for s, _ in spans[p]), "end": max(e for _, e in spans[p]), "source": "derived"}
            for i, p in enumerate(order, 1)]


def rounds_of(events, lanes, steps, t0, last):
    """A fix and review round: from its mark to the next one, the end of the step it is in, or the end of the run;
    with the agents started inside."""
    marks = [e for e in events if e["type"] == "loop" and isinstance(e.get("round"), int)]
    rounds = []
    for i, e in enumerate(marks):
        start = ms_between(t0, e["t"])
        end = ms_between(t0, marks[i + 1]["t"]) if i + 1 < len(marks) else next(
            (s["end"] for s in steps if s["source"] == "journal" and s["start"] <= start <= s["end"]), last)
        rounds.append({"round": e["round"], "cap": e.get("cap"), "reason": e.get("reason"), "start": start, "end": end,
                       "lanes": [l["id"] for l in lanes if l["kind"] == "agent" and start <= l["start"] < end]})
    return rounds


def facts_of(events, lanes, rounds, t0):
    """Each agent lane's `facts`, only what the journal records (A15: a fact it does not hold is no key, never 0):
    `round`, the fix round it started in (`loop`); `findings`, its findings as produced, by severity;
    `self_review_fixed`, the count of its self-review. A finding or a self-review names a logical agent (a panel run:
    `agent@model`); it goes to the last lane of that agent, on that model when named, started before it."""
    agents = [l for l in lanes if l["kind"] == "agent"]   # in start order
    for a in agents:
        a["facts"] = {}
    by_id = {a["id"]: a for a in agents}
    for r in rounds:
        for lane in r["lanes"]:
            by_id[lane]["facts"]["round"] = r["round"]

    by_name = {}   # {logical agent: its lanes in start order}
    for a in agents:
        if a["agent"]:
            by_name.setdefault(mem.agent_name(a["agent"]), []).append(a)

    def on(lane, model):
        """review-merge tags a panel run with the model as named in the panel: a tier alias (`opus`), a second run's
        file tag (`opus-2`) or a runner (`astra`); a lane holds the resolved id (`claude-opus-5-5`). A runner matches
        no lane: its findings stay unattributed, never guessed."""
        alias = re.sub(r"-\d+$", "", model)
        return isinstance(lane["model"], str) and (lane["model"] == model or lane["model"].startswith(f"claude-{alias}-"))

    def owner(name, at):
        logical, _, model = name.partition("@")
        found = [a for a in by_name.get(logical, []) if a["start"] <= at and (not model or on(a, model))]
        return found[-1] if found else None

    for e in events:
        at = ms_between(t0, e["t"])
        if (e["type"] == "finding" and e.get("stage") == "produced" and isinstance(e.get("reviewer"), str)
                and isinstance(e.get("severity"), str)):
            a = owner(e["reviewer"], at)
            if a:
                found = a["facts"].setdefault("findings", {})
                found[e["severity"]] = found.get(e["severity"], 0) + 1
        elif e["type"] == "self-review" and isinstance(e.get("name"), str) and isinstance(e.get("fixed"), int):
            a = owner(e["name"], at)
            if a:
                a["facts"]["self_review_fixed"] = e["fixed"]


VERDICT = re.compile(r"^(pass|fix|block)\b")   # the head of the merged verdict review-merge records


def story_of(events, lanes, totals, pr, folder):
    """What the Story mode tells beside the events, only from what the journal records (A15: a fact it does not hold
    is no key, never 0). `reviews`: each review-merge, its fix round (`loop`), its verdict (the `message` of kind
    verdict that closes it) and its merged findings by severity; `outcome`: the PR, the findings agent:adorno
    `decided`, those the last review `left` (unknown when a fix round followed it), the tokens; `time_share`: each
    agent's share of the agents' time, the largest first; `rules_cited`: the ids its findings cite, as /api/memory
    counts them (memory.py's scan of the same journal)."""
    reviews, current, round_, fixed_after = [], None, None, False
    decided = {}
    for e in events:
        if e["type"] == "loop" and isinstance(e.get("round"), int):
            current, round_, fixed_after = None, e["round"], True
            continue
        merged = e["type"] == "finding" and e.get("stage") == "merged" and isinstance(e.get("severity"), str)
        verdict = e["type"] == "message" and e.get("kind") == "verdict"
        if e["type"] == "finding" and e.get("stage") == "decided" and isinstance(e.get("severity"), str):
            decided[e["severity"]] = decided.get(e["severity"], 0) + 1
        if (merged or verdict) and current is None:
            current = {"t": ms_between(events[0]["t"], e["t"]), **({"round": round_} if round_ else {}), "findings": {}}
            reviews.append(current)
            round_, fixed_after = None, False   # a fix round is the round of the review that follows it only
        if merged:
            current["findings"][e["severity"]] = current["findings"].get(e["severity"], 0) + 1
        elif verdict:
            m = VERDICT.match(str(e.get("excerpt") or ""))
            if m:
                current["verdict"] = m.group(1)
            current = None
    findings = {**({"decided": decided} if decided else {}),
                **({"left": reviews[-1]["findings"]} if reviews and not fixed_after else {})}
    outcome = {**({"pr": pr} if pr else {}), **({"findings": findings} if findings else {}),
               **({"tokens": totals["tokens"]} if totals["counts"].get("model.turn") else {})}
    spent = {}
    for l in lanes:
        if l["kind"] == "agent":
            spent[l["label"]] = spent.get(l["label"], 0) + l["end"] - l["start"]
    total = sum(spent.values())
    cited = sorted(mem.scan_run(folder)["cited"])
    return {**({"reviews": reviews} if reviews else {}), **({"outcome": outcome} if outcome else {}),
            **({"time_share": [{"agent": a, "ms": ms, "share": ms / total}
                               for a, ms in sorted(spent.items(), key=lambda kv: (-kv[1], kv[0]))]} if total else {}),
            **({"rules_cited": cited} if cited else {})}


def step_index(steps, times):
    """The index of the step each of `times` (sorted) falls in, the latest started that holds it, or None: one walk
    forward over the steps by start, then back over the few started before (steps may overlap: Fix inside Review)."""
    by_start, out, k = sorted(steps, key=lambda s: (s["start"], s["index"])), [], 0
    for t in times:
        while k < len(by_start) and by_start[k]["start"] <= t:
            k += 1
        out.append(next((s["index"] for s in reversed(by_start[:k]) if t <= s["end"]), None))
    return out


def listed_files(roots):
    """The text files a run's folders hold, as the paths the file endpoint takes (bounded in depth and number)."""
    out = []
    for root in roots:
        base = os.path.realpath(root)
        for folder, dirs, files in os.walk(base):
            depth = os.path.relpath(folder, base).count(os.sep) + (0 if folder == base else 1)
            dirs[:] = sorted(d for d in dirs if not d.startswith(".")) if depth < FILES_DEPTH - 1 else []
            for name in sorted(files):
                path = os.path.join(folder, name)
                rel = os.path.relpath(path, base)
                if (name not in JOURNAL_FILES and name.lower().endswith(FILE_TYPES) and os.path.isfile(path)
                        and os.path.getsize(path) <= FILE_MAX and not any(f["path"] == rel for f in out)
                        and resolve_file(roots, rel)):
                    out.append({"path": rel, "size": os.path.getsize(path)})
                if len(out) >= FILES_LISTED:
                    return out
    return out


def normalize(name, folder):
    events, bad = read_journal(folder)
    begin, end, t0, last = head(events)
    if not events:
        return {"id": name, "run": None, "bad_lines": bad, "open": True, "outcome": "open", "t0": None, "duration_ms": 0,
                "lanes": [], "events": [], "steps": [], "rounds": [], "files": [], "pr": None, "branch": None, "guard_denied": 0, "story": {},
                "time": {"gap_ms": GAP_MS, "width": 0, "segments": time_map([], 0)},
                "totals": {"tokens": {k: 0 for k in TOKEN_KEYS}, "by_lane": {}, "by_model": {}, "counts": {}}}
    roots = file_roots(folder, begin.get("dir"))
    lanes = lanes_of(events, t0, last, roots)
    ids = {l["id"] for l in lanes}
    names = {l["id"]: l["label"] for l in lanes}
    steps = steps_of(events, lanes, t0, last)
    rounds = rounds_of(events, lanes, steps, t0, last)
    facts_of(events, lanes, rounds, t0)
    # what counts as activity: every event while it lasts, an agent while it lives; waiting for the owner does not
    spans = [(ms_between(t0, e["t"]), ms_between(t0, e["t"]) + (0 if e["type"] == "checkpoint" else duration_of(e)))
             for e in events]
    spans += [(l["start"], l["end"]) for l in lanes if l["kind"] == "agent"]
    segments = time_map(spans, last)
    totals = {"tokens": {k: 0 for k in TOKEN_KEYS}, "by_lane": {}, "by_model": {}, "counts": {}}
    out = []
    for e in events:
        totals["counts"][e["type"]] = totals["counts"].get(e["type"], 0) + 1
        if e["type"] in ("step.begin", "step.end", "loop"):
            continue  # not marks of their own: they are the steps and the rounds
        at, dur = ms_between(t0, e["t"]), duration_of(e)
        source, target = ends_of(e, ids)
        got = tokens_of(e)
        if got:
            add_tokens(totals["tokens"], got)
            add_tokens(totals["by_lane"].setdefault(source, {}), got)
            add_tokens(totals["by_model"].setdefault(str(e.get("model")), {}), got)
        detail = {k: v for k, v in e.items() if k not in COMMON}
        out.append({"t": at, "dur": dur, "type": e["type"], "from": source, "to": target, "label": label_of(e, names),
                    "tokens": got, "d": detail})
        if e["type"] == "checkpoint" and e.get("answer") is not None:
            out.append({"t": at + dur, "dur": 0, "type": "answer", "from": "you", "to": source,
                        "label": f"you answer: {e['answer']}", "tokens": None, "d": {"answer": e["answer"], "by": e.get("by")}})
    out.sort(key=lambda e: e["t"])
    times = [e["t"] for e in out]
    for i, (e, u, step) in enumerate(zip(out, drawn(segments, times), step_index(steps, times))):
        e["i"], e["u"] = i, u
        if step is not None:
            e["step"] = step
    pr = pr_of(events)
    return {"id": name, "run": begin.get("run") or events[0].get("run"), "workflow": begin.get("workflow"),
            "mode": begin.get("mode"), "level": begin.get("level"), "repos": begin.get("repos") or [],
            "outcome": (end.get("outcome") or "ended") if end else "open", "open": end is None, "bad_lines": bad,
            "t0": t0, "duration_ms": last, "lanes": lanes, "events": out, "steps": steps, "rounds": rounds,
            "time": {"gap_ms": GAP_MS, "width": segments[-1]["u1"], "segments": segments}, "totals": totals,
            "files": listed_files(roots), "pr": pr, "branch": branch_of(events), "guard_denied": guard_denied(events),
            "story": story_of(events, lanes, totals, pr, folder)}


# ── the owner's memory ────────────────────────────────────────────────────────────────────────────────────────────

def memory_of(runs, profile, memory, scans):
    """What `learn-rules`, `learn-usage` and `learn-list` print, computed by the same code (memory.py), plus what they
    do not: each waiting point's `ready` (true for the ones `learn-list --ready` lists), the files' size and date, and
    the graph rule ← candidate, run. The candidates are the ones next to the runs folder; `profile` or `memory` None:
    that part is empty. `scans`: {folder: (stamp, scan)}, a journal is read again only when it changed."""
    current = []
    for folder in mem.run_folders(runs).values():
        now = stamp(folder)
        if scans.get(folder, (None,))[0] != now:
            scans[folder] = (now, mem.scan_run(folder))
        current.append(scans[folder][1])
    found, files = mem.rules(profile), mem.memory_files(profile, memory)
    out = mem.usage(current, found, files)
    path = os.path.join(os.path.dirname(runs), "learn", "candidates.json")
    candidates = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            candidates = json.load(f)
        # shortcut: the shape and the `seen` the sort reads, not each entry's other fields (the learn-* scripts write them); check them if a hand edit ever breaks one
        if not isinstance(candidates, dict) or not all(isinstance(c, dict) for c in candidates.values()):
            raise ValueError("candidates.json: not an object of objects")
        if any("seen" in c and type(c["seen"]) is not int for c in candidates.values()):  # bool is not a count
            raise ValueError("candidates.json: a seen that is not a count")
    candidates = {key: value for key, value in candidates.items() if value.get("kind") != "repo"}
    landed = {}
    for c in sorted(candidates.values(), key=lambda c: c.get("decided") or ""):
        if c.get("status") == "accepted" and isinstance(c.get("landed"), str):
            landed.setdefault(c["landed"], []).append(c)
    dates = mem.accepted_dates(candidates)
    for i, rule in enumerate(out["rules"]):
        if found and i < len(found):
            rule.update(found[i], accepted=dates.get(rule["id"]))
        else:
            rule.update(kind="repository", lead=rule["id"])
    on_disk = {(f["kind"], f["name"]): os.stat(f["path"]) for f in files}
    for f in out["files"]:
        st = on_disk[(f["kind"], f["name"])]
        f["size"] = st.st_size
        f["modified"] = datetime.fromtimestamp(st.st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # the points are decided there, never here: the server and the viewer only read
    out["candidates"] = {"command": "/adorno-profile-learn", "items": mem.waiting(candidates)}
    nodes, edges = {}, []
    for r in out["rules"]:
        rule = "rule:" + r["id"]
        nodes[rule] = {"id": rule, "kind": "rule", "label": r["lead"]}
        for c in landed.get(r["id"], []):
            nodes["candidate:" + c["key"]] = {"id": "candidate:" + c["key"], "kind": "candidate", "label": c["key"]}
            edges.append({"from": "candidate:" + c["key"], "to": rule})
        for run in sorted({b["run"] for b in r["cited"]["by"]}):
            nodes["run:" + run] = {"id": "run:" + run, "kind": "run", "label": run}
            edges.append({"from": "run:" + run, "to": rule})
    out["graph"] = {"nodes": list(nodes.values()), "edges": edges}
    return out


# ── files ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def file_roots(folder, run_dir):
    """Where a run's files may be read: its journal folder, and the folder run.begin recorded as `dir` only when that
    is an `.agent-run/<x>` folder (agents' deliverables by convention, never a checkout nor a home)."""
    roots = [os.path.realpath(folder)]
    if isinstance(run_dir, str) and os.path.isabs(run_dir):
        real = os.path.realpath(run_dir)
        if os.path.isdir(real) and os.path.basename(os.path.dirname(real)) == ".agent-run" and real not in roots:
            roots.append(real)
    return roots


def resolve_file(roots, rel):
    """The real path of a file a request may read, or None: relative, without `..`, of a text type, and still inside
    one of the roots once every link is resolved."""
    if not rel or "\0" in rel or os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
        return None
    if not rel.lower().endswith(FILE_TYPES):
        return None
    for root in roots:
        real = os.path.realpath(os.path.join(root, rel))
        if os.path.commonpath([root, real]) == root and real != root and os.path.isfile(real):
            return real
    return None


def usage_window(query):
    """{since, until} of /api/usage's query, as run-usage report takes them, or the reason it is refused."""
    asked = parse_qs(query, keep_blank_values=True)
    window = {}
    for key in ("since", "until"):
        values = asked.get(key, [])
        if len(values) > 1:
            return f"{key}: given more than once"
        if values:
            try:
                usage.instant(values[0])
            except ValueError:
                return f"{key}: expected an ISO UTC timestamp like 2026-11-10T17:00:00Z"
            window[key] = values[0]
    if len(window) == 2 and usage.instant(window["since"]) > usage.instant(window["until"]):
        return "since is after until"
    return window


# ── http ──────────────────────────────────────────────────────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    server_version = "adorno-journal"
    runs = ""       # set by serve()
    profile = memory = None
    skills = None   # a function returning /api/skills (kitlib.imports.skills_status)
    static = {}     # {"/path": file}
    hosts = ()
    cache = {}      # {folder: (stamp, summary)}: a journal is read again only when it changed
    scans = {}      # {folder: (stamp, memory.py's scan)}: the same, for /api/memory

    def log_message(self, *_args):
        pass

    def reply(self, status, body, content_type="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def refuse(self, status, why):
        self.reply(status, {"error": why})   # never echoes what was asked

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self.headers.get("Host") not in self.hosts:
            return self.refuse(403, "this server only answers on its own address")
        url = urlsplit(self.path)
        path = unquote(url.path)
        try:
            if path == "/api/runs":
                return self.reply(200, {"runs": self.summaries(), "now": datetime.now(timezone.utc).isoformat(
                    timespec="milliseconds").replace("+00:00", "Z")})
            if path == "/api/memory":
                return self.reply(200, memory_of(self.runs, self.profile, self.memory, self.scans))
            if path == "/api/skills" and self.skills:
                return self.reply(200, self.skills())
            if path == "/api/usage":
                window = usage_window(url.query)
                if isinstance(window, str):
                    return self.refuse(400, window)
                return self.reply(200, usage.report(self.runs, mem.agent_name, **window))
            if path.startswith("/api/runs/"):
                name, _, rest = path[len("/api/runs/"):].partition("/")
                folder = mem.run_folders(self.runs).get(name)
                if not folder:
                    return self.refuse(404, "no such run")
                if rest == "":
                    return self.reply(200, dict(normalize(name, folder), usd=self.costs().get(name)))
                if rest == "file":
                    return self.file(folder, (parse_qs(url.query).get("path") or [""])[0])
                return self.refuse(404, "not found")
            if path in self.static:
                with open(self.static[path], "rb") as f:
                    kind = CONTENT_TYPES.get(os.path.splitext(self.static[path])[1], "application/octet-stream")
                    return self.reply(200, f.read(), kind)
            return self.refuse(404, "not found")
        except (OSError, ValueError) as e:   # ValueError: a candidates file that does not parse or has the wrong shape
            print(f"kit serve: {path}: {e}", file=sys.stderr)   # the cause, for the owner; the answer never echoes it
            return self.refuse(500, "could not read")

    def summaries(self):
        out, costs = [], self.costs()
        for name, folder in mem.run_folders(self.runs).items():
            now = stamp(folder)
            if self.cache.get(folder, (None,))[0] != now:
                self.cache[folder] = (now, summarize(name, folder))
            out.append(dict(self.cache[folder][1], usd=costs.get(name)))   # outside the cache: usage.json lands after the journal
        return sorted(out, key=lambda r: r["start"] or "", reverse=True)

    def costs(self):
        """{run: usd} as run-usage report prices it. A usage.json that does not read leaves every cost unknown, its cause
        in the server's log: the runs are still served, and /api/usage says it failed."""
        try:   # shortcut: every journal and usage.json read again on each request; cache on their stamps when the list gets slow
            return usage.costs(self.runs)
        except (OSError, ValueError) as e:
            print(f"kit serve: usage: {e}", file=sys.stderr)
            return {}

    def file(self, folder, rel):
        events, _bad = read_journal(folder)
        real = resolve_file(file_roots(folder, head(events)[0].get("dir")), rel)
        if not real:
            return self.refuse(404, "no such file")
        if os.path.getsize(real) > FILE_MAX:
            return self.refuse(413, "file too large")
        with open(real, "rb") as f:   # as text, whatever it holds: a file an agent wrote is never a page of this origin
            kind = "application/json; charset=utf-8" if real.lower().endswith(".json") else "text/plain; charset=utf-8"
            return self.reply(200, f.read(), kind)

    def do_POST(self):
        self.refuse(405, "read-only")

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_POST


def static_files(viewer):
    """{"/path": file} of the viewer's files, read once: a request is a lookup in this table, never a path joined to a
    folder."""
    table = {}
    for folder, _dirs, files in os.walk(viewer):
        for name in files:
            path = os.path.join(folder, name)
            if not name.startswith(".") and os.path.isfile(path) and not os.path.islink(path):
                table["/" + os.path.relpath(path, viewer).replace(os.sep, "/")] = path
    if "/index.html" in table:
        table["/"] = table["/index.html"]
    return table


def serve(port, runs, viewer, profile=None, memory=None, skills=None):
    """`profile`: the installed profile's references; `memory`: Claude Code's projects folder (None: none served)."""
    if port == 8000:
        print("kit serve: port 8000 is taken by convention on this machine: pass another --port", file=sys.stderr)
        return 2
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        print(f"kit serve: cannot listen on 127.0.0.1:{port} ({e.strerror}): pass another --port", file=sys.stderr)
        return 1
    bound = server.server_address[1]
    Handler.runs, Handler.static = os.path.realpath(runs), static_files(viewer)
    Handler.profile, Handler.memory = profile, memory
    Handler.skills = staticmethod(skills) if skills else None
    Handler.hosts = (f"127.0.0.1:{bound}", f"localhost:{bound}")
    print(f"http://127.0.0.1:{bound}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
