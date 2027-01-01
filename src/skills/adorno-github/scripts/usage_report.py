"""Read the run summaries once. Shared by run-usage report and kit serve."""
import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).absolute().parent
HOME = Path.home() / ".adorno"
RATES = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")


def registry():
    path = HOME / "registry.json"
    if not path.is_file():
        path = HERE.parent / "repos.json"
        if not path.is_file():  # In the source checkout the fallback is in the built plugin.
            path = HERE.parents[3] / "dist/claude-plugin/skills/adorno-github/repos.json"
    return json.loads(path.read_text(encoding="utf-8"))


def models_for(repo, reg):
    if repo:
        result = subprocess.run(["jq", "--arg", "r", repo, "-f", str(HERE / "resolve.jq")],
                                input=json.dumps(reg), text=True, capture_output=True)
        if result.returncode:
            raise ValueError("could not resolve repository models")
        if result.stdout.strip():
            return json.loads(result.stdout).get("models", {})
    return reg.get("defaults", {}).get("models", {})


def read_usage(path):
    """Validate the fields used for aggregation before returning any costs to either caller."""
    def count(value):
        return type(value) is int and value >= 0

    def priced(detail):
        if not isinstance(detail, dict) or "usd" not in detail:
            return False
        usd = detail["usd"]
        return usd is None or count(usd) or (type(usd) is float and math.isfinite(usd) and usd >= 0)

    def tokens(detail):
        if not isinstance(detail, dict):
            return False
        keys = ("input", "cache_read", "output", "cache_write")
        if "cache_write_5m" in detail or "cache_write_1h" in detail:
            keys += ("cache_write_5m", "cache_write_1h")
        return all(count(detail.get(key)) for key in keys)

    row = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(row, dict):
        raise ValueError("invalid usage.json")
    calls, unpriced = row.get("agents", []), row.get("unpriced", [])
    if (not isinstance(calls, list) or not isinstance(unpriced, list)
            or not all(isinstance(model, str) for model in unpriced)
            or ("started" in row and not isinstance(row["started"], str))
            or ("session" in row and not isinstance(row["session"], str))):
        raise ValueError("invalid usage.json")
    if row.get("source") in ("unavailable", "error"):
        if "totals" in row or "session_usage" in row or calls:
            raise ValueError("invalid usage.json")
        return row
    totals, session = row.get("totals"), row.get("session_usage")
    if (not priced(totals) or not isinstance(session, dict) or not count(session.get("messages"))
            or not isinstance(session.get("models"), dict) or bool(session["messages"]) != bool(session["models"])):
        raise ValueError("invalid usage.json")
    for group in (totals, session):
        models = group.get("models", {})
        if not isinstance(models, dict) or not all(priced(value) for value in models.values()):
            raise ValueError("invalid usage.json")
    if not all(tokens(value) for value in session.get("models", {}).values()):
        raise ValueError("invalid usage.json")
    for call in calls:
        if (not priced(call) or not tokens(call.get("tokens"))
                or not all(isinstance(call.get(key), str) and call[key] for key in ("model", "type"))):
            raise ValueError("invalid usage.json")
    return row


def summaries(root):
    """Only run.begin and run.end provide metadata. The index repeats charges and can outlive the runs."""
    sources = {}
    for folder in sorted(root.iterdir()) if root.is_dir() else ():
        if folder.name == "active" or folder.is_symlink() or not folder.is_dir():
            continue
        begin, end = {}, {}
        journal = folder / "events.jsonl"
        if journal.is_file() and not journal.is_symlink():
            with journal.open(encoding="utf-8", errors="replace") as events:
                for line in events:
                    if '"run.begin"' not in line and '"run.end"' not in line:
                        continue
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    if event.get("type") == "run.begin":
                        begin = event
                    if event.get("type") == "run.end":
                        end = event
        path = folder / "usage.json"
        # run-begin --dir can put deliverables in the worktree. Match kit serve's file_roots boundary.
        if not path.exists() and isinstance(begin.get("dir"), str):
            actual = Path(begin["dir"])
            if actual.is_absolute() and actual.resolve().parent.name == ".agent-run" and not actual.is_symlink():
                path = actual.resolve() / "usage.json"
        if path.is_symlink() or not path.is_file():
            continue
        sources.setdefault(path, []).append((folder, begin, end.get("outcome", "unknown")))

    for path, candidates in sources.items():
        row = read_usage(path)
        matches = [(folder, begin, outcome) for folder, begin, outcome in candidates if folder == path.parent]
        # run-end's collection failure has no session. Its start must identify exactly one attempt.
        no_session = row.get("source") == "error" and "session" not in row
        if not matches and row.get("started") and (no_session or "session" in row):
            # A shared worktree holds only its latest summary. The grant is stamped in seconds and
            # run.begin in milliseconds. The run ID covers a journal write crossing a second boundary.
            start = instant(row["started"]).replace(microsecond=0)
            for folder, begin, outcome in candidates:
                if not isinstance(begin.get("t"), str) or (not no_session and begin.get("session") != row["session"]):
                    continue
                if (instant(begin["t"]).replace(microsecond=0) == start
                        or str(begin.get("run")).startswith(f"{start:%Y%m%dT%H%M%S}-")):
                    matches.append((folder, begin, outcome))
        if len(matches) > 1:
            raise ValueError("ambiguous usage.json")
        for folder, begin, outcome in matches:
            repos = begin.get("repos", [])
            if (not isinstance(repos, list) or not all(isinstance(r, str) for r in repos)
                    or not isinstance(begin.get("workflow", ""), str) or not isinstance(outcome, str)):
                raise ValueError("invalid run metadata")
            yield row, begin, outcome, folder


