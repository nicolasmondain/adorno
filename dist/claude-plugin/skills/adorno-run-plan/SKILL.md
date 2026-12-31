---
name: adorno-run-plan
description: How the main session executes a run-plan.yaml written by agent:core:router — one delegation per step, capped loops, parallel reviews merged by script, escalations, status.md. Use in workflow:feature:build (and any workflow that unrolls a plan) (a subagent cannot start others, the session does it).
---

# Executing a run plan

0. **Resume first.** From the original worktree, inspect `state.json` with `adorno-github/scripts/run-resume <folder>`.
   Confirm the same workflow. Stop on `resumable: false`. Use the current session's grant for this folder and repo.
   Inspect interrupted work before marking or retrying it, especially commits and PR creation.
1. Run `adorno-run-plan/scripts/run-exec <folder> [--only-read-only] [--max-parallel N] [--review-panel VALUE]`
   from that worktree. Only the main session does this. Forward the workflow's panel override, including `off`.
   A run opened with `--model NAME` (the grant's `model`): the executor's headless calls and the `model` it returns
   use that model, with no tier climb on a loop's last round; the reviewers keep their tiers and their panel, and
   the session passes that model to every agent it starts for the run except them. A forced session
   (`ADORNO_FORCE_MODEL`, started by `run-model`) has one model for the whole session: every headless call uses it,
   the reviewers and the panel included, and `review-run` is never called.
   Both modes are read-only. The default batch limit is four. Without a plan, the router returns YAML for validation
   before the first mark. If handed back to the session, route once without marking the router and run the executor
   again. With a plan, the executor uses the same scheduler as `plan-next` and skips finished work.
   The executor reserves up to 16 automatic agent delegations per run folder in `auto-launches.json`,
   including routing and each expanded panel entry. This bounds headless costs across waves and resumes.
   Each delegation can retry once. If a batch would exceed the limit, `reason: agent-limit` hands the
   first step back before starting the batch. Neither the plan nor `--max-parallel` can raise this limit.
2. On `stopped: needs-session`, run the returned `step` in the session, mark it as below and invoke `run-exec` again.
   This includes builders, workflows and configured routes. Without Claude's CLI or its rendered agent files
   (including Codex and Gemini installs), delegate in the session with the same checks. Give each agent its inputs,
   area skills and ponytail.
   Follow Memory by area on handoffs. The executor shares the session's `memory-sync.json`, uses
   `memory-core-planner.json` or, failing that, `memory-core-intake.json` before a diff exists. A changed
   branch refreshes planning and review from the diff.
   Before native planning the executor also queries past runs for the grant's repository, even without a vault.
   It ranks by checkpoint areas when available, then recency. On a planner handoff, follow `adorno-recall`
   to refresh `past-runs.json` with known areas and non-sensitive search terms.
   With a vault, a `memory-*.json` marker or a `past-runs.json` marker, a runner gets the brief and the whole spec
   only when its provider is in the repo's `models.memory_providers`, the acceptance criteria of the spec alone
   otherwise. This includes earlier runs under the worktree's `.agent-run/`.
   Keep markers on resume even if the vault or index disappears. No reviewer but `agent:review:memory` gets notes.
   A CLI unable to keep its commands inside the worktree returns a failed marker.
   On `partial: true`, inspect the interrupted panel and complete the missing reviews before deciding
   on fixes. Adorno notes use completed prerequisite reviews from the checkpoint. On `reason: review-inputs`,
   inspect missing or inconsistent results before preparing notes in the session.
   The executor can launch only the router, planner, specialist reviews and Adorno branch notes
   (`agent: agent:adorno, out: review-notes.md`). Script steps accept only `script: plan-next` (validate the plan)
   and `script: pr-areas` (classify changes against the repo base). Never run arbitrary text from a plan.
3. On `waiting`, inspect `waiting[].on` and provide missing facts. On `done`, report failures and skipped steps too.
   Escalate blocks, failed or incomplete reviews and exhausted caps. A disputed spec goes back to intake.
   A nonzero budget result stops the run before another batch. Follow the budget stop instructions, then
   `adorno-github/scripts/run-end <id> stopped`. Never ship after a budget stop. A dry run starts nothing.

## Loops and session marks

Use `adorno-github/scripts/run-budget <id>` before each session round or delegation. Add `--run <id>` to these marks.

- Before work, call `run-mark step-begin INDEX NAME --model MODEL` using the step's index and ID (legacy plans
  use the pending name). For a running step check existing effects first. Mark each attempt with
  `run-mark round N CAP --open COUNT --step INDEX --model MODEL`, COUNT being the failing tests or the 🔴 and 🟠 left.
  Exit 4: the previous round reduced nothing. Record it with `run-mark reject APPROACH REASON EVIDENCE` and give the
  `rejected` list to the next agent with another diagnosis, or stop as at the cap. Use the returned round, cap, model and effort when present.
  Run the repo tests and lint or the refactor gate as prescribed by the workflow. A review requesting a fix with
  `fix_with: same_agent` stays running. Choose the fixer's model for round one and record it on the round mark.
  The next escalation uses that model. Delegate fixes and repeat the review in session within its cap.
  Update the verdict before the final mark. On failure, ask `run-exec`
  for the next round before retrying. Keep per-slice outcomes in `slices.log` and self-review notes in `status.md`.
- Finish with `run-mark step-end INDEX NAME [--out RELATIVE_PATH]`. Use `--status failed` on terminal failure.
  Only legacy sequential plans use `--next NAME` before the last step. Mark each builder's self-review with
  `run-mark self-review AGENT N`. Stop on mark errors.
- The executor calls `review-panel`, then `adorno-github/scripts/review-run` for configured runners and the
  restricted native launcher for the others. Each owns its one retry. Check `review-merge --expect` results.
  A runner sends the diff to its provider. Headless charges, separate from the session budget, are in `status.md`.
  They include reported costs for retries. A runner's review file keeps the successful attempt's `cost_usd`.
  Preserve those lines when closing the run.

## Graph inputs

Use the router's YAML subset. Indent with spaces, use block mappings and lists or flow `{...}` and `[...]`
collections, and quote text that contains YAML punctuation. Keep quoted scalars on one line. Avoid tags,
anchors and multiline scalars. Validate with `adorno-run-plan/scripts/plan-next --check <plan file>` before
the first mark. Exit 2 names the problem and line. Keep the plan unchanged thereafter.

Give each step a unique word or hyphenated `id` (unnamed steps get `step-N`). A `needs: [a, b]` list requires
both successes. Failed or skipped prerequisites skip dependents. A reference in `when` waits for the outcome
without requiring success. For a failure handler use `when: build.status == failed` without `needs: [build]`.
Supported predicates are `always`, `never`, `ID.status == done|failed`, `ID.verdict == pass|fix|block`,
`state.blockers > 0` and `areas has NAME`. Use one value per comparison. Precedence is `not`, then `and`,
then `or`. A false condition skips the step. No code runs from the plan.

Record the facts used by conditions as soon as available, before ending their producer. For example,
`run-mark set areas '["api","back"]'`, `run-mark set blockers 0` and `run-mark set review.verdict pass`
for the merged result of the review step named `review`. Use the same `--run <id>` as the other marks.
A completed review keeps its verdict. A started step keeps the blocker count and area names its condition
used. Later updates affect pending steps only and cannot reopen an exhausted plan.

Deliverable: `status.md` up to date and a five-line report — what is done, what was verified, where it stopped and
why, what waits for the owner, and the cost line `run-end` printed.
