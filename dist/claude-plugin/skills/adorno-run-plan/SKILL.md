---
name: adorno-run-plan
description: How the main session executes a run-plan.yaml written by agent:core:router — one delegation per step, capped loops, parallel reviews merged by script, escalations, status.md. Use in workflow:feature:build (and any workflow that unrolls a plan) (a subagent cannot start others, the session does it).
---

# Executing a run plan

Only the main session delegates: agents never start agents. You hold the plan and the state; each agent gets only
its input.

0. **Resume first.** From the original worktree, before regenerating a plan or repeating work, check the validated
   folder for `state.json`. If present, confirm the workflow matches and run `adorno-github/scripts/run-resume <folder>`.
   On a mismatch or `resumable: false`, give the reason and stop. Otherwise skip every index in `done` and start at
   `next` on the existing branch. With `next: null`, report completion. Check the unfinished step's effects before
   retrying it, especially commits and PR creation. Keep the recorded rounds, caps and stop conditions. State never
   grants rights. Reopen the run under the current session when necessary and use its new ID for marks and budget checks.
1. Read `run-plan.yaml` and `spec.md` (for an issue fix, `diagnosis.md`). The level is the one of the run opened by the workflow (`run-begin`); never
   widen it.
2. For each step, delegate to the agent named, passing only its input (the previous deliverable and the spec) and the `skills` of its areas and the `ponytail` level (`pr-areas`), never
   the whole history. `parallel` steps: start them in the same turn. Before each step and each loop round,
   `adorno-github/scripts/run-budget <id>`: a non-zero exit → stop (step 5).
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
7. Mark steps from the worktree, adding `--run <id>` to each command. Number the executed plan from 1, expanding
   `per: slice` in plan order and keeping each parallel group together. Use stable names, including the slice number.
   Call `adorno-github/scripts/run-mark step-begin <index> <name> --model <model>` before a step and
   `run-mark step-end <index> <name> --next <next-name>` after success. Omit `--next` only at the end of the plan.
   On failure use `--status failed` instead of `--next`. Stop on a failed mark and report it in `status.md`.
   Call `run-mark round <n> <max> "<why>" --model <model>` when a loop round starts, `run-mark self-review <agent> <N>` after a step
   whose agent returned a `Self-review` (`<agent>` its logical id, `<N>` the count of its `Fixed (N):`).

Deliverable: `status.md` up to date and a five-line report — what is done, what was verified, where it stopped and
why, what waits for the owner, and the cost line `run-end` printed.
