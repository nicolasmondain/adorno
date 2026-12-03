---
description: agent:review:back — Back-end reviewer — server logic in any stack, entry points (routes, RPC methods, handlers), jobs, errors, concurrency, server-side permissions, performance (unbounded reads, per-item I/O, blocking work in a request path, memory growth). Called when a diff touches the server, or to verify a review comment about the back end.
argument-hint: <request>
disable-model-invocation: true
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Delegate the request below to the `adorno-agent-review-back` sub-agent (agent:review:back) and return its result as is. If the sub-agent is not available, take on its role (skill or file `adorno-agent-review-back`) to handle the request.

Request: $ARGUMENTS
