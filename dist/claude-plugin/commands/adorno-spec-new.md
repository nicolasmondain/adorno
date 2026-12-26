---
description: Scope a code request with the intake agent, challenged against the code — by discussing (discuss), or from an already clear prompt, a Slack thread, a Notion page, an issue or a written plan (file, pasted or linked), writing the spec right away (confirm). Goes on by itself when nothing blocks; waits for your answer only on a blocking point. First step of any non-trivial feature or fix.
argument-hint: <the request, and/or Slack, Notion, GitHub links, a plan file or a pasted plan> [owner/repo] [--mode discuss|confirm]
model: sonnet
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Request: $ARGUMENTS

Three ways to pass a request, which can be mixed:

| You give | Example | Default mode |
| --- | --- | --- |
| an idea to build | `campaign CSV export? on acme/app` | `discuss`: the agent challenges, one question at a time |
| an already clear prompt | criteria, expected behavior, target files | `confirm`: spec written right away, challenged against the code |
| links that detail the implementation | a Slack thread, a Notion page, `acme/app#42`, `docs/plan.md` | `confirm` |
| an implementation plan pasted in the request | steps, slices, files, API | `confirm` |

`--mode` forces one or the other. When a point blocks, answer "ok" to accept every recommended answer, or correct
the ones that are off; "let's discuss" switches back to `discuss`.

1. **Repo and folder** — the target repo: given, read from the sources (issue, PR), or the current clone. It must be
   declared (`repo-conf` answers); otherwise, first offer `workflow:repo:onboard`. Create the run folder
   `.agent-run/<date>-<slug>/` in the repo (and add `.agent-run/` to `.git/info/exclude`), then write the request
   as given in `<run folder>/request.md` (skill `adorno-inputs` § 1: with your file tool).
2. **Sources** — `${CLAUDE_PLUGIN_ROOT}/skills/adorno-inputs/scripts/input-refs < <run folder>/request.md > <run folder>/refs.json`. Links or a
   file: read each with its connector and write `source.md` (skill `adorno-inputs`). A connector is missing or a
   page is unreadable: say which, and ask to connect it or paste the content; never guess what a link says.
3. **Mode** — `--mode` if given. Otherwise `confirm` if `source.md` exists, if the request contains an
   implementation plan, or if it already says what to do and how to verify it (expected behavior, scope, at least
   one testable criterion); `discuss` otherwise. Announce the chosen mode in one line, with how to change it.
4. **Scope** — follow Memory by area first. Pass `agent:core:intake` its `${CLAUDE_PLUGIN_ROOT}/skills/adorno-memory/scripts/repo-recall owner/repo --for plan`
   result (`--paths` or `--tags` from the sources, when known) as `memory-core-intake.json` when available.
   Independently run `${CLAUDE_PLUGIN_ROOT}/skills/adorno-recall/scripts/run-recall --repo owner/repo` with known areas and search terms
   before intake. Follow the skill's private handoff for `<run folder>/past-runs.json`.
   Delegate with `request.md`, `source.md`, the mode and the repo's
   `max_level` (from step 1's `repo-conf`): in `discuss`, the conversation; in `confirm`, the spec right away, each
   point classed Blocking or Assumption. It writes `spec.md` (with its Sources, the Provided plan if
   there is one, and `## Gate`, `## Blocking`, `## Assumptions`).
5. **Checkpoint 1** — the challenge gate (orchestration › Challenge gate), applied on `spec.md`. You set the
   level: `min(L3, max_level)`, `max_level` read from step 1's `repo-conf` (or a lower level the owner answers),
   never copied from the agent's `pending · <level>`; an agent level that differs is noted in `status.md`.
   - `## Blocking` is `none`, in an attended session that is not the action of a watch: rewrite the `## Gate` line
     `pending · <level>` as `auto-continued · <level> · <date>`; `status.md` in the run folder opens with
     `Gate: auto-continued at <level> — <N> assumptions (spec.md § Assumptions)`, and below L3 a second line says
     what the level leaves out (`L2: branch pushed, no PR`). Present the summary, the level, the assumptions and the
     path of `spec.md` in one message, not a question, and go on to step 6 without waiting.
   - otherwise: present the numbered blocking points, each with its recommended answer and evidence, then the
     assumptions, and wait. The agent writes the answers into `spec.md` and re-evaluates; once no blocking point is
     left, the `## Gate` line becomes `waited · answered <date> · <level>`, `status.md` opens with
     `Gate: waited — <N> blocking points answered`, and the run goes on without a second "yes".
   - `discuss`: the interview questions are the blocking points; when it ends, the same rule applies.
6. Return the path of the run folder and the next command: `workflow:feature:build <folder>`,
   `workflow:feature:refactor <folder>` for a refactor, or `workflow:issue:fix <folder>` for a fix.
