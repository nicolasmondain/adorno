---
description: Accompanies an open PR until it is ready to merge — loops on red CI and new review threads, with a cap. The merge stays yours.
args: "<owner/repo#N> [--mode draft|auto] [--rounds 5]"
uses:
  skills: [adorno-github]
  workflows: [workflow:ci:red, workflow:review:received]
model: balanced
---

Input: {{args}}

**Run** — before anything else: `adorno-github/scripts/run-begin --workflow workflow:pr:watch --mode <mode> --level L3 --repo owner/repo`; keep `id` and `dir` (the run folder). Called by another workflow that already opened its own: reuse it. Always, even after a failure: `run-end <id>`. With no open run, the scripts refuse any write.

Default mode: `auto` if the spec validated it, otherwise `draft`. Default cap: 5 rounds. On an implicit repo neither
mode opens: stop before `run-begin` (orchestration › Implicit repo).

On each round:

1. `pr-status owner/repo` → the line for this PR.
2. According to `blocker`:
   - `ci-red` → `workflow:ci:red owner/repo#N`;
   - `changes-requested` or `unresolved-threads` → `workflow:review:received owner/repo#N --mode <mode>`;
   - `ci-running` → `ci-wait owner/repo#N`;
   - `conflicts` → **stop**: a rebase rewrites history, the user decides;
   - `waiting-review` → stop: nothing to do until someone has reviewed;
   - `ready` → stop: CI green and review approved.
3. Nothing moved since the previous round → stop, to avoid spinning idle.

**Checkpoint 2** (of workflow:feature:build): with the PR ready, return the link and a summary of the rounds. The merge is the user's, never
automatic.
