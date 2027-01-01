---
description: Ends every workflow that touched code — commit (the repo's commit_skill), review and fix until no 🔴 or 🟠 is left and the change meets the request, its proof attached (test output, screenshots and videos of what a user sees, and the before/after or final videos that justify a fix, a refactor or a feature), then the PR (the repo's pr_skill) opened ready for review, or pushed and updated when it is already open. No confirmation and no permission prompt, within the run's level. Last step of feature:build, feature:refactor, issue:fix, ci:red, review:received and repo:onboard.
args: "<owner/repo> <branch> [worktree path] [.agent-run folder] [--review-panel <t1,t2,…|off>]"
roles: [fix, perf, review]
uses:
  skills: [adorno-github, adorno-commit, adorno-voice, adorno-memory]
  agents: [agent:adorno, agent:review:code, agent:review:ponytail, agent:review:front, agent:review:back, agent:review:mongodb, agent:review:sql, agent:review:api, agent:review:security, agent:review:tests, agent:review:memory, agent:fix:patch, agent:refactor:simplify, agent:test:unit, agent:perf:mongodb, agent:perf:nodejs, agent:chore:deps, agent:ci:fix, agent:docs:write, agent:fix:security, agent:test:e2e, agent:perf:front]
  workflows: [workflow:pr:open]
model: balanced
---

Input: {{args}}

