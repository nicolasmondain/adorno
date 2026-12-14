# `workflow:spec:*`

## `workflow:spec:new`

```mermaid
flowchart TD
  IN["Input: idea, clear prompt, links, plan file or pasted plan, optional owner/repo and --mode"]
  RP["Resolve repo (repo-conf); create .agent-run/date-slug/; write request.md with the file tool"]
  UN{"Repo declared?"}
  ON["Offer workflow:repo:onboard"]
  SR["request.md on stdin -> adorno-inputs/scripts/input-refs -> refs.json, source.md"]
  MD{"Mode"}
  DI["discuss: one question at a time"]
  CO["confirm: spec written directly, each point Blocking or Assumption; only the blocking points are asked"]
  IT["agent:core:intake challenges, writes spec.md: Blocking, Assumptions, Gate"]
  CP{"Checkpoint 1, challenge gate: Blocking is none?"}
  AC["Auto-continue: Gate auto-continued, one message, no question"]
  WA["Wait: blocking points with recommended answers, then Gate waited"]
  FX["Corrections: agent updates spec"]
  US["Unattended or watch: real stop point, item skipped, reason at the top of the report"]
  OUT["Return run folder + next command"]
  FB["workflow:feature:build folder"]
  FR["workflow:feature:refactor folder"]
  IF["workflow:issue:fix folder"]
  IN --> RP --> UN
  UN -->|"no"| ON
  UN -->|"yes"| SR --> MD
  MD -->|"idea, no sources"| DI --> IT
  MD -->|"source.md or clear request"| CO --> IT
  IT --> CP
  CP -->|"yes, attended"| AC --> OUT
  CP -->|"no"| WA
  CP -->|"unattended or watch"| US
  WA -->|"corrections"| FX --> CP
  WA -->|"all answered"| OUT
  OUT --> FB
  OUT --> FR
  OUT --> IF
