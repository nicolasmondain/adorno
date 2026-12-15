# Engineering — scale (synthetic profile of the bench)

> Synthetic: written for `bench/`, it is nobody's profile.

## Volume

- **Bounded reads**: a list query without a limit is a major finding, even behind an admin route.

## Errors

- **No silent default**: a `catch` that returns a default value without logging the error is a blocker.
