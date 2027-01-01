---
name: adorno-setup
description: Sets up adorno for its owner — mode `profile` builds a fine-grained profile from their own writings (GitHub reviews and diffs, Slack messages, Notion pages, files they point to) and writes who they are, how they work in tech, product and code, how they write and their vision; mode `voice` fills, alone, the two files that make agents sound and behave like them (voice.md with examples by use case, openers, emojis and phrases; personality.md with behaviors by situation and how they approach a problem); mode `repo` declares the current repo (or a whole workspace) with its reviewers, team, context, rights and voice. Everything goes to the personal layer (local/, git-ignored). Use on first use, when an agent reports that the profile or voice is missing, when a repo is not declared, or to change a profile, voice, personality, vision or a repo's settings.
---

# Set up adorno

Everything this skill writes goes to the owner's **personal layer** (`local/` of the adorno repo, git-ignored): never
to a tracked file of the adorno repo, never to the current project. Nothing is written before the owner has read and
validated it. Ask **one question at a time**, propose a default each time, and move on when they say "skip".

Locate the layer first with `scripts/adorno-source` for `source` (the adorno repo), `local` (the layer),
`localExists` and `memory` (resolved root or null). Stop on error. When `memory` is set, the profile and
voice already have their own source. For those modes, point to `workflow:profile:learn` for updates and
skip the local profile steps below. Never create a competing copy. Repo mode still uses `local/adorno.yaml`.
`localExists: false` → offer `cp -r <source>/local.example <local>` and continue once they agree.
Exit 3 (no adorno checkout, e.g. a plugin-only session) → show its message, tell the owner that once that install has
a personal layer the implicit scope is gone (every repo it does not declare exits 3 until mode `repo` declares it),
then stop: nothing below runs, nothing is written.

Mode from the request: `profile`, `voice`, `repo`, or several (`profile` first, it includes `voice`). Unclear → ask.

## Legacy `area_reviewers` (any mode, at the start)

Run `<source>/bin/kit migrate areas` (read-only, works even when `check` fails). An empty list → nothing to do.
Otherwise `local/adorno.yaml` still has `area_reviewers`, now replaced by `areas.<area>.review`:

1. Show the conversion as a **diff of `local/adorno.yaml`** built from its output (JSON rows on stdout, YAML snippet
   per scope on stderr): the `area_reviewers` lines removed, `areas.<area>.review` added.
2. Explain in one line: `areas.<area>.review` is **additive** to the public list, and `-x` removes one reviewer `x`.
3. Write **only after an explicit yes**, by editing those lines in place — never regenerate the file, its comments
   and order stay.
4. Apply: `<source>/bin/kit check`, then `<source>/bin/kit install`.

## Merged agent ids (any mode, at the start)

Run `<source>/bin/kit migrate agents` (read-only, works even when `check` fails). An empty list → nothing to do.
Otherwise each row (`scope`, `path`: `old` → `new`) is a setting naming an agent merged into another: show the diff and
apply it as in steps 1, 3 and 4 above. A row with `decision` is a question for the owner, never converted silently.

## Mode `profile`

Goal: `agent:adorno` decides and writes like the owner. The templates of `local.example/` show the expected shape;
the owner's real words beat any template.

1. **Identity** → `local/adorno.yaml` › `owner`: `name`, GitHub login (`gh api user --jq .login`), `language` of the
   exchanges with the agents.
