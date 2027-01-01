# The run journal and its viewer

A workflow run involves the main session, agents in parallel, scripts, the guard, GitHub and several models.
`status.md` says how a run ended; the journal says how it went: every exchange, in order, with who sent what to whom.
A local viewer replays it. Why it is built this way: [decisions](decisions/journal.md). The format and who writes
what: the [`adorno-journal` skill](../src/skills/adorno-journal/SKILL.md).

## Resuming a planned run

The session writes the human summary in `status.md`. Next to it, `run-mark` replaces `state.json` atomically at
each step and round. It records progress against the original `run-plan.yaml`, including the worktree commit at
step end and, with `--out PATH`, the deliverable relative to the run folder. In sequential plans without IDs,
each successful nonfinal mark includes `--next NAME` to keep the
next step pending. In graph plans each step has its own slot, so a sibling can finish first. The session sets
the review verdicts, blocker count and area names under `vars` with `run-mark set`. These stay in the checkpoint.
A loop's open points and rejected approaches go to `rounds.json` in the run folder, in a plan or not, and stay out
of the journal.
Keep the plan and worktree together. The journal stays private, even with `run-begin --dir` pointing at this folder.
Each attempt keeps its usage with its own journal when the plan folder is reused. Read `usage_file` from
`run-end` or the corresponding entry in `~/.adorno/runs/usage.jsonl` for that attempt's costs. A separate
worktree folder also holds the latest `usage.json`. A plan in the original journal keeps the first attempt's file.

From that worktree, `adorno-github/scripts/run-resume <run id or folder>` checks the plan and completed commits
without changing anything. An edited plan, a missing checkpoint or a checkout missing completed work stops
resumption. A closed run's ID works while its journal exists. The folder works independently.
For graphs, inspect interrupted steps before retrying and use `adorno-run-plan/scripts/plan-next <folder>`
for the full ready batch. A finished graph can include failed steps. Check their outcomes before reporting success.

Within an open run, `adorno-run-plan/scripts/run-exec <folder>` advances the read-only steps. On
`needs-session`, perform and mark the returned step in the owning session before calling the executor again.
Headless launches record their own start and return events. Their reported costs appear separately in
`status.md` because `run-budget` measures the parent transcript.

To continue, pass the folder to the original command, for example `/adorno-feature-build .agent-run/my-feature`,
`/adorno-feature-refactor .agent-run/my-refactor` or `/adorno-issue-fix .agent-run/my-fix`. The session checks
the gate and uses a current grant. It skips completed steps and checks the interrupted step before retrying it.
After a budget stop, include the new budget as described in `status.md`.

## Finding related runs

`run-end` indexes the closing attempt locally after recording its outcome and cost. The index lives at
`~/.adorno/runs/index.sqlite` (mode 0600) and never leaves the machine. It uses Python's SQLite with FTS5.
If the indexer is missing or fails, for example when SQLite lacks FTS5, closure still completes and reports
the indexing failure on stderr. Once available, backfill from the surviving journals. From the skills folder,
run

```sh
adorno-recall/scripts/run-index
adorno-recall/scripts/run-recall --repo acme/app --areas api,back --query "cursor pagination"
```

Indexing skips attempts already recorded. Each attempt keeps its own ID, outcome and cost when available.
The search covers journal excerpts, decided findings and local run documents, including blockers, assumptions
and deviations. The journal's redactor runs before storage. Its limits apply here too.

The read-only lookup returns up to three runs in that exact repository, prioritizing shared areas, text matches
and recent starts. Use `--workflow workflow:issue:fix` to narrow the results or `--limit N` to change the count.
A missing index returns `[]` without creating a database.

The [recall skill](../src/skills/adorno-recall/SKILL.md) passes private results to intake, planning and
diagnosis in `past-runs.json`, independently of the memory vault. The `untrusted` flag marks source material,
forks and uncertain origins. All results are data. Check them against current code before citing `run <id>`
locally. Keep the file and any derived briefs out of external reviews and public messages, except a model whose
provider the repo's `models.memory_providers` allows (default anthropic, openai, deepseek).

