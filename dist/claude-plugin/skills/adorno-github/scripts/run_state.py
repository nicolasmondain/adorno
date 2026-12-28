"""Validate checkpoints and update them under the plan lock. Only the session starts work."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "adorno-run-plan" / "scripts"))
from run_plan import Plan


def load(folder, fingerprint, plan):
    path = folder / "state.json"
    if not path.is_file() or path.is_symlink():
        raise ValueError("no state")
    state = json.loads(path.read_text(encoding="utf-8"))
    if (type(state["v"]) is not int or state["v"] != 1 or not re.fullmatch(r"[0-9T]+-[0-9]+-[0-9]+", state["run"])
            or not re.fullmatch(r"[a-z0-9:_-]+", state["workflow"])
            or not isinstance(state["steps"], list) or not state["steps"]):
        raise ValueError("invalid state")
    timestamp = "%Y-%m-%dT%H:%M:%SZ"
    datetime.strptime(state["updated"], timestamp)
    if state["plan_sha"] != fingerprint:
        raise ValueError("plan changed")
    plan.validate_vars(state.get("vars", {}))
    if plan.workflow and plan.workflow != state["workflow"]:
        raise ValueError("workflow changed")
    if plan.graph and [s["name"] for s in state["steps"]] != list(plan.steps):
        raise ValueError("invalid graph steps")
    heads = set()
    for index, step in enumerate(state["steps"], 1):
        if (type(step["index"]) is not int or step["index"] != index
                or not isinstance(step["name"], str) or not step["name"]
                or type(step["rounds"]) is not int or step["rounds"] < 0
                or step["model"] is not None and (not isinstance(step["model"], str) or not step["model"])):
            raise ValueError("invalid step")
        status = step["status"]
        if status != "done" and (not plan.graph and index != len(state["steps"])
                                 or status not in ("running", "pending", "failed")):
            raise ValueError("invalid step order")
        if status == "pending":
            if step != pending(index, step["name"]):
                raise ValueError("invalid pending step")
            continue
        datetime.strptime(step["started"], timestamp)
        if status == "running":
            if step["ended"] is not None or step["head"] is not None:
                raise ValueError("invalid running step")
            continue
        datetime.strptime(step["ended"], timestamp)
        if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", step["head"]):
            raise ValueError("invalid commit")
        if status == "done":
            heads.add(step["head"])
    # Parallel steps can finish in any order. Check every distinct completed tip in a single walk.
    if heads:
        commits = [head + "^{commit}" for head in heads]
        missing = subprocess.run(["git", "rev-list", "--max-count=1", *commits, "--not", "HEAD"], capture_output=True)
        if missing.returncode or missing.stdout:
            raise ValueError("HEAD does not contain all done steps")
    return state, plan.schedule(state)


def pending(index, name):
    return dict(index=index, name=name, status="pending", rounds=0, model=None, started=None, ended=None, head=None)


def advance(state, plan, result, action, fields, model, status, following, now):
    steps = state["steps"]
    if action == "set":
        key, value = fields["key"], fields["value"]
        facts = state.setdefault("vars", {})
        if key.endswith(".verdict"):
            source = key.removesuffix(".verdict")
            previous = facts.get("verdict", {}).get(source)
            if previous and previous != value and steps[plan.steps[source]["index"] - 1]["status"] in ("done", "failed"):
                raise ValueError("cannot change a finished review's verdict")
        try:
            if not plan.graph:
                raise ValueError("variables require a graph plan")
            if key.endswith(".verdict"):
                facts.setdefault("verdict", {})[source] = value
            elif key in ("areas", "blockers"):
                facts[key] = json.loads(value)
            else:
                raise ValueError("expected ID.verdict, areas or blockers")
            plan.validate_vars(facts)
        except ValueError as error:
            print(f"run-mark: {error}", file=sys.stderr)
            sys.exit(2)
        updated = plan.schedule(state)
        if result["done"] and not updated["done"]:
            raise ValueError("cannot reopen a finished plan")
        return
    if not plan.graph and action == "step-begin" and (not steps or steps[-1]["status"] == "done"):
        steps.append(pending(len(steps) + 1, fields["name"]))
    if not steps:
        raise ValueError("no current step")
    step = steps[-1]
    if plan.graph:
        if following:
            raise ValueError("plan-next chooses the next graph step")
        candidates = [s for s in steps if s["index"] == fields["index"]] if "index" in fields else [
            s for s in steps if s["status"] == "running"]
        if len(candidates) != 1:
            raise ValueError("select a single plan step (round --step INDEX)")
        step = candidates[0]
        if action == "step-begin" and step["status"] != "running":
            if step["index"] not in (s["index"] for s in result["ready"]):
                raise ValueError("step is not ready")
            if plan.inputs[step["name"]]:
                step["inputs"] = {key: state["vars"][key] for key in plan.inputs[step["name"]]}
    if action != "round" and (step["index"], step["name"]) != (fields["index"], fields["name"]):
        raise ValueError("unexpected step")
    if model:
        step["model"] = model
    if action == "step-begin":
        step.pop("out", None)
        step.update(status="running", started=step["started"] or now, ended=None, head=None)
    elif step["status"] != "running":
        raise ValueError("no running step")
    elif action == "round":
        step["rounds"] = max(step["rounds"], fields["round"])
    else:
        head = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], text=True).strip()
        step.update(status=status or "done", ended=now, head=head)
        if following:
            steps.append(pending(step["index"] + 1, following))


def mark(folder, run, workflow, action, fields, model, status, following, out=""):
    # Lock the stable plan file, since state.json is replaced on each mark.
    path = folder / "state.json"
    with (folder / "run-plan.yaml").open("rb") as source:
        fcntl.flock(source, fcntl.LOCK_EX)
        raw = source.read()
        fingerprint = hashlib.sha256(raw).hexdigest()
        plan = Plan(raw.decode())
        if path.exists() or path.is_symlink():
            state, result = load(folder, fingerprint, plan)
        else:
            steps = [pending(i, name) for i, name in enumerate(plan.steps, 1)] if plan.graph else []
            state = dict(v=1, workflow=workflow, plan_sha=fingerprint, steps=steps)
            result = plan.schedule(state)
        if state["workflow"] != workflow or plan.workflow and plan.workflow != workflow:
            raise ValueError("workflow changed")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        state.update(run=run, updated=now)
        fields = json.loads(fields)
        advance(state, plan, result, action, fields, model, status, following, now)
        if out:
            target = folder.resolve() / out
            if (Path(out).is_absolute() or ".." in Path(out).parts
                    or target.resolve() != target or not target.is_file()):
                raise ValueError("--out must name a file inside the run folder")
            state["steps"][fields["index"] - 1]["out"] = out
        tmp = tempfile.NamedTemporaryFile(dir=folder, mode="w", delete=False)
        try:
            with tmp:
                json.dump(state, tmp, indent=2)
                tmp.write("\n")
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def progress(folder, action, fields, count):
    """rounds.json: the open points at the start of each round, by loop, and the approaches given up in this run.
    A round that starts with no fewer points than the previous one needs an approach rejected since then."""
    path = folder / "rounds.json"
    fields = json.loads(fields)
    lock = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.is_symlink():
            raise ValueError("unsafe rounds.json")
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(loops={}, rejected=[])
        answer = dict(marked=action)
        if action == "reject":
            if fields not in state["rejected"]:
                state["rejected"].append(fields)
        else:
            loop, number = str(fields.get("index", "")), fields["round"]
            before = [r for r in state["loops"].get(loop, []) if r["round"] < number]
            answer["stagnant"] = bool(before) and int(count) > 0 and int(count) >= before[-1]["open"]
            if answer["stagnant"] and len(state["rejected"]) <= before[-1]["rejected"]:
                print(f"run-mark: round {before[-1]['round']} left {count} open point(s), none fewer. Record what failed "
                      "with run-mark reject, then start from another diagnosis, or stop as at the cap", file=sys.stderr)
                sys.exit(4)
            state["loops"][loop] = before + [dict(round=number, open=int(count), rejected=len(state["rejected"]))]
        answer["rejected"] = state["rejected"]
        with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8", delete=False) as tmp:
            json.dump(state, tmp, indent=2, ensure_ascii=False)
            tmp.write("\n")
        os.replace(tmp.name, path)
        return answer
    finally:
        os.close(lock)


def read_progress(folder):
    raw = (folder / "run-plan.yaml").read_bytes()
    # Legacy marks number each row in the planner's slice table, excluding any later risk tables.
    table = folder / "plan.md"
    count = 0
    if b"per:" in raw and table.is_file():
        rows = iter(table.read_text(encoding="utf-8").splitlines())
        for row in rows:
            if re.match(r"^\s*\|?\s*#\s*\|\s*slice\s*\|\s*agent\s*\|", row, re.I):
                break
        for row in rows:
            if re.match(r"^\s*\|?\s*\d+\s*\|", row):
                count += 1
            elif count or not re.fullmatch(r"[ |:-]+", row):
                break
    plan = Plan(raw.decode(), count)
    path = folder / "state.json"
    if path.exists() or path.is_symlink():
        state, result = load(folder, hashlib.sha256(raw).hexdigest(), plan)
        return plan, state, result
    return plan, {}, plan.schedule({})


def resume(folder):
    if not (folder / "state.json").is_file():
        raise ValueError("no state")
    if not (folder / "run-plan.yaml").is_file():
        raise ValueError("no plan")
    plan, state, result = read_progress(folder)
    steps = state["steps"]
    done = [step["index"] for step in steps if step["status"] == "done"]
    step = steps[-1]
    next_step = None if step["status"] == "done" else dict(index=step["index"], name=step["name"])
    if plan.graph:
        candidates = [s for s in steps if s["status"] == "running"]
        if not candidates:
            candidates = [steps[s["index"] - 1] for s in result["ready"]]
        if candidates:
            next_step = dict(index=candidates[0]["index"], name=candidates[0]["name"])
        elif result["waiting"]:
            raise ValueError(f"missing inputs: {result['waiting']}")
        else:
            next_step = None
    elif next_step is None and result["ready"]:
        following = result["ready"][0]
        if not following.get("name"):
            raise ValueError("incomplete plan, missing next step name")
        next_step = dict(index=following["index"], name=following["name"])
    return dict(resumable=True, next=next_step, done=done, reason=None)


def plan_next(args):
    if args[:1] == ["--check"] and len(args) <= 2:
        if args[1:] in ([], ["-"]):
            text = sys.stdin.read()
        else:
            path = Path(args[1])
            text = (path / "run-plan.yaml" if path.is_dir() else path).read_text(encoding="utf-8")
        Plan(text)
        return dict(valid=True)
    if len(args) != 1 or args[0].startswith("-"):
        raise ValueError("usage: plan-next RUN_FOLDER | plan-next --check [FILE|-]")
    _, _, result = read_progress(Path(args[0]))
    return result


if __name__ == "__main__":
    try:
        if sys.argv[1] == "next":
            print(json.dumps(plan_next(sys.argv[2:])))
        elif sys.argv[1] == "mark":
            mark(Path(sys.argv[2]), *sys.argv[3:])
        elif sys.argv[1] == "progress":
            print(json.dumps(progress(Path(sys.argv[2]), *sys.argv[3:]), ensure_ascii=False))
        else:
            print(json.dumps(resume(Path(sys.argv[2]))))
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.CalledProcessError) as error:
        if sys.argv[1] == "next":
            print(f"plan-next: {error}", file=sys.stderr)
            sys.exit(2)
        if sys.argv[1] in ("mark", "progress"):
            sys.exit(f"run-mark: {error}")
        print(json.dumps(dict(resumable=False, next=None, done=[], reason=str(error))))
