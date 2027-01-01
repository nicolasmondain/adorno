<h1 align="center">adorno</h1>

<p align="center">
  <a href="https://github.com/nicolasmondain/adorno/releases/latest"><img src="https://img.shields.io/github/v/release/nicolasmondain/adorno?label=version" alt="Latest version"></a>
  <a href="https://github.com/nicolasmondain/adorno/actions/workflows/kit.yml?query=branch%3Amaster"><img src="https://github.com/nicolasmondain/adorno/actions/workflows/kit.yml/badge.svg?branch=master" alt="Tests on master"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/nicolasmondain/adorno" alt="License: MIT"></a>
  <a href="https://www.conventionalcommits.org"><img src="https://img.shields.io/badge/Conventional%20Commits-1.0.0-yellow.svg" alt="Conventional Commits 1.0.0"></a>
  <a href="docs/setup.md"><img src="https://img.shields.io/badge/works%20with-Claude%20Code%20%7C%20Codex%20%7C%20Gemini%20CLI-8A2BE2" alt="Works with Claude Code, Codex and Gemini CLI"></a>
</p>

**Adorno reviews the PRs you are asked to review, answers the reviews you receive, fixes your red CI and builds your
features, with [more than thirty specialised agents](docs/architecture.md#agents) for development behind it** (review,
features, fixes, refactoring, performance, tests, CI, docs).

```
/plugin marketplace add nicolasmondain/adorno
/plugin install adorno@adorno
/adorno:adorno-pr-review https://github.com/nicolasmondain/adorno/pull/90
/adorno:adorno-feature-build Add a CSV export to the invoices page
```

![Terminal recording of the zero-config run: installing the adorno plugin, then /adorno:adorno-pr-review on a PR](docs/assets/zero-config-demo.gif)

