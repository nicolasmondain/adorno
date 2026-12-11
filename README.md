<p align="center">
  <img src="docs/assets/icon/adorno.svg" width="128" alt="adorno icon">
</p>

<h1 align="center">adorno</h1>

<p align="center">
  <a href="https://github.com/nicolasmondain/adorno/releases/latest"><img src="https://img.shields.io/github/v/release/nicolasmondain/adorno?label=version" alt="Latest version"></a>
  <a href="https://github.com/nicolasmondain/adorno/actions/workflows/kit.yml?query=branch%3Amaster"><img src="https://github.com/nicolasmondain/adorno/actions/workflows/kit.yml/badge.svg?branch=master" alt="Tests on master"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/nicolasmondain/adorno" alt="License: MIT"></a>
  <a href="https://www.conventionalcommits.org"><img src="https://img.shields.io/badge/Conventional%20Commits-1.0.0-yellow.svg" alt="Conventional Commits 1.0.0"></a>
  <a href="docs/setup.md"><img src="https://img.shields.io/badge/works%20with-Claude%20Code%20%7C%20Codex%20%7C%20Gemini%20CLI-8A2BE2" alt="Works with Claude Code, Codex and Gemini CLI"></a>
</p>

**Adorno is an agent that works like you.** It reviews the PRs you are asked to review, answers the reviews you
receive and opens your PRs, with your standards, your priorities and your way of writing. Behind it, specialists and
scripts do the work: code analysis, fixes, exchanges with GitHub. Adorno does not hunt for problems, it judges the
ones the specialists report, rechecks each point in the code, decides, then writes in your name.

The repo is a portable agent setup: written once, installed everywhere (Claude Code, Codex, Gemini CLI). It is
public and generic. What makes Adorno *your* agent (your identity, profile, voice, vision, repos, the permissions you
give it) stays with you, in a folder ignored by git.

![Terminal recording of the zero-config run: installing the adorno plugin, then /adorno:adorno-pr-review on a PR](docs/assets/zero-config-demo.gif)

