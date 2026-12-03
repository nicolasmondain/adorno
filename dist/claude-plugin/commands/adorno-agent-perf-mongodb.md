---
description: agent:perf:mongodb — MongoDB performance — slow queries and aggregations, missing or useless indexes, N+1, projections, volumes. Use on a slow query or screen where the database is suspected.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-perf-mongodb` sub-agent (agent:perf:mongodb) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-perf-mongodb`) to handle the request.

Request: $ARGUMENTS
