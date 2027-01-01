---
description: Reviews a colleague's PR in a dedicated workspace — specialized reviewers chosen by the touched code areas (front, back, mongodb, api, security…), in parallel, then your agent who rechecks, slices and writes. By default, a pending review that you reread and submit yourself.
argument-hint: <owner/repo#N> [--mode report|pending|auto] [--post blocking|all] [--review-panel <t1,t2,…|off>]
model: sonnet
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Input: $ARGUMENTS

**Run** — before anything else: `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/run-begin --workflow workflow:pr:review --mode <mode> --level L3 --repo owner/repo` (`--deny submit` in `pending` mode); keep `id`, `dir` (the run folder) and `journal`. Called by another workflow that already opened its own: reuse it. Always, even after a failure: `run-end <id>`. With no open run, the scripts refuse any write.

| Mode | What goes to GitHub | Level |
| --- | --- | --- |
| `report` | nothing: the report only | L0 |
| `pending` (default) | a **pending** review, visible only to you, that you edit and submit | L3 |
| `auto` | the submitted review (`COMMENT` or `REQUEST_CHANGES`, never `APPROVE` unless `allow_approve`) | L3 |

`--post` (default `all`: today's behavior; any value other than `blocking` or `all`: stop and say so): with
`blocking`, only the 🔴 Adorno keeps become inline comments, and no 🔴 means nothing on GitHub (no pending review, no
body-only review, never an approval); the mode is otherwise unchanged.

`--review-panel <t1,t2,…|off>` (tiers `fast`, `balanced`, `deep`, `frontier`, or runners of `models.runners`) wins over the repo's `review` config and is passed on by the workflows that call this one, like `--unattended`; any other value: stop and say so in one line, before `run-begin`. It changes models, never rights.

Run folder: `<workspace>/.agent-run/review-<date>/` (excluded from git by `pr-workspace`), passed to `run-begin
--dir`; when called by `review:requested`, a subfolder of its run.

1. **Preconditions** — `pr-review-requested owner/repo` (or `pr-diff`): PR closed, put back to draft, or a pending
   review already opened by you (`pendingReview`) → stop, and say so.
2. **Workspace** — `pr-workspace owner/repo#N`: dedicated clone under `~/.adorno`, at the head commit, `diffBase`
   computed (diff of the PR against its own base, never the cumulative diff of a stack). Your own copies are not touched.
3. **Context** — `pr-diff owner/repo#N` (description, files, diff); linked issue if the description cites one.
4. **Areas and reviewers** — `pr-areas owner/repo <diff file>` → touched areas and `review` (`always` + those of
   each area, from `areas` in `repos.yaml`, overridable in `local/adorno.yaml`). Files in `other` go to `review:code`. Each reviewer gets the `skills` of its areas.
   Follow Memory by area with `${CLAUDE_PLUGIN_ROOT}/skills/adorno-memory/scripts/repo-recall owner/repo --for review --diff <diffBase>` from the
   workspace, saved as `memory-adorno.json` and `memory-review-memory.json`.
   With memory enabled save `${CLAUDE_PLUGIN_ROOT}/skills/adorno-memory/scripts/repo-check owner/repo --diff <diffBase>` locally as
   `memory-checks.json`. Give Adorno references to this file and the full recall.
5. **Local checks** according to `commands.review_checks`: `none` by default (a point that needs execution is
   a ❓, CI decides); `lint`: lint and typecheck only; `full`: + install and tests. Outputs in `checks.log`.
   A PR from a fork (`untrusted: true`): never executed, whatever the setting.
6. **Specialists in parallel** — save `pr-areas`' output with your file tool as `areas.json` in the run folder (the
   guard refuses `<` and `>` redirects), then `review-panel owner/repo --workflow <the run's workflow, as given to
   run-begin> [--panel <the flag's value>] --areas areas.json`, its output saved as `panel.json`: the runs, `[{agent,
   model, file, skills, ponytail}]` (`runner` too on a run of a runner of `models.runners`). Without a `review` key and without the flag: one run per agent in `review`,
   on its own tier, into `reviews/<agent>.json`, as before. All the runs in the same turn, in review mode, each with the
   workspace, `diffBase`, `untrusted` and `mine` (from `pr-workspace`), the description, the files of its area (all of them for `review:code`),
   its `skills`, its output `file` (as `<run folder>/<file>`, absolute, never the bare `reviews/…`), and the Agent tool's `model` set to the run's `model` (`null`: nothing passed).
   n8n Werk (tools `spawn_agent` and `run_script`): `review-panel … --host werk`, then the run's `model` and `effort` on each call and resume.
   Codex and Gemini (no `model` per delegation): one run per agent on the session's model, one line in the report.
   A run with a `runner` key is not an Agent call: start it in the same turn, in the background, through
   `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/review-run <model> <agent> <run folder>/<file> <run folder>/brief-<agent slug>@<model>.md
   --repo owner/repo --dir <workspace> --base <diffBase> --run <id> [--untrusted]` (the brief, written in the run folder so the
   guard lets the call through, leaves the owner's notes out; `--untrusted` from `pr-workspace`; a codex runner has
   no tool-less mode and returns an `untrusted` marker on a fork), one literal program per call.
   Its CLI reads the workspace and adorno's skills, never the vault, the run's folder nor your profile. The diff,
   agent instructions and brief go to the provider; with memory enabled or a handoff in this run, only when the
   runner's provider is in the repo's `models.memory_providers` (the acceptance criteria of the spec alone otherwise).
   With memory the panel ends with `agent:review:memory`, the only one given `memory-review-memory.json`. Report the inputs once with
   the `review-panel` stderr line when it dropped runners (`models.external: false`).
   `untrusted: true`: the panel changes models only, the code is still read, never run.
