---
name: adorno-flow
description: Shows, in the conversation only, the flow of a workflow run as its journal recorded it up to now (or up to a given time) — the agents that ran and the tools each used, the round trips between the session and the agents, the steps, fix rounds and review verdicts, every time the owner stepped in (prompt, answer) and every permission asked or refused. ASCII for the terminal; a Mermaid version with no free text for a diagram pasted into Notion or GitHub. Use when the owner asks to see a run's flow, what the agents did, or where a run stands.
---

# adorno-flow

Draws a run from its journal (`adorno-journal`): `~/.adorno/runs/<slug>-<run id>/events.jsonl`, and
`enriched.jsonl` once `run-end` has read the transcripts. The script reads and prints; it writes no file, and its
output is never published by this skill (no PR, comment, Slack or Notion page). The Mermaid version is for the owner to
paste themself.

## Steps

1. Run the script (path relative to this skill's folder):

   ```sh
   scripts/flow.py [RUN] [--until TIME] [--format ascii|mermaid] [--width N]
   ```

   - `RUN`: a run id (`20261204T113255-98416-13118`) or its folder name; without it, the run open for this session,
     else the most recent journal. An open run is drawn as it stands: the flow up to now.
   - `--until 14:32` (local time, `HH:MM[:SS]`) or an ISO UTC instant: the flow as it stood then.
   - `--format mermaid` only when the owner asks for a diagram to paste elsewhere.
   - `--width`: the terminal's width (default 160). Too many agent kinds for it: one line per exchange instead of
     lanes.
2. Copy its output **verbatim** in your reply, in a fenced block (` ```text ` for ascii, ` ```mermaid ` for mermaid):
   the output of a shell command does not always reach the owner's screen. Do not redraw, shorten or comment inside
   the block.
3. Under it, at most three lines on what the owner asked about (where the run stands, a loop that went round, a
   refusal), each pointing at the line of the flow it reads. Nothing else.

Exit 1: no journal to read (no run recorded, or nothing before `--until`), say so. Exit 2: fix the arguments.

## What it shows

- **Header**: workflow, mode, level, repos, start → last event, how it ended (or `still open`); how many times the
  owner stepped in, permissions, guard decisions.
- **Agents**: one line per kind (`review:code ×5`): models, time (the sum of its instances, `+` when one still
  runs), tokens and the tools used, with the session first.
- **Flow**: a lane for you, the session, each agent kind (its instances share it, drawn while one lives) and GitHub.
  `▶` an agent starts (`#n`, model), `◀` it returns (time, tools, tokens); `✍` your prompt or answer; `❓` a question
  to you; `◆` a permission Claude Code asked you or its auto mode refused (`🔐`), or a guard decision (`🛡`); `●` a
  review verdict with the merged severities; `═` a step of the plan; `┄` a fix round; `session used …` what the
  session did between two of its moves.

The Mermaid version has the same lanes and exchanges with **no free text**: no prompt, answer, question, command,
path, step name, repo, branch or URL; only actor kinds, exchange kinds, models, tool names, counts, durations and
severities.

## Limits

- What the journal does not hold, the flow does not show: a run without the hooks (`bin/kit install`), a Codex or
  Gemini session (scripts only), the owner's answer to a permission dialog (a call let through shows as its
  `tool.call`), a `consult` or a handoff through a file (`adorno-journal` › Not recorded).
- Prompts, questions and commands are the journal's excerpts, already redacted, then cut to one line.
- Model turns and tokens come from `enriched.jsonl`: while a run is open, tokens show `0` until `run-end`.
