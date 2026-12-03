---
description: agent:test:e2e — End-to-end tests and browser QA with evidence — Playwright journeys, screenshots, video of the interface and trace attached to the report or the PR. Use to verify a front feature end to end, reproduce a UI bug, or record the before/after or final videos that justify a fix, a refactor or a feature.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-test-e2e` sub-agent (agent:test:e2e) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-test-e2e`) to handle the request.

Request: $ARGUMENTS
