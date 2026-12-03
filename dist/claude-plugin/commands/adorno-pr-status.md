---
description: Status of all your open PRs (or those of one repo) — review, CI, unresolved threads, and what blocks each one. Read-only.
argument-hint: '[owner/repo]'
model: haiku
effort: low
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Input: $ARGUMENTS

1. `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/pr-status $ARGUMENTS` (read-only: no run to open).
2. Return a table sorted by urgency — `ci-red`, `changes-requested`, `unresolved-threads`, `conflicts`,
   `waiting-review`, `ci-running`, `draft`, `ready` — with: PR (link), title, blocker, who is waiting on whom
   (`waitingOn`), last update.
3. Under the table, one line per useful action, as a ready-to-run command
   (`workflow:review:received owner/repo#N`, `workflow:ci:red owner/repo#N`).
4. PRs from unregistered repos are listed separately, with no action proposed. A repo where `repo-conf owner/repo`
   (once per distinct repo) returns `implicit: true` gets only `workflow:review:received owner/repo#N --mode report`.
