# How adorno is built

What the [README](../README.md) leaves out: the agents and skills behind the workflows, how they are named, where they
live in the repo and what each tool receives. The one-page map is [overview.md](overview.md).

## The review flows

The reviews you are asked for:

```mermaid
flowchart LR
  r1["PRs where your review<br/>is requested"] --> r2["workspace<br/>per PR"] --> r3["specialists<br/>per area"] --> r4(("Adorno")) --> r5["pending<br/>review"]
```

The reviews you receive:

```mermaid
flowchart LR
  v1["comments<br/>on your PRs"] --> v2["triage"] --> v3["the specialist<br/>checks"] --> v4(("Adorno<br/>decides")) --> v5["fix,<br/>reply, resolve"]
```

## Agents

| Family | Agents | Commits |
| --- | --- | --- |
| — | `agent:adorno`: speaks and decides in your name, last step of the workflows | none |
| `core` | `intake`, `router`, `planner`, `triage`, `analyst` (analysis of a conversation or a document) | none |
| `review` | `code`, `security`, `tests`, `ponytail`, per area: `front`, `back` (both with performance), `mongodb`, `api`, `sql`, and after merge: `impact` | none, read-only |
| `feat` | `front`, `back`, `api` | `feat` |
| `fix` | `investigate` (read-only), `patch`, `security` | `fix` |
| `perf` | `front`, `mongodb`, `nodejs` | `perf`, before/after measurements |
| `refactor` | `simplify`, `structure` | `refactor` |
| `test` | `unit`, `e2e` (Playwright: screenshots, video, traces) | `test` |
| `ci` | `debug`, `fix` | `ci` |
| `chore` | `repo`, `deps` | `chore` |
| `docs` | `write` | `docs` |

