---
description: Fix a bug from a GitHub issue, a Slack thread, a Notion page, a prompt or a validated spec, with or without a plan or proposed fix — investigation that challenges it, a video of the bug in the interface, red test, minimal fix, the same user path on video without the error, review and fix until clean, PR ready for review ("Fixes #n" if there is an issue) without asking, CI and review follow-up.
args: "<owner/repo#N | Slack / Notion links | bug description with owner/repo | .agent-run folder> [a plan or fix: a .md file, pasted, or a Notion link] [--review-panel <t1,t2,…|off>]"
roles: [fix, perf, review]
uses:
  skills: [adorno-github, adorno-inputs, adorno-notion-sync, adorno-run-plan, adorno-recall]
  agents: [agent:fix:investigate, agent:fix:patch, agent:chore:deps, agent:ci:fix, agent:docs:write, agent:fix:security, agent:refactor:simplify, agent:test:e2e, agent:test:unit, agent:perf:front, agent:perf:mongodb, agent:perf:nodejs, agent:review:api, agent:review:back, agent:review:code, agent:review:front, agent:review:mongodb, agent:review:sql, agent:review:ponytail, agent:review:security, agent:review:tests]
  workflows: [workflow:pr:ship, workflow:pr:watch]
model: balanced
---

Input: {{args}}

**Run** — as soon as checkpoint 1 is passed (before it, everything is read-only): `adorno-github/scripts/run-begin --workflow workflow:issue:fix --mode auto --level <level of diagnosis.md § Gate> --repo owner/repo --dir <absolute diagnosis folder>`; keep `id` and `dir` (the run folder). Called by another workflow that already opened its own: reuse it. Always, even after a failure: `run-end <id>`. Without an open run, the scripts refuse any write.

Given a folder with a validated `diagnosis.md` and `state.json`, check the diagnosis gate and apply
`adorno-run-plan` step 0 before any new investigation. Reuse the branch and plan. After a fresh checkpoint 1,
write this `run-plan.yaml`.

```yaml
workflow: workflow:issue:fix
steps: [patch, ship, watch]
```

Mark these three steps as in `adorno-run-plan` step 7, starting with the patch in step 4 below. At a stop, record the reason and
`/adorno-issue-fix <run folder>` in `status.md`, keeping the budget stop rules.

`--review-panel <t1,t2,…|off>` (tiers `fast`, `balanced`, `deep`, `frontier`, or runners of `models.runners`) wins over the repo's `review` config and is passed on to the workflows this one calls (`pr:ship`), like `--unattended`; any other value: stop and say so in one line, before `run-begin`. It changes models, never rights.

1. **What is reported**, in a new `.agent-run/` folder: write the request as given in `request.md` (skill
   `adorno-inputs` § 1: with your file tool), then `adorno-inputs/scripts/input-refs < <folder>/request.md >
   <folder>/refs.json`;
   - an issue (`owner/repo#N` or its link): `adorno-github/scripts/issue-fetch` → `issue.json`;
   - links (Slack thread where the bug is reported, Notion page) or a file: `source.md` (skill `adorno-inputs`); an
     issue cited in the sources is read too; a plan or proposed fix (a `.md` file, a Notion page) goes to its
     § Provided plan, a pasted one stays in `request.md`;
   - an `.agent-run` folder with a validated `spec.md`: it stands in for the report, and still goes through step 2;
   - only a description: it stands in for the report, and the repo must be named in it (or be the current clone).
2. Before investigation, run `adorno-recall/scripts/run-recall --repo owner/repo` with known areas and search
   terms. Follow the skill's private handoff for `<run folder>/past-runs.json`.
   `agent:fix:investigate` reproduces from this report and writes `diagnosis.md`. No repro possible → draft a reply
   (on the issue or the original thread, never posted) in English asking for what is missing, handed to the user;
   stop.
3. **Checkpoint 1** — `workflow:spec:new` step 5 (`max_level` from `repo-conf owner/repo`), reading `diagnosis.md`
   for `spec.md` throughout (`status.md`: `diagnosis.md § Assumptions`; the answers go into `diagnosis.md`,
   `fix:investigate` re-evaluates); when it goes on: `run-begin` (Run above) then step 4 in the same turn, never
   `workflow:spec:new` step 6. Once passed, either way: `adorno-notion-sync start <.agent-run folder> owner/repo`
   (the Notion page of the report gets the repo's `notion_spec.start` properties; nothing to do without a Notion
   page or without that setting).
4. Branch `fix/<n>-<slug>` (no issue: `fix/<slug>`) from the base. **Before any change**, the bug on video: the
   `qa` agent of the diagnosis's area (`pr-areas` `by_area.<a>.qa`, null: `fallbacks.qa`) writes the user path of
   the repro of `diagnosis.md` in `<.agent-run folder>/qa/journeys.md` and records it on the branch as it is, in the
   screen that shows the bug → `qa/before-<journey>.<ext>`, the error visible in it. The repo has an `e2e` command
   (`repo-conf` › `e2e`): that recording is a committed spec's run (`agent:test:e2e` § The repo's e2e suite): the
   spec, marked expected-to-fail per the runner's convention, in a `test(e2e):` commit on the branch, run from the
   branch with video on against the app started from the code before the change (`git worktree add <run>/before
   <merge base>`); after the fix, a second `test(e2e):` commit removes the mark (the squash merge keeps only that
   one: the `before-` lives in the run and the PR). Depth `smoke` (`diagnosis.md` § QA): nothing recorded, the red
   test and `qa/tests.log` are the proof. A bug no screen reaches: no video, its `No interface: <journey> — <why>;
   proof: <tests>` line in `qa/qa.md` (`agent:test:e2e` § No interface), the red test is its proof. A bug that
   recording does not show: `status.md` says why, and the PR will go out as draft (`workflow:pr:ship` step 5). Then the agent of the diagnosis's
   area (`pr-areas`
   `by_area.<a>.fix` for a `bug`, `.perf` for a `perf`, null: `fallbacks.perf` with its `skills`), with the `skills` of that area: red test, fix, green suite; the session copies its `Self-review` into `status.md` and runs `run-mark self-review <agent> <N> --run <id>` (`<N>` from its `Fixed (N):`).
5. `workflow:pr:ship owner/repo <branch> <worktree> <.agent-run folder> [--review-panel <value>]`, without asking: `commit_skill`, the review
   loop (area reviewers and `agent:adorno` against the diagnosis and the report: every 🔴 or 🟠 back to the `fix` or `perf`
   of its file's area, two rounds), then `pr_skill`, ready for review once clean, with `Fixes #N` in the description if there is an issue
   (otherwise the links of the sources, if the team can access them), then `workflow:pr:watch`. Its step 5 records
   the same journey on the last commit, without the error (`qa/after-<journey>.<ext>`), and puts both videos in the
   PR.
