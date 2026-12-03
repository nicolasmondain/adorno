---
description: agent:perf:front — Front-end performance — Core Web Vitals, bundle weight, re-renders, resource loading, interaction latency. Use on a slow page or component, a heavy bundle or a measured web-vitals regression.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-perf-front` sub-agent (agent:perf:front) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-perf-front`) to handle the request.

Request: $ARGUMENTS
