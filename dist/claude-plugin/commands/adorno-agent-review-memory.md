---
description: agent:review:memory — Memory reviewer — compares a diff with the repository's own rules and past decisions recalled from the owner's vault, checks each rule against the current code before citing it, and proposes to demote the ones the code has outgrown. The only reviewer that reads the memory, on a native model, or on the forced model of a forced run whose provider the repo's `models.memory_providers` allows. Runs beside the panel on every review of a repo with memory.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-review-memory` sub-agent (agent:review:memory) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-review-memory`) to handle the request.

Request: $ARGUMENTS
