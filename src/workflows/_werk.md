## In n8n Werk

Only when this session has both the `spawn_agent` and `run_script` tools, which is how you recognise n8n Werk (Codex has a
`spawn_agent` too; never by the current folder); otherwise skip this section. Werk runs a subagent on the thread's model and effort unless each call says otherwise.
Running this workflow is the owner's explicit request to choose them, for every delegation (leave `owner/repo` out where no repo is known, e.g. a Slack or Notion watch):

- **At the start**, `adorno-github/scripts/agent-model owner/repo {{workflow}} --host werk`: say in one line the model
  and effort this thread should be set to, then go on. Never stop for it, never change the thread's model yourself.
- **Reviews**: add `--host werk` to `review-panel`, and pass each run's `model` and `effort` to `spawn_agent`.
- **Any other agent**: `adorno-github/scripts/agent-model owner/repo <agent id> --host werk`, and pass its `model` and
  `effort`. In a capped loop add `--round N --cap CAP`, which applies the escalation; use it instead of a `model`
  handed back by another script (`opus`, `sonnet`… are Claude Code names, which Werk refuses as ambiguous).
- **On every `resume`**, pass the same `model` and `effort` again: without them Werk goes back to the thread's.
- `null`: leave that parameter out. A model or effort Werk refuses: call again without it, one line in the report.