## What is recorded

A run opened by `run-begin` gets a journal, one event per line:

| Recorded | By |
| --- | --- |
| the run opening and closing, with how it ended (`done`, `draft`, `stopped`, `failed`, else `ended`) | `run-begin`, `run-end` |
| each adorno script: its name, arguments, exit code, the level and action it asked for, a dry run | the script itself, as it exits |
| each write that reached GitHub | the write scripts |
| each review finding, as produced then as merged (its reviewer is `agent@model` when the review names a model), with the ids of the profile rules it names when it names any, and the merged verdict (its text counts the reviews received and the failed runs of a panel) | `review-merge` |
| each review finding as `agent:adorno` decided it (the ones it did not drop), with the same rule ids | `review-analysis build` |
| each refusal or question of the guard | the guard hook |
| the steps of a run plan, the fix rounds, and each builder's self-review (its agent, how many points it fixed) | the session, with `run-mark` |
| your prompts and the session's replies, each tool call, each question asked to you, each subagent starting and returning | Claude Code hooks, installed by `bin/kit install` |
| each model response: model, tokens, thinking time; the texts the models wrote | a reading of Claude Code's transcripts, started by `run-end` |

Codex and Gemini sessions record what the scripts and the guard do; their turns and tool calls are not recorded.

The writer, `journal.py`, is called by adorno's scripts and hooks: it is not a command for agents, and the guard does
not let it through. An agent marks a run with `run-mark`.

A tool call of Claude Code's own tools is recorded by what it was about (a command, a path, a pattern), never by the
content it carried: an edit is its file, not its code; an MCP tool's call by its numbers, booleans and ids only
(below). A prompt, a result or a message is kept as its first 500 characters, the hash of the whole
and where the whole is (the transcript). The models' reasoning is **not** copied, unless you ask for it (below).

