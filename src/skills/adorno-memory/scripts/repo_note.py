"""Write one change to the configured repository memory, with a private receipt for run-end."""
import argparse
from datetime import date, datetime, timedelta, timezone
from difflib import unified_diff
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "adorno-journal" / "scripts"))
from journal import session_id  # noqa: E402
from memory_lib import checks, note, regular

HOME = Path.home() / ".adorno"
SKILLS = Path(__file__).resolve().parents[2]
TODAY = datetime.now(timezone.utc).date().isoformat()
LEARN = "workflow:repo:learn"
CANDIDATES = SKILLS / "adorno-learn/scripts"
EVIDENCE = re.compile(r"([^:]+):([1-9][0-9]{0,8})(?:-([1-9][0-9]{0,8}))?")
LINK = re.compile(r"https?://[^\s<>\x00-\x1f\x7f]+")
INDEXES = {folder: folder + "-index" for folder in ("rules", "decisions", "feedbacks")}
RADARS = ("review-radar.md", "review-radar-archive.md")
LEADING = re.compile(r"(?m)^([-*+] )\(seen: (\d+), last: (\d{4}-\d\d-\d\d)\) (.*\S)[^\S\r\n]*(\r?)$")


def refuse(reason, code=4):
    print("repo-note:", reason, file=sys.stderr)
    sys.exit(code)


def git(directory, *args, check=True, raw=False, stdin=None):
    output = subprocess.run(["git", "-C", directory, "-c", "core.hooksPath=/dev/null", "--literal-pathspecs", *args],
                            check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=not raw, input=stdin).stdout
    return output if raw else output.rstrip("\n")


def untrusted(workspace):
    directory = git(workspace, "rev-parse", "--absolute-git-dir", check=False)
    return directory and os.path.lexists(Path(directory) / "adorno-untrusted")


def active_run(args):
    runs = []
    for path in (HOME / "runs/active").glob("*.json"):
        if not regular(path) or path.name.startswith("."):
            continue
        run = json.loads(path.read_text())
        if run["expires"] > time.time() and run["session"] == session_id():
            runs.append(run)
    if not args.repo:
        learning = [r for r in runs if r["workflow"] == LEARN and (not args.run or r["id"] == args.run)]
        if len(learning) != 1 or len(learning[0]["repos"]) != 1:
            refuse("expected one active repository learning run in this session", 5)
        args.repo = learning[0]["repos"][0]
        args.run = learning[0]["id"]
    runs = [r for r in runs if args.repo.lower() in map(str.lower, r["repos"])]
    if os.getenv("ADORNO_DRY_RUN") == "1" or any(r["dry_run"] or r["mode"] == "report" for r in runs):
        return None
    selected = [r for r in runs if not args.run or args.run == r["id"]]
    if len(selected) != 1:
        refuse("expected one active run for this repo and session, use --run ID when several apply", 5)
    run = selected[0]
    if args.verb not in ("seen", "propose", "verify"):
        if run["workflow"] != LEARN or run["mode"] != "auto":
            refuse("this change requires workflow:repo:learn")
        if len(run["repos"]) != 1:
            refuse("expected one repository in the learning run")
    args.repo = next(repo for repo in run["repos"] if repo.lower() == args.repo.lower())
    if run.get("untrusted") or untrusted(".") or untrusted(run["dir"]):
        return None
    run_check = SKILLS / "adorno-github/scripts/run-check"
    if args.verb == "verify":
        # A check quotes code read in the current folder: it must be a checkout of this repository.
        origin = subprocess.run([run_check, "--dir", ".", "L0"], stdout=subprocess.PIPE)
        if origin.returncode or json.loads(origin.stdout)["repo"].lower() != args.repo.lower():
            refuse(f"expected a checkout of {args.repo}", 2)
    result = subprocess.run([run_check, args.repo, "L2"], stdout=subprocess.DEVNULL)
    if result.returncode:
        sys.exit(result.returncode)
    return run


def configuration(repo):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", repo) or {".", ".."}.intersection(repo.split("/")):
        refuse("expected owner/repo", 2)
    registry = HOME / "registry.json"
    resolver = SKILLS / "adorno-github/scripts/resolve.jq"
    data = subprocess.check_output(["jq", "--arg", "r", repo, "-f", resolver, registry])
    config = json.loads(data or b"{}")
    if config.get("implicit") or not config.get("memory"):
        refuse("expected a registered repo with memory configured", 3)
    owner = json.loads(registry.read_bytes())["defaults"]["owner"]
    vault = Path(owner["memory"])
    root = Path(config["memory"])
    if root.parent != vault / "repos" or any(p.is_symlink() for p in (vault, vault / ".git", root.parent, root)):
        refuse("unsafe memory directory")
    return vault, root, owner.get("memory_branch", "memory")


