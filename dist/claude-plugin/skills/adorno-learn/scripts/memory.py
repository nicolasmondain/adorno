#!/usr/bin/env python3
"""memory — the owner's memory as data: profile and repository rules, and how the runs use them (Python 3
standard library).

Usage: memory.py rules [--dir DIR]
       memory.py usage [--runs DIR] [--dir DIR] [--memory DIR]
  rules: every rule of the installed profile (`adorno-profile/references/*.md`, next to this skill; DIR overrides it),
  as a JSON array [{id, file, line, lead, fallback, accepted}], in file then document order. `accepted` is the date of
  the last point the owner accepted into that rule (~/.adorno/learn/candidates.json), null when none is recorded.
  usage: what the run journals (`--runs`, default ~/.adorno/runs) say of that memory: per rule, how many runs and
  agents loaded its file or cited it, and which cited it in a finding; per memory file (profile, voice, Claude Code
  auto-memory under `--memory`, default ~/.claude/projects), the runs and agents that read it; the ids cited that the
  profile does not have (`unknown`) and the rules nobody cited (`never_cited`), with the window they are counted over.

A rule is a top-level list item (`- ` or `N. ` at column 0); nested bullets, continuation lines and blockquotes are
not rules. Its id is `<file stem>#<slug>`, the slug of its bold lead (NFKD fold, lowercase, each run outside [a-z0-9]
becomes one `-`, 60 characters at most); without a bold lead, the slug of its first 6 words, `fallback: true`. The same
id twice in one file: `-2`, `-3` in document order (a suffix already taken is skipped). Rewording a lead changes the id.

Loaded: a `Read` whose path ends with `adorno-profile/references/<file>.md` (that file and each of its rules),
`adorno-voice/references/voice.md`, or lies in `.claude/projects/<project>/memory/` (whatever `--memory` lists: it
sets the files listed, not the reads counted). Repository rules count when the session sends their IDs to an agent
in a memory message. Cited: a `produced` or `decided` finding whose `rules` names the id (a
`merged` one names its reviewers joined, no agent). Each counts once per run and agent, whatever the number of reads or
stages; the agent is its logical id (a panel run's `<agent>@<model>` reviewer included). No journal: `never_cited` is
empty, nothing was counted. A line that does not parse is skipped and counted (`bad_lines`).

Reads, never writes; a link under the memory folder is not followed. Exit 0, 2 (wrong usage), 3 (rules: no profile
folder, `[]` on stdout). The only implementation of the rule ids and of the usage: `learn-rules`, `learn-usage` and
`bin/kit_serve.py` run it.
"""
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))  # not realpath: the profile is a sibling in the install, as `$0` sees it
PROFILE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "adorno-profile", "references")
RUNS = os.path.join(os.path.expanduser("~"), ".adorno", "runs")
MEMORY = os.path.join(os.path.expanduser("~"), ".claude", "projects")
CANDIDATES = os.path.join(os.path.expanduser("~"), ".adorno", "learn", "candidates.json")
ITEM = re.compile(r"^(?:-|[0-9]+\.)[ \t]+(.*)$")
LEAD = re.compile(r"^\*\*(.+?)\*\*")
SLUG_MAX = 60
FALLBACK_WORDS = 6
JOURNAL_FILES = ("events.jsonl", "enriched.jsonl")  # what the hooks and scripts wrote, what the transcripts added
RUN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
READS = (("profile", re.compile(r"adorno-profile/references/([^/]+\.md)$")),
         ("voice", re.compile(r"adorno-voice/references/(voice\.md)$")),
         ("auto-memory", re.compile(r"\.claude/projects/([^/]+)/memory/([^/]+)$")))
SPAWNED = re.compile(r"^adorno-agent-([a-z]+)-(.+)$")
AGENT = re.compile(r"agent:(?:adorno|[a-z]+:[a-z0-9-]+)")
PROFILE_ID = re.compile(r"[a-z0-9-]+#[a-z0-9-]+")
REPO_ID = re.compile(r"(?![.]{1,2}/)[A-Za-z0-9_.-]+/rules#(?![.]{1,2}$)[A-Za-z0-9_.-]+")
KINDS = ("profile", "voice", "auto-memory")


