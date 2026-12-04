# adorno

Adorno is an agent that works like you: it reviews the PRs you are asked to review, answers the reviews you receive
and opens your PRs, with specialists and scripts doing the work and Adorno judging, deciding and writing in your name.
This plugin is the public, generic part of it for Claude Code: the commands, agents and skills, the instructions
(the `adorno-instructions` skill) and the guard hook that asks before a direct push or GitHub publication.

## Use it

You need authenticated `gh`, `jq` 1.7.1 or later and `python3` 3.9 or later on your PATH. Then, in Claude Code:

```
/plugin marketplace add nicolasmondain/adorno
/plugin install adorno@adorno
/adorno:adorno-review-requested
```

The last command reviews the PRs where your review is requested and leaves a pending review on each, which you read
and submit yourself.

## What zero config allows

With no personal layer, any repo your `gh` token can read has the implicit scope: every workflow that has a `report` mode can run in it
(nothing goes out; the others stop and say so), and `workflow:pr:review` and `workflow:review:requested` can open a **pending** review. Every
other write (reply, comment, push, PR, merge) is refused. The review is written with the public defaults, not in your
voice.

## Going further

Clone https://github.com/nicolasmondain/adorno, add your profile and the repos you declare in `local/`, and install
with `bin/kit install --global`: Adorno then writes in your voice and acts on each repo within the permissions you set.
That ends the implicit scope: a repo you have not declared is refused. The step-by-step guide is
https://github.com/nicolasmondain/adorno/blob/master/docs/setup.md and the licenses of the imported skills are in
`THIRD_PARTY_NOTICES.md`.
