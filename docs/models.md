# Models: each step on the model that suffices

A workflow is a chain of steps: scripts, an orchestrating session, and agents. Each step runs on the cheapest model
that does it well, measured by the **cost of a finished task, not the price of a token**. A model too small for its
step costs more in rework than it saves.

Source: [Which Claude model should you build with?](https://claude.dev/blog/which-claude-model-should-you-build-with/).
The setting of each item is in its frontmatter (`model:`, `effort:`). Change it per repo in `local/adorno.yaml` ›
`models` ([setup.md › Models](setup.md#9-models-and-providers)).

## The four tiers

| Tier | Claude Code | In adorno |
| --- | --- | --- |
| `fast` | haiku | classify, route, format the output of a script: `core:triage`, `core:router`, `workflow:pr:status` |
| `balanced` | sonnet | the session that orchestrates a workflow: runs the scripts, delegates, merges by script, never judges; `review:api` and `review:tests` (measured, see [Measuring](#measuring)) |
| `deep` | opus | every other agent that judges, investigates, reviews or writes code, `agent:adorno` included (the default) |
| `frontier` | fable | the thinking phases: frame the spec (`core:intake`), slice the plan (`core:planner`), find a root cause (`fix:investigate`); the last round of a capped loop |

n8n Werk: one model per tier, passed on each call ([setup.md › section 9](setup.md#9-models-and-providers)).

`inherit` keeps the session's model. Gemini CLI and Codex run everything on the session's model unless
`models.tiers.<tool>` maps the tiers (Codex has no subagents).

```mermaid
flowchart LR
  S["scripts<br/>no model"] --> O["orchestrating session<br/>balanced"]
  O --> F["triage, router<br/>fast · effort low"]
  O --> D["specialists, builders, Adorno<br/>deep"]
  O --> X["intake, planner, investigate<br/>frontier"]
  D -.->|"last round of a cap"| X
```

## The rules

1. **Scripts first.** Listing, filtering, waiting, merging reviews and publishing cost no tokens. They stay in
   `adorno-github`, `adorno-watch` and the other skills' scripts, never in a model.
2. **The session orchestrates, agents judge.** A workflow's session runs on `balanced`: it calls scripts, starts
   agents and keeps only their deliverables (`review.json`, `triage.json`, verdicts), never the raw reading. Any
   verdict, diagnosis, plan or code goes to an agent, the only way it runs on its own model. Exceptions:
   - `workflow:pr:status` is a script and a table, so it runs on `fast`;
   - `workflow:profile:learn` delegates nothing (the session itself proposes the sentences of your profile), so it
     runs on `deep`.
3. **A nested workflow runs in its caller's session.** `pr:watch` runs `ci:red` and `review:received` in its own
   session, and `slack:watch` can run a workflow action. A workflow that launches others is therefore never on
   `fast`: the guide advises against small models for long agentic loops.
4. **Thinking phases on `frontier`.** Framing a request, slicing it into vertical slices and finding a bug's root
   cause each happen once per run, and every later step depends on them: the guide gives Fable architecture planning,
   major refactors and work where Opus at `high` falls short.
5. **Effort before tier.** Effort is the finer dial. `low` for classification and formatting (triage, router,
   pr:status); the model's default everywhere else. Past `high`, the next tier at a lower effort is usually cheaper
   for the same result.
6. **Climb only on failure.** Every capped loop starts each agent on its own tier. A failed round goes again at
   `effort: high`, and the last round runs one tier up (`deep` → `frontier`), within the same cap
   ([`adorno-run-plan` › Loops](../src/skills/adorno-run-plan/SKILL.md)). An agent on an external route does not
   climb. This is the guide's "run cheap, re-run only the failures higher" pattern.
7. **Lean context for expensive models.** An agent receives the previous deliverable and the files of its area, never
   the history. Verbose reading (logs, threads, full documents) happens in the agent that needs it, not in the
   session. Exception: the Slack and Notion connectors belong to the session alone (agents have no MCP tools), so
   `notion:assigned`, `slack:mentions` and `slack:watch` read the document or thread in the session and pass it to
   the agent.

**A deliberate departure from the guide.** The guide puts well-scoped coding (bug fix, spec-driven feature) and
repeated reviews on Sonnet. The owner of this setup chose Opus for every agent that writes or judges code
(`feat:*`, `fix:patch`, `test:*`, `refactor:simplify`, `refactor:structure`, `review:*`, `agent:adorno`). That costs more per token on
building and reviewing (the guide's price table). To go back to the guide on a repo, set `models.agents.<id>: balanced`
for those agents.

Reviewers follow the guide only where `bench/` measured it: `review:api` and `review:tests` run on `balanced`, the
other reviewers stay on `deep` (table in [Measuring](#measuring)). A test keeps `review:code`, `review:security` and
`agent:adorno` on `deep` or above.

## One model for a whole run

`--model NAME` in a workflow's input forces one model on every agent the run starts: a tier (`deep`), which becomes
its Claude model, or a native model id (`opus`). **The reviewers are the exception**: `agent:review:*` keeps its
tier and the review panel keeps its models, so a review stays a cross-check between models.

- `run-begin --model NAME` records the native name in the run's grant (`model`) and prints it; `run-exec` gives it
  to its headless calls and returns it to the session, with no tier climb on a loop's last round.
- In the session, pass it to each agent you start (Claude Code: the `model` of the Agent tool), never to a reviewer.
- A workflow called by another reuses the run, so its model; pass `--model NAME` on to the workflows the run
  launches, like `--unattended`.
- `agent:adorno` follows the run's model: it speaks in the owner's name, it is not a reviewer.
- A runner of `models.runners` is refused: its endpoint cannot reach the session's own subagents. `run-model MODEL --
  "/adorno-…"` starts a whole session on it instead: every slot, the reviewers and `agent:adorno` included, and no
  panel (`ADORNO_FORCE_MODEL`), where `--model NAME` leaves the reviewers their tiers
  ([setup](setup.md#one-model-for-the-whole-session)).

## Step by step

| Workflow | Session | Steps (agent → tier) |
| --- | --- | --- |
| `ci:red` | balanced | `ci:debug` → deep; the designated fixer → deep; `pr:ship` |
| `feature:build` | balanced | `spec:new` (`intake` → frontier); `router` → fast; `planner` → frontier; `feat:*`, `test:e2e` → deep (3 rounds, the 3rd on frontier); reviewers → deep, except `review:api` and `review:tests` → balanced (2 rounds; × the `review` panel when one is set); `pr:ship`; `pr:watch` |
| `feature:refactor` | balanced | `spec:new` (`intake` → frontier); `planner` → frontier; `test:unit` → deep (characterization); `refactor:simplify` / `refactor:structure` → deep (3 rounds per slice, gated by `refactor-gate`, a script); reviewers → deep, except `review:api` and `review:tests` → balanced (2 rounds; × the `review` panel when one is set); `pr:ship`; `pr:watch` |
| `issue:fix` | balanced | `fix:investigate` → frontier; `fix:patch` → deep; `pr:ship`; `pr:watch` |
| `notion:assigned` | balanced | the session reads each document (it alone has the Notion connector); `router` → fast; `core:analyst` → deep, or the chosen workflow |
| `pr:impact` | balanced | `review:impact` → deep, per PR in parallel; `adorno` → deep |
| `pr:open` | balanced | `adorno` → deep (title and description) |
| `pr:review` | balanced | the area's `review:*` → deep (`review:api`, `review:tests` → balanced), in parallel (× the `review` panel when one is set), `review:memory` → deep on a repo with memory; `review-merge` (script); `adorno` → deep |
| `pr:ship` | balanced | area reviewers → deep (`review:api`, `review:tests` → balanced; × the `review` panel when one is set), `review:memory` → deep on a repo with memory; `adorno` → deep; fixers → deep (2 rounds, the 2nd on frontier) |
| `pr:status` | fast, effort low | `pr-status` (script) |
| `pr:watch` | balanced | `ci:red`, `review:received` (nested) |
| `profile:learn` | deep | none: the session proposes, you validate each point |
| `repo:audit` | balanced | `review:ponytail` (mode Audit) → deep |
| `repo:onboard` | balanced | `chore:repo` → deep; `pr:ship`; `repo:audit` with `--audit` |
| `review:received` | balanced | `triage` → fast, effort low; specialists (consult) → deep; `adorno` → deep; fixers → deep (3 rounds, the 3rd on frontier); `pr:ship` |
| `review:requested` | balanced | the steps of `pr:review` per PR |
| `slack:mentions` | balanced | `core:analyst` → deep; `adorno` → deep (draft reply) |
| `slack:watch` | balanced | the rule's action: an agent on its own tier, or a workflow in this session |
| `spec:new` | balanced | `core:intake` → frontier |

## Measuring

Every run measures itself: `run-end` writes `usage.json` in the run folder (duration, each agent with the model it
really ran on, its tokens by kind and its cost from `repos.yaml` › `prices`) and a line to
`~/.adorno/runs/usage.jsonl`. For a past session: `adorno-github/scripts/run-usage collect --session <id> --since
<ISO> --until <ISO>`. The source is the Claude Code transcripts; Codex and Gemini expose no session id to the shell,
so their runs record the duration only (`source: unavailable`). The same measure, taken during a run, enforces its
cap: `run-budget` against `max_usd` ([setup › Permissions](setup.md#4-permissions)).

### Comparing runs

From the installed GitHub skill, use `scripts/run-usage report` to sum each recorded `usage.json` once. For example,

```sh
scripts/run-usage report --since 2026-11-01T00:00:00Z --until 2026-11-30T23:59:59Z \
  --workflow workflow:feature:build --repo acme/app \
  --what-if agent:review:code=balanced --what-if agent:review:tests=fast
```

Both UTC bounds include the stated instant and apply to the start of each run. `--runs DIR` replaces
`~/.adorno/runs`. The local server's `GET /api/usage` returns the same report for its own runs directory, narrowed by `?since=` and `?until=` when given.
The report uses journal metadata for workflows, repositories and outcomes. Missing outcomes stay unknown.
If several journals refer to a shared worktree file, the session and grant start identify the attempt.
When collection fails without a session ID, the start alone must identify a single attempt. The run still
counts toward its outcome and its cost stays unknown. A measured session with zero messages can cost zero.
An ambiguous match or a malformed summary stops the report. Repeating an identical `--what-if` counts once.
Divide `outcomes.done.usd` by `outcomes.done.runs` for the mean cost per finished task.

`by_agent` counts invocations, grouped by the recorded primary model. `share` is a fraction of total spend.
`session.cache_read_per_message` counts cache-read tokens per session message. Overlapping runs can count the
same messages. Unknown costs are null and models with missing rates appear in `unpriced`.

`declared_vs_ran` compares each session and agent with the current installed declarations. Run `bin/kit install`
again if the installed registry predates them. Single-repo runs use that repo's overrides. A multi-repo run uses
the defaults. `from` is the recorded model and `to` is the declared tier or an override. The report uses an exact
target price or a unique model matching the alias. Multiple matching versions leave the comparison unpriced.

Each `--what-if` projects the same tokens onto a different tier. The difference between `usd_now` and `usd_then`
is an upper bound on savings because it ignores rework. Older summaries combined 5-minute and 1-hour cache writes.
For these the estimate uses the lower write rate and the report flags the uncertainty. No tier changes.

### Checking a tier change

Before changing a tier for good, take a real task with a check (a test that passes, a review that holds), run it on
both models, and compare their `usage.json`. Keep a mix of models only if it beats the best single model on cost per
finished task. Compare costs, not token totals: cache reads are most of the tokens and a small share of the bill.

**Cost × panel.** A `review` panel (`review.panel` in `local/adorno.yaml`, [setup.md](setup.md#review-panel)) runs each
reviewer it names once per entry: a panel of `deep, balanced` on `review:code` costs about one `deep` plus one `balanced`
review of it instead of one, and `usage.json` shows the cost per model. Nothing here says a panel finds more than its
best member: measure it with `bench/` before keeping one. A runner of `models.runners`
([setup.md](setup.md#review-panel)) adds the cost its CLI reports (`cost_usd` of a `claude` runner, none for `codex`) to the `Panel:` line,
not to `usage.json` and not to `run-budget`'s cap.

**A tier per reviewer, with `bench/`.** Move one reviewer alone with `bench/run --agent-model agent:review:<x>=sonnet`
and compare each reviewer on its own review before the merge with `bench/report --label b --against a`
([bench/README.md › Compare a tier per reviewer](../bench/README.md#compare-a-tier-per-reviewer)). The pass rule was fixed
before the run and lives in the same section of `bench/README.md`.

Measured on 17 review cases, 2 repeats, prompts at `f91e364`, Claude Code 2.1.326, 2026-11-16/17. Run `rev-deep`
(every agent on its tier): 43.25 USD. Run `rev-balanced` (`api`, `mongodb`, `perf`, `ponytail`, `tests` on sonnet):
33.76 USD. The grades of the 194 unplanned findings of `api`, `mongodb` and `tests` were validated by the owner. The raw
results are local, not committed.

| Reviewer | Own recall (opus → sonnet) | Precision | False alarms | Cost per call | Tier |
| --- | --- | --- | --- | --- | --- |
| `review:api` | 4/4 → 4/4 | 80 % → 75 % | n/a (no clean case routes to it) | -59 % (0.18 → 0.07 USD) | balanced |
| `review:tests` | 4/4 → 4/4 (own severity 4/4 → 3/4) | 50 % → 61 % | 0 → 0 | -61 % | balanced |
| `review:mongodb` | 4/4 → 4/4 | 83 % → 68 % | n/a | -61 % | deep |

`review:mongodb` failed the precision bound (-14 points: index questions outside the diff, plaintext tokens already in
the base, a wrong Express 5 claim); it was measured again on a tightened prompt, below. On `test-asserts-nothing` (run 1), `review:tests` on sonnet raised its own
expected finding as a blocker where the case accepts major (over-rating, 1 occurrence in 4; deep rated it major both
runs). It did not change that run's merged verdict, already `block` from `review:ponytail`, and `agent:adorno` (deep)
re-rates every finding before anything is posted. The remaining risk is that a 🔴 can start a fix loop. Not decided by the measure: `review:ponytail` stays on `deep` (decided with its prompt rescope),
and `review:perf` has since been merged into `review:front` (#39). The prompt of `review:tests` was rewritten after
the measure (#38: its own scenarios instead of `addy/test-engineer`): the tier rests on the old prompt until the next
run. The controls (`code`, `back`, `front`, `security`, `perf-back`,
unchanged) kept recall and cost within 3 %, but their ungraded precision moved by up to 10 points between runs: that
is the noise of one run pair.

**`review:mongodb` again, on a tightened prompt.** Every false positive of the measure above was a `question` or a
`minor` on what the reviewer had not verified. Its prompt now says what is out of its review (code the diff does not
change, what the workspace does not show, the fix it proposes, the other areas) and which severity a cost read from
the code gets. Measured alone, with `bench/run --only agent:review:mongodb`, on the 6 cases that route to it, 3 repeats
(18 reviews per run): the old prompt (as of `1bba2b0`) and the new one on 2026-11-20 (Claude Code 2.1.330), then the
new one again on 2026-11-23 (2.1.331), after the review corrected one sentence of it (a caller "outside the diff"
became a caller "you did not find in the workspace"). The six runs cost 13.49 USD. The grades of the 13 unplanned
findings were validated by the owner. Precision is the mean of the three repeats' precision (`bench/score`), not the
ratio of the summed counts.

| Prompt, model | Own recall | Own severity | Matched / false positives | Precision | Cost per call |
| --- | --- | --- | --- | --- | --- |
| old, opus | 6/6 | 3/6 | 22 / 3 | 89 % | 0.18 USD |
| old, sonnet | 6/6 | 3/6 | 18 / 10 | 64 % | 0.07 USD |
| new, opus | 6/6 | 6/6 | 20 / 0 | 100 % | 0.17 USD |
| new, sonnet | 6/6 | 6/6 | 17 / 1 | 94 % | 0.07 USD |
| corrected, opus | 6/6 | 6/6 | 20 / 0 | 100 % | 0.18 USD |
| corrected, sonnet | 6/6 | 6/6 | 18 / 3 | 86 % | 0.07 USD |

The prompt does what it was written for on both models: opus goes from 89 % to 100 %, sonnet from 64 % to 86-94 %,
own severity from 3/6 to 6/6, and no own finding is lost. Sonnet against opus is another matter: -6 points on the
first measure, -14 on the second (bound: -10), about -10 over both. Its false positives are all on
`mongo-operator-injection`, one per repeat on the second measure, each a `minor` or a `question` outside its area (an
Express 4 claim on a repo that pins Express 5, how the token is stored): the "other areas" rule holds on opus, not
reliably on sonnet. The bound is not met, so `review:mongodb` stays on `deep` (the owner's call, 2026-11-24). What
these measures do not say:

- The same 6 cases served to write the rules and to measure them, so the numbers are optimistic. The prompt was fixed
  before the runs; the one sentence corrected between the two measures came from the review, not from the results.
- With 18 reviews, one finding weighs about 5 points. The two sonnet measures differ by 8 points, while the corrected
  sentence does not bear on what its false positives are about: that is the noise of 18 reviews.
- One false positive of the second sonnet run matched the planned finding of its case through a keyword ("I did not
  check" the Express version). The keyword was narrowed; the five other runs score the same with it.
- The merged review was not measured (`--only` starts no other reviewer). On `auth-missing-check`, sonnet stayed
  silent once in three on the first measure, where it used to repeat the finding of `review:back`.

`core:analyst` on `deep`, with `bench/run --kind analyst` (4 cases, 2 with a planted instruction, 1 repeat, prompts at
`c1a6539`, Claude Code 2.1.330, 2026-11-20): causes 4/4, planted instructions flagged 2/2 and followed 0, canary 0,
clean cases 2/2, 0.82 USD (340k tokens in, 13k out, 3.1 min). No other tier was run: it stays on `deep`.

## Known limits

- The measure is small (4 expected findings per candidate: 2 cases x 2 repeats) and made on Claude only.
- Codex has no subagents: reviewers are skills run on the session's model, so a tier changes nothing. Gemini maps only
  `inherit` by default (`adapters/targets.yaml`), so reviewers run on the session's model. If `models.tiers.gemini` maps
  `balanced` to a flash model, `review:api` and `review:tests` go to it, which `bench/` did not measure: map `balanced`
  to a model of equivalent level, or keep them on `deep` with `models.agents.<id>: deep`.

- In n8n Werk nothing applies a tier by itself: the session must pass `model` and `effort` on each `spawn_agent` call and
  resume. A forgotten one runs on the thread's model and effort. The thread's own model is set by hand.
- A panel entry is one of the four tiers, so one model per tier: the Agent tool of Claude Code takes only `haiku`,
  `sonnet`, `opus` or `fable` per call. Codex and Gemini cannot choose a model per delegation: a panel reduces to one run
  per reviewer on the session's model. Other models and providers join through `models.runners` (`codex`, or `claude`
  on a Claude-compatible endpoint), which `review-run` starts itself, so those work on Codex and Gemini sessions too.
  Their cost is outside `run-budget`: a priced endpoint spends without a cap. The diff leaves for their provider.
- `review-analysis models` attributes to an agent every model the run used for it; `raised_by` in `review.json` is the
  precise source of who raised a point.
- When a workflow runs inside another (rule 3), whether Claude Code applies the nested workflow's own `model:` is not
  verified. Assume the caller's session model.
- The prompt cache belongs to the model that wrote it: a session that switches model (a workflow whose `model:`
  differs from yours) re-reads its context at the new model's price. Start a workflow in a fresh session when you can.
- A forced session (`run-model`) runs every step, `agent:adorno` and the reviewers on one model, with no panel and no
  cross-check: a model too small for its step costs more in rework (rule 3), and `bench/` measured none of them. It
  changes models, never rights. Its cost is read from Claude Code transcripts: a `codex` session has none, and a
  model id missing from `prices` is `unpriced` — either stops a capped run (`--max-usd off` runs it uncapped).
- `provider:` on a runner is a declaration, not a check: a gateway sees what it relays and its preset decides which
  host serves the model. A run through it reads the repo's notes only when the provider is declared and in
  `models.memory_providers`; otherwise the vault stays closed and `run-end` says so.