def branch_check(vault, branch):
    top = git(vault, "rev-parse", "--show-toplevel", check=False)
    if not top or not vault.samefile(top) or git(vault, "symbolic-ref", "-q", "HEAD", check=False) != "refs/heads/" + branch:
        refuse("check out owner.memory_branch in the configured vault first", 3)


def edited(vault, names):
    return (git(vault, "--no-optional-locks", "status", "--porcelain", "--ignored", "--untracked-files=all", "--", *names)
            or any(not row.startswith("H ") for row in git(vault, "ls-files", "-v", "--", *names).splitlines()))


def clean_targets(vault, names):
    if edited(vault, names):
        refuse("a target path has local changes")


def commit(vault, branch, changes, message, expected=None):
    """Only clean target paths. Leave the owner's index and worktree outside this pathspec alone."""
    names = [str(p.relative_to(vault)) for p in changes]
    clean_targets(vault, names)
    branch_check(vault, branch)
    if expected is None:
        originals = {p: p.read_bytes() if p.exists() else None for p in changes}
    else:
        originals = {p: migration_bytes(vault, p) for p in changes}
        if originals != expected:
            refuse("migration targets changed after review")
    try:
        deletes = []
        for path, content in changes.items():
            if content is None:
                deletes.append(str(path.relative_to(vault)))
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
        if deletes:
            git(vault, "rm", "--", *deletes)
        created = [str(p.relative_to(vault)) for p in changes if originals[p] is None]
        if created:
            git(vault, "add", "--", *created)
        git(vault, "commit", "--only", "-m", message, "--", *names)
    except (OSError, subprocess.CalledProcessError):
        git(vault, "restore", "--staged", "--", *names, check=False)
        for path, content in originals.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)  # git rm may have removed the last entry.
                path.write_bytes(content)
        raise
    return git(vault, "rev-parse", "HEAD")


def valid_slug(slug):
    return isinstance(slug, str) and re.fullmatch(r"[\w.-]+", slug) and slug not in (".", "..")


def rule_path(root, repo, identifier):
    slug = identifier.removeprefix(repo + "/rules#")
    if not valid_slug(slug):
        refuse("expected a rule ID for this repository", 2)
    path = root / "rules" / (slug + ".md")
    if path.parent.is_symlink() or not regular(path) or path.stat().st_nlink != 1:
        refuse("missing or unsafe rule")
    return path


def readable_rules(root, repo):
    """(path, fields, entry) of each rule of this repository, links and malformed notes left out."""
    rules = root / "rules"
    if rules.is_symlink():
        refuse("unsafe rules folder")
    for path in sorted(rules.glob("*.md")):
        if not regular(path) or path.stat().st_nlink != 1:
            continue
        try:
            fields, entry = note(path, repo, "rules")
        except ValueError:
            continue
        yield path, fields, entry


def update(path, fields, text=None):
    """Keep unknown front matter, comments and body intact when replacing a field."""
    lines = (path.read_text(encoding="utf-8") if text is None else text).splitlines(keepends=True)
    newline = lines[0][3:]
    end = next(i for i in range(1, len(lines)) if lines[i].rstrip("\r\n") == "---")
    kept = []
    replacing = False
    for line in lines[1:end]:
        if line.strip() and not line.lstrip().startswith("#"):
            if not line.lstrip().startswith("- "):
                replacing = line.partition(":")[0] in fields
            if replacing:
                continue
        kept.append(line)
    values = [f"{k}: {json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v}{newline}"
              for k, v in fields.items() if v is not None]
    return "".join(lines[:1] + kept + values + lines[end:])


