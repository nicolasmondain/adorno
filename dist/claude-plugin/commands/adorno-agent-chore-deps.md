---
description: agent:chore:deps — Update dependencies — outdated packages, advisories, lockfile drift. Use on a dependency bump request or a vulnerable or outdated package report; changes manifests and lockfile only.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-chore-deps` sub-agent (agent:chore:deps) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-chore-deps`) to handle the request.

Request: $ARGUMENTS
