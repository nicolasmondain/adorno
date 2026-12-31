# Working on adorno

The rules for a change to this repo (where to put what, the checks to run, branches and pull requests) are in
[AGENTS.md](../AGENTS.md). This page says how to contribute, then lists the commands.

## How to contribute

- **A feature**: open an issue with the feature form before a large change, so the approach is agreed before you build
  it. [AGENTS.md](../AGENTS.md) › "Where to put what" tells you which file a new item goes in.
- **A pull request**: keep it small and focused. Branch, title and checks:
  [AGENTS.md](../AGENTS.md) › Branches and pull requests, After every change.

Bugs, questions and vulnerabilities: see [SUPPORT.md](../SUPPORT.md).

Everyone taking part follows the [code of conduct](../CODE_OF_CONDUCT.md).

## Kit commands

```sh
bin/kit check [--dist]       # validates (and checks that the committed dist/ is up to date)
bin/kit init                 # first install: doctor, local/ from local.example/ if none, check, install --global
bin/kit update               # git pull --ff-only, then reinstalls the global install the way it was made
bin/kit doctor               # checks the minimum versions of jq, python3, gh and uv
bin/kit build                # regenerates dist/ and the marketplace (never with local/)
bin/kit list                 # everything available, with its provenance
bin/kit conf [owner/repo]    # the settings a repo resolves
bin/kit new agent fix:flaky  # or: new workflow ci:flaky, new skill <name>
bin/kit import [--update]    # imported skills and agents (commits pinned in kit.lock)
bin/kit import --check       # how far each import is behind upstream and which items changed (changes nothing in the repo; `kit serve` › Skills shows the result; CI runs it weekly and opens a PR)
bin/kit install PATH|--global|--workspace NAME [--targets claude,codex] [--public-only] [--dry-run]
bin/kit uninstall PATH|--global|--workspace NAME
bin/kit serve [--port 8765]  # replay your runs in a browser, on 127.0.0.1 only (docs/journal.md)
bin/kit journal enrich RUN   # read a run's Claude Code transcripts again (models, tokens)
tests/adorno-github.test.sh     # tests of the GitHub scripts, no network
tests/adorno-journal.test.sh # tests of the run journal: format, redaction, hooks, transcripts
tests/adorno-flow.test.sh    # tests of a run's flow (adorno-flow): ascii, mermaid without free text, --until
tests/kit-serve.test.sh      # tests of the journals' local server
tests/journal-viewer.test.sh # tests of the viewer, in Chromium when Playwright is there (with axe-playwright-python, test only)
tests/adorno-watch.test.sh   # tests of the watch scripts, no connector
tests/adorno-slack.test.sh   # tests of the Slack read and send commands, no connector
tests/adorno-llm.test.sh     # tests of the call to an external model, no network
tests/kit.test.sh            # tests of bin/kit: validation, install, uninstall
tests/adorno-setup.test.sh   # tests of the setup (adorno source, voice samples)
tests/adorno-learn.test.sh   # tests of the learning profile
tests/adorno-inputs.test.sh  # tests of the reading of a request's links
tests/deps-update.test.sh    # tests of the weekly dependency PRs, no network
tests/bench.test.sh          # tests of the reviewer benchmark: cases, routing, runner and scoring, no model
# CI also runs them on macOS, with /bin/bash 3.2
```

## Dependency updates

Every Monday, the `deps` workflow runs `bin/deps_update.py`, which opens or refreshes one PR per outdated group:

| Group | What it covers | Branch |
| --- | --- | --- |
| `imports` | the skills of `kit.yaml`, with `dist/` rebuilt | `build/update-imports` |
| `python` | the `==` pins in the headers of the Python scripts | `build/update-python` |
| `actions` | the GitHub Actions, pinned by commit | `ci/update-actions` |

Nothing is merged for you. A branch you committed to is no longer refreshed: merge the PR, or delete the branch to get
a new one. A PR you close comes back the next week while its group is outdated. The `package.json` files of `bench/cases/` are test cases, left out on purpose.

It needs the `DEPS_UPDATE_TOKEN` repository secret: a fine-grained token limited to this repo, with read and write on
Contents, Pull requests and Workflows. When it is missing or expired, the run is red: create a new one and replace the
secret. To run it now: `gh workflow run deps.yml`.

## What `kit install` guarantees

`kit install` is idempotent, removes what has disappeared from the kit and touches neither your files nor those you
modified. In a repo, everything it installs is added to `.git/info/exclude` (nothing can be committed by mistake), it
never writes into a `CLAUDE.md` or `AGENTS.md` tracked by the repo (Claude then gets `.claude/rules/adorno.md`),
and next to a global install (with your personal layer) it leaves the instructions to that one for Claude,
Codex and Gemini. Your full registry lives in `~/.adorno/registry.json`, outside any repo, read-only; each
install with your layer rewrites it, and the scripts warn when `local/` has changed since. An invalid settings file
stops the install before any write.
A checkout older than what is already installed (or missing the recorded commit) only warns on stderr, offline, and
the install goes on; run `git pull` in the checkout, then install again.
