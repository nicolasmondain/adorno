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
    if plan.graph:
        if [s["name"] for s in state["steps"]] != list(plan.steps):
            raise ValueError("invalid graph steps")
        status = {s["name"]: s["status"] for s in state["steps"]}
        for name, needs in plan.needs.items():
            if status[name] != "pending" and any(status[n] != "done" for n in needs):
                raise ValueError("unsatisfied step dependency")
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
    return state


def pending(index, name):
    return dict(index=index, name=name, status="pending", rounds=0, model=None, started=None, ended=None, head=None)


def advance(state, plan, action, fields, model, status, following, now):
    steps = state["steps"]
    if action == "set":
        key, value = fields["key"], fields["value"]
        facts = state.setdefault("vars", {})
        try:
            if not plan.graph:
                raise ValueError("variables require a graph plan")
            if key.endswith(".verdict"):
                facts.setdefault("verdict", {})[key.removesuffix(".verdict")] = value
            elif key in ("areas", "blockers"):
                facts[key] = json.loads(value)
            else:
                raise ValueError("expected ID.verdict, areas or blockers")
            plan.validate_vars(facts)
        except ValueError as error:
            print(f"run-mark: {error}", file=sys.stderr)
            sys.exit(2)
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
        if action == "step-begin" and step["status"] != "running" and step["index"] not in (
                s["index"] for s in plan.schedule(state)["ready"]):
            raise ValueError("step is not ready")
    if action != "round" and (step["index"], step["name"]) != (fields["index"], fields["name"]):
        raise ValueError("unexpected step")
    if model:
        step["model"] = model
    if action == "step-begin":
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


def mark(folder, run, workflow, action, fields, model, status, following):
    # Lock the stable plan file, since state.json is replaced on each mark.
    path = folder / "state.json"
    with (folder / "run-plan.yaml").open("rb") as source:
        fcntl.flock(source, fcntl.LOCK_EX)
        raw = source.read()
        fingerprint = hashlib.sha256(raw).hexdigest()
        plan = Plan(raw.decode())
        if path.exists() or path.is_symlink():
            state = load(folder, fingerprint, plan)
        else:
            steps = [pending(i, name) for i, name in enumerate(plan.steps, 1)] if plan.graph else []
            state = dict(v=1, workflow=workflow, plan_sha=fingerprint, steps=steps)
        if state["workflow"] != workflow or plan.workflow and plan.workflow != workflow:
            raise ValueError("workflow changed")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        state.update(run=run, updated=now)
        advance(state, plan, action, json.loads(fields), model, status, following, now)
        tmp = tempfile.NamedTemporaryFile(dir=folder, mode="w", delete=False)
        try:
            with tmp:
                json.dump(state, tmp, indent=2)
                tmp.write("\n")
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def resume(folder):
    if not (folder / "state.json").is_file():
        raise ValueError("no state")
    plan = folder / "run-plan.yaml"
    if not plan.is_file():
        raise ValueError("no plan")
    raw = plan.read_bytes()
    parsed = Plan(raw.decode())
    state = load(folder, hashlib.sha256(raw).hexdigest(), parsed)
    steps = state["steps"]
    done = [step["index"] for step in steps if step["status"] == "done"]
    step = steps[-1]
    next_step = None if step["status"] == "done" else dict(index=step["index"], name=step["name"])
    if parsed.graph:
        result = parsed.schedule(state)
        candidates = [s for s in steps if s["status"] == "running"]
        if not candidates:
            candidates = [steps[s["index"] - 1] for s in result["ready"]]
        if candidates:
            next_step = dict(index=candidates[0]["index"], name=candidates[0]["name"])
        elif result["waiting"]:
            raise ValueError(f"missing inputs: {result['waiting']}")
        else:
            next_step = None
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
    folder = Path(args[0])
    raw = (folder / "run-plan.yaml").read_bytes()
    # Legacy marks number each slice in the planner's "# | slice | agent | ..." table separately.
    table = folder / "plan.md"
    slices = 1
    if b"per:" in raw and table.is_file():
        slices = len(re.findall(r"(?m)^[ \t]*\|?[ \t]*\d+[ \t]*\|", table.read_text(encoding="utf-8")))
    plan = Plan(raw.decode(), slices)
    path = folder / "state.json"
    state = load(folder, hashlib.sha256(raw).hexdigest(), plan) if path.exists() or path.is_symlink() else {}
    return plan.schedule(state)


if __name__ == "__main__":
    try:
        if sys.argv[1] == "next":
            print(json.dumps(plan_next(sys.argv[2:])))
        elif sys.argv[1] == "mark":
            mark(Path(sys.argv[2]), *sys.argv[3:])
        else:
            print(json.dumps(resume(Path(sys.argv[2]))))
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.CalledProcessError) as error:
        if sys.argv[1] == "next":
            print(f"plan-next: {error}", file=sys.stderr)
            sys.exit(2)
        if sys.argv[1] == "mark":
            sys.exit(f"run-mark: {error}")
        print(json.dumps(dict(resumable=False, next=None, done=[], reason=str(error))))
