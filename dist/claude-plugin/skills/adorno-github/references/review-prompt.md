# Your answer

You run headless, in a read-only sandbox, with nobody to answer a question or approve a command: read the worktree
(the code around the diff, not only the diff), never modify it, write no file. A command that is refused fails back to
you: go on without it.

Answer with the review as one JSON object, alone, in this format (`verdict` and every `severity` one of the listed
values):

```json
{"agent": "agent:review:code", "verdict": "pass | fix | block",
 "findings": [{"severity": "blocker | major | minor | question", "file": "src/a.ts", "line": 12,
               "title": "…", "detail": "…", "fix": "…", "rules": ["process#…"]}]}
```

`rules` is optional. A finding you cannot anchor on a `file:line` of the worktree, or that requires running something,
is a `question`. No finding: `"findings": []`.