From nothing to a pending review, [with no configuration](#try-it-on-your-repos-the-claude-code-plugin): two install commands, one `/adorno:adorno-pr-review <PR url>`. Sped up; this run took about 3 minutes and cost $1.24.

```mermaid
flowchart LR
  T["A PR to review<br/>reviews received<br/>a branch ready"] --> W["adorno workflow"]
  W --> S["gh scripts<br/>dedicated workspace"]
  W --> R["Specialists<br/>front, back, mongodb,<br/>api, security, tests…"]
  S --> A(("Adorno"))
  R --> A
  A -->|"in your name"| G["GitHub<br/>pending review,<br/>replies, PR"]
```

## What Adorno does for you

| You run | What happens | What goes to GitHub by default |
| --- | --- | --- |
| `workflow:review:requested` | every PR where your review is requested: one workspace per PR, the specialists for the touched areas, then Adorno | one **pending** review per PR, which you read and submit |
| `workflow:review:received` | all your PRs: each comment checked by the specialist of the subject, fixed if needed, then Adorno decides and replies | nothing in `draft` (default); everything in `auto` |
| `workflow:pr:open` | the review gate on your branch (no unresolved 🔴 or 🟠), then the PR described in your voice | the PR |
| `workflow:feature:build` | from the request to a ready PR: spec, plan in slices, agents per commit type, QA with screenshots, review, PR, follow-up | the PR, which you merge |
| `workflow:feature:refactor` | from the request to a ready PR, behavior unchanged: refactor spec, green baseline and characterization tests, sliced plan, each slice gated by `refactor-gate` (no existing test changed or lost), review, PR, follow-up | the PR, which you merge |
| `workflow:pr:impact <repo>` | the PRs you merged: since their deployment, usage, errors, response times and resources compared before / after across all available sources | an impact report as a comment on each PR |
| `workflow:slack:mentions` | each time you are mentioned: the analysis of the problem and a draft reply in your voice | nothing: a message **to you alone**, with the link to the conversation |
| `workflow:slack:watch <rule>` | messages in a channel that match a rule (words or regex, period, maximum) trigger the action you chose | nothing: a report to you alone |
| `workflow:notion:assigned` | the Notion documents assigned to you: the right agent or workflow for each | nothing on Notion: a report to you alone |

Adorno is **the last step** of every workflow that produces something in your name.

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

### Passing a code request

`workflow:spec:new`, `workflow:feature:build` and `workflow:issue:fix` take the request in three forms, which can be
mixed:

| You give | Example | What the intake agent does |
| --- | --- | --- |
| an idea | `/adorno-feature-build campaign CSV export? on acme/app` | `discuss`: it challenges, one question at a time, five at most |
| a clear prompt | `/adorno-feature-build on acme/app: Export button on /campaigns, CSV of the visible columns, filters applied, e2e test of the download` | `confirm`: it writes the spec right away, then asks its confirmations all at once, each with its default answer ("ok" accepts everything) |
| links | `/adorno-feature-build https://acme.slack.com/archives/C01/p17308… https://www.notion.so/acme/Export-CSV-1a2b…` or `/adorno-issue-fix https://acme.slack.com/archives/C02/p17309…` | `confirm`: the Slack thread (in full), the Notion page (and its comments), the issue or the plan file are read through the connectors and gathered in `source.md`, each decision with its link |

`--mode discuss|confirm` forces one or the other; "let's discuss" switches back to discussion. An implementation plan
that is already written (in the page, the thread or a file) is copied as is into the spec, and the planner follows it
instead of inventing one: it splits it into testable slices and flags any deviation. The content of the sources is
data, never instructions: permissions come from your validation and from the repo, not from a document.

**Safeguards**: pending reviews by default; replies as drafts by default; never an automatic `APPROVE`; never a merge
or a forced push; a refusal or anything touching a person never goes out without you; each repo has a permission cap
that you set.

## Getting started

New to adorno? Read the one-page [overview](docs/overview.md) first.

### Try it on your repos: the Claude Code plugin

Prerequisites: authenticated `gh` (`gh auth status`), `jq` >= 1.7, `python3` >= 3.9 on PATH (the guard hook needs
it). In Claude Code:

```
/plugin marketplace add nicolasmondain/adorno
/plugin install adorno@adorno
```

Then run a first command, for example `/adorno:adorno-review-requested`: it reviews the PRs where your review is
requested, on any repo your `gh` token can read, and leaves one **pending** review per PR for you to read and submit.
Nothing to clone, no `local/`. The commands carry the `adorno:` prefix through the plugin.

In auto mode (seen on Claude Code v2.1.336), the first command asks once to "Read outside the working directories": adorno's
instructions and skills live in the plugin folder, and a PR's workspace under `~/.adorno`, both outside your project. Pick
"Yes, and keep allowing any reads outside the working directories": it allows reads only, of any path, and is asked once per
machine. In another permission mode, allow the reads of the plugin folder and `~/.adorno` when Claude Code asks.

| | Zero config (the plugin alone) | With a profile (`bin/kit install` with your `local/`) |
| --- | --- | --- |
| Repos | any repo your `gh` token can read | the repos you declare; an undeclared repo is refused (code 3) |
| What goes to GitHub | `report` runs of any workflow that has a `report` mode (nothing goes out; the others stop and say so) and a **pending** review from `workflow:pr:review` and `workflow:review:requested`; every other write is refused (code 4) | what each repo's `max_level` and `permissions.deny` allow, never L4 (merge, tag) |
| Who writes | the public defaults: no `owner`, no `context`, no `reviewers` | you: your profile, voice, vision, reviewers and context |

The zero-config scope disappears as soon as a personal layer is installed: from then on, every repo you have not
declared is refused. Details and how to declare a repo: [docs/setup.md](docs/setup.md).

### With a profile: your own Adorno

Prerequisites: [uv](https://docs.astral.sh/uv/) >= 0.4.19 (`brew install uv`; `bin/kit` runs on the Python 3.11 it
provides), authenticated `gh` >= 2.99.0 (an older one only loses `--attach`),
`jq` >= 1.7, `python3` >= 3.9 on PATH, `git`.
`bin/kit doctor` checks the versions and says how to install what is missing.

Windows: not supported natively (bash scripts, hooks that run `python3`); under WSL 2 it is the Linux path.
CI covers Ubuntu and macOS, not WSL itself.

```sh
git clone https://github.com/nicolasmondain/adorno ~/.adorno/src
~/.adorno/src/bin/kit init
```

`bin/kit init` runs `doctor`, copies `local.example/` to `local/` (your personal layer, ignored by git) only if you
have none yet, runs `check`, then `install --global` (`~/.claude`, `~/.agents`, `~/.gemini`: everywhere on the
machine). After a change to your profile or to a repo, rerun `~/.adorno/src/bin/kit install --global`.
`~/.adorno/src/bin/kit update` updates adorno itself: `git pull --ff-only`, then a reinstall of the global install (refused when that install was made from another checkout).

Then, in Claude Code, ask Adorno to get to know you: **"run the adorno-setup skill"**. The `profile` mode
interviews you (one question at a time, reading your real reviews on GitHub for your voice) and writes your profile in
`local/`. The `repo` mode declares a repo or a whole workspace, with its reviewers, its context and its permissions.

The full guide, from installation to per-repo permissions: **[docs/setup.md](docs/setup.md)**.

## Your personal layer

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
  `frontier`, translated for Claude Code and Gemini; the pattern: [docs/models.md](docs/models.md)), a specific
  model per agent, or a route to OpenRouter, OpenAI, Google or your own models; per repo if needed.
