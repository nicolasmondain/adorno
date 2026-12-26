# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.64.0", "axe-playwright-python==0.1.10"]
# ///
"""Captures the viewer's screens on the big synthetic volume for the PR (spec criterion 38): the home, the 600-event run
in Story and in Lanes, the memory, the imported skills, at 1440x1000, and the home at 390x800 (mobile), each in dark
and in light. Each capture whose mockup is in MOCKUPS, as <screen>-<theme>.png or else <screen>.png (home, story,
lanes, memory, skills, mobile), gets a twin with the two side by side, the viewer on the left.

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
DESKTOP, PHONE = {"width": 1440, "height": 1000}, {"width": 390, "height": 800}
# screen: (hash, what tells it is drawn, its size)
SCREENS = {
    "home": ("", '#runs .kpis > [data-kpi="spent today"]', DESKTOP),   # the fifth card: /api/usage answered
    "story": ("#run={big}", "#story .story-phase", DESKTOP),
    "lanes": ("#run={big}&view=lanes", "#diagrams:not([hidden]) .diagram", DESKTOP),   # Lanes itself, not Story's
    "memory": ("#memory", "#memory-health", DESKTOP),
    "skills": ("#skills", "#skills tr[data-skill]", DESKTOP),
    "mobile": ("", "#runs tr[data-run]", PHONE),   # the home under the top bar, over the bottom tabs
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
            context = browser.new_context(timezone_id=f"Etc/GMT{-offset:+d}")
            if theme == "light":   # what the theme menu stores (viewer/theme.js); nothing stored is dark
                context.add_init_script("localStorage.setItem('adorno-viewer-theme', 'light')")
            page = context.new_page()
            for screen, (route, drawn, size) in SCREENS.items():
                page.set_viewport_size(size)
                page.goto(f"{base}/{route.format(big=big)}")
                page.wait_for_selector(drawn, state="attached")
                page.mouse.move(0, 0)
                shot = os.path.join(out, f"{screen}-{theme}.png")
                page.screenshot(path=shot)
                print(shot)
                mock = next((m for m in (os.path.join(mockups, f"{screen}-{theme}.png"), os.path.join(mockups, f"{screen}.png"))
                             if os.path.isfile(m)), None)
                if mock:
                    pair = context.new_page()
                    pair.set_viewport_size({"width": 2 * size["width"], "height": size["height"]})
                    pair.set_content("<body style='margin:0;display:flex'>" + "".join(
                        f"<img src='{data_uri(p)}' width='{size['width']}' height='{size['height']}'>"
                        for p in (shot, mock)) + "</body>")
                    twin = os.path.join(out, f"{screen}-{theme}-vs-mock.png")
                    pair.screenshot(path=twin)
                    pair.close()
                    print(twin)
            context.close()
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
