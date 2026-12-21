"""The planned work is sequential. A parallel batch is one step, marked by the session."""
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


def load(folder, fingerprint):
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
    head = None
    for index, step in enumerate(state["steps"], 1):
        if (type(step["index"]) is not int or step["index"] != index
                or not isinstance(step["name"], str) or not step["name"]
                or type(step["rounds"]) is not int or step["rounds"] < 0
                or step["model"] is not None and (not isinstance(step["model"], str) or not step["model"])):
            raise ValueError("invalid step")
        status = step["status"]
        if status != "done" and (index != len(state["steps"]) or status not in ("running", "pending", "failed")):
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
            head = step["head"]
    if head and subprocess.run(["git", "merge-base", "--is-ancestor", head, "HEAD"], stderr=subprocess.DEVNULL).returncode:
        raise ValueError("HEAD does not contain last done step")
    return state


def pending(index, name):
    return dict(index=index, name=name, status="pending", rounds=0, model=None, started=None, ended=None, head=None)


def advance(steps, action, fields, model, status, following, now):
    if action == "step-begin" and (not steps or steps[-1]["status"] == "done"):
        steps.append(pending(len(steps) + 1, fields["name"]))
    if not steps:
        raise ValueError("no current step")
    step = steps[-1]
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
    with (folder / "run-plan.yaml").open("rb") as plan:
        fcntl.flock(plan, fcntl.LOCK_EX)
        fingerprint = hashlib.sha256(plan.read()).hexdigest()
        state = load(folder, fingerprint) if path.exists() else dict(v=1, workflow=workflow, plan_sha=fingerprint, steps=[])
        if state["workflow"] != workflow:
            raise ValueError("workflow changed")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        state.update(run=run, updated=now)
        advance(state["steps"], action, json.loads(fields), model, status, following, now)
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
    steps = load(folder, hashlib.sha256(plan.read_bytes()).hexdigest())["steps"]
    done = [step["index"] for step in steps if step["status"] == "done"]
    step = steps[-1]
    next_step = None if step["status"] == "done" else dict(index=step["index"], name=step["name"])
    return dict(resumable=True, next=next_step, done=done, reason=None)


if __name__ == "__main__":
    try:
        if sys.argv[1] == "mark":
            mark(Path(sys.argv[2]), *sys.argv[3:])
        else:
            print(json.dumps(resume(Path(sys.argv[2]))))
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError) as error:
        if sys.argv[1] == "mark":
            sys.exit(f"run-mark: {error}")
        print(json.dumps(dict(resumable=False, next=None, done=[], reason=str(error))))
