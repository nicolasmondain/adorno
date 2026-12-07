"""Writing the rendered targets to disk and comparing a tree with the committed one."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from kitlib.paths import LOCK, ROOT, SRC, VENDOR
from kitlib.util import die, dump_md, license_files, load_yaml, sha
from kitlib.registry import local_on
from kitlib.model import Config
from kitlib.render import build_target, FileMap, render_instructions

GUARD_NAME = "adorno-github/scripts/guard_bash.py"
CLAUDE_GUARD_MATCHER = "Bash|AskUserQuestion|mcp__.*__(slack_|notion-).*"
CLAUDE_GUARD_TIMEOUT = 10
PLUGIN_SKILLS = "${CLAUDE_PLUGIN_ROOT}/skills/"
SCRIPT_REF = re.compile(r"(?<![\w/-])adorno-[a-z-]+/scripts/")
READ_FIRST = (f"Read `{PLUGIN_SKILLS}adorno-instructions/SKILL.md` first. adorno's skills are in `{PLUGIN_SKILLS}`: "
              "a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves "
              "from there.")


def guard_command(script: Path | str, mode: str, fmt: str, remedy: str = "bin/kit uninstall") -> str:
    """The hook command. Closed on failure: without python3, or without the guard file, every shell command (and, in
    Claude Code, every question and Slack or Notion call) is refused (exit 2) rather than let through."""
    return (f'command -v python3 >/dev/null 2>&1 || {{ echo "adorno: python3 is missing, the guard blocks shell commands '
            f'and questions (install python3, or {remedy})" >&2; exit 2; }}; '
            f'python3 "{script}" {mode} --format={fmt} || exit 2')


def plugin_body(path: str, text: str) -> str:
    """A command or agent of the plugin: the read-first line opens its body, and its script references go under the
    plugin root (body only, its front matter untouched; an already rooted one is left as is)."""
    end = text.find("\n---\n", 4) if text.startswith("---\n") else -1
    if end < 0:
        die(f"plugin {path}: no front matter")
    end += len("\n---\n")
    body = SCRIPT_REF.sub(lambda m: PLUGIN_SKILLS + m[0], text[end:].lstrip("\n"))
    return f"{text[:end]}\n{READ_FIRST}\n\n{body}"


def claude_plugin(cfg: Config, files: FileMap, instructions: str) -> FileMap:
    m = cfg.manifest
    out: FileMap = {}
    for path, v in files.items():
        for src, dst in ((".claude/skills/", "skills/"), (".claude/agents/", "agents/"),
                         (".claude/commands/", "commands/")):
            if path.startswith(src):
                out[dst + path[len(src):]] = v
    for path, (data, exe) in list(out.items()):
        if path.startswith(("commands/", "agents/")):
            out[path] = (plugin_body(path, data.decode()).encode(), exe)
    out["skills/adorno-instructions/SKILL.md"] = (dump_md({
        "name": "adorno-instructions",
        "description": "adorno's orchestration instructions: naming, permission levels, runs, review format and the "
                       "list of workflows. Every adorno command and agent reads it first; use it in any session that "
                       "works with adorno."}, instructions).encode(), False)
    extras = SRC / "extras" / "claude-plugin"
    if extras.is_dir():
        for f in sorted(extras.rglob("*")):
            if f.is_file() and f.name != ".DS_Store":
                out[f.relative_to(extras).as_posix()] = (f.read_bytes(), os.access(f, os.X_OK))
    guard = guard_command(PLUGIN_SKILLS + GUARD_NAME, "ask", "claude", remedy="disable the adorno plugin")
    hooks = {"hooks": {"PreToolUse": [{"matcher": CLAUDE_GUARD_MATCHER, "hooks": [
        {"type": "command", "command": guard, "timeout": CLAUDE_GUARD_TIMEOUT}]}]}}
    out["hooks/hooks.json"] = (json.dumps(hooks, indent=2, ensure_ascii=False).encode() + b"\n", False)
    manifest = {"name": m["name"], "version": m.get("version", "0.0.0"),
                "description": m.get("description", "")}
    if m.get("author"):
        manifest["author"] = m["author"]
    if m.get("license"):
        manifest["license"] = m["license"]
    out.update(license_tree(cfg))
    out[".claude-plugin/plugin.json"] = (json.dumps(manifest, indent=2, ensure_ascii=False).encode() + b"\n", False)
    return out


def license_tree(cfg: Config) -> FileMap:
    """What the plugin owes: our LICENSE, each import's license and notice files, and THIRD_PARTY_NOTICES.md (source,
    pinned commit, license and items per import, then what the kit changes in the files it imports)."""
    out: FileMap = {"LICENSE": ((ROOT / "LICENSE").read_bytes(), False)}
    lock = load_yaml(LOCK)
    lines = ["# Third-party notices", "",
             "adorno is released under the terms of `LICENSE`. It ships items "
             "imported from the projects below, each under its own license: the full texts, with their copyright "
             "notices, are in the files listed for each one.", ""]
    for imp in cfg.manifest.get("imports") or []:
        name, locked = imp["name"], lock.get(imp["name"])
        if not locked:
            die(f"import {name} is not in kit.lock: run `bin/kit import {name}`")
        texts = []
        for f in license_files(VENDOR / name):
            out[f"licenses/{name}/{f.name}"] = (f.read_bytes(), False)
            texts.append(f"licenses/{name}/{f.name}")
        if not texts:   # no file at the root of the upstream repo: the one inside each skill, shipped with it
            texts = [f"skills/{d.name}/{f.name}" for d in sorted((VENDOR / name / "skills").glob("*"))
                     for f in license_files(d)]
        if not texts:
            die(f"vendor/{name}: no LICENSE, COPYING or NOTICE file, at its root or in its skills")
        lines += [f"## {name}", "",
                  f"- Source: {imp['source'].replace('github:', 'https://github.com/', 1)} at commit `{locked['commit']}`",
                  f"- License: {imp['license']}, in " + ", ".join(f"`{t}`" for t in texts),
                  "- Items: " + ", ".join(f"`{i}`" for i in locked["items"]), ""]
    lines += ["## Changes made to the imported files", "",
              # true while no import sets `prefix`, imports agents or workflows, or is the target of an `extends:`
              "`kit import` re-serializes the YAML front matter of each imported `SKILL.md` (setting its `name`) and "
              "trims the whitespace around its body. At build, `kit build` adds "
              "`disable-model-invocation: true` to the imported skills no "
              "workflow or instruction of adorno names, so they stay out of the model's list. The text of each "
              "`SKILL.md` body and every other imported file are shipped unchanged.", ""]
    out["THIRD_PARTY_NOTICES.md"] = ("\n".join(lines).encode(), False)
    return out


def marketplace_json(cfg: Config) -> bytes:
    m = cfg.manifest
    data = {
        "name": m["name"],
        "owner": m.get("author") or {"name": m["name"]},
        "description": m.get("description", ""),
        "plugins": [{"name": m["name"], "source": "./dist/claude-plugin",
                     "description": m.get("description", ""), "version": m.get("version", "0.0.0"),
                     **({"license": m["license"]} if m.get("license") else {})}],
    }
    return json.dumps(data, indent=2, ensure_ascii=False).encode() + b"\n"


def write_tree(base: Path, files: FileMap) -> None:
    for path, (data, exe) in files.items():
        p = base / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        if exe:
            p.chmod(p.stat().st_mode | 0o111)


def build_all(cfg: Config, items, out_root: Path) -> None:
    if local_on() and out_root == ROOT:
        die("refusing to write the personal layer (local/) into dist/ (its plugin is committed and public)")
    dist = out_root / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    instructions = render_instructions(cfg, items)
    write_tree(dist, {"AGENTS.md": (instructions.encode(), False)})
    for target in cfg.default_targets:
        files = build_target(cfg, target, items)
        write_tree(dist / target, files)
        if target == "claude":
            write_tree(dist / "claude-plugin", claude_plugin(cfg, files, instructions))
    if "claude" in cfg.default_targets:
        write_tree(out_root, {".claude-plugin/marketplace.json": (marketplace_json(cfg), False)})


def tree_digest(base: Path) -> dict[str, str]:
    if not base.exists():
        return {}
    return {p.relative_to(base).as_posix(): sha(p.read_bytes())
            for p in sorted(base.rglob("*")) if p.is_file()}


def committed(digest: dict[str, str], prefix: str) -> dict[str, str]:
    """The entries of a digest that git does not ignore: git's ignore rules decide what of dist/ is committed."""
    res = subprocess.run(["git", "check-ignore", "-z", "--no-index", "--stdin"], cwd=ROOT, capture_output=True,
                         text=True, input="".join(f"{prefix}/{p}\0" for p in digest))
    if res.returncode not in (0, 1):   # 1: nothing ignored
        die(f"git check-ignore failed: {res.stderr.strip()}")
    ignored = set(res.stdout.split("\0"))
    return {p: h for p, h in digest.items() if f"{prefix}/{p}" not in ignored}