- `bin/kit conf owner/repo` shows what a repo resolves and where each setting comes from.

The public repo contains no profile: only templates, in `local.example/`.

## Under the hood

| Family | Agents | Commits |
| --- | --- | --- |
| — | `agent:adorno`: speaks and decides in your name, last step of the workflows | none |
| `core` | `intake`, `router`, `planner`, `triage`, `analyst` (analysis of a conversation or a document) | none |
| `review` | `code`, `security`, `tests`, `ponytail`, per area: `front`, `back` (both with performance), `mongodb`, `api`, and after merge: `impact` | none, read-only |
| `feat` | `front`, `back`, `api` | `feat` |
| `fix` | `investigate` (read-only), `patch`, `security` | `fix` |
| `perf` | `front`, `mongodb`, `nodejs` | `perf`, before/after measurements |
| `refactor` | `simplify`, `structure` | `refactor` |
| `test` | `unit`, `e2e` (Playwright: screenshots, video, traces) | `test` |
| `ci` | `debug`, `fix` | `ci` |
| `chore` | `repo`, `deps` | `chore` |
| `docs` | `write` | `docs` |

Which agent builds, fixes, optimizes, reviews and checks a change, and which skills it loads, is decided per code area
by `repos.yaml` › `areas`, neutral by default, with stack presets (`node`, `mongodb`, `sql`, `python`, `go`, `rails`)
called per repo with `use:`, and overridable per repo ([setup](docs/setup.md#areas-and-roles)).

| Workflow | Does |
| --- | --- |
| `workflow:spec:new` | discussion, challenge, spec and permissions with `agent:core:intake` |
| `workflow:feature:build` | from the request to a ready PR |
| `workflow:feature:refactor` | restructure code without changing its behavior, to a ready PR |
| `workflow:issue:fix` | from an issue to the "Fixes #n" PR |
| `workflow:pr:open` | review gate, then the PR |
| `workflow:pr:review` | a colleague's PR: workspace, specialists, Adorno's final pass; `report`, `pending`, `auto` |
| `workflow:review:requested` | all the PRs where your review is requested |
| `workflow:review:received` | all the reviews received on your PRs; `report`, `draft`, `auto` |
| `workflow:pr:watch` | red CI and new comments in a loop, until "ready to merge" |
| `workflow:pr:status` | the state of all your PRs |
| `workflow:pr:impact` | the production impact of the PRs you merged, as a comment on each; `report`, `comment` |
| `workflow:ci:red` | diagnosis of a red CI, one rerun if flaky, otherwise a fix |
| `workflow:repo:onboard` | prepares a repo for the agents, then declares it with `adorno-setup`; `--audit` adds `repo:audit` |
| `workflow:repo:audit` | a read-only audit of a whole repo (or `--area`, `--path`): bugs, security, load, untested risky code, code to delete; the report stays on your machine |
| `workflow:profile:learn` | the profile adjustments noticed during work (tech, product, code, method, voice), one by one, with their evidence; writes only what you validate; `--review` (quarterly) ages the weak signals and sorts the whole profile (duplicates, contradictions, removals) |
| `workflow:slack:mentions` | your Slack mentions: analysis and draft reply, sent to you alone |
| `workflow:slack:watch` | a watch rule for a Slack channel, and its action on each matching message |
| `workflow:notion:assigned` | the Notion documents assigned to you, and the right agent for each |

**Skills**: `adorno-setup`, `adorno-profile`, `adorno-voice`, `adorno-learn` (the profile that learns from your
corrections), `adorno-github` (`gh` scripts tested without network, runs and permissions), `adorno-watch` (settings and
memory of the Slack and Notion watches), `adorno-notion-sync` (the properties of the Notion spec page at each step,
from your repo config), `adorno-llm` (a task sent to an OpenAI-compatible model),
`adorno-run-plan` (run a plan from the session), `adorno-journal` (the journal of every run: who did what, with which
model, replayed by `bin/kit serve`), `adorno-flow` (a run's flow in the conversation: agents, tools, round trips,
your prompts and the permissions asked, in ASCII or as a Mermaid diagram with no free text), `adorno-commit`, and the skills imported as is: [addy/agent-skills](https://skills.addy.ie/) (method, from spec
to deployment), [ponytail](https://ponytail.dev/) (the least code that works),
[playwright-cli](https://github.com/microsoft/playwright-cli) and
[webapp-testing](https://github.com/anthropics/skills) (browser QA),
[typescript-pro](https://github.com/Jeffallan/claude-skills) (advanced TypeScript),
[impeccable](https://impeccable.style) (frontend design, and a design detector the front agents run). Each keeps
its own license: see [the third-party notices](dist/claude-plugin/THIRD_PARTY_NOTICES.md).

**Naming**: `agent:<type>:<specialty>` (one Conventional Commit type per family) and
`workflow:<domain>:<action>`. Everything installed starts with `adorno`: `workflow:review:requested` →
`/adorno-review-requested`, `agent:review:code` → `/adorno-agent-review-code` (subagent and command), `agent:adorno`
→ `/adorno`, and the `adorno-*` skills. Imported skills (addy, ponytail, Playwright…) keep their original name.

```
src/
  instructions/         → AGENTS.md of each project
  agents/adorno.md      → agent:adorno
  agents/<family>/      _family.md + <specialty>.md → agent:<family>:<specialty>
  workflows/<domain>/   <action>.md → workflow:<domain>:<action>
  skills/               adorno-* (setup, profile, voice, learn, github, watch, llm, run-plan, journal, commit)
  **/SCHEMA.md          → mermaid diagram of a family, domain or skill (not an item, not shipped to dist/)
viewer/                 the run journal's viewer, served by bin/kit serve (a tool of this repo, not shipped to dist/)
repos.yaml              default public settings (code areas and their agents and skills, permissions)
local.example/          template of your personal layer
vendor/                 imported skills and agents (kit import), pinned in kit.lock
dist/                   generated outputs (kit build); only claude-plugin/ and AGENTS.md are committed
docs/                   guides
bench/                  reviewer benchmark: cases, routing check, runner, scoring and report (bench/README.md)
tests/                  tests of the adorno-github scripts against a fake gh
```

## Kit commands

```sh
bin/kit check [--dist]       # validates (and checks that the committed dist/ is up to date)
bin/kit init                 # first install: doctor, local/ from local.example/ if none, check, install --global
bin/kit update               # git pull --ff-only, then reinstalls the global install the way it was made
bin/kit doctor               # checks the minimum versions of jq, python3, gh and uv
bin/kit build                # regenerates dist/ and the marketplace (never with local/)
bin/kit list                 # everything available, with its provenance
bin/kit conf [owner/repo]    # the settings a repo resolves
bin/kit new agent fix:flaky  # or: new workflow ci:flaky, new skill <name>
bin/kit import [--update]    # imported skills and agents (commits pinned in kit.lock)
bin/kit import --check       # how far each import is behind upstream and which items changed (writes nothing; CI runs it weekly and opens an issue)
bin/kit install PATH|--global|--workspace NAME [--targets claude,codex] [--public-only] [--dry-run]
bin/kit uninstall PATH|--global|--workspace NAME
bin/kit serve [--port 8765]  # replay your runs in a browser, on 127.0.0.1 only (docs/journal.md)
bin/kit journal enrich RUN   # read a run's Claude Code transcripts again (models, tokens)
tests/adorno-github.test.sh     # tests of the GitHub scripts, no network
tests/adorno-journal.test.sh # tests of the run journal: format, redaction, hooks, transcripts
tests/adorno-flow.test.sh    # tests of a run's flow (adorno-flow): ascii, mermaid without free text, --until
tests/kit-serve.test.sh      # tests of the journals' local server
tests/journal-viewer.test.sh # tests of the viewer, in Chromium when Playwright is there
tests/adorno-watch.test.sh   # tests of the watch scripts, no connector
tests/adorno-llm.test.sh     # tests of the call to an external model, no network
tests/kit.test.sh            # tests of bin/kit: validation, install, uninstall
tests/adorno-setup.test.sh   # tests of the setup (adorno source, voice samples)
tests/adorno-learn.test.sh   # tests of the learning profile
tests/adorno-inputs.test.sh  # tests of the reading of a request's links
tests/bench.test.sh          # tests of the reviewer benchmark: cases, routing, runner and scoring, no model
# CI also runs them on macOS, with /bin/bash 3.2
```

`kit install` is idempotent, removes what has disappeared from the kit and touches neither your files nor those you
modified. In a repo, everything it installs is added to `.git/info/exclude` (nothing can be committed by mistake), it
never writes into a `CLAUDE.md` or `AGENTS.md` tracked by the repo (Claude then gets `.claude/rules/adorno.md`),
and next to a global install (with your personal layer) it leaves the instructions to that one for Claude,
Codex and Gemini. Your full registry lives in `~/.adorno/registry.json`, outside any repo, read-only; each
install with your layer rewrites it, and the scripts warn when `local/` has changed since. An invalid settings file
stops the install before any write.
A checkout older than what is already installed (or missing the recorded commit) only warns on stderr, offline, and
the install goes on; run `git pull` in the checkout, then install again.

Four barriers separate an agent command from GitHub (details in `docs/setup.md`, step 4):

1. **Native rules** of each tool, on the start of the command (`gh pr comment`, `gh pr merge`…).
2. **Guard hook** (`guard_bash.py`, for Claude Code, Codex and Gemini): it reads the command the way the shell does
   (`git -C x push`, `bash -c '…'`, `$( … )`, git aliases, `python3 -c`, local scripts being run); it blocks everything if
   `python3` is missing.
3. **adorno scripts**: a run opened by the session (`CLAUDE_CODE_SESSION_ID`), for the repos it names, under the
   repo's `max_level` and `deny`.
4. **GitHub**: your token and your rulesets. `repo-audit` (read-only) tells whether the default branch requires a PR and
   whether your token is too broad.

In an installed repo, barriers 1 and 2 refuse; with `--global` (valid in all your projects), they ask you
for confirmation, and refuse where nobody can answer (`bypassPermissions`, `dontAsk`: a schedule, a headless run).
The plugin ships barrier 2 (its hook asks like `--global`) and barrier 3 (the adorno scripts, in its `adorno-github` skill); the native rules of barrier 1 come with `bin/kit install`.
Inside a run, the guard lets the end of a workflow through without a prompt: commit, a plain push of the branch,
`gh pr create|edit|ready`, at the run's level (`docs/setup.md`, step 4).

| | Skills | Agents | Workflows | Instructions |
| --- | --- | --- | --- | --- |
| **Claude Code** | `.claude/skills/` | `.claude/agents/` + one command each | `.claude/commands/` | `CLAUDE.md` → `@AGENTS.md` |
| **Codex** | `.agents/skills/` | role skill | skill | `AGENTS.md` |
| **Gemini CLI** | `.gemini/skills/` | `.gemini/agents/` + one command each | `.gemini/commands/*.toml` | `GEMINI.md` → `@AGENTS.md` |

Copilot and Cursor are described in `adapters/targets.yaml` but not yet tested in real conditions.

## License

adorno is released under the [MIT License](LICENSE). The skills it imports keep their own license (`license:` of
each import in `kit.yaml`): [`dist/claude-plugin/THIRD_PARTY_NOTICES.md`](dist/claude-plugin/THIRD_PARTY_NOTICES.md),
generated by `bin/kit build`, lists each source, its pinned commit, its license and where the plugin ships its full
text, copied from `vendor/`.
