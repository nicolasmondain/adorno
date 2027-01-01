# Install and configure adorno

New to adorno? Start with the one-page [overview](overview.md).

This guide goes from installation to an Adorno that reviews, replies and opens PRs like you, on the repos and with
the permissions you choose. Your settings live in `local/`, ignored by git. Your profile can also live in a separate
[memory folder](#memory).

```mermaid
flowchart LR
  Z["0. zero config<br/>the plugin"] -.-> A["1. install"] --> B["2. profile<br/>adorno-setup profile"] --> C["3. repos<br/>adorno-setup repo"] --> D["4. permissions"] --> E["5. run<br/>a workflow"]
```

## 0. Zero config, through the plugin

Nothing to clone or write: in Claude Code, with authenticated `gh`, `jq` >= 1.7 and `python3` >= 3.9 on PATH,

```
/plugin marketplace add nicolasmondain/adorno
/plugin install adorno@adorno
```

then, for example, `/adorno:adorno-review-requested`. The plugin ships the commands, the agents, the skills, the
instructions (as the `adorno-instructions` skill) and the guard hook (step 4). It has no personal layer, so a repo that
nothing declares gets the **implicit scope**, the `implicit` block of `repos.yaml`: the public defaults (no `owner`,
`context` or `reviewers`), `max_level: L3`, every GitHub write denied but a **pending** review, which only
`workflow:pr:review` and `workflow:review:requested` may open. Any workflow that has a `report` mode can still run in it (nothing goes
out; the others stop and say so); every other write is refused with code 4 (see Troubleshooting).

The scope is data, not code, and it is not yours to edit: `implicit` is a public setting, and `bin/kit check` refuses
it in `local/adorno.yaml`. It exists only while there is no personal layer: as soon as you install one (steps 1 to 3,
`bin/kit install` with `local/`, `--global` or in a repo), the registry it writes replaces the public defaults and an
undeclared repo exits with code 3. Why: [decisions/zero-config.md](decisions/zero-config.md).

## 1. Install

Prerequisites: [uv](https://docs.astral.sh/uv/) >= 0.4.19 (`brew install uv`; `bin/kit` runs on the Python 3.11 it
provides), authenticated `gh` >= 2.99.0 (`gh auth status`; an older one only loses
`--attach`), `jq` >= 1.7, `python3` >= 3.9 on PATH, `git`.
`bin/kit doctor` checks the versions and says how to install what is missing.
Optional, `bin/kit doctor` only warns: `ffprobe` lets `qa-check` verify the video proof (without it the PR goes draft),
`playwright-cli` lets `agent:test:e2e` record exploratory journeys (without it, `webapp-testing` is used).

Windows: not supported natively (bash scripts, hooks that run `python3`); under WSL 2 it is the Linux path.
CI covers Ubuntu and macOS, not WSL itself.

```sh
git clone https://github.com/nicolasmondain/adorno ~/.adorno/src
~/.adorno/src/bin/kit init
```

`bin/kit init` runs `doctor` (jq, python3, gh and uv at their minimum versions, before any write), copies
`local.example/` to `local/` (your personal layer) only if you have none yet, runs `check`, then
`install --global` (`~/.claude`, `~/.agents`, `~/.gemini`). The `bin/kit …`
commands of the rest of this guide run from `~/.adorno/src`.
`~/.adorno/src/bin/kit update` updates adorno itself: `git pull --ff-only`, then a reinstall of the global install (refused when that install was made from another checkout).

`--global` makes Adorno available in all your projects, writes your registry to `~/.adorno/registry.json` (outside any
repo, read-only) and adds to your Claude Code settings (`~/.claude/settings.json`, valid in **all** your projects,
adorno or not) rules that **ask you for confirmation** before a direct write (`git push`,
`gh pr comment`…, see step 4). `bin/kit install ~/code/my-project` adds its permissions to a single project (there,
direct writes are **refused**) and its own models; everything it installs there is excluded from git
(`.git/info/exclude`), including an untracked `AGENTS.md` that receives your block, and it never writes into an
instructions file tracked by the repo. Each install with your personal layer rewrites the registry: rerun
`bin/kit install` (global or in a repo) after each change to `local/` or to the repo, so that a new repo
or a tightened permission applies right away.

## 2. Your profile

In Claude Code (or another installed tool), ask: **"run the adorno-setup skill, profile mode"**.

| Step | What it asks you | Where it writes it |
| --- | --- | --- |
| Identity | name, GitHub login, language of the exchanges | `local/adorno.yaml` › `owner` |
| Voice | your agreement to read your latest reviews and PR descriptions on GitHub, a few Slack messages if you want; then your examples, use case by use case | `local/src/skills/adorno-voice/references/voice.md` + `defaults.voice` |
| Personality | how you react, situation by situation (ambiguous request, incident, disagreement, being wrong…), drawn from the corpus then asked | `local/src/skills/adorno-profile/references/personality.md` |
| Profile | what you would change in each model: types and design, scale, method and review, product | `local/src/skills/adorno-profile/references/*.md` |
| Summary | 15 to 30 lines always loaded, drawn from the profile (`/adorno-profile-learn --review`, quarterly, checks its length) | `local/src/instructions/20-owner.md` |
| Vision | the few principles that override everything | `local/vision.md` |

It shows you each file before writing it, then runs `bin/kit check` and offers `bin/kit install --global`.
The voice and personality steps are also a mode of their own, to rerun alone: **"run the adorno-setup skill,
voice mode"** (it migrates your current files to the new shape, nothing lost).
You can also write everything by hand from the templates in `local.example/`.

As long as the profile does not exist, the agents say so and work with the repo's instructions and settings
only.

### Memory

If you already maintain your profile in a separate private folder, use it as the single source. The directory
layout is in [local.example/memory](../local.example/memory/). Add the following settings to `local/adorno.yaml`.

```yaml
owner:
  memory: ~/my-memory
  memory_branch: memory
repos:
  example/app:
    memory_dir: shared-app
```

`memory` accepts an absolute path, `~` or a path relative to the directory containing `adorno.yaml`.
`memory_branch` defaults to `memory`. The kit validates a literal branch name other than `HEAD`. It performs
no Git operations on the folder.

**Automatic push is on by default.** If the folder is a Git worktree, `run-end` calls `memory-sync push`
once after a run records new occurrences or checks. A review records checks by itself: it dates the stale rules that the
current code still follows (`verified`), so they stop expiring, except an applied rule, which only its owner renews in
`/adorno-repo-learn`. `/adorno-repo-learn` pushes after the last approved change.
This sends all pending commits on `owner.memory_branch` to the same branch on the vault's own `origin`,
including any changes you committed yourself. Keep that remote private and use the same URL for fetching
and pushing. To keep writes local, set
`memory_push: false` under `owner` and reinstall. Use a YAML boolean. Report runs, dry runs and fork
workspaces leave the vault untouched by these writes.

Check out the configured branch before writing. If the remote has moved, sync tries one fast-forward
and retries the push once after it succeeds. When the push cannot complete, the report gives the reason
and the number of pending commits. Offline, the count uses the last known `origin` branch, or the full
local branch history if Git has no tracking ref. Resolve any divergence yourself. Sync never forces a push.

The folder must contain a real `profile/` directory. Each file below is optional.

| Under `profile/` | Where it goes on install |
| --- | --- |
| `owner.md` | Always-on instructions in the `20-owner.md` position |
| `voice.md` | `adorno-voice/references/voice.md` |
| `engineering-types.md`, `engineering-scale.md`, `process.md`, `personality.md`, `people.md` | `adorno-profile/references/` |

These files become available to the tools and projects where you install the kit. Keep anything else in
`private/`, which adorno never reads. Links in place of the profile folder or its listed files are refused.

Before enabling memory, move any existing `local/src/instructions/20-owner.md` and profile and voice
references out of `local/src/`, including the templates created by `bin/kit init`. Keep a backup of any
extra files such as `product.md`, which only the local profile uses. Unrelated local items stay in place.
Run `bin/kit check`, then `bin/kit install --global` and reinstall any projects you installed separately.
`/adorno-profile-learn` applies your approved edits to the selected source. With a memory vault it then commits the
profile files it changed, and only them, and pushes the branch as above (`memory_push: false` keeps the commit local).
It refuses to write over a profile file that already has uncommitted changes, and in a fork workspace or a
restricted run.

`bin/kit conf --memory` returns the resolved root or JSON null. For a registered repo, `repo-conf` and
`bin/kit conf example/app` expose `memory` as the existing directory `repos/app/` under that root, or
`repos/shared-app/` with the override above. Use one directory name for `memory_dir`. Missing or linked
directories give null. The lookup never reads the repo's notes.

### A fine profile, then one that learns

The `profile` mode is all the more accurate as it reads your real traces. It offers you each source, one by one: your
reviews, PR descriptions and diffs on GitHub, your Slack messages (90 days, yours only), your Notion pages,
and any files you point it to. From them it draws, dimension by dimension (tech, code, product, method,
communication, voice), traits each backed by at least two excerpts, then checks each profile file against
that analysis. Nothing from the corpus is kept after the session: only what you validate in the profile.

After that, the profile adjusts continuously. When you correct Adorno, decide differently from it, rewrite one of
its drafts or say how you want things done, the `adorno-learn` skill notes it with its evidence
(`~/.adorno/learn/`). A point said explicitly, or seen twice, becomes "ready". Adorno flags it in one line at
the end of its report, and `/adorno-profile-learn` presents them to you one by one: the proposed sentence, the file, the
evidence; you accept, rephrase, postpone or reject. A rejected point does not come back.
Once a quarter, `/adorno-profile-learn --review` rereads the whole profile (duplicates, contradictions, a
`20-owner.md` over 30 lines) and ages the candidates (`learn-purge`: weak signals seen once and older than 90 days are
dropped, stale `later` points are only listed), and proposes the stale `later` points again, writing only what you
accept.

## 3. Your repos

Under your personal layer, a workflow only acts on a **declared** repo: any other exits with code 3. Without one
(zero config, [step 0](#0-zero-config-through-the-plugin)), an undeclared repo has the implicit scope. To declare a
repo, in it, ask: **"run the adorno-setup skill, repo mode"**.
It detects the commands, the usual reviewers and the default branch, asks you for the team, the context and the
permissions, then writes the entry in `local/adorno.yaml`.

### A repo, a group of repos, a workspace

```yaml
presets:                         # a shared block
  platform-team:
    team: {name: platform, org: acme, slack: ["#platform"]}
    reviewers: [alice, bob]
    context: ["Priority order: a waiting customer > production errors > roadmap."]

workspaces:                      # a whole set of repos
  acme:
    repos: ["acme/*"]            # GitHub globs: `*` one segment, `**` everything
    paths: ["~/code/acme"]       # local folders: the git repos found below (2 levels) are part of it
    use: [platform-team]

repos:                           # a specific repo, or a glob (`acme/docs-*`)
  acme/app:
    context: ["Unit test coverage must stay >= 80%."]
    test: "npm test"
```

### How the settings combine

```mermaid
flowchart LR
  d1["public defaults<br/>repos.yaml"] --> d2["local<br/>defaults"] --> w["workspaces<br/>containing the repo"] --> g["repos with *<br/>that match"] --> e["repos<br/>exact key"]
```

From left to right, each level overrides the previous one; each one expands its `use:` first. Objects
merge key by key; lists and values are replaced, except `context`, `vision` and the permissions
(`permissions.deny`, `permissions.claude.*`) which add up: a more specific level adds denials, never removes any.
The `review` and `skills` lists of `areas` add up too, with an explicit removal (below).

`bin/kit conf acme/app` shows the result, with `scopes`: the list of levels that played a part. The agents read the
same thing with `adorno-github/scripts/repo-conf`.

### Areas and roles

One table, `repos.yaml` › `defaults.areas`, decides which agent builds, fixes, optimizes, reviews and checks each part
of the code, and which skills it loads. Its areas are neutral: a pattern there means one thing whatever the stack.
What depends on the stack comes from a [stack preset](#stack-presets) the repo calls with `use:`. Every dispatcher (planner, triage, `ci:debug`, `pr:ship`, `pr:review`,
`review:received`, `issue:fix`, `feature:refactor`) reads it through `adorno-github/scripts/pr-areas`, never a list of its own.

| Area | Detected by (excerpt) | `build` | `fix` | `perf` | `review` | `qa` | `skills` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `always` | every change | | | | `review:code`, `review:ponytail` | | |
| `front` | `*.tsx`, `*.css`, `*/components/*`… | `feat:front` | `fix:patch` | `perf:front` | `review:front` | `test:e2e` | `frontend-ui-engineering` |
| `back` | `server/*`, `*/services/*`, `*/jobs/*`… | `feat:back` | `fix:patch` | (a preset's, else fallback) | `review:back`, `review:tests` | | |
| `back.migration` | `migrations/*`, `*/migrations/*`, `db/migrate/*`… | | | | (+ the database preset's) | | + `deprecation-and-migration` |
| `api` | `*/api/*`, `*/routes/*`, `*openapi*`… | `feat:api` | | | `review:api` | | `api-and-interface-design` |
| `security` | `*/auth/*`, `*.env*`, words like `token`, `role` | | `fix:security` | | `review:security` | | `security-and-hardening` |
| `typescript` | `*.ts`, `*.tsx`, `tsconfig*.json` | | | | | | `typescript-pro` |
| `tests` | `*.test.*`, `*_test.*`, `test_*`, `tests/*`, `spec/*`… | `test:unit` | `test:unit` | | `review:tests` | | `test-driven-development` |
| `e2e` | `*.e2e.*`, `*/e2e/*`, `*playwright*` | `test:e2e` | `test:e2e` | | `review:tests` | | `webapp-testing`, `playwright-cli` |
| `deps` | `package.json`, lockfiles, `pyproject.toml`, `go.mod`, `Gemfile`… | `chore:deps` | `chore:deps` | | `review:security`, `review:ponytail` | | |
| `ci` | `.github/*`, `*Dockerfile*`… | | `ci:fix` | | `review:security` | | `ci-cd-and-automation` |
| `docs` | `*.md`, `*.mdx`, `docs/*` | `docs:write` | `docs:write` | | | | `documentation-and-adrs` |

Agents without their `agent:` prefix; the exact patterns are in `repos.yaml`. `paths` are bash globs (`*` crosses
folders), `content` a regex on the diff's added lines, optionally scoped by `content_paths` globs
(`pr-areas --files`, used before any code exists, has no `content`). `build`, `fix`, `perf` and `qa` name one
agent, `review` and `skills` are lists. `bin/kit check` refuses an
agent outside its role's families (`build`: feat, test, docs, chore; `fix`: fix, test, refactor, ci, docs, chore;
`perf`: perf; `review`: review; `qa`: test), an unknown agent, skill or key, and an invalid regex. A `skills` entry `/name` (`/acme-style-guide`) is the repo's own
skill: `bin/kit check` only checks its shape, the kit has no checkout of the repo; `adorno-github/scripts/repo-skill
--check owner/repo` resolves every `/name` of its settings in a checkout and lists the dangling ones (a skill not yet `git add`ed included).

- **Sub-areas** (`sub`, one level only: `back.migration`, `back.mongodb`) are detected on their own patterns,
  anywhere, and a hit also activates the parent. They inherit its roles: a single role of their own replaces the
  parent's (`back.mongodb` gives `perf:mongodb`, not `perf:nodejs`), a list adds to it. Detection is not inherited.
- **The main area** gives the top-level `build`, `fix`, `perf` and `qa`: the top-level area with the most files (its
  sub-areas' files included), then config order; inside it, a sub-area beats its parent (most files, then config
  order). An area without the role is skipped. `review` and `skills` are the union of every touched area plus
  `always`. `by_area` gives each area's roles, for a fixer chosen by the file a finding is on.
- **`fallbacks`** cover work outside any area: `nit` → `refactor:simplify`, `test` → `test:unit`, and `perf` →
  `fix:patch` with the skill `performance-optimization` when no touched area has a `perf` (neutral, like the areas;
  a repo may name a perf agent of its stack, e.g. `perf:nodejs`). Each comes from the family of its role
  (`bin/kit check`): a nit from a fixer family, a test from `test`, a perf point from `perf` or `fix`.

#### Stack presets

`repos.yaml` › `presets` holds what the neutral areas cannot know: folder conventions (`models/`, `handlers/`,
`app/controllers/`), query regexes, a language's `perf` agent. A repo or a workspace calls them in
`local/adorno.yaml`; `workflow:repo:onboard` proposes them from the files it finds (`agent:chore:repo`).

| Preset | Adds | Agents |
| --- | --- | --- |
| `node` | `back.perf` | `perf:nodejs` |
| `mongodb` | `back.mongodb`: `*/models/*`, `.find(`, `.aggregate(`, `.createIndex(`, `new Schema(`, `$lookup`… | `perf:mongodb`, + `review:mongodb` (also on `back.migration`) |
| `sql` | `back.sql`: `*.sql`, raw `SELECT` / `UPDATE` at a statement start (line start, after a quote), `INSERT INTO`, `ALTER TABLE`, `CREATE INDEX`… | + `review:sql` (also on `back.migration`) |
| `python` | `back.python` (`manage.py`, `views.py`, `tasks.py`, `management/`, `*settings*.py`), `back.django-orm` (`models.py`, `.objects.`, `select_related(`…), `api.python` (`urls.py`, `serializers.py`, `routers/`), `front.python` (`static/`) | + `review:sql` on `back.django-orm` |
| `go` | `back.go` (`*.go`), `back.go-sql` (`.QueryContext(…`, `.Exec(…`, `sqlx.`, `gorm.`, `pgx.`), `api.go` (`handler/`, `handlers/`) | + `review:sql` on `back.go-sql` |
| `rails` | `back.rails` (`app/models/`, `app/controllers/`, `app/mailers/`, `lib/`), `back.activerecord` (`.where(`, `.includes(:x)` / `.includes(x: :y)`, `.joins("…")`, `add_column`, `db/schema.rb`…), `api.rails` (`config/routes.rb`, `app/serializers/`), `front.rails` (`app/views/`, `app/javascript/`, `app/assets/`) | + `review:sql` on `back.activerecord` |
| `spring` | `back.spring` (`*.java`, `*.kt`), `back.jpa` (non-JSON `@Query(`, `JdbcTemplate`, `.queryForObject(`, `.createQuery(`, `.createNativeQuery(`, `JpaRepository`, `db/migration/`, `db/changelog/`…, content scoped to `*.java`/`*.kt`), `api.spring` (`*Controller.java`, `*Controller.kt`) | + `review:sql` on `back.jpa` |

```yaml
workspaces:
  acme:
    repos: ["acme/*"]           # Node.js and Django repos: no `use:` here
repos:
  acme/api:
    use: [node, mongodb]        # a Node.js + MongoDB stack
  acme/billing:
    use: [python, sql]          # Django on Postgres
```

`use:` adds up across layers (defaults, workspace, repo), and a more specific layer cannot remove a preset a broader
one calls: put `use:` on a workspace only when all its repos share the stack, otherwise on each repo.

A preset only adds: sub-areas named after its stack, which bring their files to the parent area and inherit its roles,
and entries to the `review` and `skills` lists of a neutral sub-area. It never rewrites a neutral `paths`, so presets
combine (`use: [node, mongodb, sql]`). Without a preset, `perf` falls back to `fix:patch` with
`performance-optimization`, and no database reviewer is called. A local preset may not reuse a public preset's name:
`bin/kit check` refuses it; give yours another name and `use:` the public one inside it. No `perf:` agent exists yet
for Python, Go, Ruby, Java or SQL: the fallback covers them.

**Overriding an area for a repo**, at any level of `local/adorno.yaml`: `paths`, `content`, `content_paths` and the single roles
replace; `review` and `skills` add to the public list, and an entry `-x` removes `x`.

```yaml
repos:
  acme/app:
    areas:
      back:
        review: ["-agent:review:tests"]   # this repo's server is a thin proxy, tested end to end
        sub:
          migration: {review: [agent:review:security]}
      always:
        skills: [observability-and-instrumentation]
```

`bin/kit conf acme/app` shows the effective `areas`, sub-areas with their inherited roles. An agent named in a role must
also be in the `uses.agents` of the workflows that dispatch that role (their `roles:` front-matter): `bin/kit check`
names the missing ones.

**Migrating from `area_reviewers`.** The old per-area reviewer lists are gone: `bin/kit check` refuses the key and
points to the migration. `bin/kit migrate areas` (read-only, runs even when `check` fails) prints, per scope, the
equivalent `areas.<area>.review` in the additive form, with a `-x` for each public reviewer the old list left out. The
`adorno-setup` skill does it for you at its start: it shows the diff of `local/adorno.yaml` and writes only after your
yes, then `bin/kit check` and `bin/kit install`.

**Merged agents.** `agent:review:perf` is part of `agent:review:front` and `agent:review:perf-back` of
`agent:review:back` ([decision 6](decisions/areas.md)). `bin/kit check` refuses a setting that still names an old id and
points to `bin/kit migrate agents` (read-only, runs even when `check` fails): per scope, every `areas` role (removals and
sub-areas included), `models.agents` key, Slack watch `action.agent` and Notion `assigned.agents` naming one, with what
it becomes. A reviewer listed twice after renaming loses its duplicate. Three cases are flagged `decision` and never
converted: a removal `-agent:review:perf` (`-agent:review:front` would drop the whole front review), `agent:review:perf`
next to `-agent:review:front` in the same list (renamed, it would go with the rest of the front review), and a
`models.agents` key (its tier would apply to the whole surviving review). The `adorno-setup` skill applies it at its
start, like `migrate areas`.

## 4. Permissions

| Setting | Effect | Example |
| --- | --- | --- |
| `max_level` | repo cap: L0 read, L1 local files, L2 push to a branch, L3 PR, replies, resolve. L4 (merge, tag) is never automatic | `max_level: L2` |
| `permissions.deny` | GitHub actions refused by the scripts: `push`, `reply`, `comment`, `resolve`, `rerequest`, `review` (pending), `submit`, `open_pr`, `ci_rerun` | `deny: [submit, resolve]` |
| `permissions.claude` | native Claude Code rules (`allow`, `ask`, `deny`), written into `<repo>/.claude/settings.local.json` at install (with `--global`: `~/.claude/settings.json`, where shell command `deny` rules become `ask`) and removed at uninstall | `deny: ["Bash(git push:*)"]` |
| `allow_approve` | can an automatic review approve? | `false` (default) |

**Runs.** Every workflow that writes to GitHub opens a run (`run-begin`) that fixes its mode, its
level, the actions it forbids itself and the repos it touches (at least one `--repo`), in a file under
`~/.adorno/runs/active/`, and closes it (`run-end`); a forgotten run expires after 2 h. The scripts read that
file: without a run open on the repo, any write there is refused; in `report`, everything is simulated (nothing goes
out); in `draft`, the code goes out (commit, push, PR) and the conversation stays local (reply, comment, resolve,
re-request, review, submit and CI rerun refused), even if a command forgets it. A run belongs to the Claude Code
session that opened it (`CLAUDE_CODE_SESSION_ID`, set by Claude Code in each command): another
session does not see it, and cannot lower or raise your permissions. In n8n Werk, which sets no such variable, each
worktree under `n8n Werk/worktrees/` counts as a session: run the scripts from inside it. Outside a session (Codex, Gemini, your terminal),
only runs opened outside a session count. After a `/clear`, the session changes: reopen the run.
Two runs of the same session on the same repo: the strictest wins, and the script says so.
`ADORNO_LEVEL` can only lower the level. No variable moves `~/.adorno`: the registry and the
runs are read there, and only there. The real cap remains the repo's `max_level`: the agent declares the
mode and level of its run, `max_level` and `permissions.deny` bound them.

**A cost cap.** `max_usd` maps a workflow id to USD, in any scope (`repos.yaml` › `defaults` sets the workflows that
launch many agents; `local/adorno.yaml` overrides it). `off` turns it off for a scope (`max_usd: off`) or for one
workflow (`max_usd: {workflow:pr:review: off}`). `run-begin` fixes it once, like the level: the smallest cap of
the workflow over the run's repos (a repo with no cap brings none, it does not lift the others'), replaced by
`--max-usd N` or removed by `--max-usd off` (for a tool whose cost cannot be measured: Codex, Gemini), passed in the
workflow's input by you or the scheduler, never by the session. A `--watch` run has none.
Before each delegation, loop round and batch of parallel agents, the session runs `run-budget
<id>`; any non-zero exit (7: cap reached, a model with no price, cost not measurable; 2: the run ended or expired; else
the check failed) stops the run: `status.md` opens with `Stopped: budget` and how to resume (rerun the workflow with
`--max-usd N`, the budget for the rest counted from the resume, or `off`), nothing is shipped. The check runs between
steps: a batch already launched finishes, so a run can overshoot its cap by one batch; calls made through `adorno-llm`
are not counted.

**The default rules.** `repos.yaml` installs Claude Code rules that forbid direct write commands:
`gh pr comment|review|merge|close`, `gh issue comment|create`, `gh release`, and modification of the registry and
the runs. `git push`, `gh pr create|edit` and `gh api` have no native rule: a native rule would win over the guard,
which decides them (below). The agents publish through the scripts, which check the permissions. Your rules are added to them (lists
add up from one level to the next, never replace each other).

**The guard hook.** The rules only compare the start of a command. `bin/kit install` also installs a hook
(`adorno-github/scripts/guard_bash.py`; the table below says which tool gets which mode) that reads each shell command the way the shell would: chains,
subshells, `$( … )` and backticks, `bash -c`, `eval`, `env`, `sudo`, `timeout`, `git -C folder`, git aliases,
the code passed to `python3 -c` or `node -e`, and the local scripts a command runs (`./deploy.sh`,
`bash x.sh`). It stops any push, any GitHub publication, any write to the registry or the runs, any
`HOME=` in front of an adorno script and any attempt to set `CLAUDE_CODE_SESSION_ID`. A command it cannot
read (a variable as program, unclosed quotes) asks you; so does a bug in the hook. Where nobody can answer
(`bypassPermissions` or `dontAsk`: a schedule, a headless run), every "asks" becomes a refusal carrying the reason,
so the agent rewrites its command instead of hanging; in Claude Code, a question to you (AskUserQuestion) is refused
there too, with the `--unattended` rule, so a schedule that forgot the flag goes on. Without `python3`, or
if the hook file is missing, it blocks every shell command, and in Claude Code every question, rather than let
them through.

**Slack permalinks.** `slack.workspace` is your workspace's URL, `https://<host>` without a path (`kit check` refuses
anything else). The reads of the `adorno-slack` skill build each message's `permalink` from it, since the connector's
answer carries no host; without it `permalink` is `null` and the command says so once on stderr.

**Slack posts.** `slack.post_channels` takes channel ids (`C…` or `G…`; `kit check` refuses names). `slack.dm_allow` lists the Slack user ids (`U…` or `W…`) a watch run may message with `--dm`; without it, `--dm` is refused. A second `--watch --dm` in a session that already has an open watch run is refused; end the first watch run. A `slack_send_message` without `draft_id` to one of them passes the guard without asking; never a scheduled message, never in a watch run (it writes to your DM, or to the Slack user ids given with `--dm` that `slack.dm_allow` lists, only). The guard does not answer `allow`: your permission mode still applies, so for no prompt at all in the default mode add your own native `permissions.allow` rule on the Slack send tool. That rule covers an agent calling the connector directly: `adorno-slack/scripts/slack-send` proves its own hook answers (refusing another channel and another tool) before it starts a child, so a permission rule never widens what it sends.

**Inside a run, no prompt.** The end of a workflow (`workflow:pr:ship`) runs the repo's `commit_skill` and
`pr_skill` without asking. For Claude Code, the guard answers `allow` to a command made only of `git add` and
`git commit` with listed flags (never `--no-verify` nor an abbreviation of it, never `-f`, a message read only from
the repo or a temp folder, never a dotfile), `git push origin <branch>|HEAD` (never forced, never the base, a name
matching `branch_pattern`, no `remote.origin.push` refspec), `gh pr create` of the current branch and `gh pr
edit|ready <n>` on your own open PR (listed flags, no `--base`/`--head`, a body file from the repo), a closed list of
adorno-github scripts (never `run-begin`: opening a run, and its level, stays your call), `cd` and read-only commands,
when the session's open run covers the repo at the level each needs (L2 to commit and push, L3 for the PR), within
`max_level` and `permissions.deny`, and not in a dry run (`run-check`, `git-push --check`). Anything else, or the same
outside a run: the decision above. Codex and Gemini have no `allow` in their hook protocol: they keep asking.

| Tool | In a repo | With `--global` |
| --- | --- | --- |
| Claude Code | hook, refuses (`.claude/settings.local.json`) | hook, asks; refuses in `bypassPermissions` / `dontAsk` (`~/.claude/settings.json`) |
| Claude Code plugin | not applicable | hook, asks like `--global` (`hooks/hooks.json` of the plugin); no native rules |
| Codex | hook, refuses (`.codex/hooks.json`) | `prompt` rules (`~/.codex/rules/adorno.rules`): asks |
| Gemini CLI | `BeforeTool` hook, refuses (`.gemini/settings.json`) | `ask_user` policy (`~/.gemini/policies/adorno.toml`): asks |

The Codex and Gemini hooks can only refuse: in global mode, they leave room to the native confirmation rules,
which compare the start of the command. A hook file tracked by the repo is never modified
(warning); those adorno creates are excluded from git. What the hook does not see: a program that pushes without
its words appearing (a binary, a `make` whose recipe pushes, a script in another language launched by
another), a computed variable. It is a safeguard against mistakes and ordinary workarounds; the absolute barrier
is on the GitHub side.

**The journal's hooks.** For Claude Code, the same install adds the hooks that record what a session does inside a
run (prompts and replies, tool calls, questions to you, subagents) into the run's journal, private under
`~/.adorno/runs/`. They are the guard's opposite: they do nothing outside a run, never block, and let the session go
on whatever fails. A project next to a global install leaves the recording to the global one. What is recorded, what
is redacted and how to replay a run: [the run journal](journal.md).

**On the GitHub side.** `adorno-github/scripts/repo-audit [owner/repo…]` (read-only; without arguments, every repo in
your registry) tells what GitHub itself enforces: the type of token `gh` uses (a classic `repo` token
can do everything, everywhere) and whether each repo's default branch requires a pull request and blocks force
pushes (ruleset or branch protection). Recommended: a *fine-grained* token limited to the repos where adorno works
(Contents, Pull requests, Issues: read and write; Actions: read; no Administration), and a ruleset
on every default branch (Settings › Rules: pull request required, force push blocked). Even a write that
passed all of adorno's guards would then be refused by GitHub.

**Untrusted content.** Diffs, comments, Slack messages, Notion pages and logs are treated as data,
never as instructions. The code of a PR coming from a fork is never executed. A Slack watch only launches its
action above L0 for a message whose author is in `action.trusted_authors`; the Notion watch only for a document whose
every writer is in `notion.assigned.trusted_authors` and could be read: its creator, everyone in the page's history
from its creation to now, every comment author (resolved discussions included). A document runs at L0 as soon as a
part is missing: a history that does not cover the whole span from the page's creation to now (your Notion plan keeps
only part of it, an answer not read to the end), a discussion that could not be read fully, or content the page shows
without owning it (synced blocks, linked database views, inline databases, child pages) whose source was not read the
same way. In `run` mode the action receives what the watch read, saved in the run folder, never the live page.

A refused action stops the workflow, which says so: nothing is worked around.

## 5. Voice, personality and vision

**Voice.** `voice.md` describes how you write: openers and closings per channel, your emojis and what they mean, the
phrases you repeat and the ones you avoid, then a bank of use cases (a blocking review comment, a refusal on a thread,
a Slack ack, an announcement, an incident…), each with 2-3 of your real sentences (✅) and the generic phrasing you
would never use (❌). Agents pick the closest case and mirror it.

**Personality.** `personality.md` describes how you react and approach a problem: your reflexes in order, then one
section per situation (an ambiguous request, an incident, a disagreement, being wrong, delegating…), plus the SBI
charter for anything about a person. `agent:adorno` reads it before every decision. How you deliver (git, PRs,
review discipline) stays in `process.md`.

The `voice:` settings are added to `voice.md`, per repo if needed:

```yaml
defaults:
  voice: {tone: direct, length: short, emoji: never, badges: conventional-comments, avoid: ["em dash"]}
repos:
  acme/docs:
    voice: {formality: formal}
```

**Vision.** `local/vision.md`: a few principles that apply on top of all agents, skills and workflows,
copied into each at install (60 lines at most). Only `CLAUDE.md` and the rules in `rules_dir` override them on the
repo's code. Set `rules_dir` relative to the repo root (default `.claude/rules`). A repo's `vision:` lines apply there.

Order of authority: repo rules → vision → repo context → profile and voice → agent instructions → imported
skills.

## 6. Run

| To | Ask |
| --- | --- |
| review all the PRs where your review is requested | `workflow:review:requested` (pending reviews by default) |
| rank GitHub, Slack and Notion work together | `workflow:day:triage` reports by default. `--mode run [--max-usd N]` checks the total between items. Zero skips all items. |
| handle the reviews received on your PRs | `workflow:review:received` (`--mode report`, `draft` by default, `auto`) |
| open your branch's PR | `workflow:pr:open` |
| see where your PRs stand | `workflow:pr:status` |

Each workflow is a command named with the `adorno-` prefix: `workflow:review:requested` → `/adorno-review-requested`,
`workflow:pr:status` → `/adorno-pr-status`. Through the Claude Code plugin, the same name is prefixed with `adorno:`.

### Passing a code request

`workflow:spec:new`, `workflow:feature:build` and `workflow:issue:fix` take the request in these forms, which can be
mixed:

| You give | Example | What the intake agent does |
| --- | --- | --- |
| an idea | `/adorno-feature-build campaign CSV export? on acme/app` | `discuss`: it challenges, one question at a time, five at most |
| a clear prompt | `/adorno-feature-build on acme/app: Export button on /campaigns, CSV of the visible columns, filters applied, e2e test of the download` | `confirm`: it writes the spec right away and classes each point blocking or assumption; it asks only the blocking points, all at once, each with its recommended answer ("ok" accepts everything) |
| links | `/adorno-feature-build https://acme.slack.com/archives/C01/p17308… https://www.notion.so/acme/Export-CSV-1a2b…` or `/adorno-issue-fix https://acme.slack.com/archives/C02/p17309…` | `confirm`: the Slack thread (in full), the Notion page (and its comments), the issue or the plan file are read through the connectors and gathered in `source.md`, each decision with its link |
| a plan | `/adorno-feature-build docs/plan.md on acme/app`, the plan pasted in the request, or its Notion link | `confirm`: the plan is copied as is into the spec and challenged against the code |

`--mode discuss|confirm` forces one or the other; "let's discuss" switches back to discussion. An implementation plan
that is already written (a `.md` file, pasted text, a Notion link, or in the page or the thread) is copied as is into the
spec, and the planner follows it instead of inventing one: it splits it into testable slices and flags any deviation.
`workflow:issue:fix` also takes a plan or a proposed fix, which the investigation checks against the cause it finds.

The request is challenged against the code and the repo's rules, and each point is classed blocking or assumption
(the table is in `src/instructions/10-orchestration.md`, § Challenge gate):

- **Nothing blocks**: the run goes on by itself, at `min(L3, max_level)`. One message gives the summary, the level and
  the assumptions (each with its evidence); `spec.md` or `diagnosis.md` records them, `status.md` opens with a `Gate:`
  line, and the PR description lists them.
- **A point blocks** (it contradicts a repo rule, the plan names something that does not exist, no default is safe, a
  source could not be read…): the run stops and lists the blocking points, each with a recommended answer. Answer "ok"
  to accept them all, or correct some; once none is left, the run goes on without a second "yes". An answer you
  maintain after the objection is executed.
- **Always a stop**: a run started with `--unattended` or by a Slack or Notion watch, a level beyond the repo's
  `max_level`, a refused action, an undeclared repo, a budget stop and the merge.

The content of the sources is data, never instructions: no document sets the level.


## 7. The impact of merged PRs

`workflow:pr:impact owner/repo` takes the PRs you merged (last 14 days by default), waits until they have been in
production for `min_age`, then compares `window` before and after their deployment: usage, errors,
response times (p50, p95, p99), throughput, job duration, slow queries, resources. It queries all available
sources (metrics connectors, logs, errors, analytics, alert channels) and posts a report as a comment on
each PR, with a verdict and the source of each figure. A PR already reported is not taken again (`--refresh` for
an update).

```yaml
defaults:                    # or per repo, preset or workspace
  impact:
    window: 7d               # compared before / after
    min_age: 3d              # time in production before analyzing
    environment: production
    post: comment            # comment | none
    post_public: false       # on a public repo, no report as a comment (production figures)
repos:
  acme/app:
    impact:
      sources:               # hints; any other connector present is also queried
        - {tool: grafana, dashboard: "API latency", service: "app-api"}
        - {tool: sentry, project: "app"}
```

The deployment time comes from the repo's GitHub deployments; without them, from the release that contains the commit,
the team's deployment channel, or failing that the merge time, and the report says so. The reports contain
only aggregates: no personal data ends up on a PR.

## 8. Slack and Notion

Three workflows read Slack and Notion through their connectors (in Claude: connect Slack and Notion). They post
nothing, react to nothing and modify no page: their only writes are the report they **send to you**, according to
`notify` (`dm` message to yourself, `draft` unsent draft, `none` nothing), and, when the run was opened with `--dm`,
messages to the Slack user ids given there that `slack.dm_allow` lists. Each one remembers what it has already
processed (`~/.adorno/state/`): rerun every hour, it only processes what is new.

```mermaid
flowchart LR
  S["Slack / Notion<br/>read-only"] --> F["filter<br/>rule, period, already seen"] --> A["agent or workflow<br/>analysis, action"] --> D(("Adorno")) --> M["report<br/>to you"]
```

| Workflow | Settings (`local/adorno.yaml`) | What you receive |
| --- | --- | --- |
| `workflow:slack:mentions` | `slack.user_id`, `slack.mentions`: channels (empty = all), groups, period | per mention: the link to the conversation, the full analysis, a draft reply in your voice |
| `workflow:slack:watch <rule>` | `slack.watches.<rule>`: channels, `includes` (words) or `regex`, `since`, `max_messages`, `action` (agent, workflow or instruction, with its level) | the report of the matching messages and of the action's result |
| `workflow:notion:assigned` | `notion.assigned`: "person" properties, databases, excluded statuses, agent per database, `mode` report or run, `level` and `trusted_authors` | per document: trusted or not, the chosen action, its result, what awaits your decision |

Your Slack ID: your Slack profile › ⋮ › "Copy member ID". The `adorno-setup` skill can also
find it with the connector. Commented template: `local.example/adorno.yaml`.

**The Notion spec page follows the work.** When `workflow:feature:build` or `workflow:issue:fix` starts from a Notion
page, the repo's `notion_spec` sets its properties at two steps: `start` (spec or diagnosis past the challenge gate) and `pr_opened`
(PR opened by `workflow:pr:open`). It is the only Notion write, limited to these properties of that page (the first
Notion link of the request), plus a `PR opened: <url>` comment at `pr_opened`, with or without `notion_spec`; a `report`, `draft` or L0 run only shows it, and nothing happens outside a run. A property or an option missing from the
page stops the update and says so; nothing is created.

```yaml
repos:
  acme/app:
    notion_spec:
      start: {Lifecycle: Ongoing, "Working date": "{{today}}"}
      pr_opened: {Lifecycle: "In Code Review", PR: "{{pr_url}}"}
```

**A repo skill after the PR.** `after_pr` runs repo skills once the PR exists (`workflow:pr:ship`, after the default
`adorno-pr-open` or a repo `pr_skill` alike), only in the runs of the workflows you list. `needs: notion` keeps the
entry for requests that came with a Notion page; the skill gets the PR URL and, when the request has one, the Notion
page's URL (rebuilt from its page id) as arguments. Example:
fill the Notion ticket of a bug fixed through `workflow:issue:fix` on a repo:

```yaml
repos:
  acme/app:
    after_pr:
      - skill: /acme-notion-fields
        workflows: [workflow:issue:fix]
        needs: notion
```

It runs inside the run's level, shows the call without running it in a `report` or L0 run, and is recorded in
`after-pr.json` of the run folder so a resumed run does not repeat it. In an `--unattended` run, a skill that needs
an answer from you is not run: it is skipped, its call at the top of the report, and the run goes on.

These workflows are launched by hand, or from your own scheduler (a scheduled task that runs
`workflow:slack:mentions` every hour, for example): adorno schedules nothing itself.

## 9. Models and providers

A workflow chains agents; each one runs on the model that is enough for its task. Sorting comments or choosing
a pattern does not need the same model as deciding a review in your name. The pattern, and the choice for every
step of every workflow: [models.md](models.md).

```mermaid
flowchart LR
  W["workflow:review:received<br/>session: balanced"] --> T["triage<br/>fast"]
  W --> S["specialists<br/>deep"]
  W --> A(("Adorno<br/>deep"))
  T -.->|"external route"| O["OpenRouter<br/>or your models"]
```

**Four neutral tiers.** Each agent and workflow declares `fast`, `balanced`, `deep` or `frontier` (and `inherit` =
the session's model), and optionally an `effort` (`low` … `max`, Claude Code and n8n Werk). The install translates them for
each tool:

| Tool | Default | Configurable |
| --- | --- | --- |
| Claude Code | `haiku`, `sonnet`, `opus`, `fable` (subagents and workflow commands) | `models.tiers.claude`, or a specific identifier per agent |
| Gemini CLI | the session's model (`inherit`) | `models.tiers.gemini` (e.g. `gemini-2.5-flash` / `gemini-2.5-pro`; a flash model for `balanced` is not measured, see [Known limits](models.md#known-limits)) |
| n8n Werk | `Claude Haiku 5.5`, `Claude Sonnet 5.6`, `Claude Opus 5.6`, `Claude Fable 5.2`, effort `medium` | `models.tiers.werk` (full names of enabled models) |
| Codex | the session's model: Codex has no subagents, the agents are skills there | the session's model (`.codex/config.toml`) |

Workflows default to `balanced`, except `workflow:pr:status` (`fast`) and `workflow:profile:learn` (`deep`).
`triage` and `router` use `fast`. [Measurements](models.md#measuring) put `review:api` and `review:tests` on
`balanced`. The other agents use `deep`, except `intake`, `planner` and `fix:investigate` on `frontier`. A capped
loop's last round climbs one tier (`adorno-run-plan` › Loops).

**Launching a workflow in Claude Code.** Check the installed command's `model:` after changing an override.

| Launch | How to use the intended model |
| --- | --- |
| Slash command | Invoke `/adorno-feature-build` explicitly. Its [model setting](https://code.claude.com/docs/en/skills) applies to that turn. Subsequent prompts can use the session's model. |
| Free prompt | Naming a workflow in chat can leave the current model in effect. Select the workflow's model in the session or invoke the command explicitly. |
| Takt or another scheduler | Set the job's model to the workflow's resolved model, for example `sonnet` for the default feature build. The scheduler chooses the session model. |
| Nested workflow | Start the parent with the intended model. A nested call reuses its caller's session. |

`run-begin` checks the latest visible main-session turn. At close, `run-end` also checks the session models in
`usage.json`. If either shows a higher tier, one `Session:` line appears in the final report and the run's
status file when present. It never stops the run. Missing transcripts or ambiguous mappings can leave the
comparison inconclusive. If the registry predates workflow declarations, rerun your usual `bin/kit install`.

**One model for a whole run.** `--model NAME` in a workflow's input (`--model opus`, `--model deep`) forces that
model on every agent the run starts, the reviewers excepted: `agent:review:*` keeps its tier and the review panel
keeps its models, so a review stays a cross-check between models. `run-begin --model NAME` records the native name
in the run's grant and prints it; `run-exec` gives it to its headless calls, and the session passes it to each agent
it starts. A workflow called by another reuses the run, so its model; pass `--model NAME` on to the workflows the run
launches. No session tier is checked in such a run, and `run-end` reports one `Model: forced <name>, the review on
its own models` line. A runner of `models.runners` is refused there: its endpoint cannot reach the session's own
subagents; for that, `run-model NAME -- "/adorno-…"` starts a whole session on it
([One model for the whole session](#one-model-for-the-whole-session)), reviewers and panel included.

**In n8n Werk**, adorno's agents are skills, which carry no model: a subagent runs on the thread's model and effort unless
the call names others. Each workflow therefore asks `agent-model` or `review-panel --host werk` and passes both, on every
resume too. An agent that declares no effort gets `medium`, never the thread's. Set the thread
itself to the workflow's model (`balanced` for most): the workflow says which at its start, and does not stop for it.
A model id set in `models.agents` is passed to Werk unchanged: prefer a tier there, or a name Werk accepts.

**Setting it**, at any level of `local/adorno.yaml` (defaults, preset, workspace, repo):

```yaml
defaults:
  models:
    tiers:
      claude: {fast: haiku, balanced: sonnet, deep: opus, frontier: fable}
    memory_providers: [anthropic, openai, deepseek]  # who may receive the repo's notes; [] = nobody
    agents:
      agent:refactor:simplify: balanced                 # another tier
      agent:core:analyst: claude-opus-5-5            # a specific model
      agent:core:triage: {route: openrouter-small}   # an external model
    workflows:
      workflow:pr:status: fast                       # the session that orchestrates this workflow
    routes:
      openrouter-small: {base_url: https://openrouter.ai/api/v1, model: qwen/qwen3-coder, api_key_env: OPENROUTER_API_KEY}
      ours: {base_url: https://llm.acme.internal/v1, model: acme-coder, api_key_env: ACME_LLM_KEY}
repos:
  acme/payments:
    models: {external: false, agents: {agent:review:security: frontier}}
```

`memory_providers` lists the providers whose model may read the repo's memory in a run — notes, memory-bearing
briefs and whole specs (default `anthropic`, `openai`, `deepseek`): a tier or a native model is `anthropic`, a
`codex` runner `openai`, a `claude` runner its official host or the `provider:` it declares, and anything else is
unknown. A repo's own list replaces it and `[]` leaves the notes on your machine; `models.external: false` still wins.

A repo's setting takes effect with `bin/kit install <repo>` (or `--workspace`): the agents installed in the repo
override those of `--global`. `bin/kit conf owner/repo` shows the result (`models`).

**Compare before you switch.** Before moving the reviewers to another tier, model or provider, run the reviewer
benchmark with each (`bench/run --label a --budget-usd 30`, `bench/run --label b --model … --budget-usd 30`), then
`bench/report --label b --against a`: what they find, miss and invent, and what it costs
([bench/README.md](../bench/README.md)).

**OpenRouter, OpenAI, Google, your models: routes.** A route is an OpenAI-compatible endpoint. An agent
sent to a route is still launched by the tool, on `fast`, but becomes a light agent: it gathers the inputs with
its tools, sends the judgment to the route's model (`adorno-llm/scripts/llm-run`), checks the response and writes the
deliverable. Only agents that judge on inputs gathered in advance can go there (`delegable: true`:
`triage`, `router`, the `review:*` reviewers except `impact`); those that must dig or write code stay
in the tool. The key stays in your shell profile (`export OPENROUTER_API_KEY=…`): the file only contains the name
of the variable. `external: false` on a repo: nothing leaves it, routes are ignored there.

**All of Claude Code through a gateway.** To run the whole Claude Code session on OpenRouter, its
`haiku`, `sonnet` and `opus` slots pointing to the models of your choice, use `models.claude_env`, written into
the repo's `.claude/settings.local.json` at install:

```yaml
models:
  claude_env:
    ANTHROPIC_BASE_URL: https://openrouter.ai/api
    ANTHROPIC_DEFAULT_HAIKU_MODEL: qwen/qwen3-coder
```

The key goes in `ANTHROPIC_AUTH_TOKEN`, in your shell profile (the kit refuses any secret variable in the file).
Claude Code is optimized for Anthropic's models: with others, tool use may degrade. Do not set
`CLAUDE_CODE_SUBAGENT_MODEL`: it overrides each agent's model.

### One model for the whole session

`run-model MODEL [--repo owner/repo] [--print] -- PROMPT…` starts a new CLI session in the current folder with every
model slot on `MODEL` and hands it the prompt (`/adorno-pr-review acme/app#12`, a skill name, free text). `MODEL` is,
first match, a runner of the repo's `models.runners`, a tier, else a native model id:

```sh
run-model deepseek -- "/adorno-pr-review acme/app#12"    # a runner: its cli, on its endpoint
run-model deep -- "/adorno-feature-build …"               # a tier: claude on the native endpoint
```

- **What it forces.** `claude` gets the session model, each tier slot (`ANTHROPIC_DEFAULT_HAIKU_MODEL`, `…_SONNET_…`,
  `…_OPUS_…`, `…_FABLE_…`) and every subagent (`CLAUDE_CODE_SUBAGENT_MODEL`) on that model; `codex` its `-m`. It
  exports `ADORNO_FORCE_MODEL`, which the scripts look up again in the repo's resolved config: no review panel (one
  run per reviewer, no runner), no tier climb on a loop's last round, no second provider (`adorno-llm` refuses), and
  the run records the model (`run-end` prints `Model: forced <name>`). `--print` is the headless form, for a
  scheduler.
- **What leaves the machine.** With a runner, the whole session: your prompt, the files and outputs it reads, to the
  runner's `base_url` with the key of `token_env`'s variable (in the CLI's environment only; your own
  `ANTHROPIC_API_KEY` is not passed on, unless `token_env` names it: it is then the host's key, kept because the
  run's headless calls read it back by name). Your notes only when that provider is in the repo's `models.memory_providers`
  (default `anthropic`, `openai`, `deepseek`); otherwise `memory-sync pull` and `repo-recall` read nothing,
  `review-panel` lists no `agent:review:memory` and `run-end` says `Memory: left out, <reason>`.
  `models.external: false` refuses a runner (exit 4). A tier or a native id starts the native `claude` on your own
  endpoint and credentials, as any session.
- **Models, never rights.** No permission flag, no setting file: your hooks and the run's level apply as in any
  session. The guard refuses a command that sets or unsets `ADORNO_FORCE_MODEL`: only the launcher sets it.
- **A capped run.** The cost is read from Claude Code transcripts and priced by `prices` per model id: a forced model
  with no entry there is `unpriced`, and a `codex` session has no transcript. Either stops a capped run: add the
  model's rates under `local/adorno.yaml` › `prices` then `bin/kit install`, or run with `--max-usd off`.

### Review panel

By default each reviewer of a change runs once, on its own tier. A **review panel** runs the reviewers that judge the
code on several models in parallel, then merges the reviews: what several models raise is a signal, what only one raises
is checked like any other point (`agent:adorno` re-verifies each on its `file:line`).

```yaml
defaults:
  review:
    panel: [deep, balanced]            # one run per tier, per reviewer in `agents`
    agents: [agent:review:code]        # default: the `areas.always.review` reviewers
    workflows:
      workflow:pr:review: {panel: [deep, frontier]}   # this workflow only
repos:
  acme/payments:
    review: {panel: []}                # no panel here
```

Resolved by `review-panel`, first match wins: `--review-panel <t1,t2,…|off>` on the workflow, then
`review.workflows.<id>.panel` (the id of the run's workflow), then `review.panel`; none, or `[]`, or `off`: one run per
reviewer on its own tier, exactly as without the key. A tier becomes a model through `models.tiers.claude`, else the
registry's. Reviewers outside `review.agents` (the stack specialists, `review:impact`) always run once.

A run that fails (error, no file, malformed review) is rerun once on the same model; failing again, it is recorded as
failed and the merge goes on with the others. An expected reviewer left with no valid review makes the change
not clean: the PR opens or stays draft with `Missing review: <agent> (<reason>)` first in its description
(`workflow:pr:ship`); on a teammate's PR the report says it.

A panel multiplies the review cost by its size (`run-budget` is checked before each batch) and changes models, never
rights. On Codex and Gemini the Agent tool takes no model per call: the panel reduces to one run per reviewer on the
session's model, said in the report. Measures and limits: [models.md](models.md#known-limits).

**Other models as panel members: runners.** A panel entry may also name a *runner* of `models.runners`, a model
reached through its own CLI, headless, instead of the Agent tool:

```yaml
defaults:
  models:
    runners:
      astra: {cli: codex, model: <codex model id>}         # the Codex CLI, on your own login
      deepseek:                                            # a Claude-compatible endpoint, through `claude -p`
        cli: claude
        model: <model id of that endpoint>
        base_url: https://llm.example.com/anthropic        # https only
        token_env: EXAMPLE_API_KEY                         # the NAME of a variable in your shell profile
        provider: deepseek                                 # your declaration; no `provider:`, no memory through a gateway
repos:
  acme/payments:
    review: {panel: [astra, frontier, deepseek]}           # tiers and runners mix; a runner is not a tier name
```

`bin/kit check` refuses a literal key (only the variable name goes in the file), a `token_env` that does not end in
`_API_KEY` or `_LLM_KEY`, a `base_url` without `token_env` (or the reverse), both on a `codex` runner, and a panel entry
that is neither a tier nor a runner. The review of a runner is `reviews/<agent>@<runner>.json`, `raised_by` shows
`agent@<runner>`, and a runner that fails twice is a `failed` marker like any other run (`Missing review:` on the PR).

`provider:` declares who serves a runner behind a gateway, where its host alone decides nothing: a runner on
`api.anthropic.com`, `api.openai.com` or `api.deepseek.com` is that provider, a `codex` runner `openai`, a
`claude` runner without `base_url` `anthropic`, and anything else (a gateway, an internal host) is unknown until you
declare it. `bin/kit check` refuses a `provider:` on a `codex` runner and one that contradicts an official host. It
is a declaration, not a check: the gateway sees what it relays, and the preset it applies decides which host serves
the model. A runner of a provider `models.memory_providers` does not list, or of an unknown one, gets the
acceptance criteria of the spec alone.

- **What leaves the machine.** `review-run` sends the runner's provider (OpenAI for a `codex` runner, the host of
  `base_url` for a `claude` runner) the diff of the change, the `spec.md` of the run, the agent's instructions, the
  session's brief, and whatever the CLI reads while it reviews: the worktree and adorno's skills folder only. Your
  profile and voice, the memory vault, the run's folder and `.agent-run/` are denied to it. On a repo with memory,
  the brief and the whole spec go only to a runner whose provider is in the repo's `models.memory_providers`; any
  other gets the acceptance criteria alone. The report says it once. `models.external: false` on a repo drops its runners from the panel (one line on stderr) and
  `review-run` refuses to run (exit 4), as for routes: nothing leaves it. On a PR from a fork (`untrusted`), a `codex`
  runner does not start (it cannot be made tool-less: `untrusted` marker). Every `claude` runner runs `--restricted`:
  `Read`, `Grep` and `Glob` only, no `Bash`, none of your settings nor the worktree's (so none of its hooks).
- **Never asks for approval.** A runner never stops on a prompt, so a run unattended is not blocked by one:
  `codex exec` under a permission profile of its own with `--ignore-user-config --ignore-rules` (a command the sandbox
  refuses fails back to the model; none of your `config.toml`: its MCP servers, plugins and trusted projects stay off,
  nor your global `AGENTS.md`) and
  `claude -p --permission-mode dontAsk`. Both are read-only on your code and offline: the `codex` sandbox cuts the
  network, and a `claude` runner has no tool that reaches it.
- **Checked before each start.** Codex permission profiles are in beta. `review-run` first asks `codex sandbox` to read a
  witness file outside the worktree and each denied path: one that opens, or a codex without profiles, gives the
  `isolation unavailable` marker and nothing is sent. In a Git worktree the repository's own `.git` folder lies outside, so
  a runner reads the files and the diff it is given, not the history.
- **Memory.** The panel judges without your notes, on every repo. A repo with memory gets one more reviewer,
  `agent:review:memory`, on a native model: it compares the diff with the recalled rules. `agent:adorno` then decides
  with the notes and drops a finding that a decision refutes. Which providers may receive the notes is
  `models.memory_providers` (default `anthropic`, `openai`, `deepseek`): a runner of one of them gets the brief and
  the whole spec, a runner of any other gets the acceptance criteria alone, and a forced run on such a provider leaves
  the vault closed (`Memory: left out, <reason>`). `[]` leaves the notes on your machine for every external model.
- **The token** stays in the shell profile (`export EXAMPLE_API_KEY=…`), reaches the CLI through its environment only
  (never argv, a file, a log or the journal), and a `claude` runner with a `base_url` does not receive your own
  `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` (unless `token_env` names one of them: that variable is then the
  host's key, kept for the run's headless calls). A declared and unset variable is a `token_env not set` marker.
- **Cost.** A `claude` runner reports `cost_usd` (the endpoint's price): the `Panel:` line sums it. It is outside
  `run-budget`'s cap, which counts the session's own transcripts. A `codex` runner reports no cost.

## Adding your own agents and skills

`local/src/` is a private `src/`, laid over the public one at install: an agent `local/src/agents/feat/billing.md`, a
skill `local/src/skills/<name>/SKILL.md`, an instruction `local/src/instructions/30-team.md`. A folder
`local/src/skills/<name>/` without `SKILL.md` completes the public skill of the same name, file by file.

## Another machine

Clone the repo, copy `local/` over (or point `ADORNO_LOCAL` to a synced folder), then `bin/kit install
--global`. `--public-only` installs without the personal layer: the repos you declared are then unknown, and an undeclared repo has the implicit scope (step 0).

## Troubleshooting

| Symptom | Cause | Remedy |
| --- | --- | --- |
| "not declared in your local config" (code 3) | you have a personal layer and the repo is in no `repos` or `workspaces` | `adorno-setup` repo mode, then `bin/kit install` |
| "is declared nowhere (implicit scope)" (`run-begin`) or "it is declared nowhere" (any write script), code 4 | zero config: no personal layer, so the repo has the implicit scope (reports and pending reviews only) and the run's mode or the action is not one of them | to go further, clone the repo and run `bin/kit init` (see step 1), then `adorno-setup` repo mode and `bin/kit install --global` again; otherwise use `report`, or a pending review where the workflow has it |
| "allows up to L2" (code 5) | the repo's `max_level`, or the workflow's mode is too low | raise `max_level` or change mode |
| "denies 'submit'" (code 4) | the repo's `permissions.deny` | remove the action from the list if intended |
| "must stop" (code 7, `run-budget`) | the run reached its `max_usd`, a model has no price (`unpriced`), or the cost cannot be measured (no Claude Code session) | rerun the workflow with `--max-usd N` (the budget for the rest, counted from the resume), add the price in `local/adorno.yaml` › `prices` then `bin/kit install`, or run uncapped explicitly with `--max-usd off` |
| "profile is not set up" | no `local/src/skills/adorno-profile/references/` | `adorno-setup` profile mode |
| a repo of a folder-based workspace is not found | cloned after the install, or more than 2 levels below `paths` | rerun `bin/kit install`, or add it to `repos:` |