7. **Merge** — a run that failed (Agent error, no file) or that `invalid` lists (malformed review) is rerun once on
   the same model (a runner run: never, `review-run` retried already; no file → you write the marker); still failing → you write `{"agent", "model", "failed": "<reason>"}` at its `file` with your file
   tool. Then `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/review-merge --run <id> --expect panel.json
   [--memory memory-adorno.json --memory-slice agent:review:memory memory-review-memory.json] reviews/`, its output saved as `review.json`:
   always the same merge (duplicates, highest severity, most severe verdict, `raised_by`); do not read each review
   yourself, only `review.json`. `complete: false` (an expected reviewer has no valid review): no effect on GitHub
   (no PR of ours to draft), the report names the reviewer and the reason; `review-analysis` is built as usual.
   With memory, then record from the workspace the rules `agent:review:memory` checked:
   `${CLAUDE_PLUGIN_ROOT}/skills/adorno-memory/scripts/repo-note --run <id> verify owner/repo <run folder>/reviews/review-memory.json`.
   A refusal or a `skipped` entry is one line of the report (counts and reasons, no rule ID) and never stops the review.
8. **Your pass** — `agent:adorno`, situation 2, with `review.json` and the workspace: loads the area (repo rules,
   profile, `repo-conf`), rechecks each point, keeps what you would post (8 inline comments at most), writes
   `review-final.json` and `review-notes.md`. If it returns `consult` requests, run those specialists on their
   precise question and call it back with their answers (once).
   With `review_checks: full` and `untrusted: false`, it also returns a `consult` for each 🔴 it would post that a
   test can decide: the specialist tries to refute it with a throwaway test in the workspace, deleted afterwards. The
   test exercises the case and passes → the 🔴 is dropped, the reason naming the test; it fails → its output is the
   evidence; no test can reach the case → the 🔴 is judged on the code, as before.
   Pass it the mode and the flag (`--mode <mode> --post <post>`): with `--post blocking` it writes the situation 2
   "Blocking only" output, whose body depends on the mode.
   It also writes `review-decisions.json` (summary in the owner's language, one decision per finding). A file it
   returns in a fenced block (its write was refused) is saved verbatim with your file tool, never retyped.
9. **Publish** — `report`: nothing. `pending`: `pr-review-submit owner/repo#N review-final.json` without `event` → pending
   review. `auto`: same script, with the chosen `event`. Nothing worth posting (no comment, empty body) → no review,
   and say so. Its output goes to the PR's folder: `pr-review-submit … > review-posted.json`.
   With `--post blocking`: no comment in `review-final.json` → no `pr-review-submit` call, and the report says
   "nothing posted (no blocker)"; otherwise `pr-review-submit owner/repo#N review-final.json --post blocking`.
10. **Analysis** — `review-analysis build owner/repo#N <PR folder> --workspace <workspace> --run <id>
    [--post <post>] [--memory memory-adorno.json --memory-slice agent:review:memory memory-review-memory.json]` as in step 7
    (`--producer "adorno workflow:review:requested"` when called by it), in every mode: `analysis.json`, and the head
    recorded as analyzed (`analyzedHead`). Exit 1 → call Adorno back once with the stderr, to fix
    `review-decisions.json` only, then `build` again; still failing → said in the report, the PR not recorded: it
    comes back on the next run. Each failed build is counted at its head (the stderr says `failure N of 3`); the 3rd
    one records the head all the same, with no `analysis.json`, and still exits 1: the report names the PR, the fault
    and `--include-reviewed` to take it again.
    `recorded: false` (a review was to be posted and `review-posted.json` is missing or not its output: the post
    failed) → the report names the PR and the `reason`; it comes back on the next run. Failed posts and failed
    builds share that count: the 3rd failure at the same head is recorded all the same (`recorded: true` with a
    `reason`): the report names the PR, the `reason`, and `--include-reviewed` to take it again.
11. **Models and hand-off** — after `run-end` (it writes `<dir>/usage.json`), when the Analysis step passed; called
    by `review:requested`, that workflow does it for each PR after its own `run-end`.
    `review-analysis models <PR folder> --usage <dir>/usage.json --journal <journal>/events.jsonl`: each finding's
    agents get the models the run used; what cannot be linked stays `unknown` (said on stderr, never guessed).
    Then the hand-off, to a tool whose name ends with `store_pr_analysis` (Takt: `mcp__takt__store_pr_analysis`):
    look for it in your tool list, then by that exact name among the tools you can load on demand (a tool search),
    and load it when found. Found → one call, `{"path": "<analysis from build's output>"}`; it returns the stored
    key, or a refusal naming the field: quoted in the report, the file not edited, the call not retried. Found in
    neither → skipped (no tool). Never call a tool that is not available.
12. **Report** — scope, a `Panel:` line when a panel ran (models, points per model, failed runs and their reason, the runners' cost: the sum of `runs.ok[].cost_usd`, outside `run-budget`'s cap), one line per point (severity, `file:line`, problem, consequence, source), verdict,
    review agents and areas, dropped points and why, review link.
    With `--post blocking`, the kept points that were not posted (🟠, 🟡, ❓), marked as such.
    The `analysis.json` path and its hand-off: stored (the key), skipped (no tool), or refused (the tool's message).
