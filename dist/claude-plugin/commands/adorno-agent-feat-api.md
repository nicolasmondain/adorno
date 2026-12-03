---
description: agent:feat:api — API contracts — REST endpoints, methods, input and output schemas, contracts between modules. Use for a feat slice that creates or extends a public or internal interface.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-feat-api` sub-agent (agent:feat:api) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-feat-api`) to handle the request.

Request: $ARGUMENTS
