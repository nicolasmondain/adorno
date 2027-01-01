# `adorno-run-plan`

```mermaid
flowchart TD
  SESSION["Owning session, active run and validated spec"] --> CHECK{"Checkpoint?"}
  CHECK -->|yes| RESUME["run-resume, inspect interrupted work"]
  RESUME -->|valid| RUN
  CHECK -->|no| RUN["run-exec"]
  RUN --> GRAPH{"Plan exists?"}
  GRAPH -->|no| ROUTE["Check budget, call router or hand back to session, validate YAML"]
  ROUTE --> NEXT
  GRAPH -->|yes| NEXT["plan-next scheduler"]
  NEXT -->|done| OUT["Report outcomes, skipped steps and costs"]
  NEXT -->|waiting| HOLD["Inspect missing inputs or interrupted work"]
  NEXT -->|ready| ALLOWED{"Read-only and supported here?"}
  ALLOWED -->|no| MANUAL["needs-session, inspect the step, run within its cap and mark"]
  MANUAL --> RUN
  ALLOWED -->|yes| BUDGET{"run-budget before each batch"}
  BUDGET -->|stop| STOP["Write budget reason, session closes run"]
  BUDGET -->|ok| EXEC["Bounded batch, restricted CLI or known script"]
  EXEC -->|review| PANEL["review-panel, native or configured review-run, one retry"]
  PANEL --> MERGE["review-merge --expect"]
  MERGE -->|fix loop| MANUAL
  MERGE -->|blocked or incomplete| HOLD
  MERGE -->|pass| MARK
  EXEC -->|other| MARK["run-mark records output and status"]
  MARK --> NEXT
```
