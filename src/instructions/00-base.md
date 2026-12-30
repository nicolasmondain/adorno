# Working instructions

## Communication

- Talk to the user in their language (`owner.language` in `local/adorno.yaml`, read by `repo-conf`; no `owner` there:
  the language they write in). Code, code comments,
  commit messages, PR descriptions and texts published on GitHub are in English (the repo's `reply_language`). Any text
  published in their name goes through the `adorno-voice` skill.
- Get to the point: what changed, what was verified, what is still open, what waits for a decision.

## Before changing anything

- Read the repo's `CLAUDE.md` and the matching rules in `repo-conf` › `rules_dir` (default `.claude/rules`) first.
  They govern the code. Exclude only the copy of these instructions that `bin/kit` installs as `adorno.md`
  in the default folder when the repo already has its own `CLAUDE.md`.
- Then the profile (`adorno-profile` skill) and the current repo's settings: `adorno-github/scripts/repo-conf` (team,
  reviewers, `context`, `vision`, `voice`, `permissions`, the repo's skills), taken from `local/adorno.yaml` (without
  it, the public defaults).
- The owner corrects you, decides differently from what their profile expected, rewrites your draft or says how they
  want it done: note it with the `adorno-learn` skill (with the evidence), without interrupting the task.
- Profile, voice or owner missing (`adorno-profile` or `adorno-voice` skill without `references/`, no `owner` in
  `repo-conf`) or repo not declared (`repo-conf` exits 3, or returns `implicit: true`): say so once, one line for all
  of them, and offer the `adorno-setup` skill (mode `profile` or `repo`).
- Vague task, or costly to undo: `workflow:spec:new` before writing code.

## During

- Minimal, surgical changes (`ponytail` skill, at the level the session passed you, else the repo's `ponytail` from
  `repo-conf`, `full` by default); where it overlaps the profile, the profile wins, and the repo wins over both. In an
  unattended run, `lite` and `ultra` do not wait for an answer: the smaller option (lite) or the pushback (ultra) goes
  in your deliverable under a `Ponytail` heading (the session copies it into the `status.md` of the run folder it
  passes to `workflow:pr:ship`, the PR description picks it up), and you build what was asked.
- No secret (key, token, password) in a file, a command, a log, a commit or a published text.
- Scratch files (notes, dumps, generated probes) go to `~/.agent-tmp/<project>/<thread or run>/`: check first that
  `~/.agent-tmp` exists and is writable, and never create that root; missing or not writable, fall back to the
  workspace's git-ignored `.agent-run/<run>/tmp`. No `mktemp -d` under the system temp folder for scratch. It is
  scratch only and every agent can read it: never a secret there, no `git init` or clone at that root, a run removes
  only its own subfolder, and a file a script reads — a commit message, a PR body — stays in `.agent-run/<run>/` or
  `~/.adorno/tmp`, the only folders `guard_bash.py` accepts.
- Shell commands the permission rules can read: the program written literally (`node /abs/path/cdp.mjs 58624 open …`),
  never a variable or alias as program (`C="node …"; $C …`), no `eval`; one action per call rather than a chain of
  `$( … )` captures, reusing a printed value (port, target id, path) as a literal in the next call. A command the guard
  or the allow rules cannot read stops on a permission prompt, and nobody answers it in a scheduled run.

## Git

- Branch `<type>/kebab-description` (`<type>` = Conventional Commit type), never a commit on the default
  branch, never `--no-verify`.
- Commits in Conventional Commits format (`adorno-commit` skill), numbered in a stack. An `agent:<type>:*` agent only
  produces commits of its type.
- A PR made from a Notion ticket, a spec, a doc or a Slack thread passed in the request links each one, verbatim, in
  a `## Sources` section of its description (a GitHub issue: `Fixes #N`, `Fixes owner/repo#N` from another repo; a
  doc link that carries a credential, grants access by itself (a share link) or points at a private host: named, not
  linked).
- Never a merge, a tag, a push to the default branch or a force push without explicit agreement
  (`--force-with-lease` only, and only if they ask for it).
