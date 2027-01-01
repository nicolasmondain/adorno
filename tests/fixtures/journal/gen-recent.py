#!/usr/bin/env python3
"""Writes three synthetic runs dated from now into a runs folder, for what the home tells from the clock: one open
and "live" (its last event minutes ago, a guard refusal, a PR opened), one open and "silent" (its last event over an hour ago, no
token), one stopped (a refused push, then run.end). Dates are computed when the test runs, never committed. Standard
library only.

Usage: gen-recent.py RUNS_FOLDER   (prints the three run folders' names: live, silent, stopped)
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone


def write(runs, slug, pid, events):
    run = f"{events[0][0].strftime('%Y%m%dT%H%M%S')}-{pid}-1"
    name = f"{slug}-{run}"
    folder = os.path.join(runs, name)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "events.jsonl"), "w") as out:
        for at, kind, fields in events:
            line = {"v": 1, "t": at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{at.microsecond // 1000:03d}Z", "run": run,
                    "session": f"sess-{pid}", "actor": "session", "parent": None, "type": kind, **fields}
            if kind == "run.begin":
                line["dir"] = folder
            out.write(json.dumps(line, separators=(",", ":")) + "\n")
    print(name)


def main(runs):
    now = datetime.now(timezone.utc)
    ago = lambda minutes: now - timedelta(minutes=minutes)
    begin = {"mode": "draft", "level": "L2", "repos": ["acme/app"], "dry_run": False}
    write(runs, "feature-build", 9100, [
        (ago(20), "run.begin", {"workflow": "workflow:feature:build", **begin}),
        (ago(19), "model.turn", {"model": "claude-sonnet-5-5", "tokens": {"in": 900, "out": 120, "cache_read": 0, "cache_write": 0},
                                 "dur": 3000, "stop": "tool_use"}),
        (ago(10), "guard", {"decision": "deny", "reason": "adorno: a direct write", "command": "git push --force"}),
        (ago(8), "github", {"action": "open_pr", "target": "acme/app@feat/x", "url": "https://github.com/acme/app/pull/12"}),
        (ago(3), "tool.call", {"tool": "Read", "input": "src/app.ts", "dur": 20}),
    ])
    write(runs, "issue-fix", 9101, [
        (ago(110), "run.begin", {"workflow": "workflow:issue:fix", **begin}),
        (ago(100), "tool.call", {"tool": "Read", "input": "src/app.ts", "dur": 20}),
    ])
    write(runs, "issue-fix", 9102, [
        (ago(50), "run.begin", {"workflow": "workflow:issue:fix", **begin}),
        (ago(49), "model.turn", {"model": "claude-sonnet-5-5", "tokens": {"in": 400, "out": 300, "cache_read": 0, "cache_write": 0},
                                 "dur": 2000, "stop": "tool_use"}),
        (ago(46), "script.call", {"script": "git-push", "args": ["acme/app"], "exit": 4}),
        (ago(45), "run.end", {"workflow": "workflow:issue:fix", "outcome": "stopped"}),
    ])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
