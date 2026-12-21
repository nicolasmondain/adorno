# `agent:core:*`

## `agent:core:analyst`

```mermaid
flowchart TD
  A["Slack thread or Notion doc (workflow:slack:mentions, slack:watch, notion:assigned)"] --> B["Read everything: full thread or doc with properties and comments"]
  B --> C["Restate the problem in one sentence"]
  C --> D["Locate repo: watch-conf channel-repos, repo-conf context"]
  D --> E["Look for evidence, read-only"]
  E --> E1["Code file:line"]
  E --> E2["GitHub PRs, issues, commits"]
  E --> E3["Logs and metrics via connectors"]
  E --> E4["Related Slack and Notion"]
  E1 --> F["Conclude: ranked causes with confidence, unknowns, next step"]
  E2 --> F
  E3 --> F
  E4 --> F
  F --> G["analysis.md in .agent-run/id"]
  G --> H["Owner, then agent:adorno drafts a reply if needed"]
```

## `agent:core:intake`

```mermaid
flowchart TD
  A["request.md + source.md from adorno-inputs, mode discuss or confirm"] --> B["Read repo: AGENTS.md, CONSTRAINTS.md, repo-conf, source.md"]
  B --> C{"Mode?"}
  C -->|"discuss"| D["Challenge one question at a time (interview-me, idea-refine), stop at testable criteria or 5 questions"]
  C -->|"confirm"| E["Write spec directly, class each point Blocking or Assumption; ask only the blocking points"]
  D --> F["Write spec.md (spec-driven-development)"]
  E --> F
  F --> G{"Plan in request.md or source.md?"}
  G -->|"yes"| H["Copy into spec.md Provided plan and challenge it against code"]
  G -->|"no"| I["Class each point Blocking or Assumption; Gate line pending at min(L3, max_level)"]
  H --> I
  I --> J["Summary of 10 lines max, Blocking, Assumptions"]
  J --> K{"Challenge gate: Blocking is none?"}
  K -->|"yes: auto-continue"| L["Next: agent:core:router"]
  K -->|"no: wait for answers, re-evaluate"| D
```

## `agent:core:planner`

```mermaid
flowchart TD
  A["Validated spec.md + code"] --> B["Re-read spec, spot contracts to set first (api-and-interface-design)"]
  B --> C{"Provided plan in spec?"}
  C -->|"yes"| D["Follow it: keep order, choices, names"]
  C -->|"no"| E["Design the order"]
  D --> F["Split into vertical slices under ~150 diff lines, repo stays green"]
  E --> F
  F --> G["Per slice: goal, files, acceptance test, build agent from pr-areas --files"]
  G --> H{"UI-visible slice?"}
  H -->|"yes"| I["Add the qa agent of pr-areas"]
  H -->|"no"| J["Mark parallel slices and dependencies"]
  I --> J
  J --> K{"Deviation from provided plan?"}
  K -->|"yes"| L["Flag in plan.md Deviations from the provided plan"]
  K -->|"no"| M["plan.md: table + risks"]
  L --> Z{"Blocking deviation (B1 to B4)?"}
  Z -->|"yes: stop before any slice"| ZS["Blocking points with recommended answers"]
  Z -->|"no: assumption, copied into status.md"| M
```

## `agent:core:router`

```mermaid
flowchart TD
  A["Validated spec"] --> B{"A script suffices?"}
  B -->|"yes"| N["No agent"]
  B -->|"no"| C{"One agent suffices?"}
  C -->|"yes"| O["One agent, no workflow"]
  C -->|"no"| D{"Steps depend on each other?"}
  D -->|"yes"| P["Sequential (default)"]
  D -->|"no"| E{"Independent subtasks or several viewpoints?"}
  E -->|"yes"| Q["Parallel, merge rule written first"]
  E -->|"no"| F{"Measurable criterion, weak first draft?"}
  F -->|"yes"| R["Evaluator-optimizer, capped rounds"]
  F -->|"no"| P
  P --> G["Choose agents: family by commit type; reviewers from pr-areas on the real diff"]
  Q --> G
  R --> G
  G --> H["run-plan.yaml: pattern, steps, permissions, budget, gates"]
  H --> I["Level never above the spec's"]
```

## `agent:core:triage`

```mermaid
flowchart TD
  Q["Day queue, repo context and priorities"] --> R["triage.json: ordered indices, workflows and reasons. Stop"]
  A["PR feedback: threads, comments, review summaries"] --> B{"needsReply?"}
  B -->|"false"| X["Skip"]
  B -->|"true"| C["Categorize: fix, perf, nit, test, question, disagree, scope, done"]
  C --> D["Area via pr-areas on the PR diff"]
  D --> E["Consult list: review of the area, from pr-areas"]
  E --> F["Likely fixer: by_area fix or perf, fallbacks nit or test, or none"]
  F --> G["triage.json: id, kind, category, area, consult, fixer, summary"]
  G --> H["agent:adorno decides and replies"]
  D --> J{"pr-areas exit code 3, 4 or 5?"}
  J -->|"yes"| K["Stop and report"]
```
