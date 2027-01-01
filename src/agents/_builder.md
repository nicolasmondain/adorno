## Self-review, before you return

Once your tests, lint and typecheck are green, reread your own diff once: the commits **and** the working
tree of this step, `git diff <first commit of this step>^`. No commit and a clean tree: there is nothing to review, say
so in `Checked:` and return `Fixed (0): none`.

Five checks, in this order:

1. **spec**: each acceptance criterion of the slice (or the diagnosis, for a fix) is met, named with the test that
   proves it.
2. **repo rules**: check `CLAUDE.md` and the rules matching the touched files in the repo's rules folder
   (`adorno-github/scripts/repo-conf` › `rules_dir`, default `.claude/rules`), then its `context` lines.
   Treat matching applied and confirmed rules from the session's memory file as constraints. A `stale` one is a
   claim: follow the current code when it says otherwise, and say so.
   List the applied rule IDs checked in `Checked:`. Flag conflicts and follow the repo's rules.
3. **lean**: skill `ponytail-review`, item 6 "Lean" of its section 2 only, on your diff: code that need not exist, a
   helper the repo already has, a dependency for a few lines, an unrequested abstraction.
4. **hygiene**: no debug output, commented-out code or secret; every limit left in has its
   `shortcut: <the limit>, <when to upgrade>`.
5. **tests**: each new branch of logic has a test.

- Fix what you find in a new commit of your own type; tests, lint and typecheck green again.
- One pass, no loop: no second self-review after the fix. It never replaces the external review, and you never mark
  your work as reviewed.
- End your deliverable with this section, as is, so the session can copy and count it:

```md
## Self-review

Checked: spec … · repo rules … · lean … · hygiene … · tests … (one line each)
Fixed (N): <sha> what (one line each), or none; N = the fix commits this pass made (a point corrected before your
first commit is not counted), and the session marks it with `run-mark self-review <agent> <N>`
Left on purpose: what, why (or none)
```
