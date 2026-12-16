# `agent:test:*`

## `agent:test:e2e`

```mermaid
flowchart TD
  IN["Front feature to verify, UI bug to reproduce, or visual proof of a fix"]
  TL{"Tool available?"}
  TL -->|"playwright-cli"| T1["playwright-cli: screenshots, WebM video, traces"]
  TL -->|"else webapp-testing"| T2["Python Playwright: screenshots, console logs, video via record_video_dir"]
  TL -->|"neither"| SAY["Say so, do not install without approval"]
  T1 --> APP["Start local app on explicit free port"]
  T2 --> APP
  IN --> JR["journeys.md: id, Criterion, Data, Steps, Expected"]
  JR --> E2E{"Repo has an e2e command?"}
  E2E -->|"yes"| CT["Committed e2e test, test(e2e) commits; a fix: marked expected to fail, then unmarked"]
  CT --> RUN
  E2E -->|"no, or the suite cannot reach it"| TL
  APP --> RUN["Run journey: role or accessible-text selectors, no fixed wait"]
  T1 -.->|"exploratory"| XP["1280x800, --cursor, a chapter per step, actions shown; Exploratory line in qa.md"]
  IN -.->|"no screen reaches the path"| NV["No video: No interface in qa.md, proof is tests.log"]
  RUN --> EV["Evidence in .agent-run/id/qa/: screenshot per key step, video with video on, trace on failure"]
  EV --> QA["qa.md: a row per recording, facts only: journey, moment, sha, file, expected, observed, assertions, console errors"]
  QA --> STOP["Stop the app"]
  STOP --> CK["pr:ship step 5: qa-check, then agent:adorno judges the frames into qa/verdict.md"]
  CK --> PR["Evidence goes in the PR, no personal data or secret visible"]
```

## `agent:test:unit`

```mermaid
flowchart TD
  IN["Review thread classified test, or gap listed by review:tests"] --> FW["Use framework and helpers already in the repo"]
  FW --> RISK["Cover risky branches first: empty/null, bounds, errors, money, dates"]
  RISK --> W["Write tests: one behavior each, descriptive name, no flaky wait/time/order/network"]
  W --> MUT["Invert a condition in the code: test must go red"]
  MUT --> RES{"Test fails?"}
  RES -->|"no"| W
  RES -->|"yes"| RST["Restore the code"]
  RST --> CM["Commit test(module), code under test untouched"]
  W -.-> BUG{"Test reveals a bug?"}
  BUG -->|"yes"| XF["Mark expected-fail or do not commit; flag for agent:fix:investigate"]
```