def instant(text):
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z", text):
        raise ValueError("expected an ISO UTC timestamp")
    return datetime.fromisoformat(text[:-1])


def plus(a, b):
    return None if a is None or b is None else a + b


def share(usd, total):
    return usd / total if total and usd is not None else None


def target_id(alias, prices):
    if alias in prices:
        return alias
    matches = [model for model in prices if model.startswith(f"claude-{alias}-") and "@" not in model]
    return matches[0] if len(matches) == 1 else alias


def estimate(tokens, rates):
    if not rates:
        return None
    cost = sum(tokens[key] * rates[key] for key in ("input", "cache_read", "output"))
    if "cache_write_5m" in tokens and "cache_write_1h" in tokens:
        cost += sum(tokens[key] * rates[key] for key in ("cache_write_5m", "cache_write_1h"))
    else:
        # Legacy summaries combine both durations. The lower rate gives an upper bound on savings.
        cost += tokens["cache_write"] * min(rates["cache_write_5m"], rates["cache_write_1h"])
    return cost / 1_000_000


def price_table(reg):
    """The models of the registry with every rate known: any other is unpriced."""
    return {k: v for k, v in reg.get("prices", {}).items() if all(v.get(key) is not None for key in RATES)}


def run_cost(row, prices):
    """(usd, unpriced models) of one run's summary: usd None when it was not measured or a model it used has no price."""
    totals = row.get("totals", {})
    actual = (set(totals.get("models", {})) | set(row.get("session_usage", {}).get("models", {}))
              | {call["model"] for call in row.get("agents", [])})
    missing = set(row.get("unpriced", [])) | (actual - prices.keys())
    return (None if missing else totals.get("usd")), missing


def costs(runs):
    """{run folder name: usd} of the runs that have a summary, priced as report() prices them (None: unknown)."""
    prices = price_table(registry())
    return {folder.name: run_cost(row, prices)[0] for row, _begin, _outcome, folder in summaries(Path(runs))}


