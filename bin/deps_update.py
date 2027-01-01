#!/usr/bin/env python3
"""Weekly dependency updates (.github/workflows/deps.yml): one PR per group that is outdated. Standard library only.

  deps_update.py update GROUP OUT    move GROUP to its latest versions in the working tree, write the change to
                                     OUT/change.patch and the PR body to OUT/body.md; nothing outdated: no file
  deps_update.py publish GROUP OUT   in a clean checkout of the same commit, apply that change, commit it on the
                                     group's branch, push it, open or refresh its PR

GROUP: imports (kit.yaml, through bin/kit), python (exact pins of the PEP 723 headers), actions (GitHub Actions pinned
by commit). For imports they run on two machines: update runs code from PyPI (bin/kit's PyYAML), so the token that can
push is only where publish runs, which takes the change as data and refuses what an import never writes. publish reads GH_TOKEN and GITHUB_REPOSITORY. It never merges, and never overwrites a commit it did not make.
Exit: 0 done or nothing to do, 1 a lookup or a write failed.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "master"
BOT = ("github-actions[bot]", "41898282+github-actions[bot]@users.noreply.github.com")
PYPI = os.environ.get("ADORNO_PYPI", "https://pypi.org/pypi")
GROUPS = {   # group: (branch, title of the commit and of the PR, what its change may touch)
    "imports": ("build/update-imports", "build(kit): move the imports to their latest upstream",
                ("vendor/", "dist/", ".claude-plugin/", "kit.lock")),
    "python": ("build/update-python", "build(deps): update the pinned Python packages", ("bin/", "src/", "tests/")),
    "actions": ("ci/update-actions", "ci: update the pinned GitHub Actions", (".github/workflows/",)),
}
REPORT_MAX = 50_000   # GitHub refuses a PR body over 65,536 characters
VERSION = r"\d+(?:\.\d+)*"
SCRIPT_RE = re.compile(r"^# /// script\n(?:#.*\n)*?# ///$", re.M)
PIN_RE = re.compile(rf'"([A-Za-z0-9][A-Za-z0-9._-]*)==({VERSION})"')
USES_RE = re.compile(r"^\s*(?:-\s+)?uses:\s*(?!\./)(\S.*)$", re.M)
ACTION_RE = re.compile(rf"([\w.-]+/[\w.-]+)((?:/[\w./-]+)?)@([0-9a-f]{{40}})\s+#\s*(v{VERSION})\s*")


def die(message):
    # it may quote upstream text: no line of it may be a workflow command
    sys.exit("deps_update: " + message.replace("::", ": :").replace("##[", "## ["))


def run(*cmd, ok=(0,)):
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if p.returncode not in ok:
        die(f"{' '.join(cmd[:4])}… exited {p.returncode}: {(p.stderr or p.stdout).strip()[-2000:]}")
    return p


def git(*args):
    return run("git", *args).stdout.strip()


def gh(*args):
    return json.loads(run("gh", "api", *args).stdout)


def key(version):
    parts = [int(n) for n in version.lstrip("v").split(".")]
    while parts and parts[-1] == 0:   # 1.2 and 1.2.0 are the same version
        parts.pop()
    return parts


def update_imports():
    check = run("bin/kit", "import", "--check", ok=(0, 1))
    if check.returncode == 0:
        return None
    if not check.stdout.strip():   # Python exits 1 on a crash too
        die(f"bin/kit import --check says nothing: {check.stderr.strip()[-2000:]}")
    run("bin/kit", "import", "--update")
    run("bin/kit", "build")
    return check.stdout


def latest_python(name):
    with urllib.request.urlopen(f"{PYPI}/{name}/json", timeout=30) as r:
        releases = json.load(r)["releases"]
    stable = [v for v, files in releases.items()
              if re.fullmatch(VERSION, v) and any(not f.get("yanked") for f in files)]
    if not stable:
        die(f"{name}: no stable release on PyPI")
    return max(stable, key=key)


def update_python():
    latest, moved = {}, set()
    for path in git("ls-files", "bin", "src", "tests").splitlines():
        file = ROOT / path
        if file.suffix != ".py" and path != "bin/kit":
            continue
        text = file.read_text(encoding="utf-8")
        header = SCRIPT_RE.search(text)
        if not header:
            continue
        if header[0].count("==") != len(PIN_RE.findall(header[0])):
            die(f"{path}: a pin of its script header is not \"name==1.2.3\"")

        def move(m):
            name, old = m.groups()
            if name not in latest:
                latest[name] = latest_python(name)
            if key(latest[name]) <= key(old):
                return m[0]
            moved.add(f"{name}: {old} -> {latest[name]}")
            return f'"{name}=={latest[name]}"'

        new = PIN_RE.sub(move, header[0])
        if new != header[0]:
            file.write_text(text[:header.start()] + new + text[header.end():], encoding="utf-8")
    return "\n".join(sorted(moved))


def latest_action(repo):
    tag = gh(f"repos/{repo}/releases/latest")["tag_name"]
    if not re.fullmatch(f"v{VERSION}", tag):
        die(f"{repo}: its latest release is not a version: {tag!r}")
    sha = gh(f"repos/{repo}/commits/{tag}")["sha"]   # the commit, also behind an annotated tag
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        die(f"{repo}: no commit for {tag}")
    return tag, sha


def update_actions():
    latest, moved = {}, set()
    for file in sorted((ROOT / ".github" / "workflows").glob("*.y*ml")):

        def move(m):
            pin = ACTION_RE.fullmatch(m[1])
            if not pin:
                die(f"{file.name}: not pinned as owner/action@<commit>  # v1.2.3: {m[1]}")
            repo, sub, _, old = pin.groups()
            if repo not in latest:
                latest[repo] = latest_action(repo)
            tag, sha = latest[repo]
            if key(tag) <= key(old):
                return m[0]
            moved.add(f"{repo}: {old} -> {tag}")
            return m[0].replace(m[1], f"{repo}{sub}@{sha}  # {tag}")

        text = file.read_text(encoding="utf-8")
        new = USES_RE.sub(move, text)
        if new != text:
            file.write_text(new, encoding="utf-8")
    return "\n".join(sorted(moved))


UPDATE = {"imports": update_imports, "python": update_python, "actions": update_actions}


def update(group, out):
    report = UPDATE[group]()
    if not report:
        print(f"{group}: up to date")
        return
    print(report)
    # an indented code block, not a fence: upstream names cannot close it (splitlines: CR is a line end too)
    block = "\n".join("    " + line for line in report.splitlines())
    if len(block) > REPORT_MAX:
        block = block[:REPORT_MAX] + "\n    [cut: the full list is in the log of the run]"
    out.mkdir(parents=True, exist_ok=True)
    git("add", "-A")
    git("diff", "--cached", "--binary", f"--output={out / 'change.patch'}")
    (out / "body.md").write_text(
        f"## What\n\nThe weekly check found outdated dependencies (group: {group}). This moves them to their latest "
        f"version.\n\n{block}\n\n## How\n\nWritten by {chr(96)}bin/deps_update.py{chr(96)} "
        f"({chr(96)}.github/workflows/deps.yml{chr(96)}), which refreshes this PR every week until it is merged. It stops "
        "refreshing it once the branch holds a commit of someone else.\n\n## Verification\n\nThe CI of this PR. Read the "
        "release notes of a major version, and the diff of any imported script, before merging.\n", encoding="utf-8")


def publish(group, out):
    if not os.environ.get("GH_TOKEN"):
        die("the DEPS_UPDATE_TOKEN secret is missing (docs/contributing.md, Dependency updates)")
    body = out / "body.md"
    if not body.exists():
        print(f"{group}: nothing to publish")
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    branch, title, allowed = GROUPS[group]
    base = git("rev-parse", "HEAD")
    git("apply", "--cached", str(out / "change.patch"))   # not the files: no filter runs before the check
    raw = run("git", "diff", "--cached", "--raw", "--no-renames", "-z").stdout.split("\0")
    for info, path in zip(raw[::2], raw[1::2]):   # ":<old mode> <new mode> …", then the path
        inside = any(path.startswith(a) if a.endswith("/") else path == a for a in allowed)
        if not inside or path.lower().endswith(".gitattributes") or info.split()[1] not in ("100644", "100755", "000000"):
            die(f"{group}: its change may not touch {path!r} (mode {info.split()[1]})")
    git("-c", f"user.name={BOT[0]}", "-c", f"user.email={BOT[1]}", "commit", "-q", "-m", title)
    remote = git("ls-remote", "origin", f"refs/heads/{branch}").split("\t")[0]
    if remote:
        git("fetch", "-q", "origin", remote)
        emails = set(git("log", "--format=%ae%n%ce", f"{base}..{remote}").split())
        if emails - {BOT[1]}:
            print(f"::warning::{branch} holds commits the updater did not make: left as it is")
            return
    # kit.lock dates each update: that line alone is not a change
    same = remote and git("rev-parse", f"{remote}^") == base and not git("diff", "-I", "^  fetched:", remote, "HEAD")
    if not same:
        # the lease: refused if the branch moved since it was read (empty: if it exists)
        git("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential", "push", "-q",
            f"--force-with-lease=refs/heads/{branch}:{remote}", "origin", f"HEAD:refs/heads/{branch}")
    # head=owner:branch leaves out a fork's branch of the same name
    found = gh(f"repos/{repo}/pulls?state=open&base={BASE}&head={repo.split('/')[0]}:{branch}")
    fields = ("-f", f"title={title}", "-F", f"body=@{body}")
    if found:
        pr = gh("-X", "PATCH", f"repos/{repo}/pulls/{found[0]['number']}", *fields)
    else:
        pr = gh("-X", "POST", f"repos/{repo}/pulls", "-f", f"head={branch}", "-f", f"base={BASE}", *fields)
    print(f"{group}: {pr['html_url']}")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("update", "publish") or sys.argv[2] not in GROUPS:
        die(f"usage: deps_update.py update|publish {'|'.join(GROUPS)} OUT")
    {"update": update, "publish": publish}[sys.argv[1]](sys.argv[2], Path(sys.argv[3]).resolve())
