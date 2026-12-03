---
description: agent:ci:fix — Fix the CI pipeline itself — workflow file, job configuration, cache, matrix, pinned action, check script. Use when ci:debug classified a red check as a pipeline problem, not a code or test failure.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-ci-fix` sub-agent (agent:ci:fix) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-ci-fix`) to handle the request.

Request: $ARGUMENTS