def report(runs, agent_name, since=None, until=None, workflow=None, repo=None, what_if=()):
    reg = registry()
    what_if = dict.fromkeys(tuple(pair) for pair in what_if)
    native = reg.get("tiers", {}).get("claude", {})
    if any(tier == "inherit" or tier not in native for _, tier in what_if):
        raise ValueError("expected a priced tier from the installed registry")
    prices = price_table(reg)
    unpriced, warnings = set(), set()
    settings, by_workflow, by_model, outcomes, agents, own = {}, {}, {}, {}, {}, {}
    drift, projections = {}, {}
    count = total = session_usd = reads = messages = 0

    def compare(item, model, usd, tokens):
        key = "agents" if item.startswith("agent:") else "workflows"
        tier = config.get(key, {}).get(item, reg.get("declared_models", {}).get(item))
        if isinstance(tier, dict):
            tier = tier.get("model") or tier.get("tier")
        targets = [(projections, dest) for agent, dest in what_if if agent == item]
        if tier and tier != "inherit":
            alias = tiers.get(tier, tier)
            if model != alias and not model.startswith(f"claude-{alias}-"):
                targets.append((drift, tier))
        else:
            warnings.add("Some models have no comparable declaration in the installed registry.")
        for group, dest in targets:
            target = target_id(tiers.get(dest, dest), prices)
            if target not in prices:
                unpriced.add(target)
            if tokens.get("cache_write") and "cache_write_1h" not in tokens:
                warnings.add("Combined cache writes use the lower target rate, an upper bound on savings.")
            key = (item, model, dest, target)
            entry = group.setdefault(key, {"agent": "session" if item == wf else item, "from": model,
                                           "to": dest, "target": target, "usd_now": 0, "usd_then": 0})
            entry["usd_now"] = plus(entry["usd_now"], usd)
            entry["usd_then"] = plus(entry["usd_then"], estimate(tokens, prices.get(target)))

    for row, begin, outcome, _folder in summaries(Path(runs)):
        wf = begin.get("workflow", "unknown")
        repos = [r.lower() for r in begin.get("repos", [])]
        if (workflow and wf != workflow) or (repo and repo.lower() not in repos):
            continue
        started = row.get("started") or begin.get("t")
        if since or until:
            if not started or (since and instant(started) < instant(since)) or (until and instant(started) > instant(until)):
                continue
        count += 1
        totals = row.get("totals", {})
        models = totals.get("models", {})
        session = row.get("session_usage", {})
        usd, missing = run_cost(row, prices)
        unpriced.update(missing)
        total = plus(total, usd)
        for group, name in ((by_workflow, wf), (outcomes, outcome)):
            bucket = group.setdefault(name, {"runs": 0, "usd": 0})
            bucket["runs"] += 1
            bucket["usd"] = plus(bucket["usd"], usd)
        if not totals:
            session_usd = None
            warnings.add("Some runs have no measured usage.")
            continue
        if row.get("overlap"):
            warnings.add("Overlapping runs may include the same messages.")
        for model, detail in models.items():
            by_model[model] = plus(by_model.get(model, 0), None if model in missing else detail["usd"])
        scope = repos[0] if len(repos) == 1 else None
        if scope not in settings:
            settings[scope] = models_for(scope, reg)
        config = settings[scope]
        tiers = {**native, **config.get("tiers", {}).get("claude", {})}
        messages += session.get("messages", 0)
        for model, tokens in session.get("models", {}).items():
            cost = None if model in missing else tokens.get("usd")
            own[model] = plus(own.get(model, 0), cost)
            session_usd = plus(session_usd, cost)
            reads += tokens["cache_read"]
            compare(wf, model, cost, tokens)
        for call in row.get("agents", []):
            agent, model, tokens = agent_name(call["type"]), call["model"], call["tokens"]
            cost = None if model in missing else call.get("usd")
            bucket = agents.setdefault((agent, model), dict(agent=agent, model=model, calls=0, usd=0, output=0, cache_read=0))
            bucket["calls"] += 1
            bucket["usd"] = plus(bucket["usd"], cost)
            bucket["output"] += tokens["output"]
            bucket["cache_read"] += tokens["cache_read"]
            compare(agent, model, cost, tokens)

    for entry in agents.values():
        entry.update(share=share(entry["usd"], total), usd_per_call=share(entry["usd"], entry["calls"]))
    result = dict(window=dict(since=since, until=until), runs=count, usd=total, by_workflow=by_workflow,
                  by_agent=sorted(agents.values(), key=lambda a: a["usd"] if a["usd"] is not None else -1, reverse=True),
                  by_model=by_model, session=dict(usd=session_usd, share=share(session_usd, total), by_model=own,
                                                  cache_read_per_message=share(reads, messages)),
                  outcomes=outcomes, declared_vs_ran=list(drift.values()), unpriced=sorted(unpriced))
    if what_if:
        result["what_if"] = list(projections.values())
        warnings.add("Savings are an upper bound and ignore rework.")
    if warnings:
        result["warning"] = " ".join(sorted(warnings))
    return result


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1] / "adorno-learn/scripts"))
    from memory import agent_name

    parser = argparse.ArgumentParser(prog="run-usage report", allow_abbrev=False)
    parser.add_argument("--runs", default=HOME / "runs")
    parser.add_argument("--since")
    parser.add_argument("--until")
    parser.add_argument("--workflow")
    parser.add_argument("--repo")
    parser.add_argument("--what-if", action="append", default=[])
    args = parser.parse_args()
    if args.workflow and not re.fullmatch(r"workflow:[a-z0-9-]+:[a-z0-9-]+", args.workflow):
        parser.error("expected a workflow ID")
    if args.repo and not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo):
        parser.error("expected owner/repo")
    try:
        start, end = (instant(t) if t is not None else None for t in (args.since, args.until))
        if start and end and start > end:
            parser.error("--since is after --until")
        for i, value in enumerate(args.what_if):
            if not re.fullmatch(r"agent:[a-z0-9-]+(?::[a-z0-9-]+)?=[a-z]+", value):
                parser.error("expected --what-if agent:<id>=<tier>")
            args.what_if[i] = value.split("=")
        print(json.dumps(report(**vars(args), agent_name=agent_name)))
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1 if isinstance(error, OSError) else 2, f"run-usage report: {error}\n")
