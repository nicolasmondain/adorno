---
description: Handles a red CI on a PR — diagnosis from the logs, a single rerun if flaky, otherwise a fix by the designated agent, committed and pushed without asking (workflow:pr:ship), the PR description updated if the scope moved. Use as soon as a check fails.
args: "<owner/repo#N> [--review-panel <t1,t2,…|off>]"
roles: [fix, perf]
uses:
  skills: [adorno-github, adorno-watch]
  agents: [agent:ci:debug, agent:fix:patch, agent:test:unit, agent:refactor:simplify, agent:chore:deps, agent:ci:fix, agent:docs:write, agent:fix:security, agent:test:e2e, agent:perf:front, agent:perf:mongodb, agent:perf:nodejs]
  workflows: [workflow:pr:ship]
model: balanced
---

Input: {{args}}

**Run** — before anything else: `adorno-github/scripts/run-begin --workflow workflow:ci:red --mode auto --level L3 --repo owner/repo`; keep `id` and `dir` (the run folder). Called by another workflow that already opened its own: reuse it. Always, even after a failure: `run-end <id>`. With no open run, the scripts refuse any write.

`--review-panel <t1,t2,…|off>` (tiers `fast`, `balanced`, `deep`, `frontier`, or runners of `models.runners`) wins over the repo's `review` config and is passed on to the workflows this one calls (`pr:ship`), like `--unattended`; any other value: stop and say so in one line, before `run-begin`. It changes models, never rights.

1. `agent:ci:debug` reads `ci-failed {{args}}` and writes `ci.md` (class, cause, designated agent).
2. According to the class:
   - **infra**: nothing to fix; report and stop.
   - **flaky**: `ci-rerun owner/repo <run>` only once, then `ci-wait`. Relapse → treat as a real failure.
   - **real failure**: the designated agent fixes on the PR's branch, in its worktree (`pr-workspace {{args}}`), with the `skills` of its files' areas (`pr-areas --files`);
     tests and lint locally first, one typed commit. The session copies the fixer's `Ponytail` note (if any) and its `Self-review`
     into `<worktree>/.agent-run/<date>-ci-<branch slug>/status.md`, then runs `run-mark self-review <agent> <N>` (`<N>` from its `Fixed (N):`). Then
     `workflow:pr:ship owner/repo <branch> <worktree> <worktree>/.agent-run/<date>-ci-<branch slug>/ [--review-panel <value>]`: the
     repo's `commit_skill` for what is left, `pr-push` (or the repo's `pr_skill` pushes itself), the title and
     description updated if the fix moved the scope.
3. `ci-wait {{args}}`. Still red after two fix attempts: stop.
4. Report: check, class, what was done (commit or rerun), final CI state.
   When dispatched directly by `workflow:day:triage`, only after green CI and a completed report, record
   the original queued `/ci@` ID with `adorno-watch/scripts/watch-seen mark review-received <id>`.
