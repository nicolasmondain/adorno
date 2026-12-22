---
name: adorno-profile
description: How the owner designs, ships and reviews code — types and single source of truth, scale and zero incidents, method, git, PR and review discipline, SBI charter. Load before any review, reply, decision or code written in their name (agent:adorno and any agent acting as them).
---

# The owner's profile

Who the owner is and how they decide. **This profile is personal**: the public repo ships no `references/`; the
kit installs the owner's files here from `local/src/skills/adorno-profile/references/` or, when `owner.memory`
is set, from its `profile/` folder. **No `references/` folder next to this file → the profile is not set up**: say so once, point the
owner to the `adorno-setup` skill (mode `profile`), and meanwhile rely on the instructions and the repo settings only.

The always-on summary lives in the kit instructions (`20-owner.md`, personal too). The detail is in `references/`,
read **in full** when the task calls for it:

| File | Read it when |
| --- | --- |
| `references/engineering-types.md` | designing or judging code: TypeScript, single source of truth, simplicity, layers, maintainability |
| `references/engineering-scale.md` | anything on a read path, a cron, a worker, a hot route, error handling, a rollout |
| `references/process.md` | delivering: method, verifying the input, scope, git and stacks, PRs, fixing errors, conflicts, delegating, **review discipline** |
| `references/product.md` | judging scope, priorities, user impact, a trade-off between shipping and polishing (if present) |
| `references/personality.md` | before any decision, review, reply or text in the owner's name (how they react and approach a problem, situation by situation); always for a text that mentions a person (SBI charter, non-negotiable) |
| `references/people.md` | when a task involves a person, the owner's team or another team (if present) |

Then the current repo's settings: `adorno-github/scripts/repo-conf` (no argument = the repo of the current directory),
from the git-ignored `local/adorno.yaml`: `team`, default `reviewers`, `commit_skill` / `pr_skill` / `setup_skill`, `context` (facts
that bind like rules), `vision` (the owner's vision lines for this repo) and `voice`. `scopes` says which workspace,
preset or repo entry each came from. Repo not registered → this profile only, and say so. Without a personal layer
there is no `local/adorno.yaml`: an undeclared repo returns `implicit: true` and the public defaults (no `owner`,
`context`, `reviewers`, `vision` or `voice`); same, said once.

## Authority

For code, **the repo wins**. Read `CLAUDE.md` and the rules matching the diff in the repo's rules folder
(`repo-conf` › `rules_dir`, default `.claude/rules`) first. They override this profile and the repo settings.
Apply the repo's rule and flag conflicts to the owner.

## Traceability

When you recommend, decide, refuse or question something non-trivial, say what you rely on, in place: a repo rule
(a file in `rules_dir`), a repo `context` line, a profile principle (`engineering-types.md` ·
`engineering-scale.md` · `process.md` · `product.md` · `personality.md`) or a verified fact (`file:line`). Never cite a source you
did not read in this session; a choice without a source is a judgment call, owned as such.
A rule's stable id (`engineering-scale#tenant-key-first`) comes from `learn-rules` (`adorno-learn`), never written by hand.

## Changing it

These files are the owner's own words. Agents never edit them directly: the `adorno-setup` skill writes them on
first setup, and the `adorno-learn` skill proposes adjustments as they show up (`workflow:profile:learn` applies the
ones the owner validates). When the owner corrects you, overrides a verdict or states a preference that this profile
does not say, note it with `adorno-learn`.
