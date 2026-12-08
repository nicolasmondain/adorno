---
description: Analyzes all the PRs where your review is requested — a dedicated workspace per PR, specialized reviewers chosen by the touched code, then your agent who slices and writes. By default, a pending review per PR, that you reread and submit yourself.
argument-hint: '[owner/repo] [--mode report|pending|auto] [--post blocking|all] [--include-reviewed] [--direct-only] [--max N] [--unattended]'
model: sonnet
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Input: $ARGUMENTS

**Run** — before any write: `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/run-begin --workflow workflow:review:requested --mode <mode> --level L3 --repo owner/repo [--repo …]` — once the PR list is known, one `--repo` per repo of the kept PRs (a run only covers the repos it names) (`--deny submit` in `pending` mode); keep `id`, `dir` (the run folder) and `journal`. Called by another workflow that already opened its own: reuse it. Always, even after a failure: `run-end <id>`. With no open run, the scripts refuse any write.

Modes of `workflow:pr:review`: `report` (nothing on GitHub), `pending` (default: a pending review, visible only to
you), `auto` (submitted, never `APPROVE` if `allow_approve` is false). `--post blocking|all` (default `all`; any
other value: stop and say so) is passed as is to each PR's steps: with `blocking`, only the 🔴 kept by Adorno are
posted, and a PR with none gets nothing on GitHub.

1. **List** — `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/pr-review-requested [owner/repo]`. Drop and cite in the report:
   - unregistered repos (`registered: false`);
   - drafts (`isDraft`);
   - PRs already reviewed at their current commit (`reviewedHead`), unless `--include-reviewed`;
   - PRs this workflow already analyzed at their current commit (`analyzedHead`), even when nothing was posted, unless
     `--include-reviewed`; a new commit on the PR brings it back;
   - those where you already have a pending review (`pendingReview`): it is yours, leave it alone;
   - requests made to a team only, with `--direct-only`.

   Then keep at most `--max` PRs (5 by default; a positive integer, otherwise stop and say so), in the script's
   order (not yet reviewed first, then least recently updated: the longest-waiting); the others are *deferred*:
   cited in the report.
2. **Announce** — show the kept list (repo, PR, author, size) and the number deferred before starting. More than 10
   PRs (raised `--max`) or a PR of more than 1,500 lines: ask for confirmation, the analysis is expensive;
   `--unattended`: no confirmation.
3. **Analyze** — for each PR, you run through the steps of `workflow:pr:review owner/repo#N --mode <mode> [--post <post>]` yourself
   in the already open run (a subagent cannot launch others). PRs are independent: in batches
   of `max_parallel` (3 by default), launch in the same turn the specialists of all the PRs in the batch. Each PR has its
   own workspace and `reviews/` folder; from each PR, keep in context only its merged `review.json`
   (`review-merge`) and Adorno's pass, never the raw reviews. Each PR ends with its Analysis step, inside the batch:
   `review-analysis build … --producer "adorno workflow:review:requested"` in its folder of the run (`pr-<N>/`).
   Before each batch, `run-budget <id>`: a non-zero exit
   → no further batch: the batch already launched goes to the end, Adorno's pass, its review and its Analysis step
   included; the PRs not started are *skipped* (`Stopped: budget`, orchestration › Runs), and not recorded.
4. **Models and hand-off** — after `run-end`, a budget stop included, for each PR whose Analysis step passed: step
   11 of `workflow:pr:review` (`review-analysis models <dir>/pr-<N> --usage <dir>/usage.json --journal
   <journal>/events.jsonl`, then `store_pr_analysis` when the tool is in your list), one PR after the other.
5. **Report** — a table sorted by urgency: PR (link), author, touched areas, reviewers called, verdict,
   number of points (🔴 / 🟠 / 🟡 / ❓), and the link to the pending review (or submitted in `auto`; with `--post blocking`
   and no 🔴: "nothing posted (no blocker)"). In `report`, the command
   to create the pending review: `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/pr-review-submit owner/repo#N <review-final.json>` (`--post blocking` appended under that flag, and none when it left no comment). Below the table, the deferred
   PRs (repo, PR, author) and how to take them, then the skipped ones (same columns) after a budget stop: rerun the
   workflow, in any mode (the PRs just analyzed drop out in step 1: a `report` run records them too, nothing goes to
   GitHub; `--include-reviewed` takes them again). Then the PRs not recorded, each with why: Analysis step still
   failing, or `recorded: false` (the review was to be posted and was not, `reason`): they come back on the next run.
   Then, per analyzed PR, its `analysis.json` path and its hand-off: stored (the key), skipped (no tool), or refused
   (the tool's message).

Workspaces stay in place for a second pass; `pr-workspace --clean` deletes those of closed PRs.
