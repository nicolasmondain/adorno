# Decisions — zero config: the plugin works on any repo, within a narrow scope

Date: 2026-12-02. Status: accepted (the owner's answers to the plan).

Context: the public plugin used to refuse every repo, since none is declared without a personal layer, so a visitor
could install it and do nothing. Now a repo that nothing declares gets an **implicit scope**, so the first command
works with no clone and no `local/`: `repos.yaml` › `implicit` (`max_level: L3`, every write denied but a pending
review), read by `repo-conf` (`implicit: true`) and enforced by `run-begin` and the write scripts.

| # | Decision | Why |
| --- | --- | --- |
| 1 | The scope covers **any repo the token can read**, not an allowlist. | The point is a first result on one's own repos without configuring anything; an allowlist is a configuration. GitHub already bounds what the token reaches. |
| 2 | A **pending review is allowed**, nothing else goes out: `workflow:pr:review` and `workflow:review:requested` (`implicit.pending`) open their run in `pending`; every other workflow only runs in `report`. | A pending review is visible only to its author, who reads and submits it: the first result is real and nothing reaches anyone by itself. A reply, a push or a PR is public the moment it exists. |
| 3 | The **guard hook ships in the plugin** (`hooks/hooks.json`, `ask` mode), with the instructions as the `adorno-instructions` skill. | Without them the plugin would have the scripts' limits but not the barrier against a direct `git push` or `gh pr comment`; the instructions carry the run and level rules every command reads first. |
| 4 | The scope is **data**: the registry's `implicit` block, validated by `bin/kit check` (a known `max_level`, every action denied but `review`, known workflows in `pending`), not code in the scripts. | The scripts only resolve it (`resolve.jq` makes it the only layer); changing what zero config allows is one reviewed edit of `repos.yaml`, and a block that lets an action through fails the check. A personal layer cannot carry its own (`bin/kit check` refuses `implicit` in `local/adorno.yaml`). |
| 5 | The scope **disappears as soon as a personal layer exists**: the built registry drops `implicit`, and an undeclared repo exits with code 3 again. | Someone who declared their repos meant those and no others; a repo they left out stays unregistered instead of quietly getting a scope they never chose. |

Consequences:

- A zero-config run says so (`implicit scope, zero config: reports and pending reviews only`), and a refusal quotes
  the way out: the `adorno-setup` skill, which needs a clone and `bin/kit install`.
- Installing with a personal layer on a machine that used the plugin alone ends the implicit scope: every repo not
  declared is refused until `adorno-setup` repo mode declares it.
- A write mode the user asks for on an implicit repo is refused, never narrowed to `report`: the workflow stops and
  says why.
- The plugin remains Claude Code only; Codex and Gemini keep the clone-and-install path.