def manifest(filename):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            refuse("duplicate manifest key", 2)
        return obj

    try:
        batch = json.loads(Path(filename).read_text(encoding="utf-8"), object_pairs_hook=unique)
        json.dumps(batch, ensure_ascii=False).encode("utf-8")  # Reject unpaired Unicode escapes before writing.
    except (ValueError, RecursionError):
        refuse("expected a UTF-8 JSON manifest", 2)
    if not isinstance(batch, dict) or batch.keys() - {"rules", "decisions", "radar", "remove_indexes"}:
        refuse("expected a manifest with rules, decisions, radar or remove_indexes", 2)
    if not all(isinstance(batch.get(key, False), bool) for key in ("radar", "remove_indexes")) or not any(batch.values()):
        refuse("expected a nonempty selection, a boolean radar and a boolean remove_indexes", 2)
    for folder, kind in (("rules", list), ("decisions", dict)):
        if folder not in batch:
            continue
        if not isinstance(batch[folder], kind) or not batch[folder]:
            refuse(f"expected a nonempty {folder} selection", 2)
        if any(not valid_slug(s) or s.lower() == INDEXES[folder] for s in batch[folder]):
            refuse("expected note slugs, excluding legacy indexes", 2)
    for tags in batch.get("decisions", {}).values():
        if not isinstance(tags, list) or not tags or not all(
                isinstance(t, str) and t.strip() and len(t.strip().splitlines()) == 1 for t in tags):
            refuse("expected nonempty single-line topic tags", 2)
    return batch


def missing_pulls(text, repo, links):
    """Only explicit evidence in the rule body. A review or comment URL already covers that PR."""
    base = f"github.com/{repo}/pull/"
    end = r"""(?=$|[\s)}>"'`]|\](?!\()|[.,;:!?](?:\s|$))"""
    url = rf"https?://{re.escape(base)}([1-9][0-9]*)(?=[/?#]|{end})"
    label = rf"(?:PR|pull[ \t]+request)[ \t]*#([1-9][0-9]*){end}"
    destination = re.compile(r"\]?(?:\s*[:=-])?(?:\s*\()?\s*<?https?://", re.I)
    github = re.compile(r"https?://(github\.com/[\w.-]+/[\w.-]+/(?:pull|issues)/)([1-9][0-9]*)\b", re.I)
    reference = re.compile(r"""(?<![^\s(<\[{"'`])""" + rf"(?:{url}|{label})", re.I)
    known = {m[1] for link in links if (m := re.match(url, link, re.I))}
    lines = text.splitlines()
    occurrences = False
    fence = None
    for line in lines[lines.index("---", 1) + 1:]:
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            if fence is None:
                fence = marker[1]
            elif marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = None
            continue
        if fence:
            continue
        if re.match(r"^ {0,3}#{1,2}(?:\s|$)", line):
            occurrences = line.strip() == "## Occurrences"
        if occurrences:
            # A bare label is ambiguous if the same line assigns its number to another PR or an issue.
            ambiguous = {m[2] for m in github.finditer(line) if m[1].lower() != base.lower()}
            for match in reference.finditer(line):
                if match[2] and (match[2] in ambiguous or destination.match(line, match.end())):
                    continue
                number = match[1] or match[2]
                if number not in known:
                    known.add(number)
                    yield "https://" + base + number


def index_links(root):
    folders = {}
    for folder, slug in INDEXES.items():
        name = f"{folder}/{slug}"
        for target in (slug, name, f"{root.name}/{name}", f"repos/{root.name}/{name}"):
            folders[target] = f"`{folder}/`"
    targets = "|".join(map(re.escape, folders))
    pattern = re.compile(rf"\[\[({targets})(?:\.md)?(?:[#|][^\[\]\r\n]*)?\]\]")

    def repair(text):
        start = 0
        if re.match(r"\ufeff?---[\r\n]", text):
            end = re.search(r"(?<=[\r\n])---(?=[\r\n]|\Z)", text)
            if not end:
                return text
            start = end.end()
        return text[:start] + pattern.sub(lambda m: folders[m[1]], text[start:])

    return repair


def tracked_links(vault, root, repair):
    """A local draft or deletion can hide an index link that would remain in the scoped commit."""
    prefix = str(root.relative_to(vault))
    changed = git(vault, "--no-optional-locks", "diff", "--no-ext-diff", "--no-renames", "--name-only",
                  "-z", "HEAD", "--", prefix)
    dirty = set(changed.split("\0"))
    # Git diff can omit assume-unchanged and skip-worktree paths.
    flags = git(vault, "ls-files", "-v", "-z", "--", prefix)
    dirty.update(row[2:] for row in flags.split("\0") if not row.startswith("H "))
    if not any(name.endswith(".md") for name in dirty):
        return
    tree = git(vault, "ls-tree", "-r", "-z", "HEAD", "--", prefix)
    blobs = {}
    for row in tree.split("\0")[:-1]:
        info, name = row.split("\t", 1)
        if name in dirty and name.endswith(".md") and info.startswith("100"):
            blobs[vault / name] = info.split()[-1]
    if not blobs:
        return
    ids = "".join(sha + "\n" for sha in blobs.values()).encode()
    stream = io.BytesIO(git(vault, "cat-file", "--batch", raw=True, stdin=ids))
    for path in blobs:
        size = int(stream.readline().split()[-1])
        text = stream.read(size).decode("utf-8")
        stream.read(1)  # Git terminates each blob with LF.
        if repair(text) != text:
            yield path


