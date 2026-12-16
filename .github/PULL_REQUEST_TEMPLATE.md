<!-- Title: a Conventional Commit header, e.g. `feat(agents): add perf:redis`. It becomes the squash commit. -->

## What and why

<!-- What changes, and the reason. Link the issue: `Fixes #n`. -->

## Checklist

- [ ] `bin/kit check && bin/kit build && for t in tests/*.test.sh; do $t || break; done` passes
- [ ] `src/`, `dist/`, `vendor/`, `kit.yaml`, `kit.lock` and `repos.yaml` changes are committed together; `dist/` and `vendor/` not edited by hand
- [ ] No secret, personal data or private journal in the diff
