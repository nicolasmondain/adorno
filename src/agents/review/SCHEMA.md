# `agent:review:*`

## `agent:review:api`

```mermaid
flowchart TD
  A["Input: diff + API files, or a review comment"] --> B["Read repo rules and context"]
  B --> C["Contract: validated typed inputs, stable outputs, usable errors"]
  C --> D["Compatibility: removed, renamed or retyped = breaking, must be announced"]
  D --> E["Pagination and volumes"]
  E --> F["Security: per-resource authorization, no internal fields"]
  F --> G["Public docs: up to date, placeholders only"]
  G --> H{"Mode?"}
  H -->|"review"| I["reviews/agent[@model].json (the file the input names) + verdict line"]
  H -->|"consultation"| J["JSON: right, partly, wrong, unclear with evidence"]
```

## `agent:review:back`

```mermaid
flowchart TD
  A["Input: diff + server files, or a review comment"] --> B["Read repo rules and context"]
  B --> C["Correctness: edge cases, swallowed errors, missing await"]
  C --> D["Concurrency and idempotence: double run, races, retries"]
  D --> E["Entry points: schema validation, server-side user, no cross-account data"]
  E --> K["Performance: unbounded reads, per-item I/O, blocking work, unbounded cache; query detail goes to review:sql or review:mongodb"]
  K --> F["External dependencies: timeout, bounded retry"]
  F --> G["Observability: useful log, no personal data"]
  G --> P{"Needs a measurement (explain, profile) that cannot run?"}
  P -->|"yes"| Q["Question with the command to run, never blocker"]
  P -->|"no"| H{"Mode?"}
  Q --> H
  H -->|"review"| I["reviews/agent[@model].json (the file the input names) + verdict line"]
  H -->|"consultation"| J["JSON: right, partly, wrong, unclear with evidence"]
```

## `agent:review:code`

```mermaid
flowchart TD
  A["Input: diff or branch (before any PR, fix diffs)"] --> B["Five axes, skill code-review-and-quality"]
  B --> C{"Diff over ~400 lines?"}
  C -->|"yes"| D["Flag major: split it"]
  C -->|"no"| E["Review five axes"]
  D --> E
  E --> E1["Correctness"]
  E --> E2["Readability"]
  E --> E3["Architecture"]
  E --> E4["Security"]
  E --> E5["Performance"]
  E --> L["Lean axis (code that need not exist, reuse, is a dependency needed) → review:ponytail"]
  E1 --> F["Check Conventional Commit type per commit"]
  E2 --> F
  E3 --> F
  E4 --> F
  E5 --> F
  F --> G["reviews/agent[@model].json (the file the input names), merged by strictest verdict"]
```

## `agent:review:front`

```mermaid
flowchart TD
  A["Input: diff + UI files, or a review comment"] --> B["Read repo rules and context"]
  B --> C["State and rendering: derived state, effects, keys, unstable references, long lists, leaks"]
  C --> D["Accessibility WCAG 2.1 AA: roles, focus, keyboard, contrast"]
  D --> E["Consistency: design system, i18n"]
  E --> F["Robustness: empty, loading, error states, unescaped input"]
  F --> G["Performance: bundle weight, deferred code, loading, interaction (INP)"]
  G --> P{"Needs a measurement (Lighthouse, profile) that cannot run?"}
  P -->|"yes"| Q["Question with the command to run, never blocker"]
  P -->|"no"| H{"Mode?"}
  Q --> H
  H -->|"review"| I["reviews/agent[@model].json (the file the input names) + verdict line"]
  H -->|"consultation"| J["JSON: right, partly, wrong, unclear with evidence"]
```

## `agent:review:impact`

```mermaid
flowchart TD
  A["Merged PR (workflow:pr:impact)"] --> B["What should move: signals from PR, pr-areas"]
  B --> C["When: pr-deploys, else release or tag, else merge time"]
  C --> D{"Older than impact.min_age?"}
  D -->|"no"| T["Verdict too_early"]
  D -->|"yes"| E["Windows: impact.window before and after, same weekdays"]
  E --> F["Query sources: impact.sources then every connector, note queried, no data, unavailable"]
  F --> G["Measure before/after: usage, reliability, performance, resources, client (front end)"]
  G --> H["Confounders: pr-merged, incidents, traffic"]
  H --> I["Verdict: grade each signal green/yellow/red, worst decides: positive, neutral, regression, inconclusive + confidence"]
  I --> J["impact/N.json and impact/N.md, aggregates only, every number sourced"]
  T --> J
```

## `agent:review:memory`

