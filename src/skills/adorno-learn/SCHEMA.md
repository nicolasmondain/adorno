# `adorno-learn`

```mermaid
flowchart TD
  T["Trigger: owner corrects, overrides a verdict, rewrites a draft, states a preference, repeats a choice"] --> SG{"Signal?"}
  SG -->|"one-off constraint, repo rule, third person"| NO["Not a signal, ignore"]
  SG -->|"yes"| KD["Classify: tech, code, product, process, voice, personality"]
  KD --> ST{"Strength"}
  ST -->|"said or overridden or edited draft"| EX["explicit"]
  ST -->|"repeated choice"| IN["inferred, proposed only when seen twice"]
  EX --> LL["scripts/learn-list --all: reuse the key if it exists"]
  IN --> LL
  LL --> LN["scripts/learn-note --key --kind --target --observation --proposal --evidence"]
  LN --> STA["State: ~/.adorno/learn/candidates.json"]
  END1["End of a run (last step of agent:adorno)"] --> RD["scripts/learn-list --ready"]
  STA --> RD
  RD --> ONE["One line in the report: N of your M rules applied (learn-rules), points ready to validate"]
  ONE --> WF["workflow:profile:learn (/adorno-profile-learn)"]
  WF --> BF["scripts/learn-list --ready --by-file: one diff per target file"]
  WF -->|"--key K"| KY["scripts/learn-list --key K: that one point"] --> BF
  DBL["decisions block pasted (viewer Copy decisions)"] --> WF
  BF --> LD["scripts/learn-decide KEY accepted, rejected or later"]
  LD --> PF["Owner-validated change applied to the profile"]
  PF -->|"accepted"| LDL["learn-rules on the written file, then learn-decide KEY accepted --landed file#rule or file stem"]
  LDL --> STA
  RV["workflow:profile:learn --review (quarterly)"] --> PG["scripts/learn-purge: weak signals over 90 days deleted, stale later listed"]
  PG --> STA
  PG --> WF
  PRO["adorno-profile/references/*.md (or --dir)"] --> LR["scripts/learn-rules: top-level items, id file#slug of the bold lead, fallback: first 6 words"]
  LR -->|"profile present"| IDS["JSON: id, file, line, lead, fallback"]
  LR -->|"no folder"| NP["Exit 3, [] and one line: adorno-setup (mode profile)"]
  JR["Run journals ~/.adorno/runs (or --runs), each read once"] --> LU["scripts/learn-usage"]
  PRO --> LU
  AM["Auto-memory ~/.claude/projects/*/memory (or --memory), links not followed"] --> LU
  LU --> US["JSON: window, rules loaded (count) and cited by run and agent, files loaded by run and agent, unknown, never_cited (flag only)"]
```