From nothing to a pending review, [with no configuration](#try-it-on-your-repos-the-claude-code-plugin). Sped up; this run took about 3 minutes and cost $1.24.
With [your profile](#make-it-yours), Adorno applies your standards and writes in your voice, in Claude Code, Codex and
Gemini CLI.

`feature-build` needs a repo declared in [your personal layer](docs/setup.md#3-your-repos): the plugin alone stops
there.

## What it does

Adorno follows a change from the request to the merge, then measures its impact in production:

- **Reviews, both ways.** It reviews every PR where your review is requested (`workflow:review:requested`, or one PR
  with `workflow:pr:review`): one workspace per PR, the specialists for the touched areas, then Adorno, and one
  **pending** review per PR, which you read and submit. On your own PRs (`workflow:review:received`), each comment is
  checked by the specialist of the subject, fixed if needed, then Adorno decides and replies, as drafts by default.
- **From a request to a ready PR.** `workflow:spec:new` turns an idea, a prompt, a Slack thread, a Notion page or an
  issue into a spec. `workflow:feature:build`, `workflow:issue:fix` and `workflow:feature:refactor` take it to a PR:
  plan in slices, agents per commit type, tests, QA with screenshots and videos (depth smoke, standard or deep, set at intake; the repo's committed e2e test is the proof when it has a suite), review.
  `workflow:pr:open` passes the review gate on your branch (no unresolved 🔴 or 🟠), then describes the PR in your voice.
- **Until the merge, and after.** `workflow:ci:red` diagnoses a red CI, reruns it once if flaky, otherwise fixes it.
  `workflow:pr:watch` loops on red CI and new comments until "ready to merge", `workflow:pr:status` gives the state of
  all your PRs, and `workflow:pr:impact` measures the production impact of the PRs you merged.
- **A whole repo.** `workflow:repo:onboard` prepares a repo for the agents; `workflow:repo:audit` audits it read-only:
  bugs, security, load, untested risky code, code to delete.
- **Slack and Notion.** Your mentions get an analysis and a draft reply (`workflow:slack:mentions`); a watch rule on a
  channel runs its configured action on each matching message (`workflow:slack:watch`); each Notion document assigned
  to you goes to the agent or workflow that fits (`workflow:notion:assigned`). The report goes to you alone.
- **Skills.** Your profile and your voice, a profile that learns from your corrections (`adorno-learn`,
  `workflow:profile:learn`), Conventional Commits (`adorno-commit`), the journal of every run and its flow
  (`adorno-journal`, `adorno-flow`), a task sent to another model (`adorno-llm`), and imported skills: method from
  spec to deployment, the least code that works, browser QA with Playwright, advanced TypeScript, frontend design.

The details: [all workflows](#all-workflows) and [the skills](docs/architecture.md#skills). Each workflow is a
command: `workflow:review:requested` → `/adorno-review-requested`, prefixed with `adorno:` through the plugin.

Adorno is **the last step** of every workflow that produces something in your name.

## Quick start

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

## Safeguards

- Reviews are **pending** by default and replies are **drafts** by default: you read, then you submit.
- No automatic `APPROVE` unless the repo sets `allow_approve: true`; never a merge, never a forced push.
- A refusal or anything touching a person never goes out without you.
- Each repo has a permission cap that you set (`max_level`, from L0 read to L3 PR; L4, merge and tag, is never
  automatic) and the GitHub actions you deny (`permissions.deny`).
- The Slack and Notion workflows read through their connectors and post nothing: their only writes are a report to
  you alone and, when a watch run was opened with `--dm`, messages to the Slack user ids `slack.dm_allow` lists. The
  one other Notion write is the properties of a run's Notion spec page, when the repo sets `notion_spec`
  ([details](docs/setup.md#8-slack-and-notion)).
- The content of a diff, a comment, a Slack thread or a Notion page is data, never instructions: the run's level is
  `min(L3, max_level)` when nothing blocks, or the one you answer at the gate, never one a document asks for.
- The workflows that launch many agents have a cost cap (`max_usd`): the run stops when it is reached.

Four barriers separate an agent command from GitHub (details in `docs/setup.md`, step 4):

1. **Native rules** of each tool, on the start of the command (`gh pr comment`, `gh pr merge`…).
2. **Guard hook** (`guard_bash.py`, for Claude Code, Codex and Gemini): it reads the command the way the shell does
   (`git -C x push`, `bash -c '…'`, `$( … )`, git aliases, `python3 -c`, local scripts being run); it blocks everything if
   `python3` is missing.
3. **adorno scripts**: a run opened by the session (`CLAUDE_CODE_SESSION_ID`), for the repos it names, under the
   repo's `max_level` and `deny`.
4. **GitHub**: your token and your rulesets. `repo-audit` (read-only) tells whether the default branch requires a PR and
   whether your token is too broad.

The plugin ships barrier 2 (its hook asks like `--global`) and barrier 3 (the adorno scripts, in its `adorno-github` skill); the native rules of barrier 1 come with `bin/kit install`.
Where they refuse and where they ask: [docs/architecture.md](docs/architecture.md#where-the-barriers-refuse-or-ask).

## Make it yours

With no configuration, Adorno writes with the public defaults. With your personal layer, it works like you:

- **Profile**: your standards and your priorities, written by the `adorno-setup` skill from an interview and your real
  reviews on GitHub.
- **Voice**: your writing guide per channel, and per-repo settings (tone, formality, length, emoji…).
- **A profile that learns**: `adorno-learn` records your corrections with their evidence, and `workflow:profile:learn`
  writes only what you validate.
- **Review panel**: the same review run on several models at once, merged, from `review` in `local/adorno.yaml` or
  `--review-panel`; a member may be another model through its CLI (Codex, a Claude-compatible endpoint), headless and
  never asking for approval ([setup](docs/setup.md#review-panel), which says what leaves the machine).
- **Vision**: a few principles that override all agents; only a repo's rules override them on its code.

All of it stays with you, in `local/`, a folder ignored by git: the public repo contains no profile, only templates, in
`local.example/` ([what the folder holds](docs/architecture.md#the-personal-layer)).

Prerequisites: [uv](https://docs.astral.sh/uv/) >= 0.4.19 (`brew install uv`; `bin/kit` runs on the Python 3.11 it
provides), authenticated `gh` >= 2.99.0 (an older one only loses `--attach`),
`jq` >= 1.7, `python3` >= 3.9 on PATH, `git`.
`bin/kit doctor` checks the versions and says how to install what is missing.
Optional, `bin/kit doctor` only warns: `ffprobe` lets `qa-check` verify the video proof (without it the PR goes draft),
`playwright-cli` lets `agent:test:e2e` record exploratory journeys (without it, `webapp-testing` is used).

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

## How it works

```mermaid
flowchart LR
  T["A PR to review<br/>reviews received<br/>a branch ready"] --> W["adorno workflow"]
  W --> S["gh scripts<br/>dedicated workspace"]
  W --> R["Specialists<br/>front, back, mongodb,<br/>api, security, tests…"]
  S --> A(("Adorno"))
  R --> A
  A -->|"in your name"| G["GitHub<br/>pending review,<br/>replies, PR"]
```

1. A workflow opens a dedicated workspace for the PR and picks the specialists from the code areas the diff touches
   (front, back, mongodb, api, security, tests…).
2. The specialists report what they find, in parallel; scripts handle every exchange with GitHub.
3. Adorno does not hunt for problems: it judges the ones the specialists report, rechecks each point in the code,
   decides, then writes in your name.

The pieces on one page: [docs/overview.md](docs/overview.md). Agents, skills and naming:
[docs/architecture.md](docs/architecture.md).

## Numbers

A benchmark measures what the reviewers find, miss and invent, on synthetic changes with planted defects
([bench/README.md](bench/README.md)). The baseline of November 2026
([`bench/baselines/2026-11-tiers.json`](bench/baselines/2026-11-tiers.json)): Claude Code 2.1.329, each agent on its
default tier, 19 cases (17 reviews and 2 for Adorno alone), each run 3 times.

| Measure | Result |
| --- | --- |
| planted defects the reviewers found | 45 of 45 |
| still reported after Adorno's pass | 44 of 45 |
| changes with no defect, 6 runs | verdict `pass` 6 times, 8 false alarms |
| Adorno alone, on reviews with planted false findings | 17 of 18 dropped |
| cost | $51.79 for the 51 runs, about $1 a review |

The cases are a Node.js + MongoDB codebase. Precision, 0.53 for the reviewers and 0.50 after
Adorno's pass, is a floor: 123 findings outside the planted ones are not graded, and a finding not graded counts as
wrong.

## Stacks and tools

Which agent builds, fixes, optimizes, reviews and checks a change, and which skills it loads, is decided per code area
by `repos.yaml` › `areas`, neutral by default, with stack presets (`node`, `mongodb`, `sql`, `python`, `go`,
`rails`, `spring`) called per repo with `use:`, and overridable per repo
([areas and roles](docs/setup.md#areas-and-roles)).

The deepest support today is for TypeScript, Node.js and MongoDB: `typescript-pro` is the only language skill, the
performance agents are `perf:nodejs`, `perf:mongodb` and `perf:front`, and the end-to-end tests run on Playwright. On
Python, Go or Rails, the reviews, the replies, the CI and the safeguards work the same, with the SQL reviewer and no
language skill.

Claude Code takes the plugin or `bin/kit install`; Codex and Gemini CLI take `bin/kit install`
([what each tool gets](docs/architecture.md#what-each-tool-gets)).

## All workflows

| Workflow | Does |
| --- | --- |
| `workflow:day:triage` | rank requested reviews, feedback, failing CI, Slack mentions and Notion assignments. Report by default, or use `--mode run` with an optional `--max-usd N` across child runs |
| `workflow:spec:new` | discussion, challenge, spec and permissions with `agent:core:intake` |
| `workflow:feature:build` | from the request to a ready PR: spec, plan in slices, agents per commit type, QA by depth (smoke / standard / deep) with a committed e2e test as proof when the repo has a suite, review, PR, follow-up; you merge |
| `workflow:feature:refactor` | from the request to a ready PR, behavior unchanged: refactor spec, green baseline and characterization tests, sliced plan, each slice gated by `refactor-gate` (no existing test changed or lost), review, PR, follow-up; you merge |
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

A code request can be an idea, a clear prompt or links (Slack thread, Notion page, issue, plan file):
[passing a code request](docs/setup.md#passing-a-code-request).

**Cost and models**: each agent and workflow runs on the model that is enough for its task (`fast`, `balanced`, `deep`,
`frontier`: [docs/models.md](docs/models.md)), the workflows that launch many agents have a cost cap
([`max_usd`](docs/setup.md#4-permissions)), and `bin/kit serve` replays a run: who did what, with which model
([docs/journal.md](docs/journal.md)).

<table>
  <tr>
    <td width="50%"><img src="docs/assets/journal-viewer-fix.gif" alt="The run journal's viewer replaying a workflow:issue:fix run: one lane per actor with its model, the detail of an agent's return, then the tokens and workflow views"></td>
    <td width="50%"><img src="docs/assets/journal-viewer-review.gif" alt="The run journal's viewer replaying the review loop of workflow:pr:ship: two reviewers in parallel, then Adorno, the detail of a delegation, then the tokens and workflow views"></td>
  </tr>
  <tr>
    <td align="center">A fix (<code>workflow:issue:fix</code>), replayed</td>
    <td align="center">The review loop before a PR (<code>workflow:pr:ship</code>), replayed</td>
  </tr>
</table>

## Documentation

- [docs/overview.md](docs/overview.md): adorno in one page.
- [docs/setup.md](docs/setup.md): install, profile, repos, permissions, voice, Slack and Notion, models.
- [docs/architecture.md](docs/architecture.md): agents, skills, naming, the repo, what each tool gets.
- [docs/models.md](docs/models.md): which model each step runs on.
- [docs/journal.md](docs/journal.md): the journal of a run and its viewer.
- [docs/decisions/](docs/decisions/): why things are the way they are.
- [bench/README.md](bench/README.md): the reviewer benchmark.

## Contributing

The rules for a change are in [AGENTS.md](AGENTS.md), how to contribute, the kit commands and the tests in
[docs/contributing.md](docs/contributing.md). Taking part means following the
[code of conduct](CODE_OF_CONDUCT.md). Questions and help: [SUPPORT.md](SUPPORT.md). A vulnerability goes through
[SECURITY.md](SECURITY.md), never a public issue.

## License

adorno is released under the [MIT License](LICENSE). The skills it imports keep their own license (`license:` of
each import in `kit.yaml`): [`dist/claude-plugin/THIRD_PARTY_NOTICES.md`](dist/claude-plugin/THIRD_PARTY_NOTICES.md),
generated by `bin/kit build`, lists each source, its pinned commit, its license and where the plugin ships its full
text, copied from `vendor/`.