**Run** — reuse the caller's run: it needs L3 to open or update the PR (L2: commit and push, then stop and say the
PR is beyond the run's level). Called alone: `adorno-github/scripts/run-begin --workflow workflow:pr:ship --mode auto
--level L3 --repo owner/repo`, then always `run-end <id> done | draft | stopped | failed`, even after a failure.

`--review-panel <t1,t2,…|off>` (tiers `fast`, `balanced`, `deep`, `frontier`, or runners of `models.runners`) wins over the repo's `review` config and is passed on by the workflows that call this one, like `--unattended`; any other value: stop and say so in one line, before `run-begin`. It changes models, never rights.

Nothing here waits for a "yes": running the workflow that touched the code is the explicit request. What stops it is
a refusal (exit 4 or 5 from a script, `deny` from the guard): report it, never work around it, never reword a refused
command.

1. **Settings** — `repo-conf owner/repo` → `commit_skill` (default `adorno-commit`) and `pr_skill` (default
   `adorno-pr-open`). A value starting with `/` is a command of the repo, otherwise a skill: load it and follow it.
2. **Commit** — in the branch's worktree (the given path, else the current clone; on the base or a shared branch:
   stop). `git status --porcelain` not empty → `commit_skill`: typed Conventional Commits, one intent each, never
   `.agent-run/`, a secret or a file the workflow did not touch, hooks run (never `--no-verify`). A hook fails → the
   `fix` of the area of the failing files (`pr-areas --files`; lint: `fallbacks.nit`) fixes it (its `Self-review` copied and marked as in step 4), two rounds at most, then
   stop and report. Nothing to commit and nothing
   ahead of `origin/<branch>` → nothing to ship: say so and stop.
3. **Which PR** — `pr-status owner/repo` → the line whose `branch` is this one (`isDraft` says how it stands).
4. **Review and fix, until clean** — the scope: `origin/<base>...HEAD` with no PR yet **or a PR still in draft**
   (a draft goes ready only on a verdict about the whole branch, never on its last commits alone), the commits not
   yet on `origin/<branch>` when it is open and ready.
   - Before each review, follow Memory by area on that diff. When configured, run
     `adorno-memory/scripts/repo-check owner/repo --diff <diffBase>` and save all checks locally as
     `<run>/memory-checks.json`. Give Adorno references to this file and the full recall.
     Verify each pre-PR checklist item against the branch. A proven breach enters the 🟠 fix loop.
   - `pr-areas owner/repo` on that diff, its output saved with your file tool as `<run>/areas.json` (the guard
     refuses `<` and `>` redirects), then `review-panel owner/repo --workflow <the run's workflow, as given to
     run-begin> [--panel <the flag's value>] --areas <run>/areas.json`, its output saved as `<run>/panel.json` →
     the review runs, `[{agent, model, file, skills, ponytail}]` (`runner` too on a run of a runner of `models.runners`).
     A repo with memory gets `agent:review:memory` last: give it, and no other reviewer, the reference to
     `<run>/memory-review-memory.json` (the recall of the whole diff). Without a `review` key in the repo's config and
     without the flag, that is one run per `review` agent of `pr-areas`, on its own tier, into `reviews/<agent>.json`:
     nothing changes. All the runs in the same turn, read-only, each reviewer given its `file` (its output) as `<run folder>/<file>` (absolute, never the bare `reviews/…`) and its
     `skills`, and the Agent tool's `model` set to the run's `model` (`null`: the agent's own tier, nothing passed).
     n8n Werk (tools `spawn_agent` and `run_script`): `review-panel … --host werk`, then the run's `model` and `effort` on each call and resume.
     On Codex and Gemini (no `model` per delegation) the panel reduces to one run per reviewer on the session's
     model: one line in the report. A run with a `runner` key (a Codex or a Claude-compatible endpoint) is not an Agent
     call: start it in the same turn, in the background, through `adorno-github/scripts/review-run <model> <agent>
     <run folder>/<file> <run folder>/brief-<agent slug>@<model>.md --repo owner/repo --dir <worktree> --base <diffBase>
     --run <id> [--spec <run>/spec.md] [--untrusted]` (`<model>` is the runner's name; the brief, written with your file tool in
     the run folder so the guard lets the call through, includes scope, files of the area and `skills` names.
     Leave the owner's notes out of the brief. Use `--untrusted` when `pr-workspace` says `untrusted: true`), one literal program per call, after `run-budget`. `review-run` already retries once and writes the review
     or the `failed` marker itself: never rerun it; a call refused (exit non-zero) or that left no file → you write
     the marker at its `file`. Its CLI reads the worktree and adorno's skills, never the vault, the run's folder,
     `.agent-run/` nor your profile. The diff, agent instructions, brief and spec go to the provider. With memory
     enabled or a handoff in this run, they go whole only to a runner whose provider is in the repo's
     `models.memory_providers`; any other gets the acceptance criteria of the spec alone.
     Report the runners and inputs once with the
     `review-panel` stderr line when it dropped runners (`models.external: false`). A run that fails (Agent error, no file) or that `review-merge` lists in `invalid`
     is rerun **once**, on the same model (a runner run: never, see above); still failing → you write `{"agent", "model", "failed": "<reason>"}` at
     its `file` with your file tool and go on. Then `review-merge --run <id> --expect <run>/panel.json
     [--memory <run>/memory-adorno.json --memory-slice agent:review:memory
     <run>/memory-review-memory.json] <run>/reviews` (both with memory only), its
     output saved as `<run>/review.json` → the verdict, `raised_by`, `runs`, `complete`;
     then `agent:adorno` (situation 1) rechecks the findings and judges as the owner: the repo's rules and `context`, the
     profile, and **the request** — the run's `spec.md`, the issue or the plan: an acceptance criterion missed or
     half done is a 🟠 anchored on its line there; a spec with § Invariants: one of them broken is a 🟠 too.
   - With memory, after each merge, record from the worktree the rules `agent:review:memory` checked:
     `adorno-memory/scripts/repo-note --run <id> verify owner/repo <run>/reviews/review-memory.json`.
     A refusal or a `skipped` entry is one line of `status.md` (counts and reasons, no rule ID) and stops nothing.
   - **What the reviews became**: before the PR is opened or updated, `review-report <run>/review.json --list` gives every
     finding of every round and slice with its `ref`; `agent:adorno` writes `<run>/review-outcomes.json` (format in the
     script's header): one outcome per `ref`, `fixed` with the commit that fixes it, `open`, or `dropped` with the
     reason, plus its own findings, without a `ref`. Titles and reasons are published: no secret, real data, private
     ID, path or note text (`title` rewrites one that has some). Then `review-report <run>/review-outcomes.json --run
     <id>` writes `<run>/reviews.md`: the reviewers and their models, what each found, what was fixed.
   - A 🔴 or a 🟠 → fixed in the flow: each by `by_area.<a>.fix` (or `.perf` for a performance point; null: `fallbacks.perf`, agent and its `skills`) of its file's
     area (`pr-areas --files <file>`; nit: `fallbacks.nit`, missing test: `fallbacks.test`), with that area's `skills`, tests and lint green, committed with `commit_skill`;
     each fix agent self-reviews its fix before it returns (the rule it carries); the session copies that
     `Self-review` section into `status.md`, as is, and runs `run-mark self-review <agent> <N> --run <id>` (`<N>` from its
     `Fixed (N):`); then the reviewers again on the new commits and on the points still open. A `Refuted:` returned
     by a fix agent goes to `agent:adorno` with its test and output: it checks that the test exercises the case of the
     finding, then drops it (outcome `dropped`, the reason naming the test) or keeps it open. Two fix rounds at most,
     each opened with `run-mark round <n> 2 "<what is left>" --open <🔴 and 🟠 left> --run <id>` (the run's journal
     frames it). Exit 4: the last round reduced nothing (orchestration › Runs). `run-mark reject` what it tried, then
     another diagnosis by `agent:fix:investigate`'s method, or stop as at the cap. The fixers get the `rejected` list.
   - Before each review (so before each batch of runs) and each fix round: `run-budget <id>`. A non-zero exit → stop here, nothing pushed nor opened: the
     commits stay in the worktree on their branch (`Stopped: budget`, orchestration › Runs).
   - Clean (no 🔴 nor 🟠, no open applied rule breach, the request met, `complete: true`) → **ready for review**. `complete: false` (an expected
     reviewer has no valid review on any of its models): not clean, the PR goes out or stays **draft**,
     `Missing review: <agent> (<reason>)` first in its description and in `status.md`, and `pr-ready` waits for it
     (the verdict itself stays computed on the reviews received). The cap reached with a 🔴 or 🟠 still open:
     no PR yet → it is opened as **draft**, those points at the top of its description with `file:line`; a PR already
     open → those commits are not pushed (reviewers would see known 🔴 or 🟠 land on it). Either way `status.md` says
     what waits for the owner. Any verified breach of an applied rule goes through the same fix loop
     and keeps the PR in draft while open, even at lower severity. Other 🟡 and ❓ go in the description.
5. **Proof** — every PR carries its proof, gathered in the run's `qa/` (the `.agent-run` folder given, else
   `.agent-run/<date>-<branch slug>/`, never committed), as deep as the `depth:` of the `## QA` of the run's `spec.md`
   or `diagnosis.md` asks (none: `standard`). The depth only rises: a 🔴 or 🟠 of step 4 from `agent:review:front` or
   on a file of the `front` area is the deep signal of review, so the session rewrites `depth: deep`, adds that signal
   under `signals:` and says so in `status.md`. What it holds, in order:
   - **what each depth requires**:
     - `smoke` (nothing a user sees changes): `qa/tests.log` only, no journey;
     - `standard`: plus a journey per acceptance criterion, its nominal path, with the recordings of its workflow
       (the visual justification below);
     - `deep`: plus the error and empty states and each role as journeys of their own; each journey again at a
       mobile viewport, as a journey `<journey>-mobile` of `qa/journeys.md` with the same `Criterion:` and steps, its
       `Data:` naming the 390x844 viewport it is recorded at (in place of 1280x800), its own recordings and rows;
       `console errors` 0 on every `after` and `feature` row; an axe pass per journey on the last commit, its result
       in the `observed` cell of that journey's `after` or `feature` row (`axe: <n> violations`, then their rule
       ids); and the full e2e suite (below);
   - always: the raw output of the tests, lint and typecheck run on the last commit → `qa/tests.log` (kept in the
     run: `gh` attaches only images and videos, and a PR body stops at 65,536 characters);
   - the repo has an `e2e` command (`repo-conf` › `e2e`), depth above `smoke`: the `qa` agent of `pr-areas` (its
     top-level `qa`) runs the impacted specs on the last commit, video on, raw output → `qa/e2e.log`, before any
     recording (a fix commit here would make them stale). The impacted specs, the union of: (a) for each touched area
     whose `by_area.<a>.e2e` is set, the specs that pattern selects (a path glob, or a runner pattern such as
     Playwright's `--grep`); (b) the spec files the diff touches (the `e2e` area of `pr-areas`). An empty selection,
     or depth `deep` → the full suite; never `--only-changed`. A red spec → the `fix` of its area (`pr-areas --files
     <spec>`), as for a failing hook in step 2: two rounds at most, each fix reviewed like a round of step 4; still red
     → `Proof missing: e2e <spec>`. A round never adds an expected-to-fail or skip mark to the red spec (Playwright
     `test.fail`, `test.skip`, `test.fixme`, or the runner's equivalent; the test family's rule to mark a bug does
     not apply here), and the whole branch is read, not the round: an e2e spec that `git diff origin/<base>...HEAD`
     leaves with such a mark the base did not have is `Proof missing: e2e <spec>` too, whichever step added it
     (`workflow:issue:fix`'s own temporary mark is removed by its second `test(e2e)` commit before ship, so the net
     diff does not flag it);
   - a visible change (a touched area with a `qa` agent, `by_area.<a>.qa`, or the request changes what a user sees)
     without a screenshot or a video in `qa/` → that `qa` agent (null: `fallbacks.qa`) on the branch, with its area's
     `skills`, on local or seeded data only: a journey per acceptance criterion it can show, its media in `qa/`;
   - **the visual justification**, on top of the proof, by the run's workflow (as given to `run-begin`), from depth
     `standard`. Each journey is written once in `qa/journeys.md` (`agent:test:e2e` § Journeys: id, the user path
     step by step, its seeded data, what is expected), so that every recording of it replays the same path; it is
     recorded by the `qa` agent of its area (null: `fallbacks.qa`) in the interface (`agent:test:e2e` § No
     interface):
     - `workflow:issue:fix`: `qa/before-<journey>.<ext>`, the bug on the base, recorded before the fix
       (`workflow:issue:fix` step 4), then `qa/after-<journey>.<ext>`, the same journey on the last commit, without
       the error;
     - `workflow:feature:build`: `qa/feature-<journey>.<ext>`, the finished feature on the last commit, a journey per
       acceptance criterion it can show;
     - `workflow:feature:refactor`: `qa/before-<journey>.<ext>`, recorded on the baseline (`workflow:feature:refactor`
       step 2), then `qa/after-<journey>.<ext>`, the same journey on the last commit, with the same result;
     - an `after-` or `feature-` recording older than the last commit is recorded again; a `before-` that is missing
       is recorded on the code before the change (`git worktree add <run>/before <sha>`: the merge base with
       `origin/<base>` for a fix, `baseline/sha` for a refactor), never on the branch, and a bug that recording does
       not show stays missing;
     - other workflows: none required;
   - **`qa-check`**, once the recordings are in `qa/` and before `agent:adorno`'s pass, on a run of
     `workflow:issue:fix`, `workflow:feature:build` or `workflow:feature:refactor`, or with a visible change:
     `adorno-github/scripts/qa-check <run folder> --workflow <the run's workflow, as given to run-begin> --head <sha of
     the last commit> [--spec <spec.md or diagnosis.md>] > <run folder>/qa/qa-check.json`. `--spec` whenever the run
     has a `spec.md` or `diagnosis.md`: the depth is read from it only, and a criterion shown without an interface is
     covered by its `No interface:` journey in `journeys.md`. Exit 0 → complete; exit 1 → each of its `gaps` is a
     `Proof missing: <kind> <journey> <moment>` line (a gap without `journey` or `moment`: its `detail` in their
     place; the kinds are listed once, in `qa-check`'s header); exit 2 → `Proof missing: video check unavailable (<detail>)`, the `detail`
     of its one gap, never a silent pass. Any other run: `tests.log` is its proof, no `qa-check`;
   - **before anything goes out**, `agent:adorno` checks each `No interface:` line of `qa.md` against the diff and
     the request: a visible change, or a screen that reaches the path (`agent:test:e2e` § No interface) → the claim
     is refused and counts as `Proof missing: video <before|after|feature> <journey>`. It judges each recording
     (`agent:adorno` situation 1, Proof check: its key frames taken at scene changes and the step screenshots against
     the journey's `Expected:` and the row's `observed`), its verdicts in `qa/verdict.md`: a `refused` row, or at
     depth `deep` an `after` or `feature` row without its `axe:` result, is `Proof missing: video <moment>
     <journey>`, and so is a video of which no frame can be extracted; at depth `deep`, a journey (not itself
     `-mobile`, not under `No interface:`) without its `<journey>-mobile` journey and rows is `Proof missing: video
     <moment> <journey>-mobile`. It also looks at every screenshot, the lines of `tests.log` quoted in the
     description and, for secrets, one frame per second over the whole of every video (`ffmpeg -i qa/<file> -vf
     fps=1 qa/frames/<file>/secrets-%03d.png`; the scene-change frames and their cap of 30 are for the proof check
     only): a token, a key, a password, an email or a name of a real person, production data → that file is deleted
     from `qa/` and never attached (redo it on clean data, or count it missing). A video not checked for secrets over
     its whole length is never attached and counts as `Proof missing: video <moment> <journey>`;
   - still missing (no `tests.log`, a visible change without clean media, or a `Proof missing:` line above) → the PR
     goes out or stays **draft**, its `Proof missing: <what>` lines first in its description and in `status.md`,
     under a `## Proof` heading that each pass of this step rewrites as a whole (a line from an earlier pass never
     survives a proof redone). A proof is never invented, nor taken from another commit than the one it stands for
     (the last commit; a `before-`: the code before the change);
   - a run with `qa/refactor-gate.json` (`workflow:feature:refactor`): after the last fix round, the tests again in
     the baseline's format and `refactor-gate --dir <worktree>` with the `base` of that JSON and the run's `baseline/` report, its
     answer rewritten there; a refusal or an exit 2 (nothing proven) is a proof missing (draft, `Proof missing:
     behavior preserved`).
   The media go out with the PR, never by hand: `pr-open` / `pr-edit … --attach <file>[#alt]` (`adorno-github`), in
   the `## Proof` section described in `workflow:pr:open` step 3.
6. **No PR yet** → tell `pr_skill` whether the PR goes out ready or draft. An unresolved verified breach of
   an applied rule holds draft at any severity, even minor. A stale rule never holds it alone (❓). An ordinary minor alone permits ready for review.
   For every opening, repair and update, including custom skills, supply only a shareable explanation of each
   assumption. Keep private IDs, links, paths and note text in the local spec or diagnosis.
   - default `adorno-pr-open`: `workflow:pr:open owner/repo <branch> [.agent-run folder]`;
   - a repo skill: run it in the worktree, as it is written. It may push and run `gh pr create` itself: inside the
     run the guard lets `git push origin <branch>` and `gh pr create` through (never forced, never the base, at the
     run's level). Then `pr-status owner/repo` again: no PR for the branch → stop and report what the skill did;
     its description has no `## Proof`, no `## Reviews` with the run's `reviews.md` as is, no `## Behavior preserved` (a run with `qa/refactor-gate.json`), misses the
     `## Not verified` section when there is something to put in it, a
     source of the run's `refs.json` (`## Sources`), the ponytail notes of `status.md` or, when the `## Gate` of
     `spec.md` or `diagnosis.md` reads `auto-continued`, the shareable explanations of their `## Assumptions` (both under Impact / Risks) or a
     marker of `pr-shortcuts` (`## Shortcuts`, all in `workflow:pr:open` step 3; `workflow:pr:open` step 1 does not
     run here, so write the whole branch's diff first:
     `git diff origin/<base>...HEAD > <run>/branch.diff`, then `pr-shortcuts <run>/branch.diff`) → `agent:adorno`
     appends what is missing and publishes it with `pr-edit owner/repo#N "<its title>" <file> [--refs
     <run>/refs.json [--withhold <url>]…] --attach …`; opened as draft while the verdict is clean and the proof
     complete, no applied rule breach open and `complete: true` → `pr-ready owner/repo#N`.
7. **PR already open** → push, update, ready:
   - push: `pr-push owner/repo#N` (or the repo skill pushes itself, as above). Rejected because the branch moved or was
     rewritten on GitHub: never forced, stop and report the worktree and the SHAs to rebase (`pr-workspace` refuses to
     move the worktree while it holds them);
   - default update: `agent:adorno` compares the title and description to `git diff origin/<base>...HEAD` and the
     proof to `qa/`, and takes the new ponytail notes of `status.md` into account. The scope moved (a new What or
     How, a new risk, a verification that no longer matches, a marker of `pr-shortcuts` added or gone), new proof or
     a new ponytail note, or a review in this run → new title and description in English, in the owner's voice (`adorno-voice`), keeping the
     current `## Sources`, the blocks of `## Reviews` left by earlier runs (this run's `reviews.md` added after them,
     or in place of the block with the same heading) and `## Behavior preserved` (its gate proof refreshed from `qa/refactor-gate.json`),
     `## Not verified` redone from the whole branch (a point checked since goes away), `## Shortcuts` too (rewrite `<run>/branch.diff` with
     `git diff origin/<base>...HEAD`, run `pr-shortcuts <run>/branch.diff`, never only the new commits), published
     by `pr-edit owner/repo#N "<title>" <file> [--refs <run>/refs.json [--withhold <url>]…] [--attach <new media>]…`
     (`--refs` whenever the run has one). Unchanged → nothing. A repo skill: run it in update mode (it receives
     `#N`); it may run `gh pr edit` itself, the run's `reviews.md` (`## Reviews`, earlier blocks kept as above), the new
     proof and the new ponytail notes of `status.md` (Impact / Risks) then go out with `pr-edit`;
   - still a draft, the verdict on the whole branch clean (`complete: true`), no applied rule breach open and the proof complete → `pr-ready owner/repo#N`.
8. **After the PR** — with an `.agent-run` folder (none → skip, one line in the report): the repo's `after_pr` (repo
   skills to run once a PR exists, e.g. filling the Notion ticket of a fixed bug):
   `adorno-github/scripts/after-pr plan <.agent-run folder> owner/repo --pr-url <PR URL> --workflow <the workflow of
   the run you reuse, as given to run-begin>`. Not a PR of this run (nothing was opened or updated and the PR was
   already open and unchanged): skip. `skip` in the answer → one line in the report, nothing to do (nothing
   configured, another workflow, no Notion page: normal). Otherwise, per `skills[]` in order, with `dry_run` false:
   run the skill (a value starting with `/` is a command of the repo, otherwise a skill: load it and follow it) with
   its `args`, in order, then `after-pr done <skill> <.agent-run folder>`. `dry_run` true (a `report` or L0 run):
   show the call, do not run it. The skill is the repo's own: it may write where it says (Notion included) at the
   run's level, and nothing else widens. With `--unattended`, read the skill first: one that asks for an answer
   (`AskUserQuestion`) is not started; its ready-to-run call (`<skill> <args…>`) goes at the top of the report, and
   the run goes on (never answer for the owner). A failure goes in `status.md` and the report; the PR stays.
9. **Report** — commits (SHA, message), review rounds and what they fixed, push, PR URL and `opened | updated |
   unchanged`, `ready | draft` (and why), the proof attached (or what is missing), the doc links withheld (count and
   reason, never the URL), the `after_pr` skills run (or skipped, and why), and what stopped the workflow if
   anything did — commits the cap held back:
   the worktree and their SHAs, and how to resume (fix, then `pr-push owner/repo#N`). Suggest
   `workflow:pr:watch owner/repo#N` when the caller does not run it.
