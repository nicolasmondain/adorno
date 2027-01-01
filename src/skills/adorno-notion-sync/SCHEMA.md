# `adorno-notion-sync`

```mermaid
flowchart TD
  T["Trigger: start (after checkpoint 1 of workflow:feature:build, workflow:issue:fix) or pr_opened (workflow:pr:open)"] --> P["adorno-github/scripts/notion-step plan STEP RUN_DIR owner/repo"]
  P --> SK{"skip?"}
  SK -->|"start without notion_spec.start, no Notion page in refs.json, already done"| R1["One line in the report, stop"]
  SK -->|"no"| MC{"Notion connector connected?"}
  MC -->|"no"| R1
  MC -->|"yes"| F["notion-fetch the page"]
  F --> CK{"Every property exists, every select or status value is an option?"}
  CK -->|"no"| R2["No property written, done not recorded, report property and allowed values"]
  CK -->|"yes"| MP["Map values to the connector format (date, checkbox, number, userDefined)"]
  MP --> DR{"dry_run?"}
  R2 --> C
  DR -->|"yes, report or L0 run"| R3["Show the payload, do not call"]
  DR -->|"no"| U["notion-update-page update_properties, only those properties"]
  U --> C{"pr_opened: comment already there, exact text?"}
  C -->|"no"| CC["notion-create-comment: PR opened: PR URL"]
  C -->|"yes, or start"| OK{"Success?"}
  CC --> OK
  OK -->|"yes"| D["notion-step done STEP RUN_DIR"]
  OK -->|"no"| E["Error in status.md and the final report, the workflow goes on"]
```
