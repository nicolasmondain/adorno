#!/usr/bin/env python3
"""Writes a big synthetic runs folder dated from now, for the viewer's volume checks (spec criteria 24-26): what the
home, a run and the memory look like on an owner's real volumes, never a real journal. Dates are computed when the
test runs, never committed; the shapes come from fixed rules, the same every time. Standard library only.

- 161 runs: 28 ended today (5 guard refusals each, 10 of them with a usage.json), one of 600 events with four
  marked phases and two review rounds (10 refusals, a PR opened), 2 live, 110 silent open runs (80 whose last event
  is at most 7 days old, 30 older), 20 ended on the days before (4 stopped yesterday). 150 guard refusals today.
- 90 learn points waiting (pending or later, some ready) in RUNS_FOLDER/../learn/candidates.json, where kit serve
  reads them; they target the rules of tests/fixtures/memory's synthetic profile.

Today's runs start between 6 hours and 70 minutes ago: today in the zone where it is now about noon, the one the
smoke test reads the clock in.

Usage: gen-volume.py RUNS_FOLDER   (prints one JSON object: the big run's folder name and the counts written)
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

MODEL = "claude-sonnet-5-5"   # a priced model: the usage report sums its usd
REPOS = ["acme/app", "acme/api", "acme/web"]
WORKFLOWS = ["workflow:feature:build", "workflow:issue:fix", "workflow:pr:review", "workflow:review:requested"]
PHASES = ["Frame", "Build", "Review", "Ship"]


def stamp(at):
    return at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{at.microsecond // 1000:03d}Z"


class Runs:
    def __init__(self, folder):
        self.folder, self.pid, self.names = folder, 5000, []

    def write(self, workflow, events, repo=REPOS[0]):
        """events: (at, type, fields), in time order; returns the run's folder."""
        self.pid += 1
        run = f"{events[0][0].strftime('%Y%m%dT%H%M%S')}-{self.pid}-1"
        name = f"{workflow.split(':', 1)[1].replace(':', '-')}-{run}"
        folder = os.path.join(self.folder, name)
        os.makedirs(folder)
        with open(os.path.join(folder, "events.jsonl"), "w") as out:
            for at, kind, fields in events:
                line = {"v": 1, "t": stamp(at), "run": run, "session": f"sess-{self.pid}", "actor": "session", "parent": None,
                        "type": kind, **fields}
                if kind == "run.begin":
                    line.update(workflow=workflow, mode="auto", level="L3", repos=[repo], dir=folder)
                if kind == "run.end":
                    line["workflow"] = workflow
                if line["actor"].startswith("agent:"):
                    line["parent"] = "session"
                out.write(json.dumps(line, separators=(",", ":")) + "\n")
        self.names.append(name)
        return folder


def turn(out):
    return {"model": MODEL, "tokens": {"in": 10 * out, "out": out, "cache_read": 0, "cache_write": 0}, "dur": 1500,
            "stop": "tool_use"}


def refusal(n):
    return {"decision": "deny", "reason": "adorno: a direct write outside the run's level", "command": f"git push --force origin x{n}"}


def usage(path, started, ended, usd, session):
    row = {"source": "claude-code", "session": session, "started": stamp(started), "ended": stamp(ended),
           "duration_s": int((ended - started).total_seconds()),
           "session_usage": {"messages": 12, "models": {MODEL: {"input": 4000, "cache_write": 0, "cache_read": 0,
                                                                "output": 400, "total": 4400, "usd": usd}}},
           "agents": [],
           "totals": {"agents": 0, "messages": 12, "usd": usd, "models": {},
                      "tokens": {"input": 4000, "cache_write": 0, "cache_read": 0, "output": 400, "total": 4400}},
           "unpriced": [], "skipped_lines": 0, "overlap": False}
    with open(os.path.join(path, "usage.json"), "w") as out:
        json.dump(row, out)


