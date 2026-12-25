"""Private, local search over closed attempts. Only run-index opens the database for writing."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "adorno-journal/scripts"))
import journal

ROOT = Path(journal.runs_root())
DB = ROOT / "index.sqlite"
FOLDER = re.compile(r"[a-zA-Z0-9_-]+-([0-9T]+-[0-9]+-[0-9]+)")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
MAX_FILE = 1024 * 1024
MAX_SUMMARY = 8192
# shortcut: first ten points per kind, prioritize matching points if omitted evidence hides useful blockers.
MAX_POINTS = 10
MAX_TERMS = 32
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
    run TEXT PRIMARY KEY, workflow TEXT, repo TEXT, areas TEXT, started TEXT,
    outcome TEXT, usd REAL, rounds INTEGER, summary TEXT, folder TEXT, untrusted INTEGER);
CREATE INDEX IF NOT EXISTS runs_repo ON runs(repo, workflow);
CREATE TABLE IF NOT EXISTS findings(run TEXT, severity TEXT, title TEXT);
CREATE TABLE IF NOT EXISTS gates(run TEXT, kind TEXT, text TEXT, PRIMARY KEY(run,kind,text));
"""
SEARCH = "CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(body, content='')"


def regular(path):
    try:
        info = path.lstat()
        return stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    except OSError:
        return False


def artifact(path):
    """Fixed names only. Skip an oversized file whole so a cut cannot defeat redaction."""
    if regular(path):
        try:
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
                data = f.read(MAX_FILE + 1)
            if len(data) <= MAX_FILE:
                return data.decode()
        except (OSError, UnicodeError):
            pass
    return ""


def obj(text):
    try:
        row = json.loads(text)
        if isinstance(row, dict):
            return row
    except (ValueError, RecursionError):
        pass
    return {}


def records(path, recent=False):
    if not regular(path):
        return
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        if recent:
            # run-end just appended this attempt. Never scan usage history on close.
            f.seek(max(0, os.fstat(f.fileno()).st_size - MAX_FILE))
        while True:
            line = f.readline(MAX_FILE)
            if not line:
                return
            if len(line) == MAX_FILE and not line.endswith(b"\n"):
                while line and not line.endswith(b"\n"):
                    line = f.readline(MAX_FILE)
                continue
            row = obj(line)
            if row:
                yield row


def gate_points(text):
    kind = fence = None
    parts = []
    for line in text.splitlines() + [""]:
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence) and not stripped.strip(fence[0]):
                fence = None
            continue
        opening = re.match(r"`{3,}|~{3,}", stripped)
        item = re.match(r"(?:[-*+]|\d+[.)])(?:\s+|$)", stripped)
        footer = stripped.startswith(("Cost:", "Session:", "Memory:"))
        if parts and (not stripped or item or opening or footer or stripped.startswith("#")):
            point = " ".join(parts)
            if point.strip("*_ .").lower() not in ("", "none"):
                yield kind, point[:journal.EXCERPT]
            parts.clear()
        if opening:
            fence = opening[0]
        elif stripped.startswith("#"):
            heading = stripped.lstrip("# ").lower()
            kind = {"blocking": "blocking", "assumption": "assumption", "assumptions": "assumption",
                    "deviations": "deviation", "deviations from the provided plan": "deviation"}.get(heading)
        elif footer:
            kind = None  # run-end appends these lines even if a gate was the final section
        elif kind and stripped:
            parts.append(stripped[item.end():] if item else stripped)


def attempt_id(folder):
    match = FOLDER.fullmatch(folder.name)
    if (match and folder.parent == ROOT and not folder.is_symlink() and regular(folder / "events.jsonl")
            and journal.redact_string(folder.name) == folder.name
            and not os.path.lexists(ROOT / "active" / (match[1] + ".json"))):
        return match[1]


def physical(path):
    """Only macOS system aliases may redirect any part of a recorded path."""
    expected = path
    if sys.platform == "darwin" and path.parts[1:2] in (("tmp",), ("var",)):
        expected = Path("/private") / path.relative_to("/")
    return path.resolve() == expected


def directory_id(path):
    # Claims follow the physical directory, including aliases and case-insensitive spellings.
    info = path.stat()
    return info.st_dev, info.st_ino


def plan_folder(folder, begin, owners):
    """Only an unambiguous worktree plan or a journal from this same repository."""
    path = Path(begin.get("dir", folder))
    if not path.is_absolute() or ".." in path.parts or not path.is_dir() or not physical(path):
        return None
    if owners.get(directory_id(path), begin["repos"]) != begin["repos"]:
        return None
    if path == folder or path.parent.name == ".agent-run":
        return path
    if attempt_id(path):
        owner = next(records(path / "events.jsonl"), {})
        if owner.get("type") == "run.begin" and owner.get("repos") == begin["repos"]:
            return path


