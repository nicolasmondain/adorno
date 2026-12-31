"""Read the documented subset of repo notes. No GitHub calls, sync or writes."""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from fnmatch import fnmatchcase
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def config(repo):
    """The repo's resolved settings (resolve.jq on the registry), or None when no scope of it declares the repo."""
    # Use repo-conf's resolver directly. repo-conf itself may fetch a missing default branch.
    github = Path(__file__).absolute().parents[2] / "adorno-github"
    registry = Path.home() / ".adorno/registry.json"
    if not registry.is_file():
        registry = github / "repos.json"
    out = subprocess.check_output(["jq", "--arg", "r", repo, "-f", github / "scripts/resolve.jq", registry])
    return json.loads(out) if out.strip() else None


def memory_dir(repo, conf=None):
    conf = config(repo) if conf is None else conf
    if conf is None:
        print(f"{repo} is not registered", file=sys.stderr)
        sys.exit(3)
    directory = conf["memory"]
    if directory:
        path = Path(directory)
        if not any(p.is_symlink() for p in (path.parent.parent, path.parent, path)) and path.is_dir():
            return path
    return None


# Who serves a model, and whether the repo's `models.memory_providers` lets it read the repo's memory: the twin of
# `_lib.sh` › model_provider, both tested on tests/fixtures/memory-providers.json. A tier, a native model id and a
# `claude` runner without `base_url` are anthropic (its own endpoint: a `provider:` there is ignored); a `codex`
# runner is openai; a runner calling api.anthropic.com, api.openai.com or api.deepseek.com is that provider; else the
# `provider:` it declares, a declaration and never a check; anything else is unknown. `models.external: false` wins:
# nothing leaves, whatever the list. No list at all allows nobody.
OFFICIAL_PROVIDERS = {"api.anthropic.com": "anthropic", "api.openai.com": "openai", "api.deepseek.com": "deepseek"}
NATIVE_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")


def model_provider(name, conf):
    """(provider, allowed, reason) for the model NAME designates — a runner of models.runners, a tier or a native
    model id — read from the repo's resolved config CONF. reason says why not, and is None when allowed."""
    models = conf.get("models") or {}
    runner = (models.get("runners") or {}).get(name)
    if isinstance(runner, dict):
        base_url = runner.get("base_url") or ""
        host = re.sub(r"^https?://([^/:]+).*$", r"\1", base_url).lower()
        if runner.get("cli") == "codex":
            provider = "openai"
        elif not base_url:
            provider = "anthropic" if runner.get("cli") == "claude" else None
        else:
            provider = OFFICIAL_PROVIDERS.get(host) or runner.get("provider") or None
    elif NATIVE_MODEL_ID.fullmatch(name):
        provider = "anthropic"
    else:
        provider = None
    if models.get("external") is False:
        return provider, False, "models.external is false"
    if not provider:
        return None, False, f"the provider of {name} is unknown"
    if provider not in (models.get("memory_providers") or []):
        return provider, False, f"provider {provider} is not in models.memory_providers"
    return provider, True, None


def vault_reason(conf):
    """Why the forced model (ADORNO_FORCE_MODEL, a run started by run-model) may not read this repo's vault: the
    provider rule above, on the repo's resolved config CONF. None when it may, and outside a forced run."""
    forced = os.environ.get("ADORNO_FORCE_MODEL", "")
    return model_provider(forced, conf)[2] if forced else None


STALE_DAYS = 90
# A folder holding a large part of the repo says nothing about a change. Small repos keep all their tags.
BROAD_SHARE, BROAD_FILES = 0.10, 100
# One radar line, in the only format repo-note writes. The counters close the line.
RADAR = re.compile(r"(?P<text>.+?)(?P<refs> — refs: .+?)?(?:\s+\(seen:\s*(?P<seen>\d+)\))?"
                   r"(?:\s+\(last:\s*(?P<last>\d{4}-\d\d-\d\d)\))?")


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
    for key in ("date", "first", "last", "verified"):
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


def stale(fields):
    """No dated sighting, check nor owner promotion within STALE_DAYS. An undated rule cannot prove its age.
    A check never renews an applied rule: it holds PRs, so only its owner does."""
    promoted = re.fullmatch(r"adorno \((\d{4}-\d\d-\d\d)\)", fields.get("promoted", ""))
    checked = None if fields.get("promoted", "").startswith("adorno") else fields.get("verified")
    known = [day for day in (fields.get("last"), checked, promoted and promoted[1]) if day]
    limit = datetime.now(timezone.utc).date() - timedelta(days=STALE_DAYS)
    return not known or max(known) < limit.isoformat()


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
    if kind == "rules":
        entry["stale"] = stale(fields)
        if "verified" in fields:
            entry["verified"] = fields["verified"]
        if fields.get("severity") in ("blocker", "major", "minor", "question"):
            entry["severity"] = fields["severity"]
    return fields, entry