def slug(text):
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:SLUG_MAX].strip("-")


def file_rules(path):
    stem = slug(os.path.splitext(os.path.basename(path))[0])
    out, used = [], set()
    with open(path, encoding="utf-8") as f:
        for number, line in enumerate(f, 1):
            m = ITEM.match(line.rstrip("\n"))
            if not m:
                continue
            text = m.group(1).strip()
            lead = LEAD.match(text)
            name = slug(lead.group(1)) if lead else ""
            fallback = not name
            label = lead.group(1) if lead and name else " ".join(text.split()[:FALLBACK_WORDS])
            base = name or slug(label) or "item"  # an item with no ASCII letter at all still gets a valid id
            name, n = base, 1
            while name in used:  # a duplicate takes -2, -3…, skipping a suffix another lead already slugs to
                n += 1
                name = f"{base}-{n}"
            used.add(name)
            out.append({"id": f"{stem}#{name}", "file": os.path.basename(path), "line": number, "lead": label,
                        "fallback": fallback})
    return out


def rules(directory):
    """The profile's rules, or None when there is no folder (None included)."""
    if not directory or not os.path.isdir(directory):
        return None
    out = []
    for name in sorted(os.listdir(directory)):
        path = os.path.join(directory, name)
        if name.endswith(".md") and os.path.isfile(path):
            out.extend(file_rules(path))
    return out


def accepted_dates(candidates):
    """{rule id: YYYY-MM-DD}, the last acceptance recorded for each rule."""
    points = [c for c in candidates.values() if c.get("status") == "accepted"
              and isinstance(c.get("landed"), str) and isinstance(c.get("decided"), str)]
    return {c["landed"]: c["decided"][:10] for c in sorted(points, key=lambda c: c["decided"])}


# ── usage ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def run_folders(runs):
    """{name: folder} of the runs with a journal: a real folder (not `active`, the grants; not a link) holding a regular
    events.jsonl. The folder's name is the id: a request names a run, never a path. bin/kit_serve.py lists these too."""
    try:
        names = sorted(os.listdir(runs))
    except OSError:
        return {}
    found = {}
    for name in names:
        folder = os.path.join(runs, name)
        journal = os.path.join(folder, JOURNAL_FILES[0])
        if (RUN_NAME.match(name) and name != "active" and not os.path.islink(folder) and os.path.isdir(folder)
                and os.path.isfile(journal) and not os.path.islink(journal)):
            found[name] = folder
    return found


def agent_name(kind):
    """The logical id of a spawned agent's recorded type: `adorno` → agent:adorno, `adorno-agent-<t>-<s>` →
    agent:<t>:<s> (a plugin's leading `adorno:` dropped), any other type as recorded."""
    kind = kind[len("adorno:"):] if kind.startswith("adorno:") else kind
    if kind == "adorno":
        return "agent:adorno"
    m = SPAWNED.match(kind)
    return f"agent:{m.group(1)}:{m.group(2)}" if m else kind


def memory_read(path):
    """(kind, name) of the memory file a Read path names, or None."""
    for kind, pattern in READS:
        m = pattern.search(path)
        if m:
            return kind, "/".join(m.groups())
    return None