def migration_bytes(vault, path):
    if (any((vault / parent).is_symlink() for parent in reversed(path.relative_to(vault).parents))
            or not regular(path) or path.stat().st_nlink != 1):
        refuse("missing or unsafe migration target")
    return path.read_bytes()


def migration_diff(name, before, after):
    if after is None and not before:
        return f"--- a/{name}\n+++ /dev/null\n"
    diff = unified_diff(before.splitlines(True), (after or "").splitlines(True),
                        "a/" + name, "/dev/null" if after is None else "b/" + name)
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in diff)


def migrate(args, vault, root, branch):
    branch_check(vault, branch)
    repo = args.repo.lower()
    batch = args.manifest
    decisions = batch.get("decisions", {})
    selected = {root / "decisions" / (slug + ".md") for slug in decisions}
    selected.update(root / "rules" / (slug + ".md") for slug in batch.get("rules", []))
    radars = {root / name for name in RADARS if os.path.lexists(root / name)} if batch.get("radar") else set()
    paths = selected | radars
    indexes = set()
    if batch.get("remove_indexes"):
        indexes = {root / folder / (slug + ".md") for folder, slug in INDEXES.items()}
        repair = index_links(root)
        if root.exists():
            for directory, dirs, files in os.walk(root, onerror=lambda e: refuse(str(e), 1)):
                dirs[:] = [d for d in dirs if d != ".git"]
                paths.update(Path(directory) / f for f in files if f.endswith(".md"))
        for path in indexes:
            if path.parent.is_symlink() or path.is_symlink() or path.exists() and path not in paths:
                refuse("unsafe legacy index")

    edits, changes, review, originals = {}, [], [], {}
    for path in sorted(paths, key=str):
        name = str(path.relative_to(root))
        raw = migration_bytes(vault, path)
        try:
            before = after = raw.decode("utf-8")
            if path in indexes:
                if before.lstrip("\ufeff \r\n\t").splitlines()[:1] == ["---"]:
                    refuse("refusing to delete an index with note front matter")
                after = None
            elif path in selected:
                kind = path.parent.name
                fields, _ = note(path, root.name, kind)
                key = "tags" if kind == "decisions" else "links"
                current = fields.get(key, [])
                if kind == "decisions":
                    additions = [t for t in dict.fromkeys(t.strip() for t in decisions[path.stem]) if t not in current]
                else:
                    additions = list(missing_pulls(before, repo, current))
                if additions:
                    after = update(path, {key: current + additions}, before)
                    after.encode("utf-8")
            elif path in radars:
                after = LEADING.sub(r"\1\4 (seen: \2) (last: \3)\5", before)
        except ValueError:
            refuse(f"malformed migration target: {name}")
        if indexes and after is not None:
            after = repair(after)
        if before == after:
            continue
        originals[path] = raw
        edits[path] = after
        review.append((name, before, after))
        changes.append(dict(path=name, action="delete" if after is None else "edit",
                            diff=migration_diff(name, before, after)))

    # Check even absent indexes and unchanged selections, including local removals or staged edits.
    targets = selected | radars | indexes | edits.keys()
    if indexes:
        targets.update(tracked_links(vault, root, repair))
    clean_targets(vault, [str(p.relative_to(vault)) for p in targets])
    payload = json.dumps([repo, str(root), branch, batch, review], sort_keys=True)
    fingerprint = hashlib.sha256(payload.encode()).hexdigest()
    if args.apply and edits and args.apply != fingerprint:
        refuse("migration changed since preview, review a fresh preview")
    return edits, dict(id=repo, changed=False, fingerprint=fingerprint, changes=changes), originals


def propose(args):
    digest = hashlib.sha256(json.dumps([args.repo.lower(), args.kind, args.text]).encode()).hexdigest()[:20]
    command = [CANDIDATES / "learn-note", "--key", "repo-" + digest, "--kind", "repo", "--target", args.repo,
               "--observation", "Repository " + args.kind, "--proposal", args.text, "--evidence", args.evidence,
               "--repo-kind", args.kind, "--tags", args.tags, "--from", args.author, "--path", args.path]
    if args.learn_diff:
        command.extend(["--learn-diff", "repo:" + args.repo.lower() + ":" + args.evidence])
    output = subprocess.check_output(command)
    return json.loads(output) if output else {"changed": False}


