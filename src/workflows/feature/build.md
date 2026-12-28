---
description: Take a feature end to end — scoping, routing, sliced plan, build by the feat agents, parallel review, commit and PR with the final video of the feature, without asking (workflow:pr:ship), follow-up until ready to merge. Stops for you only on a blocking point of the spec or the plan, and at the merge.
args: "<the request, Slack / Notion / GitHub links, a plan (a .md file, pasted, or a Notion link), or the .agent-run folder of a validated spec> [--mode discuss|confirm] [--review-panel <t1,t2,…|off>]"
roles: [build, qa, review, fix, perf]
uses:
  skills: [adorno-run-plan, adorno-inputs, adorno-notion-sync, adorno-memory, adorno-recall]
  agents: [agent:core:router, agent:core:planner, agent:review:code, agent:review:security, agent:review:tests, agent:review:ponytail, agent:test:e2e, agent:adorno, agent:chore:deps, agent:docs:write, agent:feat:api, agent:feat:back, agent:feat:front, agent:test:unit, agent:review:api, agent:review:back, agent:review:front, agent:review:mongodb, agent:review:sql, agent:ci:fix, agent:fix:patch, agent:fix:security, agent:refactor:simplify, agent:perf:front, agent:perf:mongodb, agent:perf:nodejs]
  workflows: [workflow:spec:new, workflow:pr:ship, workflow:pr:watch]
model: balanced
---

Input: {{args}}

**Run** — as soon as checkpoint 1 is passed, by auto-continue or by your answer (before it, everything is read-only): `adorno-github/scripts/run-begin --workflow workflow:feature:build --mode auto --level <level of spec.md § Gate> --repo owner/repo --dir <absolute spec folder>`; keep `id` and `dir` (the run folder). Called by another workflow that already opened its own: reuse it. Always, even after a failure: `run-end <id>`. Without an open run, the scripts refuse any write.

On a validated folder with `state.json`, apply `adorno-run-plan` step 0 before routing or planning. Keep both plans
and follow the remaining steps only. On a fresh plan, start marking at its first step, including the planner if listed.

`--review-panel <t1,t2,…|off>` (tiers `fast`, `balanced`, `deep`, `frontier`, or runners of `models.runners`) wins over the repo's `review` config and is passed on to the workflows this one calls (`pr:ship`), like `--unattended`; any other value: stop and say so in one line, before `run-begin`. It changes models, never rights.

1. **Scope** — without a validated spec, `workflow:spec:new {{args}}` first (checkpoint 1, conditional:
   orchestration › Challenge gate): an idea is discussed, a clear prompt, links or a plan (file, pasted, Notion) are
   confirmed. Nothing blocking, in an attended session: the run goes on in the same turn; a blocking point: it waits
   for your answer, then goes on without a second "yes". A plan that is already written goes into `spec.md`
   § Provided plan, and `core:planner` follows it. An `.agent-run` folder whose `spec.md` § Gate reads
   `auto-continued` or `waited · answered` is validated: no gate; `pending` → `workflow:spec:new` step 5 on that
   `spec.md` first; no § Gate → `agent:core:intake` (`workflow:spec:new` step 4, `confirm`) adds `## Gate`,
   `## Blocking`, `## Assumptions` to it, then step 5. Once the gate is passed, either way: `adorno-notion-sync
   start <spec folder> owner/repo` (the Notion page of the request gets the repo's `notion_spec.start` properties;
   nothing to do without a Notion page or without that setting).
2. **Route** — Run `adorno-run-plan/scripts/run-exec <run folder> [--review-panel <value>]` from the worktree.
   On a fresh spec it calls `agent:core:router` for `run-plan.yaml` before advancing the read-only steps.
   Before native planning it refreshes `past-runs.json` for the grant's repository by checkpoint areas
   and recency, or by recency alone when no areas are known.
3. **Plan** — On `needs-session` for the planner, run `adorno-recall/scripts/run-recall --repo owner/repo`
   with known areas and non-sensitive search terms. Follow the skill's private handoff for
   `<run folder>/past-runs.json` before delegating.
   Inspect `agent:core:planner`'s `plan.md` (slices, the `build` agent of each slice from `pr-areas`, acceptance
   tests). Its § Deviations from the provided plan follow orchestration › Challenge gate. A blocking one adds its line
   to `status.md`: the deviation, the question, and the resume command once it is answered in `spec.md`.
4. **Build and verify** — On `needs-session`, perform and mark the returned step, then call
   `adorno-run-plan/scripts/run-exec <run folder> [--review-panel <value>]` again
   (skill `adorno-run-plan`). On the branch `<type>/<slug>`, build slices (test loop, three rounds, the `qa` agent of `pr-areas` with
   screenshots and video for visible slices), then, per slice, `pr-areas` on its diff and its review runs in
   parallel, in `<run folder>/review-<n>/` (`panel.json`, `reviews/`, `review.json`: `review-report` reads them there) (fix loop, two rounds, each 🔴 or 🟠 to the `fix` or `perf` of its file's area): `review-panel` with
   `--workflow workflow:feature:build` and the flag's value, the runs, retry, `failed` marker and `review-merge
   --expect` as in `workflow:pr:ship` step 4 (no `review` key and no flag: one run per reviewer, as before). Each agent
   gets the `skills` of its areas from `pr-areas`. Follow Memory by area for session handoffs.
   Recall with `--for build --paths` before each slice and `--for review --diff` on its actual base afterwards.
5. **Ship** — `workflow:pr:ship owner/repo <branch> <worktree> <run folder> [--review-panel <value>]`, without asking: the repo's
   `commit_skill` commits what is left; the area reviewers and `agent:adorno` check the whole branch against the
   repo's rules and `spec.md`, and every 🔴 or 🟠 is fixed in the flow (two rounds); then its `pr_skill` (default
   `workflow:pr:open`) opens the PR **ready for review**, its description in your voice, with the proof the `depth:`
   of `spec.md` § QA asks (`workflow:pr:ship` step 5: `smoke` the tests' output only; `standard` the final video of
   the feature, `qa/feature-<journey>.<ext>`, a journey per acceptance criterion, recorded on the last commit; `deep`
   adds the error and empty states, each role and the `<journey>-mobile` journeys). The repo has an `e2e` command:
   each `feature-` is the green run, video on, of the committed spec of its journey (`agent:test:e2e` § The repo's
   e2e suite). A video missing → draft, unless no screen reaches the journey: `agent:test:e2e` § No interface.
   Still a 🔴 or 🟠 at the cap, or a review missing after its retry (`complete: false`, `Missing review: <agent>
   (<reason>)`): the PR goes out as draft, those points first, and `status.md` says what waits for you.
6. **Follow** — `workflow:pr:watch` until the PR is ready (checkpoint 2: the merge, by the user).

At every stop (blocking deviation, cap, missing permission, escalation to the spec): `status.md` says where and why,
and how to resume with `/adorno-feature-build <run folder>`, keeping the budget stop rules.
