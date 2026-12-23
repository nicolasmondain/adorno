"""Read the documented subset of repo notes. No GitHub calls, sync or writes."""
import argparse
from datetime import date
from fnmatch import fnmatchcase
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def memory_dir(repo):
    # Use repo-conf's resolver directly. repo-conf itself may fetch a missing default branch.
    github = Path(__file__).absolute().parents[2] / "adorno-github"
    registry = Path.home() / ".adorno/registry.json"
    if not registry.is_file():
        registry = github / "repos.json"
    config = subprocess.check_output(["jq", "--arg", "r", repo, "-f", github / "scripts/resolve.jq", registry])
    if not config.strip():
        print(f"{repo} is not registered", file=sys.stderr)
        sys.exit(3)
    directory = json.loads(config)["memory"]
    if directory:
        path = Path(directory)
        if not any(p.is_symlink() for p in (path.parent.parent, path.parent, path)) and path.is_dir():
            return path
    return None


def regular(path):
    return not path.is_symlink() and path.is_file()


LIST_FIELDS = ("tags", "links", "paths")
LIST_ITEM = re.compile(r'''("(?:[^"\\]|\\.)*"\s*|'(?:[^']|'')*'\s*|[^"',\[\]{}]+)(?:,\s*|$)''')


def inline_list(raw):
    if raw.endswith(","):
        raise ValueError("trailing comma")
    items = []
    pos = 0
    while pos < len(raw):
        match = LIST_ITEM.match(raw, pos)
        if not match:
            raise ValueError("invalid inline list")
        items.append(scalar(match[1].strip()))
        pos = match.end()
    return items