2. **Corpus** — the finer the sources, the finer the profile. Offer each source, take only those the owner agrees
   to, and keep **only their own words** (other people's messages serve as context, never stored or quoted):
   - **GitHub** — `scripts/voice-samples 30`: their review comments, review summaries and PR descriptions; plus the
     diffs of 5-10 of their merged PRs (`gh pr list --author @me --state merged`) for how they actually write code.
   - **Slack** — through the Slack connector: their own messages over the last 90 days (search `from:<@their id>`),
     300 at most, in the channels they name or all; threads where they decided or explained something first.
   - **Notion** — pages they wrote (specs, ADRs, post-mortems) through the Notion connector.
   - **Files** — anything they point to: notes, docs, exported conversations, a folder of past write-ups.
   Work in the run folder (`~/.adorno/runs/adorno-setup-<date>/`); nothing from the corpus is kept after the run,
   only what goes into the profile.
3. **Analyse** — per dimension, with evidence: **tech** (architecture, scale, tooling), **code** (types, naming,
   structure, tests, what they always ask to change), **product** (priorities, scope, user impact, ship vs polish),
   **process** (method, PR and review discipline), **communication** (feedback, conflict, how they address people),
   **voice** per channel (length, tone, recurring phrases, badges, what they never do). A trait needs at least two
   samples; quote short excerpts (no names of third parties) with their links; show contradictions instead of
   smoothing them. Present it as a table per dimension: trait, evidence, confidence.
   Then the files, each section confronted with the analysis, the owner correcting what doesn't sound like them:
   `local/src/skills/adorno-profile/references/{engineering-types,engineering-scale,product,process}.md` and the
   voice knobs (`defaults.voice`). `voice.md` and `personality.md`: steps 1 and 3-5 of mode `voice`, on the same
   corpus.
4. **Summary** — 15-30 lines always loaded, distilled from step 3 (hard limits included).
   → `local/src/instructions/20-owner.md`.
5. **Vision** — the few principles that must win over every agent (60 lines at most, usually 3-10).
   → `local/vision.md`; repo-specific lines go to that repo's `vision:` instead.
6. **Show, then write** — show each file in full (or the diff when it exists), write it once validated.
7. **Apply** — `<source>/bin/kit check`, then offer `<source>/bin/kit install --global` (or the project path they use).

## Mode `voice`

Goal: what agents write sounds like the owner, and they react like the owner. Two files, same paths as always:
`local/src/skills/adorno-voice/references/voice.md` (how they write) and
`local/src/skills/adorno-profile/references/personality.md` (how they react and approach a problem; delivery
method stays in `process.md`). Their shape is the template of `local.example/`: sections and use cases, each with
✅ examples and one ❌.

1. **Start from what exists** — the owner's current files, if any: **migrate**, nothing lost. Each line goes to its
   section or use case of the template; what fits none stays, in a section of its own. Show the diff.
2. **Corpus** — as in mode `profile` step 2 (same consent, one source at a time, only the owner's words, nothing kept
   after the run). Already gathered by mode `profile` → reuse it.
3. **Voice** — classify each sample into a use case of the template (a blocking review comment, a refusal on a
   thread, a Slack ack, an announcement, an incident…); a recurring case the template lacks becomes a new use case.
   Per case: 2-3 short samples as ✅, third-party names replaced (`<teammate>`, `<feature>`), the link kept; one ❌,
   the generic phrasing they would never use. Then, per channel: openers and closings, the emoji inventory (what each
   means, how often, where), the phrases they repeat, what they never write. A trait needs two samples.
4. **Personality** — the behaviors the corpus shows, situation by situation (an ambiguous request, a production
   incident, a disagreement, being wrong, reviewing, delegating, a trade-off under time pressure), each with its
   evidence. Then, **one question at a time**, the situations left empty: "A teammate pushes back on your review
   without evidence: what do you answer?", "A bug hits production on a Friday evening: your first three steps?". Their
   answer, in their words, is the example.
5. **Gaps** — a use case or a situation with nothing real: ask for one example, or leave it out. Never invent a
   sample, never keep a template placeholder in the owner's file.
6. **Show, then write** — each file in full (or the diff), written once validated.
7. **Apply** — `<source>/bin/kit check`, then offer `<source>/bin/kit install --global`. Check: draft one review
   comment and one Slack reply with `adorno-voice`, show them; what doesn't sound right goes back to step 3.

## Mode `repo`

Goal: the workflows know this repo — or a whole set of repos — and act within the rights the owner gives them.

1. **Which repo** — the current directory's GitHub `origin` (or the `owner/repo` given). `<source>/bin/kit conf
   owner/repo`: already declared → show what it resolves to (`scopes` says where each value comes from) and ask what
   to change.
2. **One repo or a workspace?** — if sibling repos share the team and the rules (same GitHub owner, same parent
   folder), propose a `workspaces:` entry (`repos: ["owner/*"]` and/or `paths: ["~/code/<folder>"]`) with the shared
   settings in a `presets:` block, and keep only what differs under `repos:`.
3. **Detect, then ask** — from the repo, not from memory:
   - commands `test`, `lint`, `typecheck`, `e2e` (package scripts, Makefile, CI workflow), `base` (default branch);
   - stack presets (`repos.yaml` › `presets`, see `agent:chore:repo` › Propose): `use: [node, mongodb]`,
     `use: [python, sql]`… on the workspace only when all its repos share the stack, otherwise on each repo (`use:`
     adds up across layers: a repo cannot remove a preset its workspace calls); none fits → no `use:`, and say the
     neutral areas apply;
   - default `reviewers`: who reviewed the last PRs (`gh pr list --state merged --limit 20 --json reviews`), never the
     owner; `team` (name, GitHub team, Slack channels) by asking;
   - `rules_dir` (default `.claude/rules`): look for that folder and `.agents/rules` in the clone. Propose the one
     found. If both exist, show both for the owner to choose. If neither exists, keep the current setting.
   - `context`: 3-8 one-line facts every agent must know (priorities, conventions, coverage bar, module layout), from
     the repo's `CLAUDE.md`, the rules in `rules_dir` and the owner's answers — never copy a whole rule file;
   - `commit_skill` / `pr_skill` / `setup_skill` if the repo has its own skills (default: `adorno-commit`,
     `adorno-pr-open`; `workflow:pr:ship` runs the first two, without asking, at the end of every workflow that
     touched code); `after_pr` to run a repo skill once the PR exists, per workflow (e.g. fill a Notion ticket after
     `workflow:issue:fix`), in `local/adorno.yaml` only.
4. **Rights** — ask, with the safe default first:
   - `max_level` (L0 read … L3 open PRs, reply, resolve; L4 is never automatic) — default `L3`, `L2` on a sensitive repo;
   - `permissions.deny`: GitHub actions to refuse there (`push`, `reply`, `comment`, `resolve`, `rerequest`, `review`,
     `submit`, `open_pr`, `ci_rerun`);
   - `permissions.claude` (`allow`, `ask`, `deny`): native Claude Code rules for that repo, e.g. allow its test and lint
     commands, ask `Bash(npm publish:*)` (a native `deny` on `git push` would also stop the end of the workflows:
     `workflow:pr:ship` then pushes through `git-push` / `pr-push`).
5. **Voice and vision for this repo** — only what differs (`voice: {formality: formal}` on public docs, a `vision`
   line…).
6. **Show, then write** — the YAML block to add to `local/adorno.yaml`, merged by hand into the existing file
   (keep its comments and order); write it once validated.
7. **Apply** — `<source>/bin/kit check`, `<source>/bin/kit conf owner/repo` to show the result, then offer
   `<source>/bin/kit install <repo path>` (or `--workspace <name>`) so the native permissions land in the repo.
   Preparing the repo itself (`AGENTS.md`, `CONSTRAINTS.md`, verified commands) is `workflow:repo:onboard`.
8. **GitHub's own guard** — run `adorno-github/scripts/repo-audit owner/repo` (read only) and show its advice: a
   classic token with broad scopes, a default branch without a ruleset, an admin token. Offer the settings to change
   (a fine-grained token limited to these repos, a ruleset requiring a pull request); never change them yourself.
9. **Design (front repos)** — only after `kit install` on the repo, and when `git -C <repo path> ls-files |
   adorno-github/scripts/pr-areas owner/repo --files - | jq -e '.by_area.front.skills // [] | index("impeccable")'`
   succeeds. The front agents already use the skill and its detector; offer its hook, default yes, saying that it runs
   impeccable's engine (unsandboxed) after each UI edit, plus a deep pass of up to 30 s when the session stops: `<repo
   path>/.claude/skills/impeccable/scripts/impeccable hooks on`, run from the repo. It writes `.impeccable/config.json`
   and the local hook files; under Codex, approve the hook once in `/hooks`. No → nothing, agents run `impeccable
   detect` themselves; the agents should not use it here → `areas.front.skills: ["-impeccable"]` (the main session still
   lists it). `PRODUCT.md`, `DESIGN.md` and `.impeccable/config.json` are team files that `workflow:repo:onboard`
   commits in its PR: the first two never here; outside onboarding, say `.impeccable/config.json` stays uncommitted and
   point to `/adorno-repo-onboard`. A later `kit uninstall` leaves the hook, harmless without the skill; `impeccable
   hooks reset` removes it.

## Afterwards

The profile keeps learning: the `adorno-learn` skill records what the owner's corrections and choices reveal, and
`workflow:profile:learn` (`/adorno-profile-learn`) proposes the updates. Running this mode again on a fresh corpus
is the deep refresh.

## Rules

- Personal data (names, logins, teammates, internal URLs, Slack channels, real samples) goes **only** to `local/`.
- Never invent a sample, a reviewer, a command or a rule: detected, or asked, or left out.
- A text about a person follows the SBI charter (`adorno-profile` › `personality.md`).