def radar_text(previous, line, links, day=TODAY):
    # Headings are outside the checklist, so evidence never becomes a new radar item.
    before, _, after = previous.partition("\n## Occurrences\n")
    evidence = "".join(f"### {day} {link}\n" for link in links)
    if after and not after.endswith("\n"):
        after += "\n"
    return before.rstrip() + line + "\n\n## Occurrences\n" + after + evidence


def radar_match(args, root):
    """Only reinforce a unique exact match. An ambiguous match remains a proposal."""
    path = root / "review-radar.md"
    if not regular(path) or path.stat().st_nlink != 1:
        return None
    found = [c for c in checks(root, args.repo.split("/")[1])
             if "/review-radar#" in c["id"] and c["text"] == args.text]
    if len(found) != 1:
        return None
    item = found[0]
    text = path.read_text()
    if any(line.endswith(" " + args.evidence) for line in text.splitlines()):
        return {}, item
    before = re.compile(r"(?m)^([^\S\n]*(?:[-*+] |\d+\. )[^\S\n]*(?:\[[ xX]\][^\S\n]*)?" + re.escape(args.text)
                        + r"(?: — refs: [^\n]+?)?)(?:[^\S\n]+\(seen:[^\S\n]*\d+\))?"
                        + r"([^\S\n]+\(last:[^\S\n]*[\d-]+\))?[^\S\n]*$")
    item["seen"] += 1
    text, count = before.subn(lambda m: f"{m[1]} (seen: {item['seen']})" + (f" (last: {TODAY})" if m[2] else ""), text)
    if count != 1:
        return None
    return {path: radar_text(text, "", [args.evidence])}, item


def candidate_text(point, text, previous, day, supersedes=None):
    kind = point["repo_kind"]
    if kind == "radar":
        line = f"\n- {text} (seen: {point['seen']})"
        # Match the original read_text rendering for both worktree and parent bytes.
        prior = previous.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        return radar_text(prior, line, point["evidence"], day)
    fields = dict(tags=point["tags"], paths=point["paths"], seen=point["seen"], first=point["first"][:10],
                  last=point["last"][:10], links=point["evidence"])
    if kind == "rule":
        fields["rule"] = text
    elif kind == "decision":
        fields.update(date=day, status="accepted")
        if supersedes:
            fields["supersedes"] = supersedes
    else:
        fields.update(feedback=text)
        fields["from"] = point["from"] or "unknown"
    content = "---\n" + "".join(f"{key}: {json.dumps(value, ensure_ascii=False)}\n" for key, value in fields.items()) + "---\n"
    if kind == "decision":
        content += text + "\n"
    return content


def apply(args, root):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", args.key):
        refuse("invalid candidate key", 2)
    points = json.loads(subprocess.check_output([CANDIDATES / "learn-list", "--repo", args.repo, "--key", args.key]))
    if len(points) != 1:
        refuse("expected an open candidate for this repository")
    point = points[0]
    kind, text = point["repo_kind"], args.text or point["proposal"]
    if not text.strip() or len(text.splitlines()) != 1 or text != text.rstrip("\r\n"):
        refuse("expected a single line of approved text")
    if not isinstance(point["evidence"], list) or not point["evidence"] or not all(
            isinstance(link, str) and LINK.fullmatch(link) for link in point["evidence"]):
        refuse("expected one link per item of repository evidence")
    supersedes = None
    if args.supersedes:
        supersedes = args.supersedes.removeprefix(root.name + "/decisions#")
        if kind != "decision" or not valid_slug(supersedes) or not regular(root / "decisions" / (supersedes + ".md")):
            refuse("--supersedes expects an existing decision of this repository, for a decision", 2)
    folder = {"rule": "rules", "decision": "decisions", "feedback": "feedbacks", "radar": ""}[kind]
    path = root / folder / (args.key + ".md") if folder else root / "review-radar.md"
    if path.parent.is_symlink() or path.is_symlink() or path.exists() and (not regular(path) or path.stat().st_nlink != 1):
        refuse("unsafe candidate file")
    previous = b"# Review radar\n"
    # A previous commit may have succeeded before learn-decide failed, even if later reverted.
    vault = root.parent.parent
    name = str(path.relative_to(vault))
    subject = f"adorno: apply {args.key}"
    head = git(vault, "rev-parse", "--verify", "HEAD", check=False)
    record = head and git(vault, "log", "-1", "--format=%H%n%ct%n%P%n%s", f"--grep=^{subject}$", head, "--", name)
    if record:
        clean_targets(vault, [name])
        sha, stamp, parents, message = record.split("\n", 3)
        day = datetime.fromtimestamp(int(stamp), timezone.utc).date().isoformat()
        if kind == "radar" and parents and git(vault, "ls-tree", f"{sha}^", "--", name):
            previous = git(vault, "cat-file", "blob", f"{sha}^:{name}", raw=True)
        expected = candidate_text(point, text, previous, day, supersedes).encode("utf-8")
        if (message != subject or not path.exists() or path.read_bytes() != expected
                or git(vault, "cat-file", "blob", f"{sha}:{name}", raw=True) != expected
                or git(vault, "cat-file", "blob", f"HEAD:{name}", raw=True) != expected):
            refuse("prior apply differs from this approval or the current note")
        return {}, {"id": args.key, "commit": sha}
    if path.exists():
        if kind != "radar" or any(c["text"] == text and "/review-radar#" in c["id"]
                                  for c in checks(root, args.repo.split("/")[1])):
            refuse("note or radar line already exists")
        previous = path.read_bytes()
    return {path: candidate_text(point, text, previous, TODAY, supersedes)}, {"id": args.key}


