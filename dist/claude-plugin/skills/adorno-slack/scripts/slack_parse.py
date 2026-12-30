#!/usr/bin/env python3
"""Turns the Slack connector's answer text into normalised messages (adorno-slack).

Usage: slack_parse.py channel FILE [--expect-channel ID]
       slack_parse.py merge FILE...
  channel FILE holds the `messages` text of a slack_read_channel answer (`-` reads stdin). Prints one JSON object
  on stdout: {"channel": "#name", "channel_id": "C…", "messages": [{id, channel, channel_id, ts, user, author, bot,
  text, permalink, thread_ts}]}, oldest first. permalink and thread_ts are null here: the commands fill them.
  merge takes several such pages of one window and prints the same object: a message returned by two pages appears
  once, oldest first.

  Only the lines Slack marks as typed (`>`) are text. Blank lines and `Reactions:` are connector metadata and are
  skipped. Anything else is an unknown shape and fails loudly: a line that is neither a message header, `Message TS:`
  nor typed text, a message without `Message TS`, a missing `Channel: #name (C…)` header, or another channel than
  the one asked. Then: exit 1, the offending text (cut) on stderr, nothing on stdout.
"""
import argparse
import decimal
import json
import re
import sys

CUT = 300
CHANNEL = re.compile(r"^Channel: (#\S+) \(([A-Z][A-Z0-9]+)\)$")
HEADER = re.compile(r"^=== Message from (.+) at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \S+) ===$")
TS = re.compile(r"^Message TS: (\d+\.\d+)$")
META = re.compile(r"^Reactions: ")
AUTHOR_ID = re.compile(r"\(([A-Z][A-Z0-9]+)\)$")
EMAIL = re.compile(r"\s*<[^>]*>")


class Shape(Exception):
    """The connector's text is not the shape this parser knows."""


def cut(text):
    text = " ".join(str(text).split())
    return text if len(text) <= CUT else text[:CUT] + "…"


def author_of(from_text, where):
    """'Name <email> (U…)' or 'Name (B…)' -> (name, id); the email is never kept."""
    found = AUTHOR_ID.search(from_text)
    if not found:
        raise Shape(f"no author id in '{cut(from_text)}' ({where})")
    name = EMAIL.sub("", from_text[:found.start()]).strip()
    if not name:
        raise Shape(f"no author name in '{cut(from_text)}' ({where})")
    return name, found.group(1)


def channel(text, expect=None):
    """A slack_read_channel answer -> {channel, channel_id, messages}."""
    lines = [line.rstrip() for line in text.split("\n")]
    at = 0
    while at < len(lines) and not lines[at]:
        at += 1
    head = CHANNEL.match(lines[at]) if at < len(lines) else None
    if not head:
        raise Shape(f"no 'Channel: #name (C…)' header: '{cut(lines[at] if at < len(lines) else text)}'")
    name, channel_id = head.group(1), head.group(2)
    if expect and channel_id != expect:
        raise Shape(f"the answer is about {name} ({channel_id}), not {expect}")
    messages, block = [], None

    def close():
        if block is None:
            return
        if not block["ts"]:
            raise Shape(f"a message without 'Message TS' (from '{cut(block['from'])}')")
        messages.append({
            "id": f"{channel_id}:{block['ts']}", "channel": name, "channel_id": channel_id,
            "ts": block["ts"], "user": block["user"], "author": block["author"],
            "bot": block["user"].startswith("B"),
            "text": "\n".join(block["lines"]), "permalink": None, "thread_ts": None,
        })

    for line in lines[at + 1:]:
        if not line or META.match(line):
            continue  # connector metadata: reactions, blank lines
        if line.startswith(">"):
            if block is None:
                raise Shape(f"typed text before any message header: '{cut(line)}'")
            block["lines"].append(line[2:] if line.startswith("> ") else line[1:])
            continue
        stamp = TS.match(line)
        if stamp:
            if block is None:
                raise Shape(f"'Message TS' before any message header: '{cut(line)}'")
            if block["ts"]:
                raise Shape(f"two 'Message TS' lines in one message: '{cut(line)}'")
            block["ts"] = stamp.group(1)
            continue
        header = HEADER.match(line)
        if header:
            close()
            author, user = author_of(header.group(1), f"at {header.group(2)}")
            block = {"from": header.group(1), "author": author, "user": user, "ts": None, "lines": []}
            continue
        raise Shape(f"a line that is neither a message header nor typed text: '{cut(line)}'")
    close()
    messages.sort(key=lambda m: decimal.Decimal(m["ts"]))
    return {"channel": name, "channel_id": channel_id, "messages": messages}


def merge(pages):
    """Several pages of one window -> one {channel, channel_id, messages}: each ts once, oldest first."""
    seen, messages = set(), []
    for page in pages:
        for message in page["messages"]:
            if message["ts"] not in seen:
                seen.add(message["ts"])
                messages.append(message)
    messages.sort(key=lambda m: decimal.Decimal(m["ts"]))
    return {"channel": pages[0]["channel"], "channel_id": pages[0]["channel_id"], "messages": messages}


def read_page(path):
    with open(path, encoding="utf-8") as handle:
        page = json.load(handle)
    if not (isinstance(page, dict) and isinstance(page.get("messages"), list)):
        raise Shape(f"{path} is not a parsed channel page")
    return page


def main(argv):
    parser = argparse.ArgumentParser(prog="slack_parse.py", description="Slack connector answer -> messages")
    shapes = parser.add_subparsers(dest="shape", required=True)
    one = shapes.add_parser("channel", help="a slack_read_channel answer")
    one.add_argument("file", help="the connector's messages text, or - for stdin")
    one.add_argument("--expect-channel", metavar="ID", help="the channel id that was asked for")
    many = shapes.add_parser("merge", help="the pages of one window, as channel printed them")
    many.add_argument("files", nargs="+", help="parsed pages, as channel printed them")
    args = parser.parse_args(argv)
    if args.shape == "merge":
        try:
            parsed = merge([read_page(path) for path in args.files])
        except (OSError, ValueError, Shape) as error:
            print(f"slack_parse.py: merge: {error}", file=sys.stderr)
            return 1
        json.dump(parsed, sys.stdout, ensure_ascii=False)
        sys.stdout.write("\n")
        return 0
    try:
        if args.file == "-":
            text = sys.stdin.read()
        else:
            with open(args.file, encoding="utf-8") as handle:
                text = handle.read()
    except OSError as error:
        print(f"slack_parse.py: cannot read {args.file}: {error.strerror}", file=sys.stderr)
        return 1
    try:
        parsed = channel(text, args.expect_channel)
    except Shape as error:
        print(f"slack_parse.py: {error}", file=sys.stderr)
        return 1
    json.dump(parsed, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