def broad_segments(segments):
    """The requested path segments that cover too much of the current worktree to select a note."""
    listed = subprocess.run(["git", "ls-files", "-z", "--full-name", ":/"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    files = listed.stdout.decode("utf-8", "surrogateescape").split("\0")[:-1]
    counts = Counter(segment for name in files for segment in segments.intersection(name.split("/")))
    return {s for s, n in counts.items() if n >= BROAD_FILES and n > BROAD_SHARE * len(files)}


def successors(decisions):
    """{replaced ID: current entry}. A chain ends at its last decision. A cycle replaces nothing."""
    direct = {}
    for fields, entry in decisions:
        slug = fields.get("supersedes", "").removesuffix(".md")
        if slug and entry["status"] not in ("proposed", "rejected"):
            direct[entry["id"].partition("#")[0] + "#" + slug] = entry
    current = {}
    for old, entry in direct.items():
        seen = {old}
        while entry["id"] in direct and entry["id"] not in seen:
            seen.add(entry["id"])
            entry = direct[entry["id"]]
        if entry["id"] not in seen:
            current[old] = entry
    return current


def recall(root, repo, paths, args):
    # The map of the repo helps to plan and build. A reviewer reads the code itself.
    names = ("principles.md",) if args.purpose == "review" else ("principles.md", "architecture.md")
    always = [str(root / name) for name in names if regular(root / name)]
    parts = [path.split("/") for path in paths]
    tags = {tag.strip() for tag in args.tags.split(",") if tag.strip()}
    segments = {segment for path in parts for segment in path}
    ignored = broad_segments(segments) - tags if segments else set()
    tags |= segments - ignored
    result = dict(memory=str(root), always=always)
    limits = {"applied": None, "confirmed": 10, "observed": 5, "decisions": 5}
    groups = {name: [] for name in limits}
    ranks, revisit, used = {}, set(), set()
    bad = 0
    for kind in ("rules", "decisions"):
        directory = root / kind
        if directory.is_symlink() or not directory.is_dir():
            continue
        notes = []
        for path in sorted(directory.glob("*.md")):
            if not regular(path):
                continue
            try:
                notes.append(note(path, repo, kind))
            except ValueError:
                bad += 1
        rarity = Counter(tag for fields, _ in notes for tag in set(fields.get("tags", [])))
        current = successors(notes) if kind == "decisions" else {}
        revisit.update(entry["id"] for fields, entry in notes if kind == "decisions" and "revisit" in fields)
        for fields, entry in notes:
            used.update(ignored.intersection(fields.get("tags", [])))
            why = dict(paths=[p for p in fields.get("paths", []) if any(matches(p, path) for path in parts)],
                       tags=sorted(tags.intersection(fields.get("tags", []))))
            if not any(why.values()):
                continue
            # The most specific reason first: a path, then the rarest tag among this repo's notes.
            rank = (bool(why["paths"]), -min((rarity[tag] for tag in why["tags"]), default=0))
            entry = current.get(entry["id"], entry)
            if entry["id"] in ranks:  # Several matches can lead to the same current decision.
                ranks[entry["id"]] = max(ranks[entry["id"]], rank)
                continue
            ranks[entry["id"]] = rank
            entry["why"] = {key: value for key, value in why.items() if value}
            groups[entry["status"] if kind == "rules" else kind].append(entry)
    truncated = False
    if args.purpose == "plan":
        groups = {"decisions": groups["decisions"], **groups}
    for group, entries in groups.items():
        entries.sort(key=lambda e: (ranks[e["id"]], e["seen"], e["last"] or ""), reverse=True)
        limit = limits[group]
        if limit is not None and args.limit is not None:
            limit = args.limit
        result[group] = entries[:limit]
        truncated |= len(result[group]) < len(entries)
    result["revisit_due"] = [entry for entry in result["decisions"] if entry["id"] in revisit]
    return dict(result, truncated=truncated, bad_notes=bad, ignored_tags=sorted(used))


def checks(root, repo):
    items = []
    counts = {}
    for name in ("pre-pr-checklist", "review-radar"):
        path = root / (name + ".md")
        if not regular(path):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            item = re.match(r"(?:[-*+] |\d+\. )\s*(?:\[[ xX]\]\s*)?", text)
            if not item or item.end() == len(text):
                continue
            parsed = RADAR.fullmatch(text[item.end():])
            text = parsed["text"]
            # Moving an item, changing its count or adding a reference should not change its ID.
            key = f"{repo}/{name}#" + hashlib.sha256(text.encode()).hexdigest()[:12]
            counts[key] = counts.get(key, 0) + 1
            suffix = f"-{counts[key]}" if counts[key] > 1 else ""
            items.append(dict(id=key + suffix, text=text, seen=int(parsed["seen"] or 1)))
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
    conf = config(args.repo)
    # shortcut: repo-check (the reviewers' checklist) reads the same vault and is not gated; gate it if the rule
    # is extended to it
    reason = vault_reason(conf) if conf is not None and not check else None
    if reason:
        # A forced run reads the vault only on a provider the repo's models.memory_providers allows: no vault read.
        return {"memory": None, "reason": reason}
    root = memory_dir(args.repo, conf)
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
