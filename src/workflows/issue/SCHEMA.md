# `workflow:issue:*`

## `workflow:issue:fix`

```mermaid
flowchart TD
  IN["Input: owner/repo#N, links, description, optional plan or fix (file, pasted, Notion) or .agent-run folder"]
  SRC{"Kind of report"}
  IF["issue-fetch -> issue.json"]
  IR["request.md on stdin -> input-refs -> refs.json, source.md"]
  SP["Validated spec.md"]
  DS["Description + repo"]
  INV["agent:fix:investigate reproduces, checks a provided plan or fix, writes diagnosis.md: nature bug or perf, area, Gate, Blocking, Assumptions"]
  REP{"Reproduced?"}
  DR["Draft reply asking for missing info - never posted, stop"]
  CP1{"Checkpoint 1, challenge gate: any blocking point?"}
  WA["Wait: blocking points with recommended answers, then go on without a second yes"]
  US["Unattended or watch: real stop point, item skipped, reason at the top of the report"]
  RB["run-begin --mode auto --level of diagnosis.md Gate"]
  NS["adorno-notion-sync start - Notion spec page properties"]
  BV["Branch fix/n-slug, before any change: qa agent records the bug - qa/journeys.md, qa/before-journey (repo e2e: committed spec marked expected-to-fail, run against the before worktree; smoke: nothing; no screen: No interface line)"]
  PT["pr-areas by_area fix (bug) or perf of the area - red test, fix, green suite"]
  RV["workflow:pr:ship review loop: area reviewers (a review panel when set) + agent:adorno vs the diagnosis"]
  BL{"red or orange?"}
  PO["Same journey on the last commit without the error - qa/after-journey (repo e2e: the spec unmarked, green); qa-check; pr_skill with the run folder: PR ready for review once clean and the proof complete (draft at the cap or Proof missing), Fixes #N if issue"]
  PW["workflow:pr:watch"]
  RE["run-end id - always"]
  IN --> SRC
  SRC -->|"issue"| IF --> INV
  SRC -->|"links or file"| IR --> INV
  SRC -->|"spec folder"| SP --> INV
  SRC -->|"description"| DS --> INV
  INV --> REP
  REP -->|"no"| DR
  REP -->|"yes"| CP1
  CP1 -->|"none, attended: auto-continue"| RB
  CP1 -->|"blocking point: wait for answers"| WA --> RB
  CP1 -->|"unattended or watch"| US
  RB --> NS --> BV --> PT --> RV --> BL
  BL -->|"yes, max 2 rounds"| PT
  BL -->|"no"| PO --> PW --> RE