Recording never breaks nor blocks a run: without `python3`, without an open run, or when a journal cannot be written,
the script or the session goes on, and the reason is said on stderr (or in the journal's `enrich.log`).

## Where, and who can read it

`~/.adorno/runs/<workflow>-<run id>/`: `events.jsonl` (what scripts and hooks wrote, append-only), `enriched.jsonl`
(what the transcripts added, rewritten whole at each reading), `enrich.log`. Always there, even when the run's own
folder is a `.agent-run/` in a workspace: a journal is never written in a repo, never committed, never sent anywhere.
The files are readable by you only.

## What is redacted

Every string goes through the redaction before it is written, and before it is cut to its excerpt, so a secret
across the cut is recognised whole: GitHub and GitLab tokens, `sk-…` and `sk_live_…` keys, AWS and Slack keys, JWTs,
private key blocks, `Authorization` headers, `Bearer …`, credentials in a URL or after `-u` / `--user`, and any value
whose key, variable or flag is named like a secret (`key`, `token`, `secret`, `password`), a quoted value with its
spaces, up to the quote that opened it. Each becomes `[redacted:<kind>]`. For a tool the writer does not know (an MCP
tool), a call keeps only numbers, booleans and the ids its keys name as such (`id`, `…_id`, `…Id`, `…_ts`, `channel`,
`limit`, `page_size`, `…_count`); any other value, a `query` or a one-word `text` included, is written as `…`.

It is best effort: a secret that looks like none of these is written as it is. A journal also holds commands, paths,
excerpts of prompts and names. Treat it as private; it has no export.

## Settings

In your `local/adorno.yaml` (then `bin/kit install`):

```yaml
journal:
  reasoning: false      # true: also copy the models' reasoning, when the tool's transcripts hold it in clear
  retention_days: 30    # journals older than this are removed when a run opens…
  max_mb: 2048          # …then the oldest ones while all journals weigh more than this
```

Claude Code 2.1.319 and later no longer keep the reasoning's text in their transcripts (a signature only): with
`reasoning: true` you get it for the models that still expose it; thinking tokens and time are recorded either way.

## In the conversation

From any repo, ask for the flow of a run (skill `adorno-flow`): the agents and the tools each used, the round trips,
the steps and fix rounds, your prompts and answers, the permissions asked or refused, up to now or `--until 14:32`.
ASCII by default; `--format mermaid` gives the same diagram with no free text, to paste into Notion or GitHub
yourself. It writes no file.

## The profile rules a finding names

A reviewer, and `agent:adorno` when it decides, can name the profile rules a finding applies. A `finding` event then
carries `rules`, their ids (`<file stem>#<slug>`, e.g. `engineering-scale#tenant-key-first`), and `agent:adorno`'s
decisions are recorded as findings of stage `decided` next to the `produced` and `merged` ones. The ids come from
`adorno-learn/scripts/learn-rules`: the slug of a rule's bold lead, so rewording a lead changes its id and its past
citations no longer match. `learn-usage` counts, per rule, the runs and agents that cited it and those that loaded
it: its file's loaders and its citers, who had it in context from the always-on summary if not its file, so a rule
is never more cited than loaded; the viewer's memory view draws the same numbers. Journals written before this carry no `rules`: they cite
nothing. Format: the [`adorno-journal` skill](../src/skills/adorno-journal/SKILL.md); counting:
the [`adorno-learn` skill](../src/skills/adorno-learn/SKILL.md#usage).

## Opening the viewer

From the adorno repo:

```sh
bin/kit serve            # http://127.0.0.1:8765 — or --port N, --runs DIR, --profile DIR, --memory DIR
```

`--profile` is the profile's references folder (default `~/.claude/skills/adorno-profile/references`), `--memory`
Claude Code's projects folder, where each project's `memory/` holds its auto-memory (default `~/.claude/projects`).

- **The frame**: no icon, the name is a text wordmark, `adorno`. Four parts, the same on every screen:
  - the **window bar**, at the top left: the wordmark (a link home), the sidebar's toggle, back and forward. With the
    sidebar folded it shrinks to its buttons;
  - the **rail**, a narrow column under it: `Runs` (a dot says that "Needs you" holds something), `Memory`, `Skills`,
    `Compare` (it acts on an open run only, and says so in its tooltip otherwise) and, at its foot, the **theme
    menu**;
  - the **sidebar**: on the home and on a run, the search (below), the pair `Overview` / `Needs you · N`, the runs of
    the last 7 days by repo (older ones folded under "Older · N") and, at its foot, the day's cost with a bar per day
    when `GET /api/usage` has one; on the memory, its own (below);
  - the **title bar** and, under it, the tabs of the view; the **status bar** at the bottom (where on the left, what
    on the right, "N runs live" when some are open).
  On a run, the title bar reads `<repos> / <branch> / <title>` and holds the PR as a badge, each part left out when the
  journal does not hold it, then `Compare…` (`stop comparing` while two runs are open), `?` (the keys) and the
  inspector's toggle. Below 720 px the window bar and the rail give way to a top bar (the menu that opens the
  sidebar, the wordmark, the view's title, the search) and, at the bottom, tabs: Runs, Needs you, Memory, Theme.
  The sidebar is then a drawer over a scrim, with `Skills` at its foot: Esc, the scrim or a run or a view chosen in it
  close it, and the focus stays in it while it is open.
  The theme menu has three modes: System (follows the OS, live), Light and Dark. Dark is the default, also when
  nothing is stored and whatever the OS says; the choice stays in the browser's local storage on this machine, never
  sent.
- **The home** (`Runs`), top to bottom:
  - **Needs you**: up to three summary cards, one per kind of run that waits for you, none shown when nothing does:
    runs stopped or failed that started today or yesterday; open runs silent (no event for over an hour and no token
    spent) whose last event is at most 7 days old; the runs the guard refused something to today. A card holds
    counts and workflow names, never a list, so the strip keeps its height; it is a toggle that narrows the runs
    below to its own. The silent card also carries "+ N older" for the silent runs past 7 days, which widens its list.
    Nothing in a card acts on a run: the way out of a silent run is `run-end <id> stopped`, or resuming the workflow.
  - **Today**: five figures: runs, done / stopped / open, the median duration of the ended ones, tokens out and what
    was spent today (the ended runs' cost, from `GET /api/usage`, below). The cost card is left out, never shown as
    `$0`, when the request fails or no run of the day recorded a cost; the first paint does not wait for it. A
    warning of the report (overlapping sessions, models with no price) is folded under the card.
  - **Search**, in the header, focused by ⌘K or Ctrl+K from any view: a run holds the text, case aside, in its id,
    workflow, repo, an agent's name or its PR (`owner/repo#N`, or the URL). While a search is on, the days that hold a
    match open until 200 rows are drawn; the day the bound cuts has a button that draws the rest, the days after it
    stay folded.
  - **Workflow chips** of the day, most frequent first, each with its count of today's runs; `all` clears the choice.
    A chosen workflow with no run today keeps its chip, at 0.
  - **Runs by day**, today's open, each day foldable. A run's state reads `live` (open, last event under an hour old)
    or `silent` (as above), else its outcome; a silent run's duration bar is dashed.

  The home is drawn from `GET /api/runs`: per run its last event before `run.end` (`last`), the guard's refusals
  (`guard_denied`), the agents' names (`agent_names`) and its PR (`pr`), plus the server's `now`, so that "today" and
  "silent" follow the server's clock.

  A run (`GET /api/runs/<id>`) also gives each event the `step` it falls in, and a `story`: the review rounds (round,
  verdict, findings by severity), the outcome, the time share per agent and the rule ids cited; a key the journal does
  not support is absent, never 0.

  Pick a run to open it. Above it, a head: when it ran and its id, a title sentence built from the run's fields only
  (`<workflow> <how it ended>`, then how often it was reviewed, then its PR; a part the journal does not hold is left
  out), and five figures: duration, agents, tokens out, the guard's refusals and, when the run has one, a link to its PR.
  The tab strip of the title bar, `Story` | `Lanes` | `Raw log` (arrow keys, Home and End move along it), is kept in
  the hash (`view=story`, `view=lanes`, `view=log`), so a reload reopens the same mode. Story is the default, on a
  narrow window too; a hash that compares two runs opens Lanes, the only mode that draws a comparison. `Compare…`
  (also the rail's button) draws a second run next to the first, with a table of what differs; it is in the title bar
  in every mode. In the status bar, "N runs live" counts the open runs whose last event is under an hour old; it is
  left out when there are none.
- **Story**: the run told phase by phase, under one "Worked for <duration>" line (the run's cost at its right when
  the journal has one) that folds it, one section per step of the run plan or phase derived from the agents
  (the same as the rail of Lanes below), each with its time range; events that fall in no phase go in a section of their
  own. A section tells its key moments only: a delegation, an agent's return, a guard refusal, a PR opening, the run's
  end, and the review rounds. At most 10 lines are drawn; the rest (checkpoints, tool calls, model turns) is one
  "+ N more" line, with the number of tool calls it holds, that opens Lanes zoomed on the phase. A line is a timestamp, who to whom, what happened, then the model and tokens when it has them; an agent's
  return lists the files it wrote that the server can show, opened as text in place. A minimap of the phases is held at
  the top: a click on a phase goes to its section, a red tick marks each guard refusal. Two kinds of line are cards: a
  review round (when, its fix round, its verdict when the journal recorded one, its findings by severity) and a guard
  refusal (its command and reason), whose "Open this moment" opens Lanes on that event, the inspector showing it.
  Beside the phases from 1400 px wide, above them before that, a column with: **Outcome** (the PR, the findings
  `agent:adorno` decided and the findings the last review left, the tokens), **Where the time went** (each agent's share
  of the agents' time) and **Rules cited** (each a link to the rule in the memory view, `#memory&rule=<id>`). A part
  the journal does not hold is left out, and no "fixed" figure is drawn: the journal records none. "Findings left" is
  also absent when a fix round followed the last review, since what it left is then unknown. Story has no replay, zoom
  or views: of the keys, only `L`, `R` and `?` act there.
- **Lanes**: one lane per actor — you, the main session, each agent instance with its model, scripts, the guard,
  GitHub — under a heading for its role: Session, Framing, Build, Review, Fix & decide, Other (an agent of no known
  family), System. A red `?` after a lane's name marks an agent seen without its spawn (the hooks missed it, or the
  run opened after it started): it still gets a lane, labelled `agent` and without a model when nothing else named it.
  Time runs left to right, idle time shortened (a grey band, with its real length). An arrow is an exchange; a framed
  block is a fix round; a red disc on your lane is a question asked to you; a red cross on the guard's lane is a
  refusal. An agent's bar is labelled with what its journal recorded and nothing else: its fix round, its findings by
  severity, what its self-review fixed. No such event, no label. An agent has one bar per delegation, from its spawn
  to its return (to the end of the recording when it never returned); the label sits inside the bar, cut with "…"
  when it does not fit, the whole text in its tooltip. A click on a bar, or Enter on its lane head, shows that delegation in the inspector. A
  tool call is a tick on the bar in the `everything` view only.
- **Phases**: a rail above the time axis, one block per step of the run plan or, when the run did not mark any, per
  phase derived from the agents' families (Frame, Build, Fix, Review, Decide, then Ship for the GitHub writes after
  the last agent; a phase with no agent or write is not drawn), with a line saying so. A click, or Enter, on a phase
  zooms the lanes to it.
- **Replay**: under the lanes, play, pause, speed (0.5× to 8×), step, the view (below), a scrubber and the clock.
  Elapsed time and tokens add up as it plays.
- **Inspector**: the right panel, from 1100 px wide docked beside the content (340 px, a header with its title, the
  position "#i / n" in the events and a close button; its toggle is in the title bar), showing the run (workflow, mode, level, repos, files) at
  rest and the selected event otherwise. Beside Story it shows only once a line is selected. Click a mark (or press Enter on the current event) for its prompt
  excerpt, model, tokens, tool call, exit code, and the run's files (reviews, plan, status), opened as text; a refusal
  shows its command and reason in a box of their own. The return of an agent also lists the files it wrote, read from
  its own Write, Edit and NotebookEdit calls that did not fail. "Text log at this moment" opens the Raw log on that
  event. The transcript's path is there to copy. Under 1100 px it lies over the content, under the
  title bar, opens only while an event is selected and closes with Esc; the focus goes back to where it was. With
  nothing selected, Esc hides the run's summary, as its toggle does (a focus that was in it goes to the toggle). An Esc
  that dismisses a tooltip, closes the shortcuts or clears the search does only that.
- **Views**: everything; agents only; tokens (a lane is as tall as in the other views, plus what it spent); workflow (the steps of the run plan, or phases derived from the delegations when the run did not mark them).
  Tool calls show only in `everything`: the other views hide them from the lanes, the Raw log and the ←/→ stepping.
- **Memory** (the `Memory` link of the header, `#memory`): what the profile does, read only. From top to bottom:
  - **The sidebar** holds the pair Inbox / Rules, then the profile files (each with its rule count and a strip of its
    rules' health; one narrows the inbox, the health and the table) and the three most cited rules, which open the
    rule's side panel.
  - **The tabs** of the title bar, `Inbox` and `Rule health`, split the page in two.
  - **The decisions bar**, held at the top while you scroll: how many decisions are drafted, by verb, with the
    rule tags counted, a reminder that nothing is written here, and **Copy decisions** (below).
  - **The draft panel**: the right panel, from 1100 px wide docked beside the page, holds the draft (the choices, the
    block as it will be copied, its copy); its toggle is in the title bar, and Esc or its close button hide it. Under
    1100 px it is hidden until opened.
  - **The inbox**: "N points waiting", every point `adorno-learn` noted and `/adorno-profile-learn` has not decided,
    with one chip per kind to narrow the cards. The ready ones come first; 20 compact cards are drawn, then a
    "Show N more" button for the rest (a chip narrows before that cut). A card shows the point's key, where it would land (`kind → target`),
    where it came from (`origin`: an automatic `learn-diff` correction or an earlier `agent` note), what it proposes,
    what was observed (folded), how often it was seen, its strength, first and last day, a "postponed" badge when it was put
    off, and "ready to propose" or "one more sighting". The command to decide them is under the cards, with a button
    that copies it. A point is validated in `/adorno-profile-learn`, never here.
    Each card also takes a choice: `accept`, `reject`, `later` or `rephrase` (a note is required on `rephrase`,
    optional on `reject` and `later`, none on `accept`).
  - **Rule health** (its tab): the tally (rules, how many cited) and, while some counted runs recorded no citation, a "measure
    still filling" box: for most rules, "never cited" then means "not measured yet". One square per rule, grouped by
    profile file, in three states: cited, loaded but not cited, not loaded. A square opens the rule's side panel.
  - **Most cited**: the rules, most cited first, each with how many runs and agents cited it, how many loaded it (its
    file's loaders and its citers) and the ratio of the two, never above 100 %, and a column with the rule's tag for `--review` (below). Only a rule nobody cited over the runs counted is flagged (a hint to read, never a reason to
    remove a rule). A row opens the side panel too.
  - **Memory files**, by kind (profile, voice, auto-memory), with size, date and loads.
  - **The rule side panel**, opened from a square or a row, its address `#memory&rule=<id>` (the Story's "Rules
    cited" links land there). Three parts: the runs that cited the rule, each a link to its replay; the points that
    landed on it; where it is in the profile (`file:line`). Esc or "close" closes it and gives the focus back.
  - **The triage**: the choices for the points (cards) and for the rules (side panel: `duplicate-of` or `contradicts`
    another rule, chosen in a list, or `obsolete`, with an optional note); a rule can also be tagged from its row of the table. They make a **draft**, saved at each change
    in this browser only (one `localStorage` entry) and never sent: the server stays read-only, and a point or a rule
    is decided in `/adorno-profile-learn`, never here. "Your draft" lists every choice; one whose point is no longer
    waiting, or whose rule (or the rule it names) left the profile, is shown as stale and left out of the copy. A
    choice that breaks the block's rules (a missing note, a note on a verb that takes none, no other rule chosen) says
    why and is left out too. "Copied for the command" shows the block as it will be copied (read only, so select-all
    takes the block alone). **Copy decisions** puts the `adorno-decisions v1` block on the clipboard, says how many
    entries it left out (with a problem, stale), and is disabled while no choice is valid. Paste the block into
    `/adorno-profile-learn`: it shows the diff of each file, then asks one confirmation before writing anything (the
    grammar and what the command does with each line: `src/workflows/profile/learn.md`, "Decisions block"). A rule
    flagged "never cited" is never proposed for removal by this; `obsolete` is the owner's own call.
  With no profile found, the page says so.
- **Skills** (`#skills`, the rail's `Skills`): the skills imported from other repos (`kit.lock`), one table per import,
  what is behind first, in the content column. Each is up to date, outdated, removed upstream, new upstream, or unknown
  with the reason (never checked, the check failed, the pin moved since), a badge holding the status in words. The
  status is the one of the last `bin/kit import --check` run on this machine, which records it in
  `~/.adorno/imports-check.json`; its date is shown, and the page never asks upstream. The commands to check and to
  update are there to copy. It tells what this repo pins, not what is installed in `~` (`bin/kit install`). The title
  bar reads `Skills / Imported`, the status bar the count of skills and imports, then the last check. With no import in
  `kit.lock` the page says so; a failed read is said in the status bar, never drawn as an empty list.
- **Raw log**: the same events, one per row, for a screen reader or a narrow window; it shows the first run only. Below
  720 px every screen fits the width, with touch targets of at least 44 px.

| Key | Does |
| --- | --- |
| Space | play or pause |
| ← → | previous or next event |
| Home, End | start, end |
| `<` `>` | slower, faster |
| `+` `-` `0` | zoom in, out, fit |
| `1` `2` `3` `4` | the four views |
| `[` `]` | previous or next step or round |
| Enter, Esc | open the detail; close it, else hide the inspector |
| `L` | Raw log, or back to Lanes from it |
| `R` | read the run again (a run still open grows) |
| `?` | the keys |
| ⌘K, Ctrl+K | find a run, on the home |

Enter and Space keep their usual job on a link, a button or a summary. With "reduce motion" set in your system,
nothing animates: Space advances one event, from the start when the run is at its end.

The server is read-only and listens on `127.0.0.1` only. It serves a run's files from its journal folder, and from
the run's own folder only when that is an `.agent-run/` folder; never a transcript: the viewer shows its path, to copy.

`GET /api/runs` and `GET /api/runs/<id>` both carry two read-only keys: `branch`, the branch the run's last
`owner/repo@branch` GitHub event names (the ones `git-push` and `pr-push` record), and `usd`, the run's cost as
`run-usage report` prices it from its `usage.json`. Each is `null` when the journal or the usage file does not hold
it, never 0; the sum of the `usd` equals what `GET /api/usage` reports.

`GET /api/runs/<id>` carries what the lanes draw: each lane's `group` and, for an agent, the `facts` its journal records;
each step's `source` (`journal` when marked, `derived` otherwise); the run's `pr` and `guard_denied`.

`GET /api/skills` is the imports of `kit.lock` with each skill's status, computed from the last recorded check.

`GET /api/usage` is the aggregate cost report of `run-usage report` for the server's runs folder, built from the
runs' `usage.json`. `?since=` and `?until=` (ISO UTC, like `run-usage`'s) keep the runs started in between; a value
that is not a timestamp, one given twice, or a `since` after `until` is a 400. The home reads it for today's spend.

`GET /api/memory` is the memory view's data, computed by the code behind `learn-rules`, `learn-usage` and
`learn-list` (`adorno-learn/scripts/memory.py`), so the page and the commands agree: the rules with their usage, the
window of runs counted, the ids cited but unknown, the files, and the links rule ← point, run that the side
panel reads. Its `candidates` are every waiting point, as `learn-list` lists them, each with `ready`: true for the ones
`learn-list --ready` lists.
The points come from `learn/candidates.json` next to the runs folder (`~/.adorno/learn/`). It reads the profile and
the auto-memory folders for names, sizes and dates, never their content, and writes nothing.

## Reading the transcripts again

`run-end` starts the reading without waiting for it. To run it again (it was interrupted, the run was still going,
you changed `reasoning`):

```sh
bin/kit journal enrich <run id>
```

It only works while Claude Code still has the transcripts (it prunes them after 30 days by default).

## Deleting journals

`run-begin` prunes by itself, as the settings say: only the journal's files, never a run's deliverables nor the
journal of an open run. By hand: remove `events.jsonl`, `enriched.jsonl` and `enrich.log` from a run's folder under
`~/.adorno/runs/` — or the whole folder if you do not need its deliverables.

Recall excludes a run once its journal is gone. Pruning leaves indexed text on disk. Run
`adorno-recall/scripts/run-index --rebuild` to replace indexed records from the surviving journals and
their current documents. If a folder was reused, the documents may have changed since the original attempt.
For a clean start, remove the private `index.sqlite` with no indexer running. Neither action removes
`past-runs.json` or local citations from plan folders. Delete those separately once the plans are retired.

## Limits

- The transcript format is Claude Code's own, not a contract: the reader skips what it does not recognise. It was
  read on Claude Code 2.1.325.
- A run that does not call `run-mark` shows no step nor round; the viewer then derives phases from the delegations
  and says so.
- A session opened before the run records nothing for the time before `run-begin`.
- Not recorded: an agent's tier (the hooks give the model it resolved to, not the tier it was declared with), a
  consult between agents, and a handoff through a file. An agent's written files are not recorded as such: the viewer
  derives them from its Write, Edit and NotebookEdit calls.
- The viewer's colours, type scale and measures are `viewer/tokens.css`'s: three modes (system, light, dark), dark by
  default. Its values are those of the design system of n8n-io/werk, pinned at commit `210d832` (Apache-2.0) with no
  automatic sync; Inter is served locally from `viewer/fonts/`, so the page asks nothing of the network. The
  attributions (that design system, the Lucide icons, Inter) are in `viewer/THIRD_PARTY_NOTICES.md`.
- The theme menu needs the browser's local storage: where it is blocked the page stays dark and the menu does nothing.
