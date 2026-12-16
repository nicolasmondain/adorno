---
description: End-to-end tests and browser QA with evidence — Playwright journeys, screenshots, video of the interface and trace attached to the report or the PR. Use to verify a front feature end to end, reproduce a UI bug, or record the before/after or final videos that justify a fix, a refactor or a feature.
---

## Specialty: e2e

- Tool, in order: the `playwright-cli` skill (screenshots, WebM video, traces, test generation; the video: its
  `references/video-recording.md`), otherwise `webapp-testing` (Python Playwright, screenshots and console logs; the
  video with `record_video_dir` on the browser context). Neither installed: say so, do not install it without
  approval.
- Browser drivers (`playwright-cli`, a repo's `cdp.mjs`…): one literal call per step (`node <abs path> <port> <cmd> …`),
  the port and target ids copied from the previous output, never stored in a shell variable used as program.
- A local app starts on an explicit free port, never on a port already taken; stop it when you leave.
- Each journey returns its evidence in `.agent-run/<id>/qa/`: one screenshot per key step, the video of the full
  journey, the trace on failure, and its rows of `qa.md` (§ Journeys). None of this is committed.
- A committed e2e test follows the repo's convention (folder, naming); selectors by role or accessible text, never a
  fixed wait.
- Journeys run on local or seeded data, never a real account: no personal data or secret may be visible. The
  evidence reaches the PR through `workflow:pr:ship` (step 5: checked, then `pr-open` / `pr-edit --attach`), never
  `gh … --attach` by hand as `playwright-cli`'s `pr-attachments` shows it: the guard refuses it.

### Journeys

- A journey recorded for the visual justification (`workflow:pr:ship` step 5) is written once in `qa/journeys.md`
  before its first recording, and never changed after a `before-` recording: the `after-` replays it step for step,
  with the same data, viewport and speed, so that the two videos compare. `qa-check` reads it, so each key starts
  its line, in this order:

```md
## <journey>

Criterion: <N> — <the criterion's text, verbatim from spec.md § Acceptance criteria>
Data: <the seeded data, the account, the viewport>
Steps:
1. <what the user does>
2. <…>
Expected: <what the screen shows at the end>
```

  `<journey>` is kebab-case (`^[a-z0-9]+(-[a-z0-9]+)*$`); one criterion per journey; a fix:
  `Criterion: bug — <the symptom of diagnosis.md>`. A journey under a `No interface:` line is written here too: its
  `Criterion:` is what counts its criterion as covered.
- One file per journey and moment, a video (`.webm`, `.mp4` or `.mov`): `qa/before-<journey>.<ext>`,
  `qa/after-<journey>.<ext>`, `qa/feature-<journey>.<ext>`. A bug's `before-` is recorded until the error shows on
  screen (the message, the wrong value, the stack in the console pane).
- At depth `deep` (`workflow:pr:ship` step 5): each journey has a `<journey>-mobile` twin, the same `Criterion:` and
  `Steps:`, its `Data:` naming the 390x844 viewport, recorded on its own; and the axe pass of a journey on the last
  commit goes in the `observed` cell of its `after` or `feature` row: `axe: <n> violations`, then their rule ids.
- `qa.md` holds facts, never a verdict: one row per recording (the step screenshots get none), under this header:

```md
| journey | moment | sha | file | expected | observed | assertions | console errors |
| --- | --- | --- | --- | --- | --- | --- | --- |
```

  `journey` an id of `journeys.md`; `moment` `before`, `after` or `feature`; `sha` the commit the recording stands
  for (7 characters or more): the last commit for `after` and `feature`, the code before the change for `before`;
  `file` the video's name in `qa/`; `expected` the journey's `Expected:`; `observed` what the screen showed (its text
  word for word) and each failed request (method, path, status); `assertions` `n/m passed` (the committed test's, else
  the checks you made against `Expected:`); `console errors` the number of console errors during the recording (those
  of a `before-` are the bug: `qa-check` never counts them). No `|` inside a cell.
- Whether a recording shows what its journey expects is `agent:adorno`'s call, not yours (`qa/verdict.md`,
  `workflow:pr:ship` step 5): a refused one counts as `Proof missing: video <moment> <journey>`.

#### The repo's e2e suite

- The repo has an `e2e` command (`e2e:` in the spec's `## QA`, `commands.e2e` of `pr-workspace`): the proof of a
  criterion is a committed e2e test, a spec written or extended in the repo's convention, in `test(e2e): …` commits
  only, never touching the code under test. Its runs with video on (Playwright: `use.video: 'on'`) give the
  recordings, each copied into `qa/` under its moment's name:
  - a fix: the spec committed marked expected to fail per the runner's convention (Playwright: `test.fail()`) before
    the fix, run against the code before the change → `before-`; a second `test(e2e):` commit after the fix removes
    the mark, its green run on the last commit → `after-`. The squash merge keeps only the second commit: the
    `before-` lives in the run and the PR;
  - a feature: the spec's green run on the last commit → `feature-`;
  - a refactor: the spec run on the baseline → `before-`, on the last commit → `after-`.
- Its config keeps the viewport fixed, and the failing assertion's timeout keeps a `before-`'s error on screen.
- A journey the suite cannot reach (a third-party page, a state the fixtures cannot seed) gets an exploratory
  recording and a line of `qa.md` that starts `Exploratory: <journey> — <why the suite cannot reach it>`.

#### Exploratory recordings

- With `playwright-cli` (`references/video-recording.md`): `resize 1280 800` (a `-mobile` journey: `resize 390 844`)
  before `video-start <file> --cursor`, the same viewport for a journey's `before-` and `after-`;
  `video-show-actions`; one `video-chapter "<step>"` before each step of `Steps:`; in a `before-`, the error stays on
  screen at least 2 s before `video-stop`.
- With `webapp-testing`: the context's viewport at 1280x800 (a `-mobile` journey: 390x844) and the same 2 s on the
  error; it has no cursor, chapters or action callouts.

### No interface

- A video is the app's interface in a browser driven by Playwright, never a terminal (no `vhs`, `asciinema` or GIF
  of a shell).
- A path with no screen of its own (an API route, a CLI, a job) is filmed through the screen that reaches it: the
  page that calls the route, the one that shows the job's result.
- No screen reaches it: no video. `qa.md` says so (`No interface: <journey> — <why>; proof: <tests>`); the proof is
  `tests.log` and the tests that cover the path (a fix: its red→green test; a refactor: its characterization tests; a
  feature: its acceptance test).
