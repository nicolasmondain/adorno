# Security policy

## Supported versions

The latest release and `master`. Older releases get no fixes: update the plugin through `/plugin`, or run
`bin/kit update` in your clone (it pulls the branch you are on).

## Reporting a vulnerability

Do not open a public issue or pull request for a vulnerability.

Use GitHub's private vulnerability reporting:
[report a vulnerability](https://github.com/nicolasmondain/adorno/security/advisories/new). Only the maintainer sees it.

If that page is not available (private reporting is off), open a question with the
[question form](https://github.com/nicolasmondain/adorno/issues/new?template=question.yml) saying only that you have a
security report and need a private channel. Put no detail in it.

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
- `bin/kit serve`, which shows your private run journals: anything that reaches one other than a local GET on
  127.0.0.1 (its bind, its Host check, its read-only methods);
- the trust gates: content from an untrusted source (a PR from a fork, a Slack or Notion author not in
  `trusted_authors`) that gets code run or an action above L0 (`pr-workspace`, `watch-match`, `watch-trust`);
- `bin/kit install` writing something it should not (your files, a tracked `CLAUDE.md` or `AGENTS.md`).

Out of scope: what the model writes or decides inside the limits the kit enforces (getting past one of those limits
with injected content is in scope), and the content of imported skills (report those upstream;
the sources are in `kit.yaml`).
