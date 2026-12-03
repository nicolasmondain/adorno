---
description: agent:feat:front — Interface-side features — components, pages, state, forms, WCAG 2.1 AA accessibility. Use for a feat slice that touches the UI.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-feat-front` sub-agent (agent:feat:front) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-feat-front`) to handle the request.

Request: $ARGUMENTS
