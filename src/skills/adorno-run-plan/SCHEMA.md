# `adorno-run-plan`

```mermaid
flowchart TD
  T["Trigger: workflow:feature:build unrolls a run-plan.yaml from agent:core:router"] --> RD["Read run-plan.yaml and spec.md; level = the run's, never widened"]
  RD --> CK{"state.json?"}
  CK -->|"absent"| ST["plan-next: inspect ready, waiting and skipped"]
  CK -->|"present"| RS{"run-resume"}
  RS -->|"refused"| NO["Report reason and stop"]
  RS -->|"next"| RC["Check interrupted steps and recorded effects"] --> ST
  RS -->|"complete"| OUT
  ST -->|"ready"| BG{"run-budget id: non-zero exit?"}
  ST -->|"done"| OUT
  ST -->|"waiting only"| NO
  BG -->|"no"| P{"Several ready or parallel group?"}
  BG -->|"yes"| BS["Stop: status.md opens with Stopped: budget, run-end id stopped"]
  P -->|"yes"| PA["Start the agents in the same turn"]
  P -->|"no"| SA["Delegate to the named agent with only its input"]
  PA --> RV
  SA --> RV{"Review step?"}
  RV -->|"yes"| RP["review-panel: one run per reviewer, per panel entry when a panel is set"]
  RP --> RR["Reviewers in the same turn write reviews/agent[@model].json; a runner entry goes through review-run in the background; a failed run is rerun once, then a failed marker"]
  RR --> MG["review-merge --expect panel.json reviews/"]
  RV -->|"no"| LP{"Loop evaluator: tests?"}
  VD{"Verdict"}
  VD -->|"block"| ESC["Stop the loop, escalate"]
  VD -->|"fix"| BF{"run-budget before the round: non-zero exit?"}
  BF -->|"yes"| BS
  BF -->|"no"| FX["fix_with: same_agent fixes the findings, capped by max"]
  MG --> CP{"complete: false?"}
  CP -->|"yes"| MS["A reviewer has no valid review: not clean, Missing review in status.md"]
  MS --> VD
  CP -->|"no"| VD
  VD -->|"pass"| UP
  FX --> RP
  LP -->|"failing"| BL{"run-budget before the round: non-zero exit?"}
  BL -->|"yes"| BS
  BL -->|"no"| RT["Send failing test/lint output back, up to max"]
  RT --> LP
  LP -->|"green"| UP["Update status.md: step, result, rounds, next action"]
  ESC --> IN["Spec disputed: back to agent:core:intake. Cap reached, missing right, unregistered repo: stop"]
  UP --> MK["run-mark: record facts and step outcomes"] --> ST
  OUT["Output: status.md and a five-line report including failures"]
  IN --> OUT
  BS --> OUT
```