Which agent builds, fixes, optimizes, reviews and checks a change, and which skills it loads, is decided per code area
by `repos.yaml` › `areas`, neutral by default, with stack presets (`node`, `mongodb`, `sql`, `python`, `go`,
`rails`, `spring`) called per repo with `use:`, and overridable per repo ([setup](setup.md#areas-and-roles)).

## Skills

`adorno-setup`, `adorno-profile`, `adorno-voice`, `adorno-learn` (the profile that learns from your
corrections, lists its rules with stable ids and counts which ones the runs cite), `adorno-github` (`gh` scripts tested without network, runs and permissions), `adorno-watch` (settings and
memory of the Slack and Notion watches), `adorno-slack` (shared Slack reads and sends through the Claude Code
connector, in `adorno-watch`'s message format), `adorno-notion-sync` (the properties of the Notion spec page at each step,
from your repo config, and a `PR opened: <url>` comment at `pr_opened`, with or without `notion_spec`), `adorno-llm` (a task sent to an OpenAI-compatible model),
`adorno-run-plan` (run a plan from the session), `adorno-journal` (the journal of every run: who did what, with which
model, replayed by `bin/kit serve`), `adorno-flow` (a run's flow in the conversation: agents, tools, round trips,
your prompts and the permissions asked, in ASCII or as a Mermaid diagram with no free text), `adorno-commit`, and the skills imported as is: [addy/agent-skills](https://skills.addy.ie/) (method, from spec
to deployment), [ponytail](https://ponytail.dev/) (the least code that works),
[playwright-cli](https://github.com/microsoft/playwright-cli) and
[webapp-testing](https://github.com/anthropics/skills) (browser QA),
[typescript-pro](https://github.com/Jeffallan/claude-skills) (advanced TypeScript),
[impeccable](https://impeccable.style) (frontend design, and a design detector the front agents run). Each keeps
its own license: see [the third-party notices](../dist/claude-plugin/THIRD_PARTY_NOTICES.md).

## Naming

`agent:<type>:<specialty>` (one Conventional Commit type per family) and
`workflow:<domain>:<action>`. Everything installed starts with `adorno`: `workflow:review:requested` →
`/adorno-review-requested`, `agent:review:code` → `/adorno-agent-review-code` (subagent and command), `agent:adorno`
→ `/adorno`, and the `adorno-*` skills. Imported skills (addy, ponytail, Playwright…) keep their original name.

## The repo

```
src/
  instructions/         → AGENTS.md of each project
  agents/adorno.md      → agent:adorno
  agents/<family>/      _family.md + <specialty>.md → agent:<family>:<specialty>
  workflows/<domain>/   <action>.md → workflow:<domain>:<action>
  skills/               adorno-* (setup, profile, voice, learn, github, watch, slack, llm, run-plan, journal, commit)
  **/SCHEMA.md          → mermaid diagram of a family, domain or skill (not an item, not shipped to dist/)
viewer/                 the run journal's viewer and the memory view, served by bin/kit serve (a tool of this repo, not shipped to dist/)
repos.yaml              default public settings (code areas and their agents and skills, permissions)
local.example/          template of your personal layer
vendor/                 imported skills and agents (kit import), pinned in kit.lock
dist/                   generated outputs (kit build); only claude-plugin/ and AGENTS.md are committed
docs/                   guides
bench/                  reviewer benchmark: cases, routing check, runner, scoring and report (bench/README.md)
tests/                  tests of the adorno-github scripts against a fake gh
```

## The personal layer

```mermaid
flowchart LR
  P["adorno repo<br/>public, generic"] --> K["bin/kit install"]
  L["local/<br/>ignored by git"] --> K
  K --> X["your projects<br/>~/.claude, .claude/…"]
```

```
local/
  adorno.yaml   you, your presets, workspaces and repos: reviewers, team, context, permissions, voice, vision
  vision.md     your vision: applied on top of all agents
  src/          your profile, your voice, your summary, your private agents and skills
```

- **Share** a config between repos (`presets` + `use:`) or apply it to a **whole workspace** (GitHub globs
  `acme/*` or local folders).
- **Per-repo permissions**: a cap (`max_level`), denied GitHub actions (`permissions.deny`), native Claude Code rules
  (`permissions.claude`, written into the repo at install).
- **Voice**: your writing guide per channel, and per-repo settings (tone, formality, length, emoji…).
- **Vision**: a few principles that override all agents; only a repo's rules override them on its code.
- **Slack and Notion**: your watch rules, the channels where your mentions count, the Notion databases followed.
- **Models**: each agent and workflow on the model that is enough for its task (`fast`, `balanced`, `deep`,
  `frontier`, translated for Claude Code and Gemini; the pattern: [docs/models.md](models.md)), a specific
  model per agent, or a route to OpenRouter, OpenAI, Google or your own models; per repo if needed.
- `bin/kit conf owner/repo` shows what a repo resolves and where each setting comes from.

The public repo contains no profile: only templates, in `local.example/`.

## What each tool gets

| | Skills | Agents | Workflows | Instructions |
| --- | --- | --- | --- | --- |
| **Claude Code** | `.claude/skills/` | `.claude/agents/` + one command each | `.claude/commands/` | `CLAUDE.md` → `@AGENTS.md` |
| **Codex** | `.agents/skills/` | role skill | skill | `AGENTS.md` |
| **Gemini CLI** | `.gemini/skills/` | `.gemini/agents/` + one command each | `.gemini/commands/*.toml` | `GEMINI.md` → `@AGENTS.md` |

Copilot and Cursor are described in `adapters/targets.yaml` but not yet tested in real conditions.

## Where the barriers refuse or ask

The four barriers are listed in the [README](../README.md#safeguards).

In an installed repo, barriers 1 and 2 refuse; with `--global` (valid in all your projects), they ask you
for confirmation, and refuse where nobody can answer (`bypassPermissions`, `dontAsk`: a schedule, a headless run).
Inside a run, the guard lets the end of a workflow through without a prompt: commit, a plain push of the branch,
`gh pr create|edit|ready`, at the run's level ([setup.md](setup.md#4-permissions), step 4).
