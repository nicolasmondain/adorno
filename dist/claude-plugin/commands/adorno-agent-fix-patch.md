---
description: agent:fix:patch — Fix a bug from a diagnosis or a review comment — red test that reproduces, then minimal fix. Use after fix:investigate, or on a review thread classified fix.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-fix-patch` sub-agent (agent:fix:patch) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-fix-patch`) to handle the request.

Request: $ARGUMENTS
