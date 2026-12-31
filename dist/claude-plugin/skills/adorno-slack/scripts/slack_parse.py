#!/usr/bin/env python3
"""Turns the Slack connector's answer text into normalised messages (adorno-slack).

Usage: slack_parse.py channel FILE [--expect-channel ID]
       slack_parse.py thread FILE [--expect-channel ID] [--expect-ts TS]
       slack_parse.py merge FILE...
  channel FILE holds the `messages` text of a slack_read_channel answer. Prints one JSON object
  on stdout: {"channel": "#name", "channel_id": "C…", "messages": [{id, channel, channel_id, ts, user, author, bot,
  text, permalink, thread_ts}]}, oldest first. permalink and thread_ts are null here: the commands fill them.
  thread FILE holds the `messages` text of a slack_read_thread answer: `=== THREAD PARENT MESSAGE ===` then the
  replies as `--- Reply N of M ---` blocks, `From:` / `Time:` / `Message TS:` in each, `No thread messsages` when
  there is none. It prints the same object, the parent first then the replies in the order of the answer, and only
  when the thread is whole: replies numbered 1..M and M of them read, or `No thread messsages` and no reply block.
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
PARENT = "=== THREAD PARENT MESSAGE ==="
REPLY = re.compile(r"^--- Reply (\d+) of (\d+) ---$")
FROM = re.compile(r"^From: (.+)$")
TIME = re.compile(r"^Time: (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \S+)$")
NO_REPLIES = re.compile(r"^No thread mess+ages$")   # the connector writes it 'messsages'
TS = re.compile(r"^Message TS: (\d+\.\d+)$")
META = re.compile(r"^Reactions: ")
AUTHOR_ID = re.compile(r"\(([A-Z][A-Z0-9]+)\)$")
EMAIL = re.compile(r"\s*<[^>]*>")


class Shape(Exception):
    """The connector's text is not the shape this parser knows."""


def cut(text):
    text = " ".join(str(text).split())
    return text if len(text) <= CUT else text[:CUT] + "…"


def shown(from_text):
    """A sender's line for a message on stderr: cut short, and the email never printed."""
    return cut(EMAIL.sub("", from_text))


def author_of(from_text, where):
    """'Name <email> (U…)' or 'Name (B…)' -> (name, id); the email is never kept."""
    found = AUTHOR_ID.search(from_text)
    if not found:
        raise Shape(f"no author id in '{shown(from_text)}' ({where})")
    name = EMAIL.sub("", from_text[:found.start()]).strip()
    # An app or bot with no display name comes as ' (B…)' alone: the id stands for the name.
    return name or found.group(1), found.group(1)


def head(text, expect=None):
    """The 'Channel: #name (C…)' header every answer starts with -> (name, id, the raw lines after it). The lines
    are not rstripped here: typed text keeps its trailing whitespace, and only the lines matched are stripped."""
    lines = text.split("\n")
    at = 0
    while at < len(lines) and not lines[at].rstrip():
        at += 1
    found = CHANNEL.match(lines[at].rstrip()) if at < len(lines) else None
    if not found:
        raise Shape(f"no 'Channel: #name (C…)' header: '{cut(lines[at] if at < len(lines) else text)}'")
    if expect and found.group(2) != expect:
        raise Shape(f"the answer is about {found.group(1)} ({found.group(2)}), not {expect}")
    return found.group(1), found.group(2), lines[at + 1:]


def message_of(name, channel_id, block):
    """One closed block -> the normalised message: the ten fields the commands print."""
    if not block["ts"]:
        raise Shape(f"a message without 'Message TS' (from '{shown(block['from'])}')")
    return {
        "id": f"{channel_id}:{block['ts']}", "channel": name, "channel_id": channel_id,
        "ts": block["ts"], "user": block["user"], "author": block["author"],
        "bot": block["user"].startswith("B"),
        "text": "\n".join(block["lines"]), "permalink": None, "thread_ts": None,
    }


def typed(block, line):
    """A line Slack marks as typed: '> text', or a lone '>' for an empty line. Trailing whitespace is the text's."""
    block["lines"].append(line[2:] if line.startswith("> ") else line[1:])


def common(block, line):
    """The line rules a channel answer and a thread answer share -> True when the line was one of them. Blank
    lines and 'Reactions:' are connector metadata, '> …' is typed text, 'Message TS:' is the message's stamp.
    Matched rstripped; the typed line itself is kept whole, trailing whitespace included."""
    bare = line.rstrip()
    if not bare or META.match(bare):
        return True   # connector metadata: reactions, blank lines
    if line.startswith(">"):
        if block is None:
            raise Shape(f"typed text before any message: '{cut(line)}'")
        typed(block, line)
        return True
    stamp = TS.match(bare)
    if stamp:
        if block is None:
            raise Shape(f"'Message TS' before any message: '{cut(line)}'")
        if block["ts"]:
            raise Shape(f"two 'Message TS' lines in one message: '{cut(line)}'")
        block["ts"] = stamp.group(1)
        return True
    return False


