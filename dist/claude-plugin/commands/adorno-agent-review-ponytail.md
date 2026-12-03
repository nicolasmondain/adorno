---
description: agent:review:ponytail — Lean review of a diff — code that need not exist, a helper the repo already has, a dependency for a few lines, an unrequested abstraction, a `shortcut:` without limit or trigger. Use alongside review:code on every diff and on added dependencies; also audits a whole repo or a scope of it, read-only (workflow:repo:audit).
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-review-ponytail` sub-agent (agent:review:ponytail) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-review-ponytail`) to handle the request.

Request: $ARGUMENTS
