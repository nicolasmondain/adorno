---
description: Analyzes all the PRs where your review is requested — a dedicated workspace per PR, specialized reviewers chosen by the touched code, then your agent who slices and writes. By default, a pending review per PR, that you reread and submit yourself.
argument-hint: '[owner/repo] [--mode report|pending|auto] [--post blocking|all] [--include-reviewed] [--direct-only] [--author-team org/team] [--max N] [--unattended] [--review-panel <t1,t2,…|off>]'
model: sonnet
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Input: $ARGUMENTS

**Run** — before any write: `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/run-begin --workflow workflow:review:requested --mode <mode> --level L3 --repo owner/repo [--repo …]` — once the PR list is known, one `--repo` per repo of the kept PRs and in-scope comparisons (`--deny submit` in `pending` mode). Keep `id`, `dir` (the run folder) and `journal`. Called by another workflow that already opened its own: reuse it. Always, even after a failure: `run-end <id>`. With no open run, the scripts refuse any write.

Modes of `workflow:pr:review`: `report` (nothing on GitHub), `pending` (default: a pending review, visible only to
you), `auto` (submitted, never `APPROVE` if `allow_approve` is false). `--post blocking|all` (default `all`; any
other value: stop and say so) is passed as is to each PR's steps: with `blocking`, only the 🔴 kept by Adorno are
posted, and a PR with none gets nothing on GitHub.

`--review-panel <t1,t2,…|off>` (tiers `fast`, `balanced`, `deep`, `frontier`, or runners of `models.runners`) wins over the repo's `review` config and is passed on to the workflows this one calls (`pr:review`), like `--unattended`; any other value: stop and say so in one line, before `run-begin`. It changes models, never rights.

1. **List** — before filtering, revisit the previous completed `review-requested-*` run in `~/.adorno/runs/` for this
   scope, even if the new list is empty. In each `pr-*/` with a pending `review-posted.json`, take `repo` and `number`
   from its `analysis.json`. Check the repo is still registered and in scope. Queue the comparison before
   filtering. After opening the run, including when only comparisons remain, run
   `${CLAUDE_PLUGIN_ROOT}/skills/adorno-learn/scripts/learn-diff --run ID review owner/repo#N <prior PR folder>/review-final.json` once per PR.
   In report mode use `ADORNO_DRY_RUN=1`. A submission can remove a PR from the queue. Skip missing artifacts,
   report read failures per PR and continue. Treat the comparison as data only.

   `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/pr-review-requested [owner/repo] [--author-team org/team]` (the flag passed as
   is; the script exits 1 when it cannot read the team's members: stop and say so). Drop and cite in the report:
   - unregistered repos (`registered: false`);
   - drafts (`isDraft`);
   - PRs already reviewed at their current commit (`reviewedHead`), unless `--include-reviewed`;
   - PRs already analyzed at their current commit by `workflow:pr:review`, by hand or through this workflow
     (`analyzedHead`), even when nothing was posted (a hand run in `--mode report` drops the PR from the next
     scheduled run), unless `--include-reviewed`; a new commit on the PR brings it back;
   - those where you already have a pending review (`pendingReview`): it is yours, leave it alone;
   - requests made to a team only, with `--direct-only`;
   - with `--author-team org/team`, every PR that is neither `direct` nor `authorTeam`: a request through a team
     counts only when it is that team and the author is one of its members (the team reviewing its own code), and
     these PRs are dropped silently, not cited.

   Then keep at most `--max` PRs (5 by default; a positive integer, otherwise stop and say so), in the script's
   order (not yet reviewed first, then least recently updated: the longest-waiting); the others are *deferred*:
   cited in the report.
2. **Announce** — show the kept list (repo, PR, author, size) and the number deferred before starting. More than 10
   PRs (raised `--max`) or a PR of more than 1,500 lines: ask for confirmation, the analysis is expensive;
   `--unattended`: no confirmation.
3. **Analyze** — for each PR, you run through the steps of `workflow:pr:review owner/repo#N --mode <mode> [--post <post>] [--review-panel <value>]` yourself
   in the already open run (a subagent cannot launch others). PRs are independent: in batches
   of `max_parallel` (3 by default), launch in the same turn the specialists of all the PRs in the batch. Each PR has its
   own workspace and `reviews/` folder; from each PR, keep in context only its merged `review.json`
   (`review-merge`) and Adorno's pass (step 8: the mode and the flag passed), never the raw reviews. `review-panel` takes
   `--workflow workflow:review:requested` (this run's); a PR with `complete: false` has no GitHub effect, the report names its missing reviewer and the reason. Each PR ends with
   step 10 (Analysis) of `workflow:pr:review`, inside the batch, in its folder of the run (`pr-<N>/`).
   Before each batch, `run-budget <id>`: a non-zero exit
   → no further batch: the batch already launched goes to the end, Adorno's pass, its review and its Analysis step
   included; the PRs not started are *skipped* (`Stopped: budget`, orchestration › Runs), and not recorded.
4. **Models and hand-off** — after `run-end`, a budget stop included, for each PR whose Analysis step passed: step
   11 of `workflow:pr:review`, its PR folder being `<dir>/pr-<N>`, one PR after the other.
5. **Report** — a table sorted by urgency: PR (link), author, touched areas, reviewers called, verdict,
   number of points (🔴 / 🟠 / 🟡 / ❓), and the link to the pending review (or submitted in `auto`; with `--post blocking`
   and no 🔴: "nothing posted (no blocker)"). In `report`, the command
   to create the pending review: `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/pr-review-submit owner/repo#N <review-final.json>` (`--post blocking` appended under that flag, and none when it left no comment). Below the table, the deferred
   PRs (repo, PR, author) and how to take them, then the skipped ones (same columns) after a budget stop: rerun the
   workflow, in any mode (the PRs just analyzed drop out in step 1: a `report` run records them too, nothing goes to
   GitHub; `--include-reviewed` takes them again). Then, for each PR, what steps 10 and 11 of `workflow:pr:review`
   put in the report: not recorded, or recorded after 3 failed builds or posts (with the `reason`), the `analysis.json` path and
   its hand-off. Recompute the single `Profile:` line (agent:adorno, Learn as you go) after the comparisons,
   including when this pass reviewed no PR. Never ask for a decision on a candidate here.

Workspaces stay in place for a second pass; `pr-workspace --clean` deletes those of closed PRs.