def channel(text, expect=None):
    """A slack_read_channel answer -> {channel, channel_id, messages}."""
    name, channel_id, lines = head(text, expect)
    messages, block = [], None

    def close():
        if block is not None:
            messages.append(message_of(name, channel_id, block))

    for line in lines:
        if common(block, line):
            continue
        header = HEADER.match(line.rstrip())
        if header:
            close()
            author, user = author_of(header.group(1), f"at {header.group(2)}")
            block = {"from": header.group(1), "author": author, "user": user, "ts": None, "lines": []}
            continue
        raise Shape(f"a line that is neither a message header nor typed text: '{cut(line)}'")
    close()
    messages.sort(key=lambda m: decimal.Decimal(m["ts"]))
    return {"channel": name, "channel_id": channel_id, "messages": messages}


def thread(text, expect=None, expect_ts=None):
    """A slack_read_thread answer -> {channel, channel_id, messages}: the parent first, then its replies."""
    name, channel_id, lines = head(text, expect)
    messages, block = [], None
    quiet, total, replies = False, None, 0

    def open_block(kind):
        return {"kind": kind, "from": "", "author": "", "user": "", "time": "", "ts": None, "lines": []}

    def close():
        nonlocal block
        if block is None:
            return
        if not block["from"]:
            raise Shape(f"a {block['kind']} message without 'From:' (Message TS '{cut(block['ts'] or 'none')}')")
        if not block["time"]:
            raise Shape(f"a {block['kind']} message without 'Time:' (from '{shown(block['from'])}')")
        messages.append(message_of(name, channel_id, block))
        block = None

    for line in lines:
        if common(block, line):
            continue
        bare = line.rstrip()
        if NO_REPLIES.match(bare):
            quiet = True
            continue
        if bare == PARENT:
            if block is not None or messages:
                raise Shape(f"'{PARENT}' after another message: '{cut(line)}'")
            block = open_block("parent")
            continue
        reply = REPLY.match(bare)
        if reply:
            close()
            if not messages:
                raise Shape(f"a reply before any '{PARENT}': '{cut(line)}'")
            number, announced = int(reply.group(1)), int(reply.group(2))
            if total is not None and announced != total:
                raise Shape(f"the total of replies changes: {total} then {announced} ('{cut(line)}')")
            if number != replies + 1:
                raise Shape(f"replies out of order: expected 'Reply {replies + 1} of {announced}', got '{cut(line)}'")
            total, replies = announced, number
            block = open_block("reply")
            continue
        found = FROM.match(bare)
        if found:
            if block is None:
                raise Shape(f"'From:' before any message: '{cut(line)}'")
            if block["from"]:
                raise Shape(f"two 'From:' lines in one message: '{cut(line)}'")
            block["author"], block["user"] = author_of(found.group(1), "a thread message")
            block["from"] = found.group(1)
            continue
        found = TIME.match(bare)
        if found:
            if block is None:
                raise Shape(f"'Time:' before any message: '{cut(line)}'")
            if block["time"]:
                raise Shape(f"two 'Time:' lines in one message: '{cut(line)}'")
            block["time"] = found.group(1)
            continue
        raise Shape(f"a line that is neither a thread header nor typed text: '{cut(line)}'")
    close()
    if not messages:
        raise Shape(f"no '{PARENT}' in the answer")
    if quiet and replies:
        raise Shape(f"the answer says 'No thread messages' and lists {replies} replies")
    if total is None:
        if not quiet:
            raise Shape("no reply block and no 'No thread messages' line: the thread is not known to be whole")
    elif replies != total:
        raise Shape(f"the reply count does not add up: {replies} read, {total} announced")
    if expect_ts and messages[0]["ts"] != expect_ts:
        raise Shape(f"the thread's parent is {messages[0]['ts']}, not {expect_ts}")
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
    one.add_argument("file", help="the connector's messages text")
    one.add_argument("--expect-channel", metavar="ID", help="the channel id that was asked for")
    talk = shapes.add_parser("thread", help="a slack_read_thread answer")
    talk.add_argument("file", help="the connector's messages text")
    talk.add_argument("--expect-channel", metavar="ID", help="the channel id that was asked for")
    talk.add_argument("--expect-ts", metavar="TS", help="the ts of the parent message that was asked for")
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
        # newline="\n": only \n ends a line, as the connector writes it. Universal newlines would turn a \r inside
        # Slack text into a line break, and the text after it into a message of its own.
        with open(args.file, encoding="utf-8", newline="\n") as handle:
            text = handle.read()
    except OSError as error:
        print(f"slack_parse.py: cannot read {args.file}: {error.strerror}", file=sys.stderr)
        return 1
    try:
        if args.shape == "thread":
            parsed = thread(text, args.expect_channel, args.expect_ts)
        else:
            parsed = channel(text, args.expect_channel)
    except Shape as error:
        print(f"slack_parse.py: {error}", file=sys.stderr)
        return 1
    json.dump(parsed, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
