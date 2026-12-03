---
description: agent:test:unit — Write unit tests for existing logic or requested in review — nominal cases, limits, errors. Use on a review thread classified test or a gap listed by review:tests.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-test-unit` sub-agent (agent:test:unit) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-test-unit`) to handle the request.

Request: $ARGUMENTS
