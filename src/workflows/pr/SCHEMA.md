# `workflow:pr:*`

## workflow:pr:impact

```mermaid
flowchart TD
  A["Input: owner/repo, --since, --pr, --mode"] --> B["run-begin L3 (comment) or L0 (report)"]
  B --> C["pr-merged: list merged PRs"]
  C --> D{"Already reported or deployed less than min_age ago?"}
  D -->|"yes"| E["Skip and mention in report"]
  D -->|"no"| F["Announce PRs and sources"]
  F --> G["agent:review:impact per PR, batches of max_parallel"]
  G --> H["impact/N.json and impact/N.md"]
  H --> I["agent:adorno: drop unsourced claims, write comment"]
  I --> J{"Mode comment and post allowed?"}
  J -->|"yes"| K["pr-comment owner/repo#N"]
  J -->|"no"| L["Reports stay in run folder"]
  K --> M["Final report table + regressions"]
  L --> M
  E --> M
  M --> N["run-end"]
```

## workflow:pr:open

```mermaid
flowchart TD
  A["Called by workflow:pr:ship: owner/repo, branch, optional .agent-run folder (alone: run workflow:pr:ship)"] --> C["Local checks: branch_pattern, diff vs base, commits, tests, lint, typecheck"]
  C -->|"fail"| X["Stop and report"]
  C -->|"ok"| G{"Verdict clean and proof complete? (tests.log; qa-check.json ok and no refused in verdict.md, when ship ran qa-check)"}
  G -->|"yes"| H["agent:adorno: title + description (What / How / mermaid / Verification / Shortcuts / Sources / Proof)"]
  G -->|"no: cap reached or proof missing"| GH["Proof missing lines, then the red and orange points, head the description"]
  GH --> H
  H --> K["git-push owner/repo branch (no checkpoint)"]
  K --> L["pr-open --attach qa media: ready for review if clean, --draft otherwise"]
  L --> NS{"agent-run folder given?"}
  NS -->|"yes"| NP["adorno-notion-sync pr_opened --pr-url: properties + PR link comment"]
  NS -->|"no"| M["Return PR URL, ready or draft, suggest workflow:pr:watch"]
  NP --> M
```

## workflow:pr:ship

```mermaid
flowchart TD
  A["Called last by every workflow that touched code: owner/repo, branch"] --> B["Reuse the caller's run (L3; L2: push only)"]
  B --> C["repo-conf: commit_skill, pr_skill"]
  C --> D{"Uncommitted changes?"}
  D -->|"yes"| E["commit_skill (default adorno-commit), hooks run"]
  D -->|"no"| F{"Anything ahead of origin?"}
  E --> G["pr-status: PR of this branch?"]
  F -->|"no"| X["Nothing to ship: say so"]
  F -->|"yes"| G
  G --> RP["pr-areas, then review-panel: one run per reviewer, per panel entry when a review panel is set"]
  RP --> R["Reviewers in parallel (a runner entry: review-run in the background) into reviews/agent[@model].json (a failed run: one retry, then a failed marker), review-merge --expect, agent:adorno checks code rules and the request (spec, issue)"]
  R --> CM{"complete: false?"}
  CM -->|"yes"| MR["Not clean: draft, Missing review: first in the description and status.md"]
  CM -->|"no"| V{"Red or orange left?"}
  MR --> V
  V -->|"yes, under 2 rounds"| FX["pr-areas --files: by_area fix or perf of the file (nit, test: fallbacks), commit_skill commits"]
  FX --> SR["Self-review of the fixer: one pass, section copied into status.md"]
  SR --> RP
  V -->|"no"| DP["Depth from spec QA (smoke, standard, deep); a red or orange front finding raises it to deep, said in status.md"]
  DP --> E2["Repo has e2e: impacted specs (areas e2e, then spec files touched; full if empty or deep) into qa/e2e.log; red spec: fix of its area, 2 rounds; a fail or skip mark added on the branch: Proof missing"]
  E2 --> PF["Proof in qa/: tests.log always; from standard, journeys recorded by workflow (Playwright, never a terminal; none if no screen reaches the path): fix and refactor before/after, feature final; deep adds states, roles, -mobile journeys, axe in observed"]
  V -->|"cap reached"| DR["No PR yet: draft, open points first; PR open: not pushed; status.md"]
  PF --> QC["qa-check (issue:fix, feature:build, feature:refactor or visible change; --spec when the run has spec.md or diagnosis.md) into qa/qa-check.json"]
  QC --> AD["agent:adorno: No interface claims, frames at scene changes into qa/verdict.md, deep: -mobile twin and axe; secrets on 1 frame per second of the whole video"]
  AD -->|"exit 0 and no refused"| OK["Clean: ready for review"]
  AD -->|"gap, exit 2 (video check unavailable), refused or e2e red: Proof missing"| DR
  OK --> P{"PR open?"}
  DR --> P
  P -->|"no"| H["pr_skill (default workflow:pr:open), proof attached"]
  P -->|"yes"| I["pr-push, pr-edit --attach if the scope moved or new proof"]
  H --> RD["Still a draft while clean: pr-ready"]
  I --> RD
  RD --> AP["after-pr plan: repo skills of after_pr for this run's workflow (needs, dry_run, unattended)"]
  AP --> J["Report: commits, rounds, PR URL, ready or draft, after_pr skills"]
  K["Repo skill pushes or runs gh pr create, edit or ready itself"] -.->|"guard: allow inside the run, at its level"| H
  K -.-> I
  J --> L["A refusal (exit 4 or 5, guard deny): reported, never worked around"]
```