def scan_run(folder):
    """What one run's journal says of the memory, read once as a stream (no event kept): {run, first, last,
    has_rules, bad_lines, loaded: {kind: {name: [agent]}}, cited: {id: [agent]}}. Pure: the same files give the same
    value, so a caller may keep it while the journal does not change."""
    types, reads, cited = {}, {}, {}
    first = last = None
    bad = 0
    for name in JOURNAL_FILES:
        path = os.path.join(folder, name)
        if not os.path.isfile(path) or os.path.islink(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    e = None
                if not isinstance(e, dict) or not isinstance(e.get("t"), str) or not isinstance(e.get("type"), str):
                    bad += 1
                    continue
                first = e["t"] if first is None or e["t"] < first else first
                last = e["t"] if last is None or e["t"] > last else last
                about = e.get("agent")
                if isinstance(about, dict) and isinstance(about.get("id"), str) and isinstance(about.get("type"), str):
                    types[f"agent:{about['id']}"] = about["type"]
                if e["type"] == "tool.call" and e.get("tool") == "Read" and isinstance(e.get("input"), str):
                    found = memory_read(e["input"])
                    if found and isinstance(e.get("actor"), str):
                        reads.setdefault(found, set()).add(e["actor"])
                elif (e["type"] == "message" and e.get("kind") == "memory" and e.get("from") == "session"
                      and isinstance(e.get("rules"), list) and isinstance(e.get("to"), str) and AGENT.fullmatch(e["to"])):
                    for rule in e["rules"]:
                        if isinstance(rule, str) and REPO_ID.fullmatch(rule):
                            reads.setdefault(("repository", rule), set()).add(e["to"])
                elif (e["type"] == "finding" and e.get("stage") in ("produced", "decided")
                      and isinstance(e.get("rules"), list) and isinstance(e.get("reviewer"), str)):
                    citer = e["reviewer"].partition("@")[0]  # a panel run's `<agent>@<model>`: its logical id
                    for rule in e["rules"]:
                        if isinstance(rule, str) and (PROFILE_ID.fullmatch(rule) or
                                                      REPO_ID.fullmatch(rule) and AGENT.fullmatch(citer)):
                            cited.setdefault(rule, set()).add(citer)
    loaded = {}
    for (kind, name), actors in reads.items():  # actors named once the whole journal is read: a spawn may come late
        agents = {agent_name(types[a]) if a in types else a for a in actors}
        loaded.setdefault(kind, {})[name] = sorted(agents)
    return {"run": os.path.basename(folder), "first": first, "last": last, "has_rules": bool(cited), "bad_lines": bad,
            "loaded": loaded, "cited": {rule: sorted(agents) for rule, agents in cited.items()}}


def memory_files(profile_dir, memory_dir):
    """[{kind, name, path}] of the memory files on disk: the profile's references, voice.md next to them, and the
    Claude Code auto-memory (`<project>/memory/*.md`, links not followed). A folder that is None or absent has none."""
    out = []
    if profile_dir and os.path.isdir(profile_dir):
        out += [{"kind": "profile", "name": n, "path": os.path.join(profile_dir, n)} for n in sorted(os.listdir(profile_dir))
                if n.endswith(".md") and os.path.isfile(os.path.join(profile_dir, n))]
        voice = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(profile_dir))), "adorno-voice", "references",
                             "voice.md")
        if os.path.isfile(voice):
            out.append({"kind": "voice", "name": "voice.md", "path": voice})
    try:
        projects = sorted(os.listdir(memory_dir)) if memory_dir else []
    except OSError:
        projects = []
    for project in projects:
        folder = os.path.join(memory_dir, project, "memory")
        if os.path.islink(os.path.join(memory_dir, project)) or os.path.islink(folder) or not os.path.isdir(folder):
            continue
        for n in sorted(os.listdir(folder)):
            path = os.path.join(folder, n)
            if n.endswith(".md") and os.path.isfile(path) and not os.path.islink(path):
                out.append({"kind": "auto-memory", "name": f"{project}/{n}", "path": path})
    return out


def counted(pairs):
    by = sorted(pairs)
    return {"count": len(by), "by": [{"run": run, "agent": agent} for run, agent in by]}


