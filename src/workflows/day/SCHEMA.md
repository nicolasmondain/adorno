# `workflow:day:triage`

```mermaid
flowchart TD
  A["Read GitHub, configured Slack mentions and Notion assignments"] --> B["Filter seen IDs, combine feedback and CI into queue.json"]
  B --> C{"Run with zero budget?"}
  C -->|yes| S["Skip every remaining item for budget"]
  C -->|no| D["core:triage ranks indexed rows and explains each choice"]
  D --> E{"day-plan validates triage.json"}
  E -->|invalid| F["Stop before dispatch"]
  E -->|report| G["Ranked table only"]
  E -->|run| H{"Next eligible item?"}
  H -->|skip| I["Record reason"] --> H
  H -->|yes| J["One scoped child with its own grants and run-end"]
  J --> K{"Budget available after child usage?"}
  K -->|yes| H
  K -->|no or unknown under cap| S
  H -->|finished| L["Needs you, Done, Skipped"]
  S --> L
```