def inventory(args, root, repo):
    cutoff = date.fromisoformat(TODAY) - timedelta(days=args.days)
    since = date.fromisoformat(args.since) if args.since else date.min
    promotions, lapsed, purged, changes = [], [], [], {}
    for path, fields, entry in readable_rules(root, repo):
        paths = fields.get("paths", [])
        if "promoted" in fields:
            if entry["status"] == "applied" and entry["stale"]:
                lapsed.append(dict(entry, paths=paths, severity=entry.get("severity", "major")))
            continue
        if entry["seen"] >= 3:
            promotions.append(dict(entry, paths=paths, severity="major"))
        last = fields.get("last")
        if (fields.get("seen") == "1" and last and fields.get("first", last) <= last
                and max(date.fromisoformat(max(last, fields.get("verified", last))), since) < cutoff):
            purged.append(entry["id"])
            changes[path] = None
    archive = root / "review-radar-archive.md"
    if regular(archive) and archive.stat().st_nlink == 1:
        lines = archive.read_text().splitlines(keepends=True)
        retained = []
        for n, line in enumerate(lines, 1):
            match = re.fullmatch(r"- (.+) \(seen: 1\) \(last: (\d{4}-\d\d-\d\d)\)", line.rstrip())
            if match and not re.search(r"\b(?:seen|last|promoted)\s*:", match[1], re.I):
                try:
                    if max(date.fromisoformat(match[2]), since) < cutoff:
                        purged.append(f"{repo}/review-radar-archive#{n}")
                        continue
                except ValueError:
                    pass  # An invalid date is never evidence for deletion.
            retained.append(line)
        if retained != lines:
            changes[archive] = "".join(retained)
    if args.verb == "list":
        # Counters at the start of a line are invisible to the readers and the purge.
        unrecognized = [f"{name}:{n}" for name in RADARS if regular(root / name)
                        for n, line in enumerate((root / name).read_text(encoding="utf-8").splitlines(), 1)
                        if re.match(r"[-*+] \(seen\b", line)]
        if unrecognized:
            print(f"repo-note: {len(unrecognized)} radar line(s) not recognized, preview migrate with radar: true",
                  file=sys.stderr)
        return {}, {"promotions": promotions, "stale_applied": lapsed, "purge": purged, "unrecognized": unrecognized}
    return changes, {"id": args.repo, "purged": purged}


def checklist(filename):
    """The `verified` list of a review file, or of a file of checks made by hand."""
    try:
        data = json.loads(Path(filename).read_text(encoding="utf-8"))
    except (ValueError, RecursionError):
        refuse("expected a UTF-8 JSON file", 2)
    entries = data.get("verified", []) if isinstance(data, dict) else None
    if not isinstance(entries, list):
        refuse("expected a JSON object with a verified list", 2)
    return entries


def past_day(value):
    if date.fromisoformat(value).isoformat() != value or value > TODAY:
        raise ValueError
    return value


def quotes_code(evidence):
    """path:line or path:start-end, whose lines exist at HEAD of the current checkout."""
    # shortcut: a line that the reviewed change itself adds is accepted, pass the diff base and refuse the lines it adds
    # or changes if a rule is ever dated from unmerged code.
    match = isinstance(evidence, str) and evidence.isprintable() and EVIDENCE.fullmatch(evidence)
    # Git reads a leading ./ or ../ from the current folder, not from the root.
    if not match or {"", ".", ".."}.intersection(match[1].split("/")):
        return False
    blob = git(".", "cat-file", "blob", "HEAD:" + match[1], check=False, raw=True)
    return int(match[2]) <= int(match[3] or match[2]) <= len(blob.splitlines())


