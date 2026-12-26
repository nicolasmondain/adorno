# Third-party notices · the run-journal viewer

The viewer (`viewer/`) is part of adorno (MIT, see `LICENSE` at the repository's root). It holds values, measures and
files from the works below, each under its own licence.

## n8n-io/werk · Apache License 2.0

- Source: the n8n-io/werk repository, commit `210d832`.
- What was copied: the values of its design tokens (`apps/desktop/src/renderer/src/styles/tokens.css` and
  `styles/themes/n8n.css`, `n8n-dark.css`, `n8n-light.css`: colours of the dark and light modes, type scale, radii,
  control heights, spacing, motion, shadows), the measures and states of its components (button, tabs, badge, status
  dot, input, tooltip, empty state, panel header), its stroke rule for icons (`components/icons.tsx`), its three
  colour modes (`lib/theme.ts`) and its app layout (rail, sidebar, title bar, tab strip, right panel, status bar).
- What changed: nothing was copied as a file. The values sit in `viewer/tokens.css` under the same names; the
  components, the modes and the layout were rewritten in plain HTML, CSS and JavaScript. Values are pinned at that
  commit, with no automatic sync (`tests/journal-viewer.tokens.py` compares them with a local checkout).
- Not taken: the names, logos and mascot of n8n and of werk (the licence grants no trademark right, § 6).
- Licence text: the Apache License, Version 2.0, <https://www.apache.org/licenses/LICENSE-2.0> (also the `LICENSE`
  file of n8n-io/werk).

## Lucide · ISC License (and the Feather MIT License)

The icons of `viewer/icons.js` are Lucide's path data (lucide.dev): book-open, bot, chart-gantt, check, chevron-down,
chevron-left, chevron-right, circle-alert, circle-help, circle-pause, clock, copy, dollar-sign, file, folder,
git-branch, git-compare, git-pull-request, history, library, menu, minus, monitor, moon, package, panel-left,
panel-right, play, plus, search, shield-alert, sun, terminal, x.

```text
ISC License

Copyright (c) 2026 Lucide Icons and Contributors

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
```

Some Lucide icons derive from the Feather project (among the ones above: check, chevron-down, chevron-left,
chevron-right, circle-alert, circle-help, circle-pause, clock, dollar-sign, minus, monitor, moon, plus, search,
terminal, x):

```text
The MIT License (MIT)

Copyright (c) 2013-present Cole Bemis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Inter · SIL Open Font License 1.1

`viewer/fonts/inter-latin-wght-normal.woff2` is Inter (latin subset, weight axis, normal style), from the npm package
`@fontsource-variable/inter` 5.3.2. Copyright 2016 The Inter Project Authors (https://github.com/rsms/inter). Licence
text: `viewer/fonts/OFL.txt`.

## Tailwind CSS · MIT License

Two colours of `viewer/tokens.css` (the status dot's good and bad tones, which werk takes from Tailwind's palette) are
Tailwind CSS v4's `emerald-500` and `red-500`. Copyright (c) Tailwind Labs, Inc.; MIT License,
<https://github.com/tailwindlabs/tailwindcss/blob/main/LICENSE>.
