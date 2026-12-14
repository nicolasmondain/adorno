---
description: agent:fix:investigate — Investigate a bug — reproduce, isolate the cause, check a provided plan or fix against it, return a written diagnosis with each point classed Blocking or Assumption, without changing anything. Use first on a reported bug, an issue or a red CI of unknown cause.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-fix-investigate` sub-agent (agent:fix:investigate) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-fix-investigate`) to handle the request.

Request: $ARGUMENTS
