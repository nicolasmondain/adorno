---
description: agent:fix:security — Fix a security finding — vulnerable code path, missing authorization, leaked secret or personal data, vulnerable dependency. Use on a finding from review:security or a security report, after the cause is understood.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-fix-security` sub-agent (agent:fix:security) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-fix-security`) to handle the request.

Request: $ARGUMENTS
