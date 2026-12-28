"""Compare the design tokens of viewer/tokens.css with the checkout of the design system they were copied from.

Usage: python3 tests/journal-viewer.tokens.py CHECKOUT [TOKENS_CSS]
CHECKOUT is the source repository's root (its styles are under apps/desktop/src/renderer/src/styles); TOKENS_CSS
defaults to viewer/tokens.css. Every token of TOKENS_CSS that the source defines, or that carries one of its name
families, must hold the source's value in dark and in light, whitespace aside. Each difference is printed as
`token · mode · viewer value · source value`. Local files only: nothing is fetched, and CI does not run it (no
checkout there). Exit: 0 every value matches, 1 a difference or a token the source does not define, 2 usage.
"""
import os
import re
import sys

STYLES = os.path.join("apps", "desktop", "src", "renderer", "src", "styles")
SHARED = ("tokens.css", os.path.join("themes", "n8n.css"))
MODES = {"dark": os.path.join("themes", "n8n-dark.css"), "light": os.path.join("themes", "n8n-light.css")}
FAMILIES = re.compile(r"--(color-|shadow-|text-|tracking-|radius-|control-height|input-height|space-|duration-|ease-|"
                      r"content-width|font-sans|font-mono|font-display)")


def blocks(path):
    """[(selector, {token: value})] of a stylesheet of custom properties, comments dropped."""
    css = re.sub(r"/\*.*?\*/", "", open(path, encoding="utf-8").read(), flags=re.S)
    out = []
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        tokens = dict((m[0], " ".join(m[1].split())) for m in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body))
        out.append((" ".join(selector.split()), tokens))
    return out


def same(a, b):
    squeeze = lambda v: re.sub(r"\s*([(),])\s*", r"\1", v).strip()
    return squeeze(a) == squeeze(b)


def main(argv):
    if len(argv) not in (1, 2):
        print(__doc__, file=sys.stderr)
        return 2
    styles = os.path.join(argv[0], STYLES)
    shared = {}
    for name in SHARED:
        for _, tokens in blocks(os.path.join(styles, name)):
            shared.update(tokens)
    source = {mode: dict(shared) for mode in MODES}
    for mode, name in MODES.items():
        for _, tokens in blocks(os.path.join(styles, name)):
            source[mode].update(tokens)
    ours = blocks(argv[1] if len(argv) == 2 else os.path.join(os.path.dirname(__file__), "..", "viewer", "tokens.css"))
    viewer = {"dark": {}, "light": {}}
    for selector, tokens in ours:   # dark under :root, light over it
        if "light" not in selector:
            viewer["dark"].update(tokens)
    viewer["light"].update(viewer["dark"])
    for selector, tokens in ours:
        if "light" in selector:
            viewer["light"].update(tokens)
    known = set(source["dark"]) | set(source["light"])
    differ = compared = 0
    for mode in MODES:
        for token, value in sorted(viewer[mode].items()):
            if token not in known and not FAMILIES.match(token):
                continue   # the viewer's own token
            compared += 1
            theirs = source[mode].get(token)
            if theirs is None or not same(value, theirs):
                differ += 1
                print(f"{token} · {mode} · {value} · {theirs if theirs is not None else '(not defined)'}")
    print(f"{compared} token values compared, {differ} different")
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