def verify(args, vault, root, repo):
    """Date the rules whose evidence exists. A refused entry is reported and blocks no other."""
    rules = {entry["id"]: (path, fields) for path, fields, entry in readable_rules(root, repo)}
    changes, verified, skipped, accepted = {}, [], [], []
    for check in args.checks:
        rule, evidence = (check.get("rule"), check.get("evidence")) if isinstance(check, dict) else (None, None)
        if not isinstance(rule, str) or rule not in rules:
            skipped.append(dict(rule=rule, reason="unknown rule or malformed note"))
            continue
        if not quotes_code(evidence):
            skipped.append(dict(rule=rule, reason="expected path:line or path:start-end, present at HEAD"))
            continue
        accepted.append((rule, evidence))
        if rule not in verified:
            verified.append(rule)
    # Notes are read last, to narrow the window.
    # shortcut: an edit the owner commits between this read and commit() is overwritten (Git keeps it), compare HEAD
    # before writing if it ever happens.
    for rule in list(verified):
        path, fields = rules[rule]
        if fields.get("verified", "") >= args.date:
            continue
        if edited(vault, [str(path.relative_to(vault))]):
            verified.remove(rule)
            skipped.append(dict(rule=rule, reason="the note has local changes"))
            continue
        changes[path] = update(path, dict(verified=args.date), path.read_bytes().decode("utf-8"))
    message = [f"adorno: verify {args.repo}", ""] + [f"{rule} {proof}" for rule, proof in accepted
                                                       if rules[rule][0] in changes]
    return changes, dict(id=args.repo, verified=verified, skipped=skipped, message="\n".join(message))


def mutation(args, vault, root):
    repo = args.repo.split("/")[1]
    if args.verb in ("list", "purge"):
        return inventory(args, root, repo)
    if args.verb == "verify":
        return verify(args, vault, root, repo)
    if args.verb == "apply":
        return apply(args, root)
    path = rule_path(root, repo, args.id)
    fields, entry = note(path, repo, "rules")
    result = {"id": entry["id"], "seen": entry["seen"]}
    if args.verb == "drop":
        return {path: None}, result
    if args.verb == "promote":
        # The owner already accepted an applied rule: promoting it again only renews its date.
        if entry["status"] != "applied" and entry["seen"] < 3 and not args.force:
            refuse("promotion requires three sightings or --force")
        if not all(p.strip() and not p.startswith("/") and ".." not in p.split("/") for p in args.paths):
            refuse("expected repository-relative globs", 2)
        data = dict(paths=args.paths, severity=args.severity, promoted=f"adorno ({TODAY})")
        if all(fields.get(k) == v for k, v in data.items()):
            return {}, result
        return {path: update(path, data)}, result
    if args.verb == "demote":
        if entry["status"] != "applied":
            refuse("expected an applied rule")
        return {path: update(path, dict(promoted=None, severity=None))}, result
    text = path.read_text(encoding="utf-8")
    if args.evidence in entry["links"] or any(line.endswith(" " + args.evidence) for line in text.splitlines()):
        return {}, result
    result["seen"] += 1
    text = update(path, dict(seen=result["seen"], last=TODAY, links=entry["links"] + [args.evidence]))
    if not re.search(r"(?m)^## Occurrences[ \t]*$", text):
        text = text.rstrip() + "\n\n## Occurrences\n"
    return {path: text.rstrip() + f"\n- {TODAY} {args.evidence}\n"}, result


