# Third-party notices

adorno is released under the terms of `LICENSE`. It ships items imported from the projects below, each under its own license: the full texts, with their copyright notices, are in the files listed for each one.

## addy

- Source: https://github.com/addyosmani/agent-skills at commit `702dac3bb2282d8c88c003acb15070e21331cd08`
- License: MIT, in `licenses/addy/LICENSE`
- Items: `skill/api-and-interface-design`, `skill/browser-testing-with-devtools`, `skill/ci-cd-and-automation`, `skill/code-review-and-quality`, `skill/code-simplification`, `skill/constraint-driven-development`, `skill/context-engineering`, `skill/debugging-and-error-recovery`, `skill/deprecation-and-migration`, `skill/documentation-and-adrs`, `skill/doubt-driven-development`, `skill/frontend-ui-engineering`, `skill/idea-refine`, `skill/incremental-implementation`, `skill/interview-me`, `skill/observability-and-instrumentation`, `skill/performance-optimization`, `skill/planning-and-task-breakdown`, `skill/security-and-hardening`, `skill/shipping-and-launch`, `skill/source-driven-development`, `skill/spec-driven-development`, `skill/test-driven-development`

## ponytail

- Source: https://github.com/DietrichGebert/ponytail at commit `c01848810e995f356b91dfcf5d1d24fa8c5dda67`
- License: MIT, in `licenses/ponytail/LICENSE`
- Items: `skill/ponytail`, `skill/ponytail-audit`, `skill/ponytail-debt`, `skill/ponytail-review`

## playwright

- Source: https://github.com/microsoft/playwright-cli at commit `e21cc1fbaaff0f57dedc4e1a07f174978f729403`
- License: Apache-2.0, in `licenses/playwright/LICENSE`
- Items: `skill/playwright-cli`

## anthropic

- Source: https://github.com/anthropics/skills at commit `719bc4d770751e89b8937629f83a2f87bcdef070`
- License: Apache-2.0, in `skills/webapp-testing/LICENSE.txt`
- Items: `skill/webapp-testing`

## jeffallan

- Source: https://github.com/Jeffallan/claude-skills at commit `2a775921812cc1621a104c29adc2a72d0d243b9d`
- License: MIT, in `licenses/jeffallan/LICENSE`
- Items: `skill/typescript-pro`

## impeccable

- Source: https://github.com/pbakaus/impeccable at commit `baf94cc174f06237455ae511b7c0fff5ee38390f`
- License: Apache-2.0, in `licenses/impeccable/LICENSE`, `licenses/impeccable/NOTICE.md`
- Items: `skill/impeccable`

## Changes made to the imported files

`kit import` re-serializes the YAML front matter of each imported `SKILL.md` (setting its `name`) and trims the whitespace around its body. At build, `kit build` adds `disable-model-invocation: true` to the imported skills no workflow or instruction of adorno names, so they stay out of the model's list. The text of each `SKILL.md` body and every other imported file are shipped unchanged.