def index_attempt(db, folder, run, usage, untrusted, owners):
    begin = end = None
    excerpts, findings, points = [], [], {}
    rounds = length = 0
    if not usage:
        usage = obj(artifact(folder / "usage.json"))
        usage["usd"] = usage["totals"].get("usd") if isinstance(usage.get("totals"), dict) else None
    usd = usage.get("usd")
    if type(usd) not in (int, float) or usd < 0 or not math.isfinite(usd):
        usd = None

    for event in records(folder / "events.jsonl"):
        if event.get("run") != run:
            continue
        kind = event.get("type")
        if kind == "run.begin":
            if begin:
                return False
            begin = event
        if not begin or begin.get("session") != event.get("session"):
            continue
        if (event.get("untrusted") or event.get("script") == "pr-workspace"
                or isinstance(event.get("args"), list) and "--untrusted" in event["args"]):
            untrusted = True  # legacy workspace events lack the fork flag
        if kind == "run.end":
            end = event
        if event.get("shared") or (usage.get("overlap") and event.get("shared") is not False):
            continue
        if kind == "loop" and type(event.get("round")) is int:
            rounds = max(rounds, event["round"])
        if (kind == "finding" and event.get("stage") == "decided" and isinstance(event.get("title"), str)
                and event.get("severity") in ("minor", "major", "blocker", "question")):
            findings.append((run, event["severity"], journal.redacted_head(event["title"], journal.EXCERPT)))
        if length < MAX_SUMMARY and isinstance(event.get("excerpt"), str):
            excerpt = journal.redacted_head(event["excerpt"], journal.EXCERPT)
            excerpts.append(excerpt)
            length += len(excerpt) + 1

    if not begin or not end:
        return False
    repos, workflow, started = begin.get("repos"), begin.get("workflow"), begin.get("t")
    if (not isinstance(repos, list) or len(repos) != 1 or not REPO.fullmatch(repos[0])
            or not re.fullmatch(r"[a-z0-9:_-]+", workflow) or end.get("workflow") != workflow
            or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z", started)
            or end.get("outcome") not in ("done", "stopped", "failed", "draft", "ended")
            or journal.redact_string(repos[0]) != repos[0] or journal.redact_string(workflow) != workflow):
        return False

    plan = plan_folder(folder, begin, owners)
    untrusted = (untrusted or plan is None
                 or workflow.startswith(("workflow:pr:", "workflow:slack:", "workflow:notion:"))
                 or any(os.path.lexists(root / "source.md") for root in (folder, plan)))
    areas = obj(artifact(plan / "areas.json")).get("by_area") if plan else None
    areas = sorted(journal.redacted_head(key, 128) for key in areas) if isinstance(areas, dict) else []
    summary = "\n".join(excerpts)[:MAX_SUMMARY]
    for name in ("spec.md", "status.md", "plan.md", "diagnosis.md") if plan else ():
        text = journal.redact_string(artifact(plan / name))
        points.update(dict.fromkeys(gate_points(text)))
        summary += "\n" + text[:MAX_SUMMARY]
    row = db.execute("INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (run, workflow, repos[0], json.dumps(areas), started, end["outcome"], usd, rounds,
                      summary.strip(), folder.name, int(untrusted)))
    if not row.rowcount:
        return False  # another folder claimed this attempt ID in the same pass
    db.executemany("INSERT INTO findings VALUES (?,?,?)", findings)
    db.executemany("INSERT INTO gates VALUES (?,?,?)", ((run, kind, text) for kind, text in points))
    body = [summary] + [title for _, _, title in findings] + [text for _, text in points]
    db.execute("INSERT INTO search(rowid,body) VALUES (?,?)", (row.lastrowid, "\n".join(body)))
    return True


