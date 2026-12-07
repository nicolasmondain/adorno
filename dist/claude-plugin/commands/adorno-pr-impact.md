---
description: Analyzes the impact of the PRs you merged on a repo — usage, errors, response times, performance and resources compared before / after their deployment across every available source — and posts the report as a comment on each PR. An already reported PR is skipped, one that is too recent waits. Modes report or comment (default).
argument-hint: <owner/repo> [--since 14d] [--pr N] [--mode report|comment] [--refresh]
model: sonnet
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Input: $ARGUMENTS

**Run** — before anything else: `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/run-begin --workflow workflow:pr:impact --mode <mode> --level L3 --deny push,reply,resolve,rerequest,review,submit,open_pr,ci_rerun --repo owner/repo`; keep `id` and `dir` (the run folder). Called by another workflow that already opened its own: reuse it. Always, even after a failure: `run-end <id>`. With no open run, the scripts refuse any write.

| Mode | Does | Level |
| --- | --- | --- |
| `report` | the reports in the run folder, nothing on GitHub | L0 |
| `comment` (default; `report` on an implicit repo, where a write mode you ask for stops before the run starts: orchestration › Implicit repo) | + one comment per analyzed PR | L3 (action `comment`) |

Repo settings: `${CLAUDE_PLUGIN_ROOT}/skills/adorno-github/scripts/repo-conf owner/repo` › `impact` (`window`, `min_age`, `environment`, `post`,
`sources`, `post_public`). `post: none` forces `report` mode; on a public repo, `pr-comment` refuses the report
unless `post_public` is true (production numbers stay with you). Run folder: `~/.adorno/runs/pr-impact-<repo>-<date>/`.

1. **List** — `pr-merged owner/repo --since <period>` (14 days by default; `--pr N` for a single PR). Drop, and say
   so: those already reported (`impactReported`, unless `--refresh`), and those that reached production less than
   `min_age` ago (`pr-deploys`) — they will be picked up on the next pass.
2. **Announce** — the retained list, and the sources you are going to query (present connectors + `impact.sources`).
   No observability connector: say so; the analysis is then limited to GitHub and alert channels, and the
   verdict cannot go beyond `inconclusive`.
3. **Measure** — `agent:review:impact` on each PR → `impact/<N>.json` and `impact/<N>.md`. PRs are
   independent: in parallel, in batches of `max_parallel`.
4. **Write** — `agent:adorno` rereads each report (a claim with no source is removed) and writes the comment
   in English, in your voice:

   ```markdown
   <!-- adorno:impact -->
   ## Impact report — <verdict> (<confidence> confidence)
   Deployed to production <date> · compared <window> before / after · sources: <list>

   | Signal | Before | After | Δ | Source |
   | --- | --- | --- | --- | --- |
   | p95 `GET /api/teams` | 420 ms | 310 ms | −26 % | [Grafana](…) |

   **What changed**: …
   **Watch out**: … (regressions, new errors, with links)
   **Caveats**: other changes in the window, unavailable sources.
   ```

   `--refresh` on an already reported PR: an "Impact report update" comment that says what changed since.
5. **Publish** (`comment` mode) — `pr-comment owner/repo#N <file>` for each PR, after checking that no personal
   data or secret appears in it. A `regression` PR: the comment still goes out, and the regression leads your report.
6. **Report** — a table: PR (link), verdict, main signal, comment link; then the skipped PRs and why;
   then, for each regression, the proposed next step (`workflow:issue:fix`, revert for you to decide).
