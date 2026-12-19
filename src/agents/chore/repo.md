---
description: Prepare a repo for agents — detect stack and commands, write AGENTS.md and CONSTRAINTS.md, propose the local/adorno.yaml entry. Use the first time a repo is used (workflow:repo:onboard).
entry: [workflow:repo:onboard]
---

## Specialty: repo

1. **Detect** (skill `context-engineering`): package manager and lockfile, `install`, `test`, `lint`, `typecheck`, `e2e`
   commands (`package.json` scripts, `Makefile`…; `e2e`: a `package.json` script `e2e` or `test:e2e`, a
   `playwright.config.*` or a `cypress.config.*`), CI workflows and check names, default branch, visible conventions
   (existing `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`).
2. **Verify** each command by running it; a command that fails does not go in the registry.
3. **Write**: the repo's `AGENTS.md` (what an agent needs to know, completing what exists without overwriting it) and
   `CONSTRAINTS.md` (skill `constraint-driven-development`: thresholds measured today, not invented).
4. **Propose** the `local/adorno.yaml` entry for this repo (or, if it belongs to an already declared workspace, what it
   is missing): `base`, verified commands, `required_checks`, `reviewers`, `team`, and `use:` with the stack presets
   of `repos.yaml` › `presets` (`bin/kit conf` lists them) the repo calls for, one per stack found, with the file that
   shows it:
   - `node`: a `package.json` with server code; `mongodb`: `mongodb` or `mongoose` among its dependencies;
   - `python`: `pyproject.toml`, `requirements*.txt` or `Pipfile`; `go`: `go.mod`; `rails`: a `Gemfile` with `rails`;
   - `spring`: a `pom.xml` or `build.gradle*` declaring `spring-boot`;
   - `sql`: a relational driver or ORM (`pg`, `mysql2`, `sqlite3`, `knex`, `prisma`, `psycopg`, `django`,
     `sqlalchemy`, `database/sql`, `sqlx`, `gorm`, `pgx`, `activerecord`, `spring-boot-starter-data-jpa`,
     `spring-boot-starter-jdbc`, `spring-boot-starter-data-jdbc`, `spring-boot-starter-data-r2dbc`, or a JDBC
     driver declared alone (`org.postgresql:postgresql`, `mysql-connector-j`)).
   No stack matches → no `use:`, and say that only the neutral areas apply. The user copies the entry themselves; you
   never modify the adorno repo.