def front_matter(path):
    """Flat fields, with inline or block lists of strings for tags, links and paths."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines[:1] != ["---"]:
        raise ValueError("missing front matter")
    end = lines.index("---", 1)
    fields = {}
    pending = None
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if pending and line.lstrip().startswith("- "):
            fields[pending].append(scalar(line.lstrip()[2:].strip()))
            continue
        key, sep, raw = line.partition(":")
        if not sep or not re.fullmatch(r"[a-z][a-z0-9_-]*", key) or key in fields:
            raise ValueError("invalid or duplicate field")
        raw = raw.strip()
        pending = None
        if key in LIST_FIELDS:
            if not raw:
                fields[key] = []
                pending = key
            elif raw.startswith("[") and raw.endswith("]"):
                fields[key] = inline_list(raw[1:-1].strip())
            else:
                raise ValueError("expected a list")
        else:
            fields[key] = scalar(raw)
    if any(not all(fields.get(k, [])) for k in LIST_FIELDS):
        raise ValueError("empty list item")
    for key in ("date", "first", "last"):
        if key in fields and date.fromisoformat(fields[key]).isoformat() != fields[key]:
            raise ValueError(f"{key} must use YYYY-MM-DD")
    return fields, "\n".join(lines[end + 1:]).strip()


def scalar(value):
    if value.startswith('"'):
        return json.loads(value)
    if value.startswith("'") and value.endswith("'") and len(value) >= 2:
        return value[1:-1].replace("''", "'")
    if value.startswith(("'", "[", "{", "!", "&", "*", "|", ">")):
        raise ValueError("invalid scalar")
    return value


def matches(pattern, parts):
    # Positions still reachable in this path. A double star consumes zero or more segments.
    positions = {0}
    for token in pattern.split("/"):
        if not positions:
            return False
        if token == "**":
            positions = range(min(positions), len(parts) + 1)
        else:
            positions = {i + 1 for i in positions if i < len(parts) and fnmatchcase(parts[i], token)}
    return len(parts) in positions


def note(path, repo, kind):
    fields, body = front_matter(path)
    count = fields.get("seen", "1")
    if not count.isdecimal():
        raise ValueError("invalid seen")
    seen = int(count)
    if kind == "rules":
        if not fields.get("rule"):
            raise ValueError("missing rule")
        status = "confirmed" if seen >= 2 else "observed"
        if fields.get("promoted", "").startswith("adorno"):
            status = "applied"
        details = re.split(r"(?m)^## Occurrences[ \t]*$", body, maxsplit=1)[0].strip()
        body = (fields["rule"] + "\n\n" + details).strip()
    else:
        status = fields.get("status")
        if not status or not fields.get("date") or not body:
            raise ValueError("incomplete decision")
    entry = dict(id=f"{repo}/{kind}#{path.stem}", file=str(path), text=body, status=status,
                 seen=seen, last=fields.get("last", fields.get("date")), links=fields.get("links", []))
    if kind == "rules" and fields.get("severity") in ("blocker", "major", "minor", "question"):
        entry["severity"] = fields["severity"]
    return fields, entry


def recall(root, repo, paths, args):
    always = [str(root / name) for name in ("principles.md", "architecture.md") if regular(root / name)]
    parts = [path.split("/") for path in paths]
    tags = {tag.strip() for tag in args.tags.split(",") if tag.strip()}
    tags.update(segment for path in parts for segment in path)
    result = dict(memory=str(root), always=always)
    limits = {"applied": None, "confirmed": 10, "observed": 5, "decisions": 5}
    groups = {name: [] for name in limits}
    revisit = set()
    bad = 0
    for kind in ("rules", "decisions"):
        directory = root / kind
        if directory.is_symlink() or not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            if not regular(path):
                continue
            try:
                fields, entry = note(path, repo, kind)
            except ValueError:
                bad += 1
                continue
            if tags.isdisjoint(fields.get("tags", [])) and not any(
                    matches(pattern, p) for pattern in fields.get("paths", []) for p in parts):
                continue
            groups[entry["status"] if kind == "rules" else kind].append(entry)
            if kind == "decisions" and "revisit" in fields:
                revisit.add(entry["id"])
    truncated = False
    if args.purpose == "plan":
        groups = {"decisions": groups["decisions"], **groups}
    for group, entries in groups.items():
        entries.sort(key=lambda e: (e["seen"], e["last"] or ""), reverse=True)
        limit = limits[group]
        if limit is not None and args.limit is not None:
            limit = args.limit
        result[group] = entries[:limit]
        truncated |= len(result[group]) < len(entries)
    result["revisit_due"] = [entry for entry in result["decisions"] if entry["id"] in revisit]
    return dict(result, truncated=truncated, bad_notes=bad)


def checks(root, repo):
    items = []
    counts = {}
    for name in ("pre-pr-checklist", "review-radar"):
        path = root / (name + ".md")
        if not regular(path):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            item = re.match(r"(?:[-*+] |\d+\. )\s*(?:\[[ xX]\]\s*)?", text)
            if item:
                text = text[item.end():]
            elif name == "pre-pr-checklist":
                continue
            seen = re.search(r"\s+\(seen:\s*(\d+)\)$", text)
            if seen:
                text = text[:seen.start()]
            if text:
                # Moving an item or changing its count should not change its ID.
                key = f"{repo}/{name}#" + hashlib.sha256(text.encode()).hexdigest()[:12]
                counts[key] = counts.get(key, 0) + 1
                suffix = f"-{counts[key]}" if counts[key] > 1 else ""
                items.append(dict(id=key + suffix, text=text, seen=int(seen[1]) if seen else 1))
    return items


def main():
    parser = argparse.ArgumentParser(prog=sys.argv[1], allow_abbrev=False)
    parser.add_argument("repo")
    check = sys.argv[1] == "repo-check"
    if check:
        parser.add_argument("--diff", required=True)
    else:
        source = parser.add_mutually_exclusive_group()
        source.add_argument("--paths", nargs="+")
        source.add_argument("--paths-json", action="store_true")
        source.add_argument("--diff")
        parser.add_argument("--tags", default="")
        parser.add_argument("--for", dest="purpose", choices=("build", "review", "plan"), default="build")
        parser.add_argument("--limit", type=int)
    args = parser.parse_args(sys.argv[2:])
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", args.repo) or {".", ".."}.intersection(args.repo.split("/")):
        parser.error("expected owner/repo")
    if not check and args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if args.diff is not None and (not args.diff or args.diff.startswith("-")):
        parser.error("invalid base")
    root = memory_dir(args.repo)
    if root is None:
        return [] if check else {"memory": None}
    repo = args.repo.split("/")[1]
    paths = []
    if not check and args.paths_json:
        try:
            paths = json.load(sys.stdin)
        except ValueError:
            parser.error("--paths-json expects a JSON array on stdin")
        if not isinstance(paths, list) or not all(isinstance(p, str) and p for p in paths):
            parser.error("--paths-json expects repo-relative paths")
    elif args.diff:
        diff = subprocess.run(["git", "diff", "--no-ext-diff", "--no-textconv", "--no-relative", "--no-renames",
                               "--name-only", "-z", args.diff + "...HEAD", "--"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if diff.returncode:
            parser.error("cannot diff BASE...HEAD in this worktree")
        if check:
            return checks(root, repo)
        paths = diff.stdout.decode("utf-8", "surrogateescape").split("\0")[:-1]
    return recall(root, repo, args.paths or paths, args)


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"{sys.argv[1]}: {error}")