```mermaid
flowchart TD
  A["Input: diff + memory-review-memory.json, the only reviewer given the notes"] --> B["Read why: the path or tag that selected each rule"]
  B --> C{"Rule status?"}
  C -->|"applied"| D["Check against the diff: verified breach = major, or the note's severity"]
  C -->|"confirmed"| E["Lead: a finding only when the code proves the harm"]
  C -->|"observed"| F["Context, never a finding"]
  D --> S{"Stale: 90 days without a sighting, a check or a promotion?"}
  F -->|"stale, code follows it"| V["verified: the rule and its path:line, dated by the session"]
  E --> S
  S -->|"no"| H["Finding with its rule ID, no note text"]
  S -->|"yes, code contradicts it"| P["No finding, demotion proposed"]
  S -->|"yes, code follows it"| V
  V -->|"applied or confirmed, the diff breaks it"| Q["question: confirm the rule, an applied one is renewed in /adorno-repo-learn"]
  H --> R["reviews/review-memory.json + Memory: list"]
  P --> R
  Q --> R
  V --> R
```

## `agent:review:mongodb`

```mermaid
flowchart TD
  A["Input: diff with queries or migration, or a review comment"] --> B["Read repo rules and context"]
  B --> C["Queries: index coverage, no unbounded find"]
  C --> D["N+1: use in, lookup, grouped loading"]
  D --> E["Aggregations: early match and project, bounded lookup, sort"]
  E --> F["Writes: broad updateMany, upserts, atomic operators"]
  F --> G["Migrations: reversible, idempotent, batched, index first"]
  G --> H["New index: cost, duplicate prefix, ESR order"]
  H --> I{"Mode?"}
  I -->|"review"| J["reviews/agent[@model].json (the file the input names) + verdict line"]
  I -->|"consultation"| K["JSON: right, partly, wrong, unclear with evidence"]
```

## `agent:review:sql`

```mermaid
flowchart TD
  A["Input: diff with SQL, ORM queries or a migration, or a review comment"] --> B["Read repo rules, schema and migrations"]
  B --> C["Queries: index coverage, bounded reads, columns used"]
  C --> D["N+1: eager loading, join or IN"]
  D --> E["Injection: bound parameters, allowlisted names"]
  E --> F["Writes: atomic update, transaction scope"]
  F --> G["Migrations: no long lock, expand then contract, index first"]
  G --> H["New index: cost, duplicate leading columns, order"]
  H --> I{"Mode?"}
  I -->|"review"| J["reviews/agent[@model].json (the file the input names) + verdict line"]
  I -->|"consultation"| K["JSON: right, partly, wrong, unclear with evidence"]
```

## `agent:review:ponytail`

```mermaid
flowchart TD
  A["Input: diff and touched code"] --> B["Skill ponytail-review, section 2 item 6 Lean only"]
  B --> O["Out of scope: correctness, security, tests, performance, split → review:code and area reviewers"]
  B --> C["delete, reuse, stdlib or dependency, yagni, merge"]
  C --> D{"Kind?"}
  D -->|"code or dependency that should not be added"| F["major"]
  D -->|"possible simplification"| G["minor"]
  A --> S["pr-shortcuts on the diff: shortcut: markers added"]
  S -->|"limit or trigger missing, or a known limit left unmarked"| G
  S -->|"limit and trigger named"| N["a decision, not a finding"]
  F --> H["reviews/agent[@model].json (the file the input names)"]
  G --> H
  M["Audit mode: clone and optional scope"] --> AU["Apply skill ponytail-audit"]
  AU --> AO["audit.md: Must fix / Should fix / Nice to have, Verdict, Lean, Not checked"]
  AO --> AP["Written in the run folder only, never published"]
```

## `agent:review:security`

```mermaid
flowchart TD
  A["Input: diff matched by a security keyword"] --> Q{"Step 0: real sensitive surface? input, authn, authz, secret, personal data, dependency"}
  Q -->|"no"| P["pass, no finding, one-line reason in the reply"]
  Q -->|"yes"| B["Audit, skill security-and-hardening, concerned files only"]
  B --> C["OWASP Top 10, authentication and authorization, sensitive data"]
  C --> D{"Real secret, token or personal data in diff, fixture or docs?"}
  D -->|"yes"| E["blocker"]
  D -->|"no"| F{"Dependency added?"}
  E --> F
  F -->|"yes"| G["Maintained, licence, known vulnerabilities; whether it is needed → review:ponytail"]
  F -->|"no"| H["reviews/agent[@model].json (the file the input names)"]
  G --> H
```

## `agent:review:tests`

```mermaid
flowchart TD
  A["Input: diff where logic changes"] --> B["Scenarios and level per changed function"]
  B --> C["Coverage of risky paths, edge cases, errors, readability"]
  C --> D["List missing tests: behavior, case, file"]
  D --> E{"Risky logic without a test?"}
  E -->|"yes"| F["major"]
  E -->|"no"| G["Run the repo's test suite"]
  F --> G
  G --> H["reviews/agent[@model].json (the file the input names) with tests: command, passed, failed"]
```
