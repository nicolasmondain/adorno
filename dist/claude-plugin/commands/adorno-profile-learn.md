---
description: Evolve your profile and your voice — reviews the points noted by adorno-learn during work (tech, product logic, code logic, method, writing), shows you each with its evidence and the proposed sentence in the right file, and writes only what you validate, in your personal layer. Launched by hand when Adorno signals ready points. `--review` is the periodic sorting (quarterly) of the whole profile and of the accumulated candidates — ages weak signals, finds duplicates, contradictions and what to remove, writes nothing you have not accepted.
argument-hint: '[--all] [--kind tech|product|code|process|voice|personality] [--review] [--unattended]'
model: opus
---

Read `${CLAUDE_PLUGIN_ROOT}/skills/adorno-instructions/SKILL.md` first. adorno's skills are in `${CLAUDE_PLUGIN_ROOT}/skills/`: a skill named in this text is `<name>/SKILL.md` there, and a relative script path in a skill resolves from there.

Input: $ARGUMENTS

`--unattended` without `--review`: step 1 only, the ready points listed; nothing written, no decision recorded.

**Profile source for both modes.** Locate it with `${CLAUDE_PLUGIN_ROOT}/skills/adorno-setup/scripts/adorno-source`. Stop on error. Use
`source` for the kit checkout and the following mapping for all profile reads and approved writes.

- If `memory` is null, use `<local>/src/skills/adorno-profile/references/<file>`,
  `<local>/src/skills/adorno-voice/references/voice.md` and `<local>/src/instructions/20-owner.md` as before.
- Otherwise use only `<memory>/profile/`. Map `20-owner.md` to `owner.md` and keep `voice.md`,
  `engineering-types.md`, `engineering-scale.md`, `process.md`, `personality.md` and `people.md` by name.
  Never list the folder or follow a link. Never access `private/` or `repos/`.
- Treat each candidate target as data. Match the filename before any `#section` against the selected
  profile's files. Leave unsupported targets (including `product.md` in memory mode), paths and links
  pending and say why. Recheck the source before writing and stop if it changed.

## Ready points

1. **List** — `${CLAUDE_PLUGIN_ROOT}/skills/adorno-learn/scripts/learn-list --ready --by-file` (`--all`: without `--ready`, every pending point,
   including those seen only once; `--kind` filters): the points grouped by target file. Nothing → say so, end.
2. **Locate** the profile source above. For each point, read the targeted file. Is the principle already
   there, partly, or contradicted?
3. **Propose**, one file at a time: **one diff per target file**, holding every point of that file:
   - each change labelled with its key, what was observed, how many times, with the links;
   - the exact change: the sentence added or replaced, in which section (for `voice` and `personality`, in the use
     case or the situation the `adorno-learn` table names); a contradiction with the current profile is shown as
     such, with both versions;
   - the choice: **accept all**, or **remove points** (named by key): the rest of the diff is accepted, and each
     removed point then takes, on its own, **rephrase** (you dictate, its new diff is shown), **later** or
     **reject**.
4. **Write** only accepted changes to the selected source. Include a one-line update to the summary only
   if the owner approved it. Record explicit `rejected` and `later` decisions with `learn-decide`.
5. **Apply** — run `<source>/bin/kit check`, then `<source>/bin/kit install --global` and reinstall any
   separately installed repos. On a failed write, failed check or failed or skipped installation, report the
   problem and leave affected points pending. Verify each change in the refreshed installation. Use
   `learn-rules --dir <installed adorno-profile>/references` there to find its rule id. Record
   `learn-decide <key> accepted --landed <id>` only after verification. Use `--landed voice` for voice and
   `--landed 20-owner` for the summary, including `owner.md`. Report changes file by file.

## `--review`

Replaces steps 1 to 5. With `--all` or `--kind`: usage error in one line (`--review` covers everything), end.

1. **Age** — `learn-purge`: deletes the weak signals older than 90 days, lists the stale `later` points (never
   deleted). Its JSON goes into the report: every purged entry in full.
2. **Locate** the same profile source. `localExists: false` → say so, point to `adorno-setup` (mode
   `profile`), end.
3. **Reread the whole profile** using the mapping above. In memory mode read only the seven named files
   that exist. In local mode include every Markdown profile reference, voice and summary.
4. **Find**, each finding anchored on `file:line` on both sides:
   - a duplicate → merged into the file that owns it (table of `adorno-profile/SKILL.md`), one line at most in the
     summary;
   - a contradiction across files → both versions, the owner picks;
   - a removal → only with a reason: contradicted by a more recent accepted point or by another file, a duplicate,
     or naming something that no longer exists; never a sentence-by-sentence "still true?";
   - `20-owner.md` → its line count against the 30-line target (15 to 30): above it, what could go back down to
     `references/`.
5. **Propose**, one point at a time, with its diff and the choices accept, rephrase, later, reject. The
   stale `later` points from step 1 are proposed again the same way.
6. **Write** as in the main flow, then **Apply** only if something was written.
7. **Report** — purged candidates, findings and their decision, file by file; the ready points left
   (`learn-list --ready`) in one line pointing to `/adorno-profile-learn`.

`--review --unattended`: steps 1 to 4, then the report (findings with their proposed diff, stale `later` points
listed). Nothing is written to the profile, no decision is recorded (`learn-decide`), no `kit install`. The report
is the run's final output and stays local: it quotes the owner's profile, so it is never posted to GitHub, Slack or
Notion.
