# `adorno-memory`

```mermaid
flowchart TD
  S["memory-sync pull"] --> B{"Configured branch checked out?"}
  B -->|no| E["Refuse, exit 3"]
  B -->|yes| F["Fetch origin, fast-forward only"]
  F -->|blocked| L["Report reason once, use files on disk"]
  F -->|success| U["Vault up to date"]
  R["repo-recall"] --> V{"Repo memory available?"}
  C["repo-check"] --> V
  V -->|no| M["Null memory or empty checks"]
  V -->|recall| A["Collect principles and architecture paths"]
  A --> N["Match rules and decisions by paths or tags, broad folders ignored"]
  N --> Q["Replace superseded decisions, flag stale rules"]
  Q --> O["Rank by path, rarest tag, then sightings. Cap groups and flag revisits"]
  V -->|checks| P["Read every checklist item and radar line"]
  P --> J["JSON for the caller"]
  O --> J
```
