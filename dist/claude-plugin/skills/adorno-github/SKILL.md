---
name: adorno-github
description: Deterministic scripts for everything GitHub — list your PRs and the reviews expected from you, prepare a dedicated workspace per PR, classify a diff by code area, read and publish reviews, reply and resolve, re-request, follow CI, open a PR. Use whenever an agent or workflow must read or write on GitHub; never call `gh` by hand to write.
---

# adorno-github

All GitHub access goes through the scripts in `scripts/` (path relative to this file). They read the `repos.json`
registry (generated from the kit's `repos.yaml`), refuse an unregistered repo, enforce the permission levels and print
JSON on stdout; messages go to stderr. Prerequisites: authenticated `gh` and `jq`.

**Implicit scope (zero config).** Without a personal layer (no `local/` at `bin/kit install`), a repo declared nowhere
is not refused: it gets the registry's `implicit` block (`repo-conf` prints `implicit: true`): L3, every action denied
but a pending review (`permissions.deny`, exit 4 naming the `adorno-setup` skill). `run-begin` opens a run on it only
in `report` mode (any workflow) or in `pending` mode for the workflows of `implicit.pending`; any other run is refused
(exit 4) before it is recorded. The defaults' `max_usd` applies. With a personal layer, a repo declared nowhere is
unregistered (exit 3).

## Scripts

| Script | Does | Level |
| --- | --- | --- |
| `repo-conf owner/repo` | the repo's merged settings (base, commands, thread policy…) | L0 |
| `repo-skill NAME [--dir PATH]` | a repo's own skill (`/NAME` in the settings) in the checkout of PATH: `{skill, path, kind}`, first of `.claude/skills`, `.agents/skills`, `PLUGIN:SKILL` in `.agents/plugins`, `.claude/commands`; exit 1 unresolved or real path not a `.md` file git tracks in the checkout, 2 a name outside `[A-Za-z0-9_-]+` with at most one `:` | L0 |
| `repo-skill --check owner/repo [--dir PATH]` | every `/name` of the repo's settings (`commit_skill`, `pr_skill`, `setup_skill`, `after_pr`, `areas.*.skills`, `fallbacks.perf.skills`) resolved in that checkout: `checked` (each with its `from` and `path` or null) and `dangling`; exit 1 when one dangles | L0 |
| `pr-status [--ready] [owner/repo]` | all your open PRs: branch, review, CI, threads, `blocker`; `--ready`: without drafts, most recent first | L0 |
| `pr-review-requested [owner/repo]` | PRs where your review is requested (directly or via a team), `reviewedHead`, `analyzedHead` (already analyzed at its head by `workflow:pr:review`, by hand or through `workflow:review:requested`, `~/.adorno/state/review-analyzed.json`; exit 1 when that file does not parse) | L0 |
| `pr-feedback-fetch owner/repo#N` | threads, comments and review summaries to handle (`needsReply`, `bot`), CI; `pending`: their ids keyed by last activity, for `watch-seen` | L0 |
| `pr-workspace owner/repo#N` | your PR, run from your clone: its branch's worktree (created if missing); otherwise a dedicated workspace under `~/.adorno` (separate clone, detached at the head commit); a fork's carries an `adorno-untrusted` marker in its worktree's git dir, which `review-run` reads | L0 * |
| `pr-workspace --clean` | deletes the workspaces of closed PRs | L0 * |
| `pr-areas owner/repo DIFF_FILE` or `owner/repo --files PATH…` (`--files -`: paths on stdin) | code areas touched (front, back, back.migration…) and the agents to use: `build`, `fix`, `perf`, `qa`, `review`, `skills`, and `ponytail` (the repo's level) | L0 |
| `pr-diff owner/repo#N` | metadata + diff saved to a file | L0 |
| `review-panel owner/repo --workflow ID [--panel ENTRY,ENTRY…\|off] [--areas FILE]` | the review runs of a change (pr-areas' JSON from `--areas FILE`, else stdin; in a run, `--areas`: the guard never lets a `<` redirect through), `[{agent, model, runner?, file, skills, ponytail}]` in pr-areas' `review` order: one run per reviewer, and one per panel entry for the reviewers the panel multiplies (`review.agents`, else `areas.always.review`). Panel: `--panel`, else `review.workflows.<ID>.panel`, else `review.panel`; `off` or `[]` = none. An entry is a tier, which becomes the repo's `models.tiers.claude`, else the registry's `tiers.claude`; else a runner of the repo's `models.runners`: `model` is its name, `runner` its entry (`{cli, model, base_url?, token_env?}`); a tier run has no `runner`. `models.external: false`: the runner entries are dropped, one line on stderr naming them (all dropped: no panel). No panel: `model` null, `file` `reviews/<slug>.json` (`agent:review:code` → `review-code`); a panel: `reviews/<slug>@<model>.json`, then `-2`, `-3`… for a model named again. `skills` and `ponytail` copied from pr-areas. Exit 2 for an entry that is neither a tier nor a runner (`inherit` included), 1 for a panel on a registry without `tiers` (run `bin/kit install`) | L0 |
| `review-run RUNNER AGENT OUT_JSON BRIEF_FILE --repo owner/repo --dir WORKTREE --base REF [--spec FILE] [--untrusted] [--timeout SECONDS]` | one review run on a runner of the repo's `models.runners` (a `review-panel` run with `runner`), headless, read-only, never waiting on an approval; the runner is read from the resolved config, never from an argument. The prompt, on the CLI's stdin (never argv): the agent's rendered body, the brief, `--spec`, `git diff REF...HEAD` of the worktree, then `references/review-prompt.md` (the review format). `cli: codex`: `codex -a never exec -s read-only --ignore-user-config --ignore-rules --ephemeral -C WORKTREE -m MODEL -o LAST -` (none of the user's `config.toml`: MCP servers, plugins, trusted projects; no execpolicy rule). `cli: claude`: `claude -p --output-format json --restricted --add-dir SKILLS --permission-mode dontAsk --model MODEL` in WORKTREE, tools `Read`, `Grep`, `Glob` only (no `Bash`), no setting file of the user or the worktree (so none of its hooks), the file tools inside the worktree and adorno's skills folder; `base_url` → `ANTHROPIC_BASE_URL` and `$token_env` → `ANTHROPIC_AUTH_TOKEN` in the CLI's environment only (never argv, a log, the file or the journal; with `base_url`, the caller's own `ANTHROPIC_API_KEY` is not passed on). Writes `OUT_JSON`: the review `{agent, model: RUNNER, verdict, findings, usage?, cost_usd?}` (`agent` and `model` set by the script; `usage` and `cost_usd` when the CLI reports them), or the marker `{agent, model: RUNNER, failed: REASON}` (`rate limit`, `tokens`, `timeout`, `invalid json`, `missing cli`, `token_env not set`, `untrusted`, `error: <one line>`); a failed CLI run is retried once, `missing cli`, `token_env not set` and `untrusted` are not; `--untrusted` (or a `--dir` whose git dir holds `pr-workspace`'s `adorno-untrusted` marker) only matters for codex: a codex runner does not start; past `--timeout` (900 s) the CLI and its children are killed. Prints `{file, failed?}`. `ADORNO_DRY_RUN=1`: prints the command, starts and writes nothing. Exit 2 usage (unknown runner or agent, a missing file or option, a `--base` that is not a commit or git cannot diff), 3 undeclared repo, 4 `models.external: false` or a `token_env` that names no model key variable; nothing written on a non-zero exit. Sends the diff to the runner's provider; allowed by the guard: no destination argument, its file arguments (`OUT_JSON` included, even before it exists) in the run folder | L0 |
| `review-merge [--expect PANEL_JSON] REVIEWS_DIR` | merges the reviews of the folder (`{agent, verdict, findings}`, optional `model`): one finding per file, line and title, the highest severity kept, the agents that raised it (`agents`) and each with its model (`raised_by`: `agent@model`, the agent alone without a model, a panel's second run on the same model by its file tag: `agent@opus-2`), and `severities` (`{raiser: severity}`) only when two raisers with a model disagree; the verdict on the reviews received. A file `{agent, model, failed: REASON}` is a failed run, never `invalid`. `--expect`: `review-panel`'s output, matched by file name and agent; a review without `model` takes its run's. Prints `{verdict, counts, findings, agents, invalid, runs: {ok, failed, missing}, complete[, unknown_rules]}` (`invalid`: files that are neither, skipped; `runs.*[].file`: the name in the folder; `runs.ok[].cost_usd`: the review's, when it has one (a runner's); `missing`: expected files with neither a matching review nor a marker; an ok file `--expect` did not list, or lists for another agent, has `expected: false` and counts in the verdict, never for a run; `complete`: false as soon as an expected agent has no matching valid review, without `--expect` an agent of a file present with no valid review). A finding's optional `rules` (profile rule ids) become the sorted union of the ids `adorno-learn/scripts/learn-rules` lists, read only when a finding names some; any other entry (unknown id, not a string, no profile installed) is dropped and listed once in a top-level `unknown_rules`, the review still valid (both keys only when non-empty). The journal's verdict reads `fix (5 of 6 reviews, 1 failed): …` (expected runs only, `, 1 unexpected` appended when there are) with `--expect` or a failed run, `fix (3 reviews): …` otherwise. Exit 2 for an `--expect` that is not a list of `{agent, model, file}` | L0 |
| `review-analysis build owner/repo#N PR_DIR --workspace DIR [--producer TEXT] [--post blocking\|all]` | assembles `PR_DIR/analysis.json` (PR analysis v1, below) from `review.json`, `review-decisions.json`, `review-final.json` and `review-posted.json` (the output of `pr-review-submit`, when it ran: its `body` becomes `draftBody`); exit 1 naming the fault (a finding without a decision, a ref twice or unknown, a missing reason or summary, a missing file, not one `posted` decision per inline comment of `review-final.json`, a non-blocker `posted` under `--post blocking`): no `analysis.json`, the failed build counted at its head in `~/.adorno/state/review-analyzed.json` (`failed`), and the 3rd failure at the same head records it all the same (still exit 1, the stderr names the fault and `--include-reviewed`), so a fault that repeats is not analyzed again at every run; a head already recorded stays so. Then records the workspace's HEAD in `~/.adorno/state/review-analyzed.json` (`analyzedHead`), unless a review was to be posted (outside a dry run, a comment, or a body under `--post all`) and `review-posted.json` is missing or not its output: `recorded: false` with a `reason`, any record of that head removed, the failed post counted in the same map; the 3rd failure (build or post) at the same head records it, `recorded: true` with a `reason`, and a success or a new head clears the count. Exit 1 when that file is not `{"seen": {…}[, "failed": {…}]}`, left as is, nothing counted. Prints `{analysis, findings, blocking, review, key, recorded}`; no GitHub call, no run needed. Inside a run, each decision that is not `dropped` goes to the journal as a `finding` of stage `decided` (reviewer `agent:adorno`), with the ids `learn-rules` lists among the decision's optional `rules` array, else among its finding's; any other entry is said on stderr, never a fault, and `analysis.json` stays the same bytes | L0 * |
| `review-analysis models PR_DIR --usage FILE --journal FILE` | after `run-end`: sets `findings[].agents[].models` in `PR_DIR/analysis.json` from the run's `usage.json` and `events.jsonl`, nothing else. An agent belongs to the PR when one of its own tool calls names `PR_DIR/` or `/workspaces/<owner>__<name>/pr-<N>` (then `/`, a space, a quote or the end); a finding's agent gets the sorted models of the linked agents of its name. None linked, a file missing or unreadable: `["unknown"]`, said on stderr, exit 0. Prints `{analysis, resolved, unknown}` | L0 * |
| `pr-shortcuts DIFF_FILE` | the `shortcut:` (and older `ponytail:`) comments the diff adds, with `file` and `line`: the PR's shortcuts ledger | L0 |
| `refactor-gate owner/repo --base SHA --baseline REPORT --after REPORT [--dir PATH]` | whether a refactor kept the behavior, from the test reports at `--base` and at HEAD (JUnit XML, else one passing id per line) and the commits of `base..HEAD`: `ok`, `green` (null for a plain list), `tests` (passing ids before and after) and `violations` (`test-file-changed`, `refactor-touches-test`, `test-lost`, `test-failing`); test files are the paths of the areas built by `agent:test:*`; it proves committed rounds only: exit 1 when refused, 2 for a dirty tree (untracked files included), a `--base` that is not an ancestor of HEAD, or a repo without an area built by `agent:test:*` | L0 |
| `issue-fetch owner/repo#N` | issue + comments | L0 |
| `pr-merged owner/repo [--since 14d] [--author LOGIN] [--pr N]` | merged PRs (yours by default): merge commit, files, whether an impact report was already posted | L0 |
| `pr-deploys owner/repo#N` | when the merge reached each environment (GitHub deployments); `source: none` without deployments | L0 |
| `ci-wait owner/repo#N [seconds]` | waits for the checks to finish (required ones only, if configured) | L0 |
| `ci-failed owner/repo#N [lines]` | failed runs on the latest commit + log tails in files | L0 |
| `ci-rerun owner/repo RUN_ID` | re-runs the failed jobs, once per run | L2 |
| `notion-step plan STEP RUN_DIR [owner/repo] [--pr-url URL] [--force]` · `done STEP RUN_DIR` | the properties your repo config sets for a workflow step (`notion_spec`) on the run's Notion spec page, or why there is nothing to do; `done` records it (skill `adorno-notion-sync`) | — |
| `after-pr plan RUN_DIR [owner/repo] --pr-url URL --workflow ID [--force]` · `done SKILL RUN_DIR` | the repo skills your config says to run once the PR exists (`after_pr`), for `--workflow` (the workflow of an active run of this session on the repo, else exit 5), each with its `args` list, or why there is nothing to do; `done` records one (`workflow:pr:ship`) | — |
| `run-begin --workflow ID --mode report\|draft\|pending\|comment\|auto --level Lx --repo owner/repo… [--deny a,b] [--ttl 2h] [--max-usd N\|off]` | opens a run for the named repos: what it may write, its folder, its cost cap (`max_usd`: the smallest of the workflow's over the repos, unless `--max-usd` replaces or removes it); `report` forces a dry run, `draft` refuses the conversation (code still goes out); on a repo in the implicit scope, only `report`, or `pending` for a workflow of `implicit.pending` (else exit 4) | — |
| `run-begin --workflow ID --watch [--ttl 24h]` | opens a watch run (`workflow:slack:*`, `workflow:notion:assigned`): report, L0, no repo, no cost cap; while it is open, the guard lets Slack and Notion read only and send to your own DM only | — |
| `guard_bash.py deny\|ask [--format=claude\|codex\|gemini]` | hook (Claude Code, Codex, Gemini) installed by `bin/kit install`: refuses or asks to confirm a push, a GitHub publication, a write to the registry or to runs, whatever the shape of the command; blocks everything without `python3`. Inside a run (Claude Code): `allow` for `git add` / `git commit` with listed flags, `git push origin BRANCH\|HEAD`, `gh pr create` of the current branch and `gh pr edit\|ready N` on your own PR, and a closed list of scripts (never `run-begin`), at the run's level, so a repo's `commit_skill` / `pr_skill` run without a prompt. Slack and Notion connectors (Claude Code): in a watch run, reads only and a message or draft to `slack.user_id` only; outside one, a Slack message to someone else asks, except `slack_send_message` (no `draft_id`) to a channel of `slack.post_channels` | — |
| `repo-audit [owner/repo…]` | read-only: type and scope of the `gh` token, default branch protection (ruleset, branch protection), admin rights; advice | — |
| `run-end ID [OUTCOME] [--status FILE]` | closes the run (always do it, even after a failure); `OUTCOME` is how it ended, recorded in the journal: `done`, `draft`, `stopped`, `failed` or `ended` (the default); any other word is said on stderr and recorded as `ended`, the run closed all the same, then exit 2. After withdrawing its grant, writes what it consumed to `<dir>/usage.json`, a line to `~/.adorno/runs/usage.jsonl` and a `Cost:` line to the run's `status.md` (FILE, else `<dir>/status.md`); prints that line as `usage` | — |
| `run-usage collect --session ID --since ISO --until ISO` | read-only: duration, agents started, the real model and the tokens of each, and the cost (`prices` of the registry), from the Claude Code transcripts of the session; `source: unavailable` without a session (Codex, Gemini, a terminal). Called by `run-end`; usable on a past session | — |
| `run-budget ID` | read-only: is the run still under its cost cap (`max_usd` of `run-begin`)? Measures it like `run-end` (`run-usage` from its start to now), writes nothing; prints `{capped, id, workflow, max_usd, usd, remaining, unpriced, source, stop, reason}`. Exit 7 when the cap is reached, a model has no price (`unpriced`) or the cost cannot be measured (`source` unavailable or error); no cap: `capped: false`, exit 0. Called before each delegation, loop round and batch | L0 |
| `run-mark step-begin\|step-end INDEX NAME` · `round N CAP [REASON]` · `self-review AGENT N` | marks in the run's journal where a step of the run plan starts and ends, where a fix and review round starts, and the self-review an agent returned (`N`: the count of its `Fixed (N):`, 0 allowed) | — |
| `run-check owner/repo\|--dir PATH LEVEL [action] [--pr N]` | read-only: would that write be allowed now (same rules as the write scripts, a dry run allows nothing; `--pr`: N is your own open PR)? Used by the guard | L0 |
| `git-push owner/repo [BRANCH] [--dir PATH] [--check]` | pushes a branch without a PR: never forced, never the base, name matching `branch_pattern`; `--check`: the checks only | L2 |
| `pr-push owner/repo#N` | pushes the workspace's commits to your PR's branch, never forced | L2 |
| `pr-reply owner/repo#N THREAD_ID FILE` | replies in a thread (`-` = stdin) | L3 |
| `pr-resolve owner/repo#N THREAD_ID` | resolves a thread if `resolve_threads: author` and you are the author | L3 |
| `pr-comment owner/repo#N FILE [--attach F]…` | comment in the PR conversation (`-` = stdin), screenshots or videos attached | L3 |
| `pr-review-submit owner/repo#N JSON_FILE [--post blocking\|all]` | publishes a review with inline comments; `APPROVE` only if `allow_approve`; `--post blocking` refuses (exit 2, before any call) a file with no comment or a comment not starting with `issue (blocking):`; prints `{submitted, pending, inline, inBody, folded, url, state, body}`, `body` being the one GitHub received (footer, overflow, 422 fold) | L3 |
| `pr-rerequest owner/repo#N [login…]` | re-requests those whose latest decisive review requested changes, once a commit or a reply of yours followed their latest review and if not already requested (named: same rule) | L3 |
| `pr-open owner/repo BRANCH "type(scope): title" FILE [--draft] [--refs R [--withhold U]…] [--attach F]…` | opens the PR, requests the registry's reviewers; `--attach`: the proof (screenshots, videos); `--refs <run>/refs.json`: refuses (2) a body that misses a Notion, doc or Slack link of the request; `--withhold`: a doc link of R not to publish (never Notion or Slack), listed in `withheld` | L3 |
| `pr-edit owner/repo#N "type(scope): title" FILE [--refs R [--withhold U]…] [--attach F]…` | updates the title and description of your open PR, new proof attached; `--refs` and `--withhold` as for `pr-open` | L3 |
| `pr-ready owner/repo#N` | marks your draft PR ready for review (once nothing 🔴 or 🟠 is left open) | L3 |

\* Writes only under `~/.adorno` (no variable moves it), never in your working copies nor on GitHub; `review-analysis`
also writes `analysis.json` in the PR folder of the run it is given.

## PR analysis v1 (`analysis.json`)

What `review-analysis build` writes for a host app, its models set by `review-analysis models` after `run-end`. The
host takes it through a tool whose name ends with `store_pr_analysis` (Takt: `mcp__takt__store_pr_analysis`), input
`{"path": "<absolute path of analysis.json>"}`, which returns the stored key or a refusal naming the field; the
session looks for it in its tool list, then by that exact name among the tools it can load on demand; found in
neither, it skips the hand-off and reports the path. No other key:

- `version` (`1`), `repo` and `number` (as given), `headSha` (the workspace's HEAD), `analyzedAt` (UTC, the time of
  the record, the first one for that head), `producer` (`adorno <workflow id>`).
- `summary`: `{language, context, goal}`, from `review-decisions.json`, in the owner's language, local only.
- `review`: `{state: "none" | "pending" | "submitted", url}`, `url` only when posted.
- `draftBody` (optional): when a review was posted (`review.state` not `none`), the body GitHub holds, character for
  character (`review-posted.json` › `body`: the `reply_footer`, the comments beyond `max_inline` and a 422 fold
  included), so that submitting the pending review with it loses nothing; otherwise `review-final.json` › `body`, the
  same string. Absent when empty.
- `findings[]`: every finding of `review.json` in its order, then Adorno's own: `blocking` (`severity == "blocker"`),
  `severity` and `status` (`posted` | `kept` | `dropped`) as Adorno decided (`posted` becomes `kept` when `review.state`
  is `none`), `title`, `detail` (`""` when none), `agents: [{name, models}]` (`models`: `["unknown"]` until resolved, and when no agent of the run can be linked);
  optional: `reason` (required in the input when dropped or when the severity changed), `file`, `line`, `fix`.

## Rules

- **Rights**: every write script checks the repo's `max_level`, its `permissions.deny`, and the active run
  (`run-begin`: level, denied actions, covered repos). Without an active run: L0, every write is refused. A run is
  valid only for the repos it names; two runs on the same repo (two sessions): the strictest applies, and the script
  says so. `ADORNO_LEVEL` can only **lower** the level.
- **Dry run**: a run in `report` mode, or `ADORNO_DRY_RUN=1`, makes the write scripts print what they would
  publish, without publishing anything. A `draft` run pushes code and opens or updates the PR, and refuses the
  conversation: `reply`, `comment`, `resolve`, `rerequest`, `review`, `submit`, `ci_rerun` (exit 4).
- **Pushing**: `git-push owner/repo <branch>` (no PR) or `pr-push owner/repo#N`. A direct push only from a repo's
  own `commit_skill` / `pr_skill`, inside the run (`workflow:pr:ship`): the guard lets it through at the run's level.
- **Language**: texts published on GitHub (replies, PR descriptions) are in the repo's `reply_language` (`en` by
  default), whatever the language of the conversation.
- **Journal**: inside a run, every script (but `run-end`, which records `run.end`) records what it did in the run's journal (skill `adorno-journal`): its
  call and exit code, the level it asked for, each write that reached GitHub, each merged and each decided finding, each refusal of
  the guard. Private (`~/.adorno/runs/<slug>-<run id>/events.jsonl`, whatever `--dir` says), secrets redacted, and
  never a reason to fail: without `python3` or the skill, nothing is recorded and the script goes on.
- **Working files**: each script has its own temporary folder, readable only by you (`~/.adorno/tmp/<pid>`, purged
  after a day); deliverables go in the run folder that `run-begin` returns.
- **Workspaces**: your PR (not a fork), `pr-workspace` run from your clone of the repo → the worktree where its branch
  is checked out, created under `~/.adorno/worktrees/<owner>__<repo>/<branch>` if there is none, fast-forwarded to the
  branch on GitHub; `pr-push` pushes from it. Any other PR, or outside your clone → one per PR,
  `~/.adorno/workspaces/<owner>__<repo>/pr-<N>`, detached at the head commit. `worktree` (`branch` | `detached`) in the
  output says which. `.agent-run/` is excluded from git there. `pr-workspace` refuses a workspace that contains
  uncommitted changes or commits missing from GitHub.
- **Signature**: if `reply_footer` is set for the repo, it is appended to any published text.

## Exit codes

| Code | Meaning | What to do |
| --- | --- | --- |
| 0 | success | — |
| 1 | failure (or red CI for `ci-wait`) | read stderr |
| 2 | wrong usage | fix the arguments |
| 3 | repo declared nowhere (`local/adorno.yaml`: `repos`, `workspaces`), under a personal layer; without one, it has the implicit scope | stop and report it, never work around it |
| 4 | refused by the repo's policy (on a repo in the implicit scope: any write but a pending review, a `run-begin` mode other than `report` or `pending` of `implicit.pending`) | stop and report it; for the implicit scope, the way out is the `adorno-setup` skill (declare the repo) |
| 5 | insufficient permission level | stop and ask the user to widen it |
| 6 | timeout (`ci-wait`) | retry later or report |
| 7 | the run's cost cap is reached, or cannot be guaranteed (`run-budget`: a model with no price, cost not measurable) | launch nothing more (any non-zero exit of `run-budget`, orchestration › Runs), `status.md` starts with `Stopped: budget`, then `run-end ID stopped`; resume: rerun the workflow with `--max-usd N` (the budget for the rest, counted from the resume) or `off` |