def usage(scans, profile_rules, files):
    """The usage report of the scans, for the rules (None: no profile) and the files on disk."""
    loaded, cited = {}, {}
    for s in scans:
        for kind, names in s["loaded"].items():
            for name, agents in names.items():
                loaded.setdefault((kind, name), set()).update((s["run"], a) for a in agents)
        for rule, agents in s["cited"].items():
            cited.setdefault(rule, set()).update((s["run"], a) for a in agents)
    # Keep the profile in document order. A repository rule may have only a handoff or only a citation.
    repository = {rule for kind, rule in loaded if kind == "repository"} | {r for r in cited if REPO_ID.fullmatch(r)}
    sources = [(r["id"], ("profile", r["file"])) for r in profile_rules or []]
    sources.extend((rule, ("repository", rule)) for rule in sorted(repository))
    known = [rule for rule, _ in sources]
    firsts = [s["first"] for s in scans if s["first"]]
    lasts = [s["last"] for s in scans if s["last"]]
    return {
        "profile": profile_rules is not None,
        "window": {"runs": len(scans), "runs_with_rules": sum(1 for s in scans if s["has_rules"]),
                   "first": min(firsts, default=None), "last": max(lasts, default=None)},
        "bad_lines": sum(s["bad_lines"] for s in scans),
        # a rule's loads are its file's united with its citers (who cites it had it in context, from the always-on
        # summary if not its file), so it is never more cited than loaded; who loaded the file is on files[] only
        "rules": [{"id": rule, "loaded": {"count": len(loaded.get(source, set()) | cited.get(rule, set()))},
                   "cited": counted(cited.get(rule, ()))} for rule, source in sources],
        "files": [{"kind": f["kind"], "name": f["name"], "loaded": counted(loaded.get((f["kind"], f["name"]), ()))}
                  for f in sorted(files, key=lambda f: (KINDS.index(f["kind"]), f["name"]))],
        "unknown": sorted(set(cited) - set(known)),
        "never_cited": [i for i in known if i not in cited] if scans else [],  # no journal: nothing was counted
    }


def waiting(candidates):
    """The points waiting for a decision, as `learn-list` lists them (pending or later), each with `ready`: true
    exactly for the ones `learn-list --ready` lists, worth proposing now (pending, said explicitly or seen at least
    twice). Explicit first, then most seen, equal ones in the file's order. Its jq is the other copy, kept equal by
    tests/kit-serve.test.sh."""
    found = [dict(c, ready=c.get("status") == "pending" and (c.get("strength") == "explicit" or c.get("seen", 0) >= 2))
             for c in candidates.values() if c.get("status") in ("pending", "later")]
    return sorted(found, key=lambda c: (c.get("strength") != "explicit", -c.get("seen", 0)))


# ── commands ──────────────────────────────────────────────────────────────────────────────────────────────────────

def emit(value):
    sys.stdout.buffer.write((json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


COMMANDS = {"rules": ("learn-rules", ("--dir",)), "usage": ("learn-usage", ("--runs", "--dir", "--memory"))}


def options(allowed, args):
    """{option: value} of `--opt VALUE` pairs, each allowed once with a value; None on wrong usage."""
    got = {}
    while args:
        if len(args) < 2 or args[0] not in allowed or args[0] in got or not args[1]:
            return None
        got[args[0]] = args[1]
        args = args[2:]
    return got


def main(argv):
    if not argv or argv[0] not in COMMANDS:
        print("memory.py: usage: memory.py rules [--dir DIR] | usage [--runs DIR] [--dir DIR] [--memory DIR]",
              file=sys.stderr)
        return 2
    script, allowed = COMMANDS[argv[0]]
    got = options(allowed, argv[1:])
    if got is None:
        print(f"{script}: usage: {script} {' '.join(f'[{o} DIR]' for o in allowed)}", file=sys.stderr)
        return 2
    profile = got.get("--dir") or PROFILE
    found = rules(profile)
    if argv[0] == "usage":
        scans = [scan_run(folder) for folder in run_folders(got.get("--runs") or RUNS).values()]
        emit(usage(scans, found, memory_files(profile, got.get("--memory") or MEMORY)))
        return 0
    if found is None:
        emit([])
        print(f"learn-rules: no profile at {profile}: set it up with the adorno-setup skill "
              "(mode profile)", file=sys.stderr)
        return 3
    try:
        with open(CANDIDATES, encoding="utf-8") as f:
            dates = accepted_dates(json.load(f))
    except (OSError, ValueError, AttributeError):  # the rules stand without the store that dates them
        dates = {}
    emit([{**rule, "accepted": dates.get(rule["id"])} for rule in found])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
