# Third-party notices

adorno is released under the terms of `LICENSE`. It ships items imported from the projects below, each under its own license: the full texts, with their copyright notices, are in the files listed for each one.

## addy

- Source: https://github.com/addyosmani/agent-skills at commit `e997ac5b9a74eab332d5e9793bb38a38c8cfdd74`
- License: MIT, in `licenses/addy/LICENSE`
- Items: `skill/api-and-interface-design`, `skill/browser-testing-with-devtools`, `skill/ci-cd-and-automation`, `skill/code-review-and-quality`, `skill/code-simplification`, `skill/constraint-driven-development`, `skill/context-engineering`, `skill/debugging-and-error-recovery`, `skill/deprecation-and-migration`, `skill/documentation-and-adrs`, `skill/doubt-driven-development`, `skill/frontend-ui-engineering`, `skill/idea-refine`, `skill/incremental-implementation`, `skill/interview-me`, `skill/observability-and-instrumentation`, `skill/performance-optimization`, `skill/planning-and-task-breakdown`, `skill/security-and-hardening`, `skill/shipping-and-launch`, `skill/source-driven-development`, `skill/spec-driven-development`, `skill/test-driven-development`

## ponytail

- Source: https://github.com/DietrichGebert/ponytail at commit `ebd8654c2c627f721eb8f9c0d1bd4090a29f9e10`
- License: MIT, in `licenses/ponytail/LICENSE`
- Items: `skill/ponytail`, `skill/ponytail-audit`, `skill/ponytail-debt`, `skill/ponytail-review`

## playwright

- Source: https://github.com/microsoft/playwright-cli at commit `bca79d3697a752a0b7fbfaeb09bcff18b9dab0a2`
- License: Apache-2.0, in `licenses/playwright/LICENSE`
- Items: `skill/playwright-cli`

## anthropic

- Source: https://github.com/anthropics/skills at commit `6e83444ffacecd38b93d1be8381967de84a427f6`
- License: Apache-2.0, in `skills/webapp-testing/LICENSE.txt`
- Items: `skill/webapp-testing`

## jeffallan

- Source: https://github.com/Jeffallan/claude-skills at commit `111c923e6f2dd4ce293265af55662f1c36deb823`
- License: MIT, in `licenses/jeffallan/LICENSE`
- Items: `skill/typescript-pro`

## impeccable

- Source: https://github.com/pbakaus/impeccable at commit `4832897cc8393c2000e5f0c6d92b85bb1cd7940a`
- License: Apache-2.0, in `licenses/impeccable/LICENSE`, `licenses/impeccable/NOTICE.md`
- Items: `skill/impeccable`

## Changes made to the imported files

`kit import` re-serializes the YAML front matter of each imported `SKILL.md` (setting its `name`) and trims the whitespace around its body. At build, `kit build` adds `disable-model-invocation: true` to the imported skills no workflow or instruction of adorno names, so they stay out of the model's list. The text of each `SKILL.md` body and every other imported file are shipped unchanged.
