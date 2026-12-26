# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.64.0", "axe-playwright-python==0.1.10"]
# ///
"""Captures the viewer's screens on the big synthetic volume for the PR (spec criterion 26): the home, the 600-event
run in Story and in Lanes, the memory, at 1440x1000 in dark and in light. Each capture whose mockup is in MOCKUPS
(mock-T-Home.png, mock-T-Run.png, mock-T-Memory.png) gets a twin with the two side by side, the viewer on the left.

Usage: uv run --script tests/journal-viewer.capture.py URL BIG_RUN MOCKUPS OUT
       URL a kit serve of tests/fixtures/journal/gen-volume.py's folder, BIG_RUN its big run; writes OUT/<screen>-<theme>.png
       and OUT/<screen>-<theme>-vs-mock.png, and prints each path written.
Exit: 0 done, 77 no browser (the same as tests/journal-viewer.smoke.py, whose Playwright pin this one repeats:
tests/journal-viewer.test.sh checks they are the same).
"""
import base64
import os
import sys
from datetime import datetime, timezone

NO_BROWSER = 77
SIZE = {"width": 1440, "height": 1000}
# screen: (hash, what tells it is drawn, its mockup)
SCREENS = {
    "home": ("", '#runs .kpis > [data-kpi="spent today"]', "mock-T-Home.png"),   # the fifth card: /api/usage answered
    "story": ("#run={big}", "#story .story-phase", "mock-T-Run.png"),
    "lanes": ("#run={big}&view=lanes", "#diagrams:not([hidden]) .diagram", "mock-T-Run.png"),   # Lanes itself, not Story's
    "memory": ("#memory", "#memory-health", "mock-T-Memory.png"),
}


def data_uri(path):
    with open(path, "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode()


def main(argv):
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    base, big, mockups, out = argv
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return NO_BROWSER
    os.makedirs(out, exist_ok=True)
    offset = 12 - datetime.now(timezone.utc).hour   # about noon, as the smoke test: gen-volume.py's today is that day
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Error as e:
            print(f"no browser: {str(e).splitlines()[0]}", file=sys.stderr)
            return NO_BROWSER
        for theme in ("dark", "light"):
            context = browser.new_context(timezone_id=f"Etc/GMT{-offset:+d}", viewport=SIZE)
            if theme == "light":   # what the theme menu stores (viewer/theme.js); nothing stored is dark
                context.add_init_script("localStorage.setItem('adorno-viewer-theme', 'light')")
            page = context.new_page()
            for screen, (route, drawn, mock) in SCREENS.items():
                page.goto(f"{base}/{route.format(big=big)}")
                page.wait_for_selector(drawn, state="attached")
                page.mouse.move(0, 0)
                shot = os.path.join(out, f"{screen}-{theme}.png")
                page.screenshot(path=shot)
                print(shot)
                if os.path.isfile(os.path.join(mockups, mock)):
                    pair = context.new_page()
                    pair.set_viewport_size({"width": 2 * SIZE["width"], "height": SIZE["height"]})
                    pair.set_content("<body style='margin:0;display:flex'>" + "".join(
                        f"<img src='{data_uri(p)}' width='{SIZE['width']}' height='{SIZE['height']}'>"
                        for p in (shot, os.path.join(mockups, mock))) + "</body>")
                    twin = os.path.join(out, f"{screen}-{theme}-vs-mock.png")
                    pair.screenshot(path=twin)
                    pair.close()
                    print(twin)
            context.close()
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
