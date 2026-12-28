# `workflow:profile:*`

## `workflow:profile:learn`

```mermaid
flowchart TD
  IN["Input: --all, --kind, --key, --review, decisions block"]
  LS["adorno-learn/scripts/learn-list --ready --by-file (or --key K)"]
  EM{"Pending points?"}
  END1["Say so, end"]
  SRC["adorno-setup/scripts/adorno-source -> personal layer; memory mode: memory-sync pull"]
  RD["Read target file: profile references, voice.md or 20-owner.md"]
  PR["One diff per target file: every point labelled with key, evidence, count; contradiction with both versions"]
  DB["Decisions block: bad first line refuses it (normal flow); check lines (ends only with no point and no rule line left), report malformed, unknown, doubled; pre-fill choices, rule tags as findings"]
  CF{"One confirmation after all diffs (--unattended: stop, diffs are the report)"}
  CH{"Owner decides"}
  RM["Removed point, on its own: rephrase, later or reject"]
  RF["Rephrase: owner dictates, new diff"]
  WR["Write in personal layer only"]
  LR["learn-rules --dir personal layer references: id of the rule each point landed in"]
  LD["learn-decide key accepted --landed id or file stem"]
  LD2["learn-decide key rejected or later"]
  AP["bin/kit check, then bin/kit install --global"]
  SV["Memory mode, something written: adorno-memory/scripts/profile-save commits those files in the vault and pushes"]
  RP["Report: what changed, file by file"]
  IN --> LS --> EM
  EM -->|"no"| END1
  EM -->|"yes"| SRC --> RD --> PR --> CH
  IN -->|"decisions block"| DB --> PR
  PR -->|"block"| CF -->|"yes"| WR
  CF -->|"any other answer"| PR
  CH -->|"remove points"| RM
  CH -->|"accept all, or the rest"| WR --> LR --> LD --> AP
  RM -->|"rephrase"| RF --> WR
  RM -->|"reject / later"| LD2 --> AP
  AP --> SV --> RP
  RV["--review: learn-purge, then reread whole profile"]
  FD["Findings: duplicates, contradictions, removals, 20-owner.md length"]
  RVP["One point at a time: accept, rephrase, later, reject"]
  IN -->|"--review"| RV --> SRC
  RD -->|"--review"| FD --> RVP -->|"write what is accepted, learn-decide"| AP
