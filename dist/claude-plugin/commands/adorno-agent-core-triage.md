---
description: agent:core:triage — Sorts the review feedback on a PR (category, area, specialist to consult, likely fixer) into triage.json. Never replies itself, agent:adorno rules and replies. Use in workflow:review:received.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-core-triage` sub-agent (agent:core:triage) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-core-triage`) to handle the request.

Request: $ARGUMENTS
