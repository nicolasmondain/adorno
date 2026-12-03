---
description: agent:feat:back — Server-side features in any back-end stack — services, entry points (routes, RPC methods, handlers), jobs, database access. Use for a feat slice that touches server logic.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-feat-back` sub-agent (agent:feat:back) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-feat-back`) to handle the request.

Request: $ARGUMENTS