## workflow:pr:review

```mermaid
flowchart TD
  A["Input: owner/repo#N, --mode, --post blocking|all"] --> B["run-begin L3"]
  B --> C{"PR closed, draft, or pendingReview?"}
  C -->|"yes"| X["Stop and say so"]
  C -->|"no"| D["pr-workspace + pr-diff"]
  D --> E["pr-areas: areas and review agents"]
  E --> F{"review_checks and not untrusted?"}
  F -->|"lint or full"| G["Local checks into checks.log"]
  F -->|"none"| H["Specialists in parallel"]
  G --> H
  H --> HP["review-panel: runs per reviewer, per panel entry when a review panel is set"]
  HP --> I["reviews/agent[@model].json (a runner entry: review-run in the background, its own retry and marker), a failed run rerun once then a failed marker"]
  I --> J["review-merge --expect: review.json (raised_by, runs, complete)"]
  J --> K["agent:adorno with --mode and --post: recheck, max 8 inline comments (situation 2)"]
  K -->|"consult requests"| L["Run specialists, recall adorno once"]
  L --> K
  K --> M["review-final.json, review-notes.md, review-decisions.json (summary, a decision per finding)"]
  M --> PB{"--post blocking and no comment (no red kept)?"}
  PB -->|"yes"| NB["Nothing posted (no blocker): body stays a local draft"]
  PB -->|"no"| N{"Mode"}
  N -->|"report"| O["Nothing published"]
  N -->|"pending"| P["pr-review-submit without event (+ --post blocking) > review-posted.json"]
  N -->|"auto"| Q["pr-review-submit with event (+ --post blocking) > review-posted.json"]
  O --> AN["review-analysis build: analysis.json"]
  NB --> AN
  P --> AN
  Q --> AN
  AN -->|"exit 1, once (each failed build counted; the 3rd at this head records it, no analysis.json)"| K
  AN -->|"recorded: head analyzed (analyzedHead)"| S["run-end: usage.json"]
  AN -->|"recorded: false, a post failed (1st or 2nd time at this head; the 3rd is recorded)"| S
  S --> MO["review-analysis models: agents' models from usage.json and the journal, unknown when not linked"]
  MO --> HO{"A store_pr_analysis tool in the session, listed or loaded by its exact name?"}
  HO -->|"yes"| HS["One call with the path: stored key, or refusal quoted"]
  HO -->|"no"| HK["Skipped (no tool): the path in the report"]
  HS --> R["Final report"]
  HK --> R
```

## workflow:pr:status

```mermaid
flowchart TD
  A["Input: optional owner/repo"] --> B["pr-status (read-only, no run)"]
  B --> C["Table sorted by urgency: ci-red, changes-requested, unresolved-threads, conflicts, waiting-review, ci-running, draft, ready"]
  C --> D["One ready-to-run command per action"]
  B --> E["Unregistered repos listed apart, no action"]
```

## workflow:pr:watch

```mermaid
flowchart TD
  A["Input: owner/repo#N, --mode, --rounds 5"] --> B["run-begin L3"]
  B --> C["pr-status: line of the PR"]
  C --> D{"blocker"}
  D -->|"ci-red"| E["workflow:ci:red"]
  D -->|"changes-requested or unresolved-threads"| F["workflow:review:received"]
  D -->|"ci-running"| G["ci-wait"]
  D -->|"conflicts"| X["Stop: user decides the rebase"]
  D -->|"waiting-review"| Y["Stop"]
  D -->|"ready"| Z["Checkpoint 2: link and summary, merge is the user's"]
  E --> H{"Anything moved and rounds left?"}
  F --> H
  G --> H
  H -->|"yes"| C
  H -->|"no"| Y
  Z --> W["run-end"]
  X --> W
  Y --> W
```
