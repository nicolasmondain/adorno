# Third-party notices

adorno is released under the terms of `LICENSE`. It ships items imported from the projects below, each under its own license: the full texts, with their copyright notices, are in the files listed for each one.

## addy

- Source: https://github.com/addyosmani/agent-skills at commit `57d90c8b288b6d87787e6451f24af6e095ef4488`
- License: MIT, in `licenses/addy/LICENSE`
- Items: `skill/api-and-interface-design`, `skill/browser-testing-with-devtools`, `skill/ci-cd-and-automation`, `skill/code-review-and-quality`, `skill/code-simplification`, `skill/constraint-driven-development`, `skill/context-engineering`, `skill/debugging-and-error-recovery`, `skill/deprecation-and-migration`, `skill/documentation-and-adrs`, `skill/doubt-driven-development`, `skill/frontend-ui-engineering`, `skill/idea-refine`, `skill/incremental-implementation`, `skill/interview-me`, `skill/observability-and-instrumentation`, `skill/performance-optimization`, `skill/planning-and-task-breakdown`, `skill/security-and-hardening`, `skill/shipping-and-launch`, `skill/source-driven-development`, `skill/spec-driven-development`, `skill/test-driven-development`

## ponytail

- Source: https://github.com/DietrichGebert/ponytail at commit `ebd8654c2c627f721eb8f9c0d1bd4090a29f9e10`
- License: MIT, in `licenses/ponytail/LICENSE`
- Items: `skill/ponytail`, `skill/ponytail-audit`, `skill/ponytail-debt`, `skill/ponytail-review`

## playwright

- Source: https://github.com/microsoft/playwright-cli at commit `57a222af808cdabefb76413a8f4f10f8562e4ca2`
- License: Apache-2.0, in `licenses/playwright/LICENSE`
- Items: `skill/playwright-cli`

## anthropic

- Source: https://github.com/anthropics/skills at commit `c82f95bc9d46711013adb11f692bcd915f559ce0`
- License: Apache-2.0, in `skills/webapp-testing/LICENSE.txt`
- Items: `skill/webapp-testing`

## jeffallan

- Source: https://github.com/Jeffallan/claude-skills at commit `a18b83dc75227e1900e1cdd450d5834dd6cf7e9f`
- License: MIT, in `licenses/jeffallan/LICENSE`
- Items: `skill/typescript-pro`

## impeccable

- Source: https://github.com/pbakaus/impeccable at commit `f28c8037d990fc9231c2bf7d80bd5e2bdad246dd`
- License: Apache-2.0, in `licenses/impeccable/LICENSE`, `licenses/impeccable/NOTICE.md`
- Items: `skill/impeccable`

## Changes made to the imported files

`kit import` re-serializes the YAML front matter of each imported `SKILL.md` (setting its `name`) and trims the whitespace around its body. At build, `kit build` adds `disable-model-invocation: true` to the imported skills no workflow or instruction of adorno names, so they stay out of the model's list. The text of each `SKILL.md` body and every other imported file are shipped unchanged.
