# `workflow:feature:*`

## `workflow:feature:build`

```mermaid
flowchart TD
  IN["Input: request, links, plan file or .agent-run folder"]
  RB["run-begin --mode auto --level of spec.md Gate"]
  SPEC{"An .agent-run folder? spec.md Gate"}
  SN["workflow:spec:new - intake challenges the request and the provided plan"]
  CG{"Checkpoint 1, challenge gate: any blocking point?"}
  WA["Wait: blocking points with recommended answers, then go on without a second yes"]
  US["Unattended or watch: real stop point, item skipped, reason at the top of the report"]
  NS["adorno-notion-sync start - Notion spec page properties"]
  RT["agent:core:router writes run-plan.yaml"]
  PL["agent:core:planner writes plan.md - a blocking deviation from a provided plan stops the run"]
  subgraph BUILD["Run plan on branch type/slug (adorno-run-plan)"]
    SL["pr-areas build agent of each slice - test loop, 3 rounds"]
    SR["Self-review of the builder: one pass, fixes in its own commit, section copied into status.md"]
    QA["pr-areas qa agent - screenshots and video for visible slices"]
    RV["pr-areas, then review-panel on the slice diff: its review agents in parallel, once per panel entry when a review panel is set; review-merge --expect"]
    FX["Fix loop: by_area fix or perf of each file - 2 rounds"]
  end
  PO["workflow:pr:ship with the spec folder - commit_skill, review loop, final video of the feature, pr_skill, without asking"]
  PW["workflow:pr:watch until ready"]
  CP3["Checkpoint 2: merge by the user"]
  ST["status.md: where, why, how to resume"]
  RE["run-end id - always"]
  IN --> SPEC
  SPEC -->|"no folder"| SN --> CG
  SPEC -->|"pending"| CG
  SPEC -->|"no Gate: intake adds Gate, Blocking, Assumptions"| CG
  CG -->|"none, attended: auto-continue"| RB
  CG -->|"blocking point: wait for answers"| WA --> RB
  CG -->|"unattended or watch"| US
  SPEC -->|"auto-continued or waited answered"| RB
  RB --> NS --> RT
  RT --> PL --> SL --> SR --> QA --> RV
  RV -->|"blocker or major"| FX --> RV
  RV -->|"pass"| PO --> PW --> CP3 --> RE
  FX -->|"cap reached"| ST --> RE
  SL -->|"cap, missing permission, spec escalation"| ST
```

## `workflow:feature:refactor`

```mermaid
flowchart TD
  IN["Input: request, links, plan file or .agent-run folder"]
  RB["run-begin --mode auto --level of spec.md Gate"]
  SPEC{"An .agent-run folder? spec.md Gate"}
  SN["workflow:spec:new - intake writes Why, Perimeter, Invariants, Measures"]
  CG{"Checkpoint 1, challenge gate: any blocking point?"}
  WA["Wait: blocking points with recommended answers, then go on without a second yes"]
  US["Unattended or watch: real stop point, item skipped, reason at the top of the report"]
  BH{"New or changed behavior?"}
  NS["adorno-notion-sync start - Notion spec page properties"]
  BG{"Base green: test, lint, typecheck?"}
  BL["Baseline on refactor/slug: JUnit report, measures before"]
  CT["Characterization tests in test: commits - pr-areas qa or fallbacks.test, 3 rounds"]
  BS["Baseline again on HEAD - baseline/sha"]
  BV["Videos before: screens that reach the perimeter, on the baseline - qa/journeys.md, qa/before-journey"]
  PL["agent:core:planner writes plan.md - the session writes run-plan.yaml"]
  subgraph SLICES["Run plan, per slice (adorno-run-plan)"]
    SL["refactor:simplify or refactor:structure - one transformation per commit"]
    GT{"Tests with JUnit, then refactor-gate passes?"}
    RV["pr-areas, then review-panel on the slice diff: its review agents in parallel, once per panel entry when a review panel is set; review-merge --expect"]
    FX["Fix loop: by_area fix or perf of each file - 2 rounds, same gate"]
  end
  FG["refactor-gate on the whole branch - qa/refactor-gate.json, measures after"]
  PO["workflow:pr:ship with the run folder - videos after, same journeys, Behavior preserved in the PR"]
  PW["workflow:pr:watch until ready"]
  CP3["Checkpoint 2: merge by the user"]
  IT["Back to agent:core:intake - status.md proposes /adorno-feature-build"]
  ST["status.md: where, why, how to resume"]
  RE["run-end id - always"]
  IN --> SPEC
  SPEC -->|"no folder"| SN --> CG
  SPEC -->|"pending"| CG
  SPEC -->|"no Gate: intake adds Gate, Blocking, Assumptions"| CG
  CG -->|"none, attended: auto-continue"| RB
  CG -->|"blocking point: wait for answers"| WA --> RB
  CG -->|"unattended or watch"| US
  SPEC -->|"auto-continued or waited answered"| RB
  RB --> BH
  BH -->|"yes"| ST
  BH -->|"no"| NS --> BG
  BG -->|"no"| ST
  BG -->|"yes"| BL --> CT --> BS --> BV --> PL --> SL --> GT
  GT -->|"refused, under the cap"| SL
  GT -->|"cap, behavior or API change needed"| IT --> ST
  GT -->|"pass"| RV
  RV -->|"blocker or major"| FX --> RV
  RV -->|"pass"| FG --> PO --> PW --> CP3 --> RE
  FX -->|"cap reached"| ST --> RE
```