def main():
    parser = argparse.ArgumentParser(prog="repo-note", allow_abbrev=False)
    parser.add_argument("--run")
    parser.set_defaults(repo=None)
    verbs = parser.add_subparsers(dest="verb", required=True)
    seen = verbs.add_parser("seen", allow_abbrev=False)
    seen.add_argument("repo")
    seen.add_argument("id")
    seen.add_argument("--evidence", required=True)
    proposal = verbs.add_parser("propose", allow_abbrev=False)
    proposal.add_argument("kind", choices=("rule", "decision", "feedback", "radar"))
    proposal.add_argument("repo")
    proposal.add_argument("--text", required=True)
    proposal.add_argument("--tags", required=True)
    proposal.add_argument("--evidence", required=True)
    proposal.add_argument("--from", dest="author", default="")
    proposal.add_argument("--path", default="")
    proposal.add_argument("--learn-diff", type=int)
    verification = verbs.add_parser("verify", allow_abbrev=False)
    verification.add_argument("repo")
    verification.add_argument("checks", metavar="FILE", type=checklist)
    verification.add_argument("--date", type=past_day, default=TODAY)
    writer = verbs.add_parser("apply", allow_abbrev=False)
    writer.add_argument("key")
    writer.add_argument("--text")
    writer.add_argument("--supersedes", metavar="DECISION")
    migration = verbs.add_parser("migrate", allow_abbrev=False)
    migration.add_argument("repo")
    migration.add_argument("--manifest", type=manifest, required=True)
    migration.add_argument("--apply", metavar="FINGERPRINT")
    promote = verbs.add_parser("promote", allow_abbrev=False)
    promote.add_argument("--paths", nargs="+", required=True)
    promote.add_argument("--severity", choices=("major", "blocker"), default="major")
    promote.add_argument("--force", action="store_true")
    for command in (promote, verbs.add_parser("demote"), verbs.add_parser("drop")):
        command.add_argument("id")
    for name in ("purge", "list"):
        command = verbs.add_parser(name, allow_abbrev=False)
        command.add_argument("repo")
        command.add_argument("--days", type=int, default=90)
        command.add_argument("--since")
    args = parser.parse_args()
    if args.verb == "migrate" and args.apply is not None and not re.fullmatch(r"[a-f0-9]{64}", args.apply):
        parser.error("expected a SHA-256 preview fingerprint")
    if hasattr(args, "evidence") and not LINK.fullmatch(args.evidence):
        parser.error("expected a single evidence link")
    if args.verb == "propose" and (not args.text.strip() or not all(t.strip() for t in args.tags.split(","))):
        parser.error("expected text and nonempty tags")
    if hasattr(args, "days") and not 0 < args.days < date.fromisoformat(TODAY).toordinal():
        parser.error("expected a positive age")
    for key in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS"):
        os.environ.pop(key, None)
    if args.verb == "list":
        return inventory(args, configuration(args.repo)[1], args.repo.split("/")[1])[1]
    if args.verb == "migrate" and args.apply is None:
        return migrate(args, *configuration(args.repo))[1]
    if not (HOME / "runs").is_dir():
        refuse("expected an active run", 5)
    # run-end takes this lock before withdrawing the grant. Validate only after acquiring it.
    with (HOME / "runs/repo-note.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run = active_run(args)
        if not run:
            return {"changed": False, "reason": "dry run or untrusted workspace"}
        vault, root, branch = configuration(args.repo)
        expected = None
        if args.verb == "propose":
            if not args.learn_diff or args.kind != "radar":
                return propose(args)
            workspace = HOME / "workspaces" / args.repo.replace("/", "__") / f"pr-{args.learn_diff}"
            if untrusted(workspace):
                return {"changed": False, "reason": "untrusted workspace"}
            match = radar_match(args, root)
            if match is None:
                return propose(args)
            changes, result = match
            args.verb = "seen"
        elif args.verb == "migrate":
            changes, result, expected = migrate(args, vault, root, branch)
        else:
            branch_check(vault, branch)
            changes, result = mutation(args, vault, root)
        message = result.pop("message", f"adorno: {args.verb} {result['id']}")
        result["changed"] = bool(changes)
        if changes:
            result["commit"] = commit(vault, branch, changes, message, expected)
            if args.verb in ("seen", "verify") and run["workflow"] != LEARN:
                journal = Path(run["journal"])
                journal.mkdir(mode=0o700, exist_ok=True)
                receipt = dict(run=run["id"], repo=args.repo, vault=str(vault), branch=branch, commit=result["commit"])
                tmp = journal / f".memory-seen.{os.getpid()}"
                tmp.write_text(json.dumps(receipt))
                tmp.replace(journal / "memory-seen.json")
        if args.verb == "apply":
            try:
                subprocess.check_output([CANDIDATES / "learn-decide", args.key, "accepted"])
            except (OSError, subprocess.CalledProcessError):
                print(json.dumps(dict(result, decision="pending")))
                refuse("vault commit succeeded, retry the same apply to record acceptance", 1)
            result["decision"] = "accepted"
        return result


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except subprocess.CalledProcessError as error:
        refuse(f"{Path(error.cmd[0]).name} failed (exit {error.returncode})", 1)
    except (OSError, KeyError, ValueError) as error:
        refuse(str(error), 1)
