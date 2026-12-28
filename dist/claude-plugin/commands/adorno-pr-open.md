---
description: Opens a branch's PR in English, in your voice, with reviewers from the registry. Draft while proof or reviews are missing or any 🔴, 🟠 or verified applied rule breach remains. Default pr_skill of workflow:pr:ship.
argument-hint: <owner/repo> <branch> [.agent-run folder]
model: sonnet
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Input: $ARGUMENTS

**Run** — reuse the run of `workflow:pr:ship`. Called alone, not by it: run `workflow:pr:ship $ARGUMENTS` instead,
which commits, reviews and fixes the branch, then comes back here.

No checkpoint: the PR opens without waiting for a "yes" (running the workflow is the request).

1. **Local checks**, in the clone where the branch lives: name matches `branch_pattern`, up to date with the base
   (`git fetch` then `git diff origin/<base>...HEAD > <run>/branch.diff`: the real scope, kept in the run folder,
   never committed), every commit in Conventional Commits format,
   tests, lint and typecheck green. A failure: stop and report.
2. **The verdict** of the review loop (`workflow:pr:ship` step 4, in the run's `reviews/`) and **the proof** (step 5,
   the run's `qa/`), read from its files: complete when `qa/tests.log` is there, `qa/qa-check.json` reads `ok: true`
   and `agent:adorno`'s `qa/verdict.md` has no `refused` row, and step 5 left no `Proof missing:` line in the run's
   `status.md` (its `## Proof` block, rewritten by its last pass). A run step 5 runs no `qa-check` on (another
   workflow than `issue:fix`, `feature:build` and `feature:refactor`, no visible change) needs no `qa/qa-check.json`
   nor `qa/verdict.md`;
   any other run without `qa/qa-check.json` is not (`Proof missing: video check unavailable (no qa/qa-check.json)`).
   Open as draft for missing proof, incomplete review, an open 🔴 or 🟠 or any unresolved verified breach of
   an applied rule, even a minor one. An ordinary minor alone permits ready for review. Put the step 5
   `Proof missing: <what>` lines first (a gap is `Proof missing: <kind> <journey> <moment>`), then the open issues.
3. `agent:adorno` writes in English, in your voice (skill `adorno-voice`):
   - the title in Conventional Commit format for the main change;
   - the description following `process.md` § Pull requests: What / How / mermaid / Verification, `How to test` opened
     by the commands actually run and their result, link to the issue (`Fixes #n`, `Fixes owner/repo#n` from another
     repo), the ponytail notes of the run's `status.md` (lite:
     the smaller option, ultra: the pushback) (`Impact / Risks`). No real data;
   - in `Impact / Risks`, when the `## Gate` line of the run's `spec.md` or `diagnosis.md` reads `auto-continued`:
     give a shareable explanation of each entry in `## Assumptions`. Keep private IDs, links, paths and
     note text in the local spec or diagnosis, including the evidence for revisiting a decision;
   - in `Impact / Risks`: what the deploy needs (a new environment variable or setting, a migration and when to run
     it) and why a plain revert would not be safe (data the change writes, a migration that does not roll back), only
     when present: a safe revert goes unsaid; the signals to watch once deployed (what `workflow:pr:impact` will
     measure) whenever the change touches a runtime path (route, job, query, UI). Otherwise nothing written;
   - a `## Not verified` section, right after `Impact / Risks`, for the human who reviews: at most 5 lines, the
     costliest to get wrong first, `` - `file:line` — <what was not checked, or is hard to undo> · <how to check it> ``.
     It holds a path no test nor recording covers, a behavior only production data or load would show, a check that
     could not run and why, a change a revert does not undo. Taken from the run's files (`qa/`, `reviews/`,
     `status.md`, the assumptions) and the diff, never a generic warning. Nothing to say: no section. It never
     replaces a `Proof missing:` line, which keeps the PR in draft;
   - a `## Shortcuts` section, after `Impact / Risks` and `## Not verified`: the shortcuts this branch leaves in the
     code, from `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/pr-shortcuts <run>/branch.diff` (only the lines the diff adds), one line per marker,
     `` - `file:line` — <the limit> · upgrade: <the trigger> ``, taken from the comment; a marker that names no
     trigger is tagged `no-trigger` (skill `ponytail-debt`). The match is textual: a hit that is not a comment in the
     code (inside a string, a test fixture, prose) is not a marker and is dropped. No marker: no section;
   - a `## Reviews` section, after `Impact / Risks` and `## Shortcuts`: the run's `reviews.md` (`review-report`,
     `workflow:pr:ship` step 4), copied as is: which models reviewed, what they found, what was fixed, left open or
     dropped. `pr-open` and `pr-edit` refuse (exit 2) a body without it when the run has reviews;
   - a `## Behavior preserved` section, before `## Sources`, only when the run has `qa/refactor-gate.json`
     (`workflow:feature:refactor`): the characterization tests added (the `test:` commits), the gate's proof that no
     existing test changed or was lost (its `ok`, `report` and `tests`), and the before/after table of
     `measures.md`;
   - a `## Sources` section, before `## Proof`: one line per Notion page, doc (`url`) and Slack thread of the run's
     `refs.json`, in the request's order, its title from `source.md` § Sources
     (`- [Notion · Export CSV](https://www.notion.so/…)`), the URL copied verbatim from `refs.json`. A doc link is
     never published when it carries a credential (a token, key, signature, password or session in its query, or
     `user:pass@`), when the link itself grants access (a share link), or when its host is localhost, a private IP or
     an internal-only domain. Its line keeps the title, `(link withheld: <reason>)`, and the URL goes to `--withhold`.
     Notion pages and Slack threads are always linked. No `refs.json` in the run: no `## Sources`;
   - a `## Proof` section: each command of `qa/tests.log` with its result line (passed / failed counts) and, in a
     `<details>` block, its first 30 failing lines (`… N more in qa/tests.log` beyond), checked for secrets like the
     media — never the whole log (a body stops at 65,536 characters); each
     screenshot or video of `qa/` cleared by `workflow:pr:ship` step 5, referenced inline
     (`![what it shows](./qa/x.png)`; the body file written in the run folder, so the path resolves; a reference gh
     cannot match is still uploaded, appended at the end). The recordings of the visual justification
     (`workflow:pr:ship` step 5) come first, per journey of `qa/journeys.md` in its order: its name and expected
     result, then `Before` (`qa/before-<journey>.*`) and `After` (`qa/after-<journey>.*`) for a fix or a refactor,
     `Feature` (`qa/feature-<journey>.*`) for a feature. Then each `No interface:` line of `qa.md`, listed whether or
     not its journey is in `qa/journeys.md`: its journey, `No interface: <why>`, the tests it names and `qa/tests.log`,
     in place of media.
4. `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/git-push owner/repo <branch>` (never a direct `git push`), then `pr-open owner/repo <branch>
   "<title>" <file> [--draft] [--refs <run>/refs.json [--withhold <url>]…] --attach <run>/qa/<media>…` (`--draft`
   for every hold in step 2, including any unresolved verified applied rule breach at any severity).
   Use `--refs` whenever the run has a `refs.json`: a missing
   source (or one not written as `[title](url)`) is refused with exit 2, add it to the body, or withhold it under the
   step 3 rule, and call again; one
   `--attach` per screenshot or video, 50 at most. Use registry reviewers without the author.
5. With an `.agent-run` folder: `adorno-notion-sync pr_opened <folder> owner/repo --pr-url <PR URL>` (the Notion page
   used as the spec gets the repo's `notion_spec.pr_opened` properties and a comment with the PR link; nothing without
   a Notion page in the request or a Notion connector; a Notion failure is reported, the PR stays).
6. Return the PR URL, ready or draft, and suggest `workflow:pr:watch owner/repo#N`.
