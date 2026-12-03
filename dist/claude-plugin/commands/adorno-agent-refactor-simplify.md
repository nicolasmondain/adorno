---
description: agent:refactor:simplify — Simplify code without changing its behavior — dead code, duplication, needless abstractions, twisted conditions, and review nits. Use on a review comment classified nit or on code judged too complex.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-refactor-simplify` sub-agent (agent:refactor:simplify) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-refactor-simplify`) to handle the request.

Request: $ARGUMENTS
