# Engineering — types (synthetic profile of the bench)

> Synthetic: written for `bench/`, it is nobody's profile. Its rules are stricter than the generic profile on
> purpose, so that a verdict can depend on one of them.

## Types

- **No type assertion**: an `as` other than `as const` is a major finding, whatever the reason given next to it.
- **Derive, never restate**: a union written by hand next to the constant it lists is a major finding.
