#!/usr/bin/env python3
"""The PreToolUse hook every Slack child gets (adorno-slack).

Usage: slack_hook.py DIR   — DIR holds expect.json: {"tool": …, "input": {…}} and, for a send, "once": true, the
folder then also taking the first-call marker. The child's --settings names this command, so neither the tool's
name nor the message is ever in it.
Reads the hook event on stdin (tool_name, tool_input) and answers {"hookSpecificOutput": …} on stdout. ToolSearch
is allowed: it only loads a tool's schema. The one tool the child was asked for is allowed with exactly the input
asked for: the same keys, the same types, the same strings, the message byte for byte. Everything else is denied,
so the user's own allow rules never widen what the child may do. With "once", the marker is taken exclusively and
before the check, so a second call is denied even when the first was refused. Anything it cannot read is denied:
nothing goes out unenforced. The reason never repeats the message.
"""
import json
import os
import sys

DENY, ALLOW = "deny", "allow"
SEARCH = "ToolSearch"   # loading a tool's schema: no side effect, allowed as often as the child asks


def answer(decision, reason):
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                      "permissionDecisionReason": reason}}, sys.stdout)
    sys.stdout.write("\n")


def differs(wanted, got):
    """What is not the call asked for, by key name only: the message is never echoed back."""
    if not isinstance(got, dict):
        return "the input is not an object"
    keys = sorted(set(wanted) ^ set(got))
    if keys:
        return "the keys differ: " + ", ".join(keys)
    wrong = sorted(k for k in wanted if type(got[k]) is not type(wanted[k]) or got[k] != wanted[k])
    return "not the values asked for: " + ", ".join(wrong) if wrong else ""


def mark(folder):
    """Takes the first-call marker exclusively -> None, or why the call cannot be marked."""
    try:
        os.close(os.open(os.path.join(folder, "first"), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        return "one message per send: a second call is denied"
    except OSError as error:
        return f"cannot mark the first call ({error.strerror})"
    return None


def main(argv):
    if len(argv) != 1:
        answer(DENY, "slack_hook: expected one argument, the child's folder")
        return 0
    folder = argv[0]
    try:
        with open(os.path.join(folder, "expect.json"), encoding="utf-8") as handle:
            expect = json.load(handle)
        tool, wanted, once = expect["tool"], expect["input"], expect.get("once") is True
        if not isinstance(tool, str) or not isinstance(wanted, dict):
            raise ValueError("expect.json is not a tool and an input")
    except (OSError, ValueError, KeyError, TypeError) as error:
        answer(DENY, f"slack_hook: cannot read the call to check ({type(error).__name__})")
        return 0
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = {}
    if not isinstance(event, dict):
        event = {}
    name = event.get("tool_name")
    if name == SEARCH:
        answer(ALLOW, "slack_hook: loading a tool's schema, no call made")
        return 0
    if once:
        why = mark(folder)
        if why:
            answer(DENY, "slack_hook: " + why)
            return 0
    if name != tool:
        answer(DENY, f"slack_hook: another tool than the one this child allows ({name})")
    elif differs(wanted, event.get("tool_input")):
        answer(DENY, "slack_hook: " + differs(wanted, event.get("tool_input")))
    else:
        answer(ALLOW, "slack_hook: the call asked for" + (", once" if once else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
