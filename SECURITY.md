# Security policy

## Supported versions

The latest release and `master`. Older releases get no fixes: update with `bin/kit update`.

## Reporting a vulnerability

Do not open a public issue or pull request for a vulnerability.

Use GitHub's private vulnerability reporting:
[report a vulnerability](https://github.com/nicolasmondain/adorno/security/advisories/new). Only the maintainer sees it.

If that page is not available (the owner has to enable private reporting on the repository), open a minimal public
issue that says you have a security report and asks for a private channel. Put no detail in it.

Include what you can:

- what is affected (script, hook, agent, workflow, `bin/kit` command) and the version or commit;
- the steps to reproduce, and the impact you expect;
- a fix or mitigation, if you have one.

Never paste a real secret or a private run journal in a report. Redact them first.

## What to expect

This is a small project maintained on a best-effort basis: no response time is promised.

## Scope

adorno installs agents, skills and scripts that run on your machine, with your credentials (`gh`, Slack, Notion).
These are in scope:

- the `adorno-github` scripts and their guard: a write that gets past the run's level, the repo's `permissions` or a
  refusal;
- path handling: a read or write outside the folder it should stay in;
- secret redaction in the run journal (`docs/journal.md`) and the hooks that write it;
- `bin/kit install` writing something it should not (your files, a tracked `CLAUDE.md` or `AGENTS.md`).

Out of scope: the behavior of the AI tool or model itself, and the content of imported skills (report those upstream;
the sources are in `kit.yaml`).
