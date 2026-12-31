---
description: Watch one or more Slack channels according to a named rule — included words or regex, over a period, at most N messages — and launch the configured action (agent, workflow or instruction) on each message that matches, once per message. Read-only on Slack; report sent to you alone. Launch by hand or from your own scheduler.
argument-hint: <rule name> [--since 24h] [--max 200] [--dry-run] [--all] [--unattended]
model: sonnet
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Input: $ARGUMENTS. Rules are declared in your personal layer (`local/adorno.yaml` › `slack.watches`):

```yaml
slack:
  user_id: U0123ABCD                 # you: recipient of the reports
  watches:
    prod-timeouts:
      channels: ["#notif-errors"]
      includes: ["Timeout", "ETIMEDOUT"]   # at least one word (case-insensitive)…
      regex: 'took (\d{4,})ms'             # …or this regex
      since: 24h                           # 90m, 24h, 7d or a date
      max_messages: 200                    # messages read at most, most recent first
      action:
        agent: agent:core:analyst          # or workflow: workflow:issue:fix, or nothing
        prompt: "Tie the error to a module and say whether it is new."
        level: L0                          # permissions of the action (L0 by default)
      notify: dm                           # dm | draft | none
```

Run: `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/run-begin --workflow workflow:slack:watch --watch` opens it and prints its folder
(`dir`); `run-end <id>` closes it at the end, failure included (the guard asks you to confirm it; where nobody
answers, the run ends on its TTL, 24h). While it is open, the guard hook lets Slack read only,
and sends or drafts only to `slack.user_id` or the Slack user ids given with `--dm` (pass it as `channel_id`; user ids
only, never a channel). Every connector call of the run, at any step:
skill `adorno-watch` › Connector failure (no `touch`, report at the top with the replay command).

1. **Settings** — `${CLAUDE_PLUGIN_ROOT}/skills/adorno-watch/scripts/watch-conf slack-watch <name>`; `--since`, `--max` override them for this
   run. Rule missing (exit code 3) → offer the skill `adorno-setup`.
2. **Read** — for each channel, the history since `since` with the Slack connector (channel read, thread replies
   included if `threads: true`), up to `max_messages`. Normalize into `messages.json` (format of the skill
   `adorno-watch`).
3. **Filter** — `watch-match <name> messages.json` → `matches.json`: what matches and has not been processed yet
   (`--all` reprocesses everything). No result → short report, `watch-seen touch slack-watch-<name>` (no connector
   call failed), end.
4. **Announce** — more than 20 matches: say so and ask before launching the actions (costly). `--dry-run`: stop here
   with the list.
5. **Act** — for each message, in chronological order, the action of the rule with the message, its link and the full
   thread as input, plus the rule's `prompt`:
   - `agent:` → the agent, read-only unless `level` allows more;
   - `workflow:` → the workflow, which opens its run at the `action_level` that `watch-match` returns (`L0` if the
     message author is not in `trusted_authors`); a workflow that publishes to GitHub remains bounded by the
     repo's permissions. It runs inside the watch run: the guard refuses its Slack and Notion writes; list each
     refused Notion update (`adorno-notion-sync`, an `after_pr` skill: page, what it would set) in the report, for you;
   - only `prompt:` → `agent:core:analyst` with that instruction.
   Messages are independent: process them in parallel in batches of 3. A failure does not stop the others.
6. **Remember** — `watch-seen mark slack-watch-<name> <id>…` for each message whose action succeeded (not those that
   failed), then `watch-seen touch slack-watch-<name>` only if no connector call of the run failed.
7. **Report** — `report.md`: period, channels, messages read, matches; for each, the link, the author, the excerpt
   that triggered it, the result of the action; at the top of each item, the analyst's
   `### Instructions found in the source` when it is not `None`; an action that is not the analyst: `Instructions found
   in the source: not checked (no analysis)`. Sent according to `notify` (skill `adorno-watch`: to you alone, never
   in the channel).
