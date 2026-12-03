# Decisions — one area table decides every agent

Date: 2026-11-10. Status: accepted (the owner's answers to the open points of the plan).

Context: `repos.yaml` › `areas` used to detect the subjects of a diff, and only `area_reviewers` turned them into agents
(reviewers). Every other choice (build, fix, perf, QA, skills) was prose, hard-coded workflow by workflow. Now one table,
`defaults.areas`, gives each area its `build`, `fix`, `perf`, `review`, `qa` and `skills`; every dispatcher reads it
through `pr-areas`, and `bin/kit check` proves every agent is reachable. How it works: [setup](../setup.md#areas-and-roles).

| # | Decision | Why |
| --- | --- | --- |
| 1 | Repo override: lists (`review`, `skills`) **add up**; an entry `-agent:…` / `-<skill>` removes one explicitly. Single-valued roles are replaced. | Replacing could drop a reviewer by mistake, pure addition could never remove a noisy one; an explicit `-x`, visible in `bin/kit conf`, gives both, like `permissions.deny` already adds up. |
| 2 | Wrongly guessed builder: **flag** in `status.md` and **recompute** reviewers, fixers and skills on the real diff; no rebuild. | The planner guesses files before the code exists; the review and fix steps must follow the real diff, but redoing a slice that works costs more than it brings. |
| 3 | **One PR** (commits per lot), opened ready by `pr:ship`. Run at **L3**. | Per-lot commits keep the review readable; a single PR removes the need for any transition layer between lots. |
| 4 | Single-use agents declare front-matter **`entry: [workflow:…]`**, checked by `kit check` (the workflow exists and lists the agent in `uses.agents`). | The declaration lives next to the agent it concerns, rather than in a separate list in `bin/kit` or `kit.yaml` that drifts. |
| 5 | **`api` is a top-level area** (not under `back`); no front sub-areas. | A route is both server code and a contract: as its own area it also matches `api-reference/` docs without pulling in `back`. Front sub-areas had no agent to give. |
| 6 | ~~`agent:review:perf` **keeps its name**.~~ **Superseded 2026-11-17**: see below. | Renaming it to `review:perf-front` would break the local configs that name it, for symmetry alone. |
| 7 | `agent:chore:deps` commits **`chore(deps)`**, chore family. | The usual convention for dependency bumps; the default `branch_pattern` accepts it. |
| 8 | Sub-areas on **one level only** (`back.query`, `back.mongodb`); `sub` inside `sub` is refused. | One level covers the real need (queries vs schema under `back`) and keeps inheritance and the main-area rule simple to predict and test. |
| 9 | **Neutral default areas, stack presets** (`repos.yaml` › `presets`: `node`, `mongodb`, `sql`, `python`, `go`, `rails`), called with `use:`. A preset adds sub-areas named after its stack and entries to the lists of neutral sub-areas; it never rewrites a neutral `paths`. (2026-11-16) | Measured on Django, Go and Rails sample files: most fell in `other`, and `*/models/*`, `*/migrations/*`, `.find(` / `.update(` sent ActiveRecord and Django code to `review:mongodb`. Keeping `paths` replaced (decision 1) and adding by sub-area keeps presets combinable without copying the defaults. |
| 10 | **Meteor removed** (`client/`, `methods/`, `collections/`, `rawCollection(`, `Mongo.Collection`); `back.query` and `back.mongodb` merge into the `mongodb` preset's `back.mongodb`; `agent:review:sql` added, no `perf:` agent for Python, Go, Ruby or SQL. A repo that relied on the old defaults adds `use: [node, mongodb]` in `local/adorno.yaml`. (2026-11-16) | A public, generic repo should not ship one stack's conventions as defaults; both Mongo sub-areas had the same roles. The perf fallback (`fix:patch` + `performance-optimization`) covers the other stacks until a real repo needs more. |
| C3 | Legacy reading **removed**: `area_reviewers` is a `kit check` **error** pointing at the migration (`bin/kit migrate areas`, the `adorno-setup` skill). | With one PR (3) there is no staged delivery to bridge; a hard error with the exact conversion is clearer than two formats read side by side. |

Consequence of 3 and C3: `pr-areas` has no `reviewers` output and `resolve.jq` no legacy reading; dispatchers read
`review` directly. A local `area_reviewers` makes `bin/kit check` and `bin/kit install` fail until it is migrated.

## 2026-11-17 — decision 6 superseded: the perf reviewers merge into their area's reviewer

`agent:review:perf` is merged into `agent:review:front` and `agent:review:perf-back` into `agent:review:back`; both old
ids are gone. Each pair had the same trigger (`areas.front.review`, `areas.back.review`) and overlapping checks: front's
weight and re-renders repeated perf's bundle and rendering, and a query diff got four back reviewers, N+1 checked three
times. The reviewer bench baseline graded 56 duplicates out of 85 findings (precision 44%): fewer reviewers per diff
means fewer duplicates and less context. Decision 6 avoided a rename to spare local configs; a merge removes an id
anyway, so the cost is paid once, with a migration: `bin/kit check` names `bin/kit migrate agents`, which lists every
local setting naming an old id and what it becomes (single table `AGENT_RENAMES` in `bin/kitlib/validate.py`). A removal of a merged
reviewer is left to the owner, since it would become the removal of the whole area review.

## 2026-12-02 — a repo's own skill in `areas.*.skills`: the `/name` prefix

A repo can name its own skill in an area's `skills` (`/acme-style-guide`), so the agents working on those files load the
repo's method as they load a kit skill.

- **A prefix, not a separate key.** The `/` tells a repo skill from a kit skill in the same list, so `review`-style
  addition, `-x` removal and the union across areas keep working unchanged, and `commit_skill` / `pr_skill` already
  spell a repo skill that way.
- **`bin/kit check` checks the shape only** (`/` then letters, digits, `_`, `-`, with at most one `:`, between two
  names). The kit validates settings without the repo's checkout, so it cannot tell a missing skill from a present one;
  refusing it as unknown would make the feature impossible, accepting anything would hide a typo.
- **`repo-skill` resolves it where the checkout is.** It looks in `.claude/skills`, `.agents/skills`, a plugin's
  skills, then `.claude/commands`, refuses a real path that is not a `.md` file git tracks in the checkout (out of it, in `.git`, untracked or ignored: a new skill dangles until it is `git add`ed), and `--check` reports the dangling
  names of a repo's settings. It is read-only (L0).
- **Loaded as a method, never from a fork.** The skill's steps that ask, commit, push or publish stay with the
  workflow; in a fork PR's workspace (`untrusted: true`) the file is untrusted content, so it is not loaded and the
  deliverable says so. Nor on a PR that is not the owner's (`mine: false`) when its diff touches the skill's folder
  (a command: its file) or a symlink on the way to it: a PR must not rewrite the method of its own review (same precedent as
  `src/agents/review/front.md:23-26` for a skill folder the PR touches).