def big_run(runs, start):
    """600 events: four marked phases, 12 agents, two reviews (the second after fix round 2), 10 refusals, a PR
    opened, the end."""
    events = [(start, "run.begin", {})]
    at = start
    tick = lambda ms: at + timedelta(milliseconds=ms)
    agent_no = 0
    fill = 600 - 1 - 2 * len(PHASES) - 2 * 12 - 2 * 3 - 10 - 1 - 1   # what the tool calls and model turns make up
    for index, phase in enumerate(PHASES):
        events.append((at, "step.begin", {"index": index, "name": phase}))
        if phase == "Review":
            events.append((tick(100), "loop", {"round": 1, "cap": 2}))
        for a in range(3):
            about = {"id": f"v{agent_no:02d}", "type": "adorno-agent-review-code" if phase == "Review" else "adorno-agent-feat-back"}
            actor = f"agent:v{agent_no:02d}"
            agent_no += 1
            at = tick(1000)
            events.append((at, "agent.spawn", {"agent": about}))
            for k in range(fill // 12 + (1 if agent_no <= fill % 12 else 0)):
                at = tick(2000)
                fields = turn(50 + k) if k % 5 == 0 else {"tool": ["Read", "Edit", "Bash", "Grep"][k % 4], "input": f"src/f{k}.ts", "dur": 40}
                events.append((at, "model.turn" if k % 5 == 0 else "tool.call", {"actor": actor, **fields}))
            if phase == "Build" and a < 2:
                for n in range(5):
                    at = tick(500)
                    events.append((at, "guard", refusal(n)))
            at = tick(1000)
            events.append((at, "agent.return", {"actor": actor, "agent": about}))
            if phase == "Review" and a < 2:   # each round: a merged finding, its verdict; then the fix round
                verdict = ["fix (1 review): 1 major", "pass (1 review): 0 finding"][a]
                events.append((tick(100), "finding", {"severity": "major", "title": f"Synthetic finding {a}", "stage": "merged"}))
                events.append((tick(200), "message", {"from": "scripts", "to": "session", "kind": "verdict", "excerpt": verdict,
                                                      "hash": "0" * 64, "chars": len(verdict)}))
                if a == 0:
                    events.append((tick(300), "loop", {"round": 2, "cap": 2}))
                at = tick(400)
        if phase == "Ship":
            at = tick(1000)
            events.append((at, "github", {"action": "open_pr", "target": "acme/app@feat/volume",
                                           "url": "https://github.com/acme/app/pull/77"}))
        at = tick(500)
        events.append((at, "step.end", {"index": index, "name": phase}))
    events.append((tick(1000), "run.end", {"outcome": "done"}))
    assert len(events) == 600, len(events)
    return os.path.basename(runs.write(WORKFLOWS[0], events))


def candidates(now):
    targets = [("process", "process.md#proof-before-merge"), ("tech", "engineering-scale.md#tenant-key-first"),
               ("code", "engineering-scale.md#batch-never-per-item-i-o"), ("voice", "voice.md"), ("product", "product.md")]
    words = ["batch-reads", "page-size", "cursor-tests", "short-replies", "tenant-filter", "manual-proof"]
    points = {}
    for i in range(90):
        kind, target = targets[i % len(targets)]
        key = f"{words[i % len(words)]}-{i:02d}"
        first, last = now - timedelta(days=30 - i % 30), now - timedelta(days=i % 7)
        points[key] = {"key": key, "kind": kind, "target": target, "observation": f"Synthetic observation {i}.",
                       "proposal": f"Synthetic proposal {i}.", "strength": "explicit" if i % 4 == 0 else "inferred",
                       "evidence": [f"pr/{100 + i}"], "seen": 2 if i % 3 == 0 else 1, "first": stamp(first), "last": stamp(last),
                       "status": "later" if i % 9 == 8 else "pending"}
        if points[key]["status"] == "later":
            points[key]["decided"] = stamp(last)
    ready = sum(p["status"] == "pending" and (p["strength"] == "explicit" or p["seen"] >= 2) for p in points.values())
    return points, ready


def main(folder):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    ago = lambda minutes: now - timedelta(minutes=minutes)
    runs = Runs(folder)
    refused = usd_today = 0
    for n in range(28):   # today, ended: 5 refusals each, the first 10 with a usage.json
        start = ago(360 - 10 * n)
        outcome = ["done", "done", "stopped", "draft", "done", "failed", "done"][n % 7]
        events = [(start, "run.begin", {}), (start + timedelta(minutes=1), "model.turn", turn(200 + n))]
        events += [(start + timedelta(minutes=2, seconds=k), "guard", refusal(k)) for k in range(5)]
        end = start + timedelta(minutes=3 + n % 5)
        events.append((end, "run.end", {"outcome": outcome}))
        path = runs.write(WORKFLOWS[n % len(WORKFLOWS)], events, REPOS[n % len(REPOS)])
        refused += 5
        if n < 10:
            usage(path, start, end, 0.25 * (n + 1), f"sess-{runs.pid}")   # binary fractions: an exact sum
            usd_today += 0.25 * (n + 1)
    big = big_run(runs, ago(300))
    refused += 10
    for n in range(2):   # live: open, its last event minutes ago, tokens spent
        runs.write(WORKFLOWS[1], [(ago(40 + n), "run.begin", {}), (ago(5 + n), "model.turn", turn(90))])
    silent = older = 0
    for n in range(110):   # silent: open, no token; 80 within 7 days, 30 older
        last = ago(120 + 120 * n) if n < 80 else now - timedelta(days=8 + n - 80)
        if last < now - timedelta(days=7):
            older += 1
        silent += 1
        runs.write(WORKFLOWS[n % len(WORKFLOWS)], [(last - timedelta(minutes=1), "run.begin", {}),
                                                    (last, "tool.call", {"tool": "Read", "input": "README.md", "dur": 10})],
                   REPOS[n % len(REPOS)])
    for n in range(20):   # ended on the days before: the first 4 stopped yesterday
        start = now - timedelta(days=1 if n < 4 else 2 + n)
        runs.write(WORKFLOWS[n % len(WORKFLOWS)], [(start, "run.begin", {}), (start + timedelta(minutes=1), "model.turn", turn(300)),
                                                    (start + timedelta(minutes=9), "run.end", {"outcome": "stopped" if n < 4 else "done"})])
    points, ready = candidates(now)
    learn = os.path.join(os.path.dirname(os.path.abspath(folder)), "learn")
    os.makedirs(learn, exist_ok=True)
    with open(os.path.join(learn, "candidates.json"), "w") as out:
        json.dump(points, out, indent=1)
    print(json.dumps({"big": big, "runs": len(runs.names), "silent": silent, "silent_older": older,
                      "refusals_today": refused, "usage_runs": 10, "usd_today": usd_today, "points": len(points), "ready": ready}))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