def index(options):
    if options.journal and not attempt_id(options.journal):
        raise ValueError("invalid journal")
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(DB, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    count = 0
    with sqlite3.connect(DB) as db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        flagged = set()
        if options.rebuild:
            flagged = {run for run, in db.execute("SELECT run FROM runs WHERE untrusted")}
            # FTS5 retains deleted terms in old segments. Recreate it as part of the same transaction.
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DROP TABLE IF EXISTS search")
            for table in ("runs", "findings", "gates"):
                db.execute("DELETE FROM " + table)
        db.execute(SEARCH)
        # A worktree may have been reused since the attempt ended. Its current files cannot
        # be attributed to either repo when the same path appears under different scopes.
        usage, owners = {}, {}

        def claim(row):
            path = row.get("dir")
            if not isinstance(path, str) or not os.path.isabs(path):
                return
            try:
                key = directory_id(Path(path))
            except (OSError, ValueError):
                return  # removed or malformed directory
            if owners.setdefault(key, row.get("repos")) != row.get("repos"):
                owners[key] = None

        for grant in (ROOT / "active").glob("*.json"):
            claim(obj(artifact(grant)))
        for row in records(ROOT / "usage.jsonl", recent=bool(options.journal)):
            if isinstance(row.get("id"), str):
                claim(row)
                usage[row["id"]] = {"usd": row.get("usd"), "overlap": row.get("overlap")}
        folders = [options.journal] if options.journal else ROOT.iterdir()
        pending = []
        for folder in folders:
            run = attempt_id(folder)
            if not run or db.execute("SELECT 1 FROM runs WHERE run=?", (run,)).fetchone():
                continue
            if run not in usage:
                try:
                    claim(next(records(folder / "events.jsonl"), {}))
                except OSError:
                    continue
            pending.append((folder, run))
        for folder, run in pending:
            db.execute("SAVEPOINT attempt")
            try:
                count += index_attempt(db, folder, run, usage.get(run), run in flagged, owners)
            except (OSError, ValueError, TypeError, OverflowError, RuntimeError):
                db.execute("ROLLBACK TO attempt")
                print("run-index: skipping malformed attempt", file=sys.stderr)
            db.execute("RELEASE attempt")
    return {"indexed": count}


def recall(options):
    if not DB.exists():
        return []
    wanted = set(options.areas.split(",")) - {""}
    terms = re.findall(r"[^\W_]+", options.query[:journal.MAX_STRING])
    query = " OR ".join(f'"{term}"' for term in terms[:MAX_TERMS]) or '""'
    matches = []
    with sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        db.create_function("shared", 1, lambda areas: len(wanted.intersection(json.loads(areas))))
        rows = db.execute("""
            SELECT run,started,workflow,outcome,usd,areas,folder,untrusted,hit.rank
            FROM runs LEFT JOIN (SELECT rowid,rank FROM search WHERE search MATCH ?) AS hit
              ON runs.rowid=hit.rowid
            WHERE repo=? AND (? IS NULL OR workflow=?)
            ORDER BY shared(areas) DESC, coalesce(hit.rank,0), julianday(started) DESC, run
        """, (query, options.repo, options.workflow, options.workflow))
        for row in rows:
            folder, run = ROOT / row["folder"], row["run"]
            if attempt_id(folder) != run:
                continue  # journal pruned, skip before applying the limit
            shared = sorted(wanted.intersection(json.loads(row["areas"])))
            why = ["same repository"]
            if shared:
                why.append("shared areas " + ", ".join(shared))
            if row["rank"] is not None:
                why.append("text match")
            result = dict(run=run, date=row["started"][:10], workflow=row["workflow"],
                          outcome=row["outcome"], usd=row["usd"], path=str(folder),
                          why_relevant=", ".join(why), untrusted=bool(row["untrusted"]))
            for field, kind in (("what_blocked", "blocking"), ("deviations", "deviation")):
                result[field] = [p[0] for p in db.execute(
                    "SELECT text FROM gates WHERE run=? AND kind=? ORDER BY rowid LIMIT ?", (run, kind, MAX_POINTS))]
            matches.append(result)
            if len(matches) == options.limit:
                break
    return matches


def main():
    parser = argparse.ArgumentParser(prog=sys.argv[1], allow_abbrev=False)
    writing = parser.prog == "run-index"
    if writing:
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--rebuild", action="store_true")
        group.add_argument("--journal", type=Path)
    else:
        parser.add_argument("--repo", required=True)
        parser.add_argument("--areas", default="")
        parser.add_argument("--query", default="")
        parser.add_argument("--workflow")
        parser.add_argument("--limit", type=int, default=3)
    options = parser.parse_args(sys.argv[2:])
    if not writing and (not REPO.fullmatch(options.repo) or not 1 <= options.limit <= 100):
        parser.error("expected owner/repo and a limit between 1 and 100")
    os.umask(0o077)
    try:
        if not physical(ROOT) or (ROOT / "active").is_symlink():
            raise ValueError("unsafe root")
        for suffix in ("", "-journal", "-wal", "-shm"):
            path = ROOT / (DB.name + suffix)
            if os.path.lexists(path) and not regular(path):
                raise ValueError("unsafe SQLite file")
        print(json.dumps(index(options) if writing else recall(options)))
    except (OSError, sqlite3.Error, ValueError):
        parser.exit(1, f"{parser.prog}: check private run files and SQLite FTS5 support\n")


if __name__ == "__main__":
    main()
