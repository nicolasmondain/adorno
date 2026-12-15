#!/usr/bin/env python3
"""memory — the owner's memory as data: the profile's rules with stable ids (Python 3 standard library).

Usage: memory.py rules [--dir DIR]
  rules: every rule of the installed profile (`adorno-profile/references/*.md`, next to this skill; DIR overrides it),
  as a JSON array [{id, file, line, lead, fallback}], in file then document order.

A rule is a top-level list item (`- ` or `N. ` at column 0); nested bullets, continuation lines and blockquotes are
not rules. Its id is `<file stem>#<slug>`, the slug of its bold lead (NFKD fold, lowercase, each run outside [a-z0-9]
becomes one `-`, 60 characters at most); without a bold lead, the slug of its first 6 words, `fallback: true`. The same
id twice in one file: `-2`, `-3` in document order (a suffix already taken is skipped). Rewording a lead changes the id.

Reads, never writes. Exit 0, 2 (wrong usage), 3 (no profile folder: `[]` on stdout).
The only implementation of the rule ids: `learn-rules` runs it.
"""
import json
import os
import re
import sys
import unicodedata

sys.dont_write_bytecode = True  # no __pycache__ left in an installed skill

HERE = os.path.dirname(os.path.abspath(__file__))  # not realpath: the profile is a sibling in the install, as `$0` sees it
PROFILE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "adorno-profile", "references")
ITEM = re.compile(r"^(?:-|[0-9]+\.)[ \t]+(.*)$")
LEAD = re.compile(r"^\*\*(.+?)\*\*")
SLUG_MAX = 60
FALLBACK_WORDS = 6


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


def rules(directory=None):
    """The profile's rules, or None when the folder does not exist."""
    directory = directory or PROFILE
    if not os.path.isdir(directory):
        return None
    out = []
    for name in sorted(os.listdir(directory)):
        path = os.path.join(directory, name)
        if name.endswith(".md") and os.path.isfile(path):
            out.extend(file_rules(path))
    return out


def emit(value):
    sys.stdout.buffer.write((json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def main(argv):
    usage = "usage: learn-rules [--dir DIR]"
    if not argv or argv[0] != "rules":
        print("memory.py: usage: memory.py rules [--dir DIR]", file=sys.stderr)
        return 2
    args, directory = argv[1:], None
    if args:
        if len(args) != 2 or args[0] != "--dir" or not args[1]:
            print(f"learn-rules: {usage}", file=sys.stderr)
            return 2
        directory = args[1]
    found = rules(directory)
    if found is None:
        emit([])
        print(f"learn-rules: no profile at {directory or PROFILE}: set it up with the adorno-setup skill (mode profile)",
              file=sys.stderr)
        return 3
    emit(found)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
