---
name: adorno-run-plan
description: How the main session executes a run-plan.yaml written by agent:core:router — one delegation per step, capped loops, parallel reviews merged by script, escalations, status.md. Use in workflow:feature:build (and any workflow that unrolls a plan) (a subagent cannot start others, the session does it).
---

# Executing a run plan

Only the main session delegates: agents never start agents. You hold the plan and the state; each agent gets only
its input.

0. **Resume first.** From the original worktree, before regenerating a plan or repeating work, check the validated
   folder for `state.json`. If present, confirm the workflow matches and run `adorno-github/scripts/run-resume <folder>`.
   On a mismatch or `resumable: false`, give the reason and stop. Skip every index in `done`. Check the effects of
   every `running` step before finishing its mark or retrying it, especially commits and PR creation. On a graph,
   `next` points to one unfinished step. Read the full batch in step 2. On a sequential plan resume at `next` on
   the existing branch. With `next: null`, report the actual outcomes, including failures. Keep rounds, caps and stops. State never
   grants rights. Reopen the run under the current session when necessary and use its new ID for marks and budget checks.
1. Read `run-plan.yaml` and `spec.md` (for an issue fix, `diagnosis.md`). The level is the one of the run opened by the workflow (`run-begin`); never
   widen it.
2. Ask `adorno-run-plan/scripts/plan-next <run folder>` from the worktree. Start the entire `ready` batch in
   the same turn, mark the results (step 7), then ask again. A `parallel` group remains one step. Give each
   agent only its inputs, spec, area skills and `ponytail` from `pr-areas`. Before each delegation, batch and
   loop round run `adorno-github/scripts/run-budget <id>`. Any non-zero exit stops the run (step 5).
   Record `skipped[].why`. If nothing is ready, inspect `waiting[].on` for active work or missing facts
   and stop with the reason if blocked. Never spin. `done` means the graph is exhausted. Report any failures.
3. **Loops**: `loop.evaluator: tests` = the repo's `test`/`lint` commands; send the failing output back to the agent,
   up to `max`. `loop.evaluator: refactor-gate` = those tests, then `adorno-github/scripts/refactor-gate` (no
   existing test changed or lost, `workflow:feature:refactor` step 4); its refusal goes back like a failing test.
   `fix_with: same_agent` = the agent that wrote the slice fixes the review findings. A round that
   fails again climbs, within `max` (the same rule for every capped loop of a workflow):
   - first round: the agent on its own tier;
   - middle rounds (from `max: 3`): the same agent with `effort: high`;
   - last round: one tier up, `fast` → `balanced` → `deep` → `frontier` (in Claude Code the Agent tool's `model`:
     haiku → sonnet → opus → fable, the only values it takes: a tier mapped to another model id does not climb);
     an agent already on `frontier` stays there with `effort: high`; an agent sent to an external route
     (`models.agents.<id>.route`) does not climb.
   Say in `status.md` which round ran on which model.
4. **Reviews**: `review-panel` (`--workflow` = the run's workflow, `--areas` = pr-areas' output saved in the run
   folder, the flag's `--panel` if any; save its output as `panel.json`: the guard refuses `<`/`>` redirects) gives the
   runs `{agent, model, file, skills}` (+ `runner` for a runner of `models.runners`); start them in the same turn (`run-budget` before the batch), each with its
   `model` (Agent tool; `null`: its own tier) and writing its `file` as `<run folder>/<file>`, absolute, never the bare `reviews/…` (no `review` key: one run per reviewer into
   `reviews/<agent>.json`, as before). A run with `runner` starts in that same turn, in the background, through
   `adorno-github/scripts/review-run <model> <agent> <run folder>/<file> <run folder>/brief-<agent slug>@<model>.md
   --repo owner/repo --dir <worktree> --base <base> [--spec <run folder>/spec.md]` (the brief in the run folder, so the
   guard lets the call through), one literal program per call (`review-run` retries itself and writes the
   review or the `failed` marker; never rerun it; no file → write the marker). The diff leaves for the runner's
   provider: said once in `status.md`, with the runners' cost (`runs.ok[].cost_usd`, outside `run-budget`). A native run that fails or leaves no valid review is rerun once on the same model;
   still failing → write `{"agent", "model", "failed": "<reason>"}` at its `file`. Merge with
   `adorno-github/scripts/review-merge --expect panel.json reviews/` and read only the merged result. A `block` stops
   the loop and goes up; `complete: false` is said in `status.md` and goes up too (the ship step makes the PR a draft).
5. **Escalations**: a reviewer disputes the spec, or a test can only pass by changing the spec → back to
   `agent:core:intake`, not to the builder. Cap reached, missing right, unregistered repo → stop. Budget reached
   (`run-budget`: a non-zero exit) → launch nothing more, `status.md` opens with `Stopped: budget`, `run-end <id> stopped`
   (orchestration › Runs).
6. After each step, update `status.md` in the run folder: step, result, rounds used, next action, and the `Ponytail`
   note of an agent's deliverable (lite: the smaller option, ultra: the pushback) and its `Self-review` section,
   both copied as is. At the end, `run-end <id> --status <run folder>/status.md` adds the run's cost line there.
7. Mark steps from the worktree, adding `--run <id>` to each command. Call
   `adorno-github/scripts/run-mark step-begin <index> <name> --model <model>` before delegating and
   `run-mark step-end <index> <name>` after success. On terminal failure add `--status failed`. Stop on a failed
   mark and report it in `status.md`.
   - In a graph use the returned `index` and `id` as the name. Never pass `--next`. A named `per: slice` step
     groups the slices of `plan.md`. Track each slice and its rounds in `slices.log` and `status.md` before
     advancing the group. For independent slices give each its own ID in the original plan.
   - With no graph fields, keep the old order. Number from 1, expanding `per: slice` in plan order.
     Use stable names including the slice number. Add `--next <next-name>` after each nonfinal success.
   - Call `run-mark round <n> <max> "<why>" --model <model>` when a loop round starts (add `--step <index>`
     for concurrent steps), `run-mark self-review <agent> <N>` after a step
   whose agent returned a `Self-review` (`<agent>` its logical id, `<N>` the count of its `Fixed (N):`).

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
