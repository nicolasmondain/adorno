#!/usr/bin/env python3
"""The PreToolUse hook the child that sends one Slack message gets (adorno-slack).

Usage: slack_send_hook.py DIR   — DIR is the folder slack_send.py made: it holds expect.json, the call asked for,
and takes the first-call marker. The child's --settings names this command, so the message itself is never in it.
Reads the hook event on stdin (tool_name, tool_input) and answers {"hookSpecificOutput": …} on stdout.
It allows one call only, of the one tool, whose tool_input is exactly the object asked for: the same keys, the same
strings, the message byte for byte. The first call takes the marker exclusively, before it is checked, so a second
call is denied even when the first was refused; another channel, an altered text or an extra key is denied too.
Anything it cannot read is denied: nothing goes out unenforced. The reason never repeats the message.
"""
import json
import os
import sys

DENY, ALLOW = "deny", "allow"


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
    wrong = sorted(k for k in wanted if not isinstance(got[k], str) or got[k] != wanted[k])
    return "not the values asked for: " + ", ".join(wrong) if wrong else ""


def main(argv):
    if len(argv) != 1:
        answer(DENY, "slack_send_hook: expected one argument, the send's folder")
        return 0
    folder = argv[0]
    try:
        with open(os.path.join(folder, "expect.json"), encoding="utf-8") as handle:
            expect = json.load(handle)
        tool, wanted = expect["tool"], expect["input"]
        if not isinstance(tool, str) or not isinstance(wanted, dict):
            raise ValueError("expect.json is not a tool and an input")
    except (OSError, ValueError, KeyError, TypeError) as error:
        answer(DENY, f"slack_send_hook: cannot read the send to check ({type(error).__name__})")
        return 0
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = {}
    if not isinstance(event, dict):
        event = {}
    # One call per send: the marker is taken exclusively and before the check, so a refused call still uses it.
    try:
        os.close(os.open(os.path.join(folder, "first"), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        answer(DENY, "slack_send_hook: one message per send: a second call is denied")
        return 0
    except OSError as error:
        answer(DENY, f"slack_send_hook: cannot mark the first call ({error.strerror})")
        return 0
    if event.get("tool_name") != tool:
        answer(DENY, f"slack_send_hook: another tool than the one this send allows ({event.get('tool_name')})")
    elif differs(wanted, event.get("tool_input")):
        answer(DENY, "slack_send_hook: " + differs(wanted, event.get("tool_input")))
    else:
        answer(ALLOW, "slack_send_hook: the message asked for, once")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
