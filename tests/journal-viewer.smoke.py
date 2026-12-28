# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.64.0", "axe-playwright-python==0.1.10"]
# ///
"""Browser smoke test of the journal viewer (viewer/), driven by the keyboard, against a running `kit serve`.

Usage: uv run --script tests/journal-viewer.smoke.py URL RUN OTHER_RUN LARGE_RUN LIVE_RUN SILENT_RUN STOPPED_RUN SCREENSHOT.png
       uv run --script tests/journal-viewer.smoke.py --install     (downloads the pinned Chromium, once)
       uv run --script tests/journal-viewer.smoke.py --volume URL BIG_RUN   (the big volume at 1440x1000: volume())
       uv run --script tests/journal-viewer.smoke.py --states URL EMPTY_URL BROKEN_RUN   (the empty and error states: states())
LIVE_RUN and SILENT_RUN are open runs dated from now, STOPPED_RUN a run stopped today (tests/fixtures/journal/gen-recent.py).
Six more screenshots go next to the first: the home as viewer-home.png (dark, the default) and
viewer-home-light.png, the text log with a focused row as viewer-log-focus.png, the lanes at 320 px as viewer-lanes-320.png,
the memory with a triage draft as viewer-memory-triage.png, its decisions block ready to copy as viewer-memory-decisions.png.
Exit: 0 every check passed, 1 a check failed, 77 no browser to run them in (tests/journal-viewer.test.sh says so).
The one place where the Playwright and axe versions are pinned; the test runs it with `uv run --offline`, so nothing is
downloaded behind your back.
"""
import base64
import json
import os
import re
import subprocess
import sys
import urllib.request
from urllib.parse import urlencode
from datetime import datetime, timedelta, timezone

NO_BROWSER = 77
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name}" + (f"\n       {detail}" if detail else ""))


def api(base, path):
    with urllib.request.urlopen(base + path) as response:
        return json.load(response)


def figure(n):   # model.js formatCount
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{round(n / 1e3)}k" if n >= 1e4 else f"{n / 1e3:.1f}k" if n >= 1e3 else str(n)


def clock(ms):   # model.js formatClock
    s = ms // 1000
    rest = f"{(s % 3600) // 60:02d}:{s % 60:02d}"
    return f"{s // 3600}:{rest}" if s >= 3600 else rest


def duration(ms):   # model.js formatDuration
    s = round(ms / 1000)
    return f"{s} s" if s < 60 else f"{s // 60} min {s % 60:02d} s" if s < 3600 else f"{s // 3600} h {(s % 3600) // 60:02d} min"


def key_moment(e):   # story.js › key: what a phase of Story tells
    return (e["type"] in ("agent.spawn", "agent.return", "run.end") or (e["type"] == "guard" and e["d"].get("decision") == "deny")
            or (e["type"] == "github" and e["d"].get("action") == "open_pr"))


def story_lines(r):
    """Story as spec criteria 12-13 tell it: per section (a phase, or a stretch outside them, by start), its name, its
    lines (["e", event index] or ["r", a review card's time]) in time order, at most 10, then its "+ N more" text."""
    phases = {s["index"]: [s["start"], s["name"], []] for s in r["steps"]}
    sections, outside = list(phases.values()), None
    for e in r["events"]:
        if e.get("step") in phases:
            phases[e["step"]][2].append(e)
            outside = None
        else:
            if outside is None:
                outside = [e["t"], "Outside the phases" if r["steps"] else "The run", []]
                sections.append(outside)
            outside[2].append(e)
    reviews, cards, k = (r["story"] or {}).get("reviews", []), {}, 0
    for e in r["events"]:   # a review card goes before the first event at or after its time
        while k < len(reviews) and reviews[k]["t"] <= e["t"]:
            cards.setdefault(e["i"], []).append(["r", clock(reviews[k]["t"])])
            k += 1
    told = []
    for _, name, events in sorted(sections, key=lambda s: s[0]):
        items = [x for e in events for x in cards.get(e["i"], []) + ([["e", e["i"]]] if key_moment(e) else [])]
        more = len(items) - len(items[:10]) + sum(1 for e in events if not key_moment(e))
        calls = sum(1 for e in events if e["type"] == "tool.call")
        told.append([name, items[:10], (f"+ {more} more" + (f" ({calls} tool call{'' if calls == 1 else 's'})" if calls else "")) if more else None])
    return told


# Story as drawn: per section, its name, its lines (["e", i] or ["r", a review card's time]) and its "+ N more" text.
DRAWN_STORY = """(ss) => ss.map((s) => [s.querySelector('h2 span').textContent,
    [...s.querySelectorAll('.story-lines > li:not(.more)')].map((l) => l.dataset.i !== undefined ? ['e', +l.dataset.i] : ['r', l.querySelector('time').textContent]),
    s.querySelector('.story-lines > .more')?.textContent ?? null])"""

# a token's computed value, for a property: what a computed style is compared with
TOKEN = """(name, prop = 'color') => { const probe = document.createElement('i'); document.body.append(probe);
    probe.style[prop] = `var(${name})`; const out = getComputedStyle(probe)[prop]; probe.remove(); return out; }"""


# the triage row of each Inbox card drawn: whether its meta line wraps, then per verb button its value, variant, icon,
# height, top and bottom (spec criterion 27)
TRIAGE_ROW = """() => [...document.querySelectorAll('#memory li.point')].filter((c) => c.checkVisibility()).map((c) => {
    const line = c.querySelector('.line').getBoundingClientRect().height, route = c.querySelector('.route').getBoundingClientRect().height;
    return [c.dataset.key, line > 1.5 * route, [...c.querySelectorAll('button.verb')].map((b) => { const r = b.getBoundingClientRect();
      return [b.value, [...b.classList].filter((k) => k.startsWith('btn-') && k !== 'btn-sm').join(' '), b.querySelector('svg.icon') !== null,
              r.height, r.top, r.bottom]; })]; })"""


def triage_aligned(rows):
    """(ok, detail): in every card the verbs as criterion 27 has them, one height in every card, one top and one bottom per row
    (0.5 px); and both a card whose meta line wraps and one whose meta line does not."""
    looks = [["accept", "btn-outline", True], ["reject", "btn-destructive", True], ["later", "btn-ghost", True], ["rephrase", "btn-ghost", False]]
    heights = {b[3] for _, _, bs in rows for b in bs}
    ok = (rows != [] and all([b[:3] for b in bs] == looks for _, _, bs in rows) and len(heights) == 1
          and all(max(b[4] for b in bs) - min(b[4] for b in bs) <= 0.5 and max(b[5] for b in bs) - min(b[5] for b in bs) <= 0.5 for _, _, bs in rows))
    return ok, str([[k, w, [[round(x, 1) for x in b[3:]] for b in bs]] for k, w, bs in rows][:3]) + f" heights {sorted(heights)}"


# the sidebar folded or not: the toggle's state, the sidebar and the rail shown, the window bar's width, where the main
# column starts, the crumbs after the window bar
FOLDED = """() => { const r = (s) => document.querySelector(s).getBoundingClientRect();
    return [document.getElementById('sidebar-toggle').getAttribute('aria-expanded'), document.getElementById('sidebar').checkVisibility(),
            document.querySelector('.app-rail').checkVisibility(), Math.round(r('.window-bar').width), Math.round(r('.app-main').left),
            r('#crumbs').left >= r('.window-bar').right]; }"""

# what the diagram is painted with: the outlined bars and the selected one's stroke width, then whether each part takes
# its token (the selected bar's ink, a bar's accent, its label, a phase, the playhead, a tick, the replay bar, its track)
DIAGRAM_PAINT = """() => { const probe = document.createElement('i'); document.body.append(probe);
    const token = (name, prop) => { probe.style[prop] = `var(${name})`; const out = getComputedStyle(probe)[prop]; probe.style[prop] = ''; return out; };
    const css = (s, p) => { const n = document.querySelector(s); return n ? getComputedStyle(n)[p] : null; };
    const out = [[...document.querySelectorAll('.diagram .delegation.selected')].map((g) => g.dataset.lane),
        css('.diagram .delegation.selected .agent-bar', 'strokeWidth'),
        css('.diagram .delegation.selected .agent-bar', 'stroke') === token('--color-ink', 'stroke'),
        css('.diagram .delegation:not(.selected) .agent-bar', 'fill') === token('--color-accent-1', 'fill'),
        css('.diagram .bar-label', 'fill') === token('--color-on-accent-1', 'fill'),
        css('.diagram .rail .phase', 'backgroundColor') === token('--color-surface-strong', 'backgroundColor'),
        css('.diagram .playhead', 'stroke') === token('--attention-mark', 'stroke'),
        css('.diagram .tick-line', 'stroke') === token('--color-ink', 'stroke'),
        css('#playback', 'backgroundColor') === token('--color-surface-card', 'backgroundColor')
            && css('#scrub', 'accentColor') === token('--color-ink', 'accentColor')];
    probe.remove(); return out; }"""

# Lucide icons of the validated mockups (source/plan-mockups.html), sorted
MOCKUP_ICONS = ["book-open", "bot", "chart-gantt", "check", "chevron-down", "chevron-left", "chevron-right", "circle-alert", "circle-pause",
                "clock", "copy", "dollar-sign", "file", "folder", "git-branch", "git-compare", "git-pull-request", "history", "library",
                "menu", "monitor", "moon", "panel-left", "panel-right", "play", "search", "shield-alert", "sun", "terminal", "x"]

# the title bar's parts, as [class, text]; the status bar's texts, left then right
CRUMBS = "() => [...document.getElementById('crumbs').children].map((c) => [c.className, c.textContent])"
STATUS = """() => [[...document.querySelectorAll('#status-where > span')].map((s) => s.textContent),
    [...document.querySelectorAll('#status-what > span')].map((s) => s.textContent)]"""


def main(argv):
    if argv == ["--install"]:
        extra = ["--with-deps"] if os.environ.get("GITHUB_ACTIONS") and sys.platform.startswith("linux") else []
        return subprocess.run([sys.executable, "-m", "playwright", "install", *extra, "chromium"]).returncode
    if argv[:1] == ["--volume"]:
        return volume(argv[1:])
    if argv[:1] == ["--states"]:
        return states(argv[1:])
    if len(argv) != 8:
        print(__doc__, file=sys.stderr)
        return 2
    base, run_id, other_id, large_id, live_id, silent_id, stopped_id, shot = argv
    try:
        from playwright.sync_api import Error, expect, sync_playwright
    except ImportError:
        return NO_BROWSER
    run = api(base, f"/api/runs/{run_id}")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Error as e:
            print(f"no browser: {str(e).splitlines()[0]}", file=sys.stderr)
            return NO_BROWSER
        problems, elsewhere, methods = [], [], []
        # Every page reads the clock in the zone where it is now about noon: the runs gen-recent.py dates up to two
        # hours back start today at any hour the test runs (CI runs in UTC), midnight included.
        offset = 12 - datetime.now(timezone.utc).hour
        zone, here = f"Etc/GMT{-offset:+d}", timezone(timedelta(hours=offset))

        def retried(assertion):
            """A state the page reaches in time (a retried Playwright assertion: the page's policy forbids the eval a
            wait_for_function needs), as (ok, detail) for check()."""
            try:
                assertion()
                return True, ""
            except AssertionError as e:
                return False, str(e).strip().splitlines()[0]

        def counted(locator, n):
            return retried(lambda: expect(locator).to_have_count(n))

        def watch(page):
            page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: problems.append(str(e)))
            page.on("request", lambda r: None if r.url.startswith(base) else elsewhere.append(r.url))
            page.on("request", lambda r: methods.append(f"{r.method} {r.url}"))
            return page

        page = watch(browser.new_page(timezone_id=zone, viewport={"width": 1280, "height": 800},
                                      permissions=["clipboard-read", "clipboard-write"]))
        stage = page.locator("#stage")

        print("the home")
        got = api(base, "/api/runs")
        listed, now = got["runs"], datetime.fromisoformat(got["now"].replace("Z", "+00:00"))
        page.goto(base + "/")
        page.wait_for_selector("#runs .day")
        check(f"the page reads the clock at about noon ({zone}), whatever the hour the test runs at",
              page.evaluate("new Date().getHours()") in (12, 13), str(page.evaluate("new Date().toString()")))
        inter = page.evaluate("""() => document.fonts.ready.then(() => [document.fonts.check('14px "Inter Variable"'),
            [...document.fonts].filter((f) => f.family.replace(/["']/g, '') === 'Inter Variable').map((f) => f.status)])""")
        check("the text is set in Inter, loaded from this server (viewer/fonts), the one font face of the page",
              inter == [True, ["loaded"]] and any(m == f"GET {base}/fonts/inter-latin-wght-normal.woff2" for m in methods), str(inter))
        icons = page.evaluate("""async (base) => { const { icon, ICONS } = await import(base + '/icons.js');
            const one = (n, s) => { const i = icon(n, s); return [i.namespaceURI, ...['width', 'viewBox', 'fill', 'stroke', 'stroke-width',
                'stroke-linecap', 'stroke-linejoin', 'aria-hidden'].map((a) => i.getAttribute(a))]; };
            let unknown = null; try { icon('nope'); } catch (e) { unknown = e.message; }
            return { sizes: [18, 16, 12].map((s) => one('search', s)), unknown, names: [...ICONS].sort(),
                     all: ICONS.map((n) => [...icon(n).children].map((c) => c.namespaceURI === 'http://www.w3.org/2000/svg')) }; }""", base)
        svg_ns = "http://www.w3.org/2000/svg"
        check("icons.js draws an icon as SVG elements, never markup: 24 x 24, stroked in the text colour, hidden from assistive "
              "technology, its stroke 2 at 18 px, 2.25 at 16, 3 at 12",
              icons["sizes"] == [[svg_ns, str(s), "0 0 24 24", "none", "currentColor", w, "round", "round", "true"]
                                 for s, w in ((18, "2"), (16, "2.25"), (12, "3"))], str(icons["sizes"]))
        check("... from the mockups' set of 30 Lucide icons, the three of the toolbars (minus, plus, circle-help) and the rail's "
              "Skills (package), each of SVG "
              "shapes; an unknown name is an error, never a blank",
              icons["names"] == sorted(MOCKUP_ICONS + ["circle-help", "minus", "package", "plus"]) and all(shapes and all(shapes) for shapes in icons["all"])
              and icons["unknown"] == "no icon named nope", f'{icons["names"]} {icons["unknown"]}')
        page.mouse.move(0, 0)
        page.screenshot(path=os.path.join(os.path.dirname(shot), "viewer-home.png"), full_page=True)
        toggles = page.locator(".day-toggle")
        days = toggles.evaluate_all("(ts) => ts.map((t) => [t.textContent, t.getAttribute('aria-expanded'), t.querySelector('.count').textContent])")
        check("the rail says the runs are the page shown",
              page.locator("#to-runs").get_attribute("aria-current") == "page" and page.locator("#to-memory").get_attribute("aria-current") is None)
        names = "(bs) => bs.map((b) => [b.getAttribute('aria-label'), b.querySelector(':scope > svg.icon') !== null])"
        check("the window bar holds the plain wordmark, the sidebar toggle, back and forward; the sidebar the search with its ⌘K; "
              "the header the runs live; the page body no search",
              page.locator(".window-bar > a#home.wordmark").inner_text() == "adorno"
              and page.locator(".window-bar button").evaluate_all(names) == [["Sidebar", True], ["Back", True], ["Forward", True]]
              and page.locator("#sidebar #search").count() == 1 and page.locator("#sidebar .search kbd").inner_text() == "⌘K"
              and page.locator("#sidebar .search > svg.icon").count() == 1
              and page.locator("main #search, main [role=search]").count() == 0
              and page.locator("#running").inner_text() == "1 run live",
              page.locator("#running").inner_text())
        frame = page.evaluate("""() => { const r = (s) => document.querySelector(s).getBoundingClientRect();
            const [bar, rail, side, main] = ['.window-bar', '.app-rail', '.sidebar', '.app-main'].map(r);
            return [bar.height, rail.width, side.width, bar.width, rail.top - bar.bottom, side.top - bar.bottom, main.left - side.right]; }""")
        check("the frame: a 40 px window bar over a 52 px rail and a 252 px sidebar, the main column beside them",
              all(abs(got - want) <= 1 for got, want in zip(frame, [40, 52, 252, 304, 0, 0, 0])), str(frame))
        rail = page.locator(".app-rail .app-rail-item").evaluate_all("""(is) => is.map((i) => [i.id, i.getAttribute('aria-label').split(',')[0],
            i.getAttribute('aria-current'), getComputedStyle(i, '::before').width, i.querySelector(':scope > svg.icon')?.getAttribute('width')])""")
        check("the rail: Runs, Memory, Skills and Compare, the theme at its foot, 18 px icons, the current view with aria-current and its 3 px marker",
              rail == [["to-runs", "Runs", "page", "3px", "18"], ["to-memory", "Memory", None, "auto", "18"], ["to-skills", "Skills", None, "auto", "18"],
                       ["rail-compare", "Compare", None, "auto", "18"],
                       ["theme-button", "Theme", None, "auto", "18"]],
              str(rail))
        cards = page.locator("#runs .need").count()
        dot = page.locator("#to-runs .app-rail-dot").evaluate(f"""(d) => [d.checkVisibility(), getComputedStyle(d).backgroundColor === ({TOKEN})('--attention-mark', 'backgroundColor'),
            d.closest('a').getAttribute('aria-label')]""")
        check("while 'Needs you' holds cards, a pink dot on Runs, and the link's name says how many",
              cards > 0 and dot == [True, True, f"Runs, {cards} need{'s' if cards == 1 else ''} you"], f"{cards} {dot}")
        page.route(f"{base}/api/runs", lambda route: route.fulfill(json={**route.fetch().json(), "runs": []}))
        page.reload()
        page.wait_for_selector("#runs .empty")
        check("... and with nothing waiting, no dot, the name 'Runs'; the sidebar says there is no run yet",
              page.locator("#to-runs .app-rail-dot").is_hidden() and page.locator("#to-runs").get_attribute("aria-label") == "Runs"
              and page.locator("#side-runs .empty").text_content() == "No run yet.")
        page.unroute(f"{base}/api/runs")
        page.reload()
        page.wait_for_selector("#runs .day")
        page.keyboard.press("Shift")   # a key last, so the focus below is a keyboard one (:focus-visible)
        tipped = []
        for item in ("#to-runs", "#to-memory", "#rail-compare", "#sidebar-toggle", "#go-back"):
            page.focus(item)
            tipped.append(page.locator("#tooltip").text_content() if page.locator("#tooltip").is_visible() else None)
        page.evaluate("document.activeElement.blur()")
        check("each button of the rail and the window bar is reached by the keyboard and shows its tooltip",
              tipped == ["Runs", "Memory", "Compare (open a run first)", "Hide the sidebar", "Back"], str(tipped))
        page.focus("#rail-compare")
        page.keyboard.press("Enter")   # a click waits for a control Playwright reads as disabled: the keyboard presses it
        check("off a run, Compare is marked disabled and does nothing",
              page.locator("#rail-compare").get_attribute("aria-disabled") == "true" and page.locator("#picker").is_hidden()
              and page.locator("#runs").is_visible())
        page.click("#sidebar-toggle")
        folded = page.evaluate(FOLDED)
        page.click("#sidebar-toggle")
        check("the window bar's toggle folds the sidebar, the main column taking its room from the rail, the window bar shrunk to "
              "108 px before the crumbs (spec criterion 19), and shows it again",
              folded == ["false", False, True, 108, 52, True] and page.locator("#sidebar").is_visible()
              and page.locator("#sidebar-toggle").get_attribute("aria-expanded") == "true", str(folded))
        page.locator(".day.today tr[data-run] a").first.click()
        page.wait_for_selector("#stage:not([hidden])")
        opened = page.url
        page.click("#rail-compare")
        compare = [page.locator("#rail-compare").get_attribute("aria-disabled"), page.locator("#picker").is_visible(),
                   page.locator("#choose").get_attribute("aria-expanded"), page.locator("#to-runs").get_attribute("aria-current")]
        listing = page.evaluate(f"""() => {{ const p = document.getElementById('picker'), s = getComputedStyle(p), token = {TOKEN};
            return [document.getElementById('rail-compare').getAttribute('aria-expanded'), document.getElementById('rail-compare').getAttribute('aria-controls'),
                    p.querySelector('h2')?.textContent, p.getAttribute('aria-labelledby') === p.querySelector('h2')?.id,
                    s.borderRadius, s.backgroundColor === token('--color-surface', 'backgroundColor'),
                    [...p.querySelectorAll('button.compare')].every((b) => b.classList.contains('btn-outline') && b.getBoundingClientRect().height === 24
                                                                         && b.querySelector('svg.icon') !== null)]; }}""")
        page.click("#rail-compare")
        check("on a run, the rail keeps Runs marked and Compare opens the runs to compare with, and closes them",
              compare == ["false", True, "true", "page"] and page.locator("#picker").is_hidden(), str(compare))
        check("... the rail's Compare saying so too (aria-expanded, aria-controls), then not, with the title bar's Compare…",
              listing[:2] == ["true", "picker"] and page.get_attribute("#rail-compare", "aria-expanded") == "false"
              and page.get_attribute("#choose", "aria-expanded") == "false", str(listing))
        check("... the runs to compare with a card titled 'Compare with another run', each compare an outline button of 24 px with its icon",
              listing[2:] == ["Compare with another run", True, "12px", True, True], str(listing))
        page.click("#go-back")
        page.wait_for_selector("#runs:not([hidden])")
        back = page.locator("#stage").is_hidden()
        page.click("#go-forward")
        page.wait_for_selector("#stage:not([hidden])")
        check("back goes to the home, forward to the run again", back and page.url == opened, page.url)
        page.goto(base + "/")
        page.wait_for_selector("#runs .day")

        bars = page.evaluate("""() => { const r = (s) => document.querySelector(s).getBoundingClientRect();
            const [top, home, main, foot] = ['header.top', '#runs', '.app-body > main', '#statusbar'].map(r);
            return [top.height, foot.height, Math.round(foot.bottom), innerHeight, home.width, Math.round(home.left - main.left - (main.right - home.right))]; }""")
        recent_n = sum(1 for r in listed if r["start"] and datetime.fromisoformat(r["start"].replace("Z", "+00:00")) >= now - timedelta(days=7))
        check("the home's title bar reads 'Runs / Today', 40 px; no run tools",
              page.evaluate(CRUMBS) == [["crumb", "Runs"], ["crumb", "/"], ["crumb-title", "Today"]] and bars[0] == 40 and page.locator("#run-tools").is_hidden(),
              str(page.evaluate(CRUMBS)))
        check("... its status bar, 30 px at the bottom of the window: 'N runs · 7 days' and the server's host, no path of the machine",
              bars[1] == 30 and bars[2] == bars[3] and page.evaluate(STATUS) == [[f"{recent_n} runs · 7 days"], [base.split("//")[1]]],
              f"{bars} {page.evaluate(STATUS)}")
        check("... and the home drawn in a column of 820 px, centred in the main area", bars[4] == 820 and abs(bars[5]) <= 1, str(bars))

        print("the sidebar")
        page.wait_for_load_state("networkidle")   # /api/usage answered
        check("no run of the day recorded a cost: the sidebar's foot is left out, never '$0'",
              page.locator("#side-usage").is_hidden() and api(base, "/api/usage")["usd"] == 0 and "$" not in page.locator("#sidebar").inner_text())
        side = page.locator("#sidebar")
        start_of = lambda r: datetime.fromisoformat(r["start"].replace("Z", "+00:00")) if r["start"] else None
        recent = [r for r in listed if r["start"] and start_of(r) >= now - timedelta(days=7)]
        older = [r for r in listed if r not in recent]

        def grouped(runs):   # model.js › byRepo, as the sidebar names a group
            out = {}
            for r in runs:
                out.setdefault(r["repos"][0] if r["repos"] else "no repo", []).append(r["id"])
            return [[repo, ids] for repo, ids in out.items()]

        groups = lambda sel: page.locator(sel).evaluate_all("""(gs) => gs.map((g) => [g.querySelector(':scope > .side-group').textContent,
            [...g.querySelectorAll('.side-run')].map((a) => a.dataset.run)])""")
        label = lambda r: r["workflow"].removeprefix("workflow:") + (f' #{r["pr"]["number"]}' if r["pr"] else "")
        short = lambda ms: f"{round(ms / 1000)} s" if ms < 59500 else f"{round(ms / 1000) // 60}m" if ms < 3599500 else f"{round(ms / 1000) // 3600}h"
        check("the sidebar: 'Runs', the search with its ⌘K, Overview pressed and 'Needs you · N', N the home's cards",
              side.locator("h2").inner_text() == "Runs" and side.locator("#search").count() == 1 and side.locator(".search kbd").inner_text() == "⌘K"
              and side.locator(".side-duo button").evaluate_all("(bs) => bs.map((b) => [b.textContent, b.getAttribute('aria-pressed'), b.querySelector('svg.icon') !== null])")
              == [["Overview", "true", True], [f"Needs you · {cards}", "false", True]], str(side.locator(".side-duo").text_content()))
        check("... the runs of the last 7 days by their first repo, newest first; the older ones only counted, under 'Older · N'",
              recent and older and groups("#side-runs > .side-groups > li") == grouped(recent) and side.locator("#side-older .side-run").count() == 0
              and side.locator(".side-older").text_content() == f"Older · {len(older)}" and side.locator(".side-older").get_attribute("aria-expanded") == "false",
              str(groups("#side-runs > .side-groups > li")))
        items = {i: side.locator(f'.side-run[data-run="{i}"]').evaluate("""(a) => [a.querySelector('.status-dot').className,
            a.querySelector('.side-label').textContent, a.querySelector('.side-time').textContent, a.querySelector('.sr').textContent]""")
                 for i in (live_id, stopped_id)}
        live_run, stopped_run = (next(r for r in listed if r["id"] == i) for i in (live_id, stopped_id))
        check("a run: its status dot, its label (workflow, PR), its duration or 'live', its state in words beside the hidden dot",
              items == {live_id: ["status-dot dot-good pulse", label(live_run), "live", ", live, "],
                        stopped_id: ["status-dot dot-bad", label(stopped_run), short(stopped_run["duration_ms"]), ", stopped, "]}, str(items))
        side.locator(".side-older").focus()
        page.keyboard.press("Enter")
        check("Enter on 'Older · N' opens them by repo, a run with no repo under 'no repo'",
              side.locator(".side-older").get_attribute("aria-expanded") == "true" and groups("#side-older > .side-groups > li") == grouped(older)
              and "no repo" in [repo for repo, _ in grouped(older)], str(groups("#side-older > .side-groups > li")))
        page.keyboard.press("Enter")
        head = side.locator("#side-runs > .side-groups > li > .side-group").first
        head.click()
        folded = [head.get_attribute("aria-expanded"), side.locator(f'.side-run[data-run="{live_id}"]').is_visible()]
        head.click()
        check("a repo's group folds, and opens again", folded == ["false", False] and head.get_attribute("aria-expanded") == "true"
              and side.locator(".side-older").get_attribute("aria-expanded") == "false", str(folded))
        side.locator("#side-needs").click()
        waiting = page.evaluate("""async () => { const { needsYou } = await import('/model.js'); const got = await (await fetch('/api/runs')).json();
            return needsYou(got.runs, Date.parse(got.now)).flatMap((n) => n.runs.map((r) => r.id)); }""")
        narrowed = sorted(side.locator(".side-run").evaluate_all("(as) => as.map((a) => a.dataset.run)"))
        check("'Needs you' narrows the sidebar to the runs of the home's cards, pressed in place of Overview",
              waiting and narrowed == sorted(set(waiting)) and side.locator("#side-needs").get_attribute("aria-pressed") == "true"
              and side.locator("#side-all").get_attribute("aria-pressed") == "false", f"{narrowed} {waiting}")
        side.locator("#side-all").click()
        page.fill("#search", other_id)
        check("the search narrows the sidebar too: a run of last January only counted under 'Older · 1'",
              side.locator(".side-run").count() == 0 and side.locator(".side-older").text_content() == "Older · 1"
              and side.locator(".side-list .empty").text_content() == "No run holds that text.", side.locator(".side-list").text_content())
        page.fill("#search", "")
        side.locator(f'.side-run[data-run="{live_id}"]').click()
        page.wait_for_selector("#stage:not([hidden])")
        chosen = side.locator(f'.side-run[data-run="{live_id}"]').evaluate(
            f"(a) => [a.getAttribute('aria-current'), getComputedStyle(a).backgroundColor === ({TOKEN})('--color-selected', 'backgroundColor')]")
        check("a run of the sidebar opens it, marked there with aria-current on the selected fill",
              chosen == ["page", True] and live_id in page.url and side.locator('.side-run[aria-current]').count() == 1, str(chosen))
        page.goto(base + "/")
        page.wait_for_selector("#runs .day")
        page.route(f"{base}/api/runs", lambda route: route.fulfill(json={**route.fetch().json(), "now": "2099-01-01T00:00:00Z"}))
        page.reload()
        page.wait_for_selector("#runs .day")
        check("with no run live, the header leaves the count out, never '0 runs live'", page.locator("#running").is_hidden())
        page.unroute(f"{base}/api/runs")
        page.reload()
        page.wait_for_selector("#runs .day")
        check("today's group comes first and open, every earlier day collapsed with its count",
              days[0][0].startswith("Today") and days[0][1] == "true" and len(days) >= 3
              and all(d[1] == "false" and (d[2].endswith(" runs") or d[2] == "1 run") for d in days[1:]), str(days))
        check("... and only the rows of the open day are in the page",
              page.locator("tr[data-run]").count() == page.locator(".day").first.locator("tr[data-run]").count() == int(days[0][2].split()[0]),
              str(page.locator("tr[data-run]").count()))
        earlier = toggles.nth(1)
        earlier.focus()
        page.keyboard.press("Enter")
        check("Enter on an earlier day opens it, its rows in the page",
              earlier.get_attribute("aria-expanded") == "true"
              and page.locator(".day").nth(1).locator("tr[data-run]").count() == int(days[1][2].split()[0]))
        page.keyboard.press("Space")
        check("... and Space closes it again", earlier.get_attribute("aria-expanded") == "false"
              and page.locator(".day").nth(1).locator("tr[data-run]").count() == 0)
        for i in range(1, len(days)):
            toggles.nth(i).focus()
            page.keyboard.press("Enter")
        check("every day open, every run is a row", page.locator("tr[data-run]").count() == len(listed))
        lefts = page.evaluate("[...document.querySelectorAll('#runs tr[data-run]')].map((r) => [...r.cells].map((c) => Math.round(c.getBoundingClientRect().left)).join(' '))")
        check("... its columns lined up from one day to the next", len(set(lefts)) == 1, str(sorted(set(lefts))))
        # between the phone and the desk: a row still names its workflow on one line, whichever layout draws it (a run
        # with no workflow shows its id, which a table's column may wrap)
        for width in (760, 800, 961, 1148):   # 1148: the narrowest window that still draws the table, the home column at 820 px
            page.set_viewport_size({"width": width, "height": 800})
            rows = page.evaluate("""[...document.querySelectorAll('#runs tr[data-run]')].map((r) => {
              const cell = r.cells[0], link = cell.querySelector('a');
              return { named: link.textContent !== link.title, cell: Math.round(cell.getBoundingClientRect().width), link: Math.round(link.getBoundingClientRect().width), lines: link.getClientRects().length,
                       row: Math.round(r.getBoundingClientRect().height), table: getComputedStyle(cell).display === 'table-cell',
                       lefts: [...r.cells].map((c) => Math.round(c.getBoundingClientRect().left)).join(' ') };
            })""")
            named = [r for r in rows if r["named"]]
            worst = [max(named, key=lambda r: r["lines"]), min(named, key=lambda r: r["cell"] - r["link"]), max(named, key=lambda r: r["row"])]
            check(f"at {width} px a workflow's link to its run is on one line, in a cell wide enough for it, the row at most 60 px tall",
                  len(named) >= 5 and all(r["lines"] == 1 and r["cell"] >= r["link"] and r["row"] <= 60 for r in named), str(worst))
            check(f"... and at {width} px a row drawn as a table leaves its workflow 120 px, lined up from day to day",
                  any(r["table"] for r in rows) == (width > 1147) and all(not r["table"] or r["cell"] >= 120 for r in rows) and len({r["lefts"] for r in rows if r["table"]}) <= 1, str(worst[1]))
            check(f"... and at {width} px the page never scrolls sideways",
                  page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
        page.set_viewport_size({"width": 1280, "height": 800})
        named = page.locator(".day-toggle").evaluate_all("(ts) => ts.map((t) => getComputedStyle(t, '::before').content)")
        check("a day's name is its label and count, the triangle is not read",
              page.get_by_role("button", name=re.compile(r"^Today · ")).count() == 1
              and page.get_by_role("button", name=re.compile(r"^[▸▾]")).count() == 0, str(named[:2]))
        agents = next(r["agents"] for r in listed if r["id"] == run_id)
        check("a wide window reads agents and tokens out under their column heads, as bare figures",
              page.locator(f'tr[data-run="{run_id}"] td:nth-child(6)').inner_text() == str(agents), page.locator(f'tr[data-run="{run_id}"] td:nth-child(6)').inner_text())
        check("the workflow is a link to the run, not a button",
              page.locator(f'tr[data-run="{run_id}"] td:first-child a[href="#run={run_id}"]').count() == 1
              and page.locator("#runs tr button").count() == 0)
        state = lambda rid: page.locator(f'tr[data-run="{rid}"] .badge').first.text_content()
        check("an open run whose last event is minutes old reads live, one silent for over an hour with no token reads silent",
              state(live_id) == "live" and state(silent_id) == "silent"
              and page.locator(f'tr[data-run="{silent_id}"] .meter.dashed').count() == 1, f"{state(live_id)} {state(silent_id)}")
        denied = {r["id"]: r["guard_denied"] for r in listed}
        check("a run's guard refusals show as a count on its row",
              page.locator(f'tr[data-run="{live_id}"] .guard').text_content() == f"{denied[live_id]} refused"
              and page.locator(f'tr[data-run="{other_id}"] .guard').count() == 0 and denied[live_id] == 1)
        check("duration and tokens out are a bar and a text", page.locator(f'tr[data-run="{run_id}"] .measure .meter').count() == 2)
        chosen = next(r["workflow"] for r in listed if r["id"] == live_id)   # a workflow of today and of earlier days
        counted_runs = sum(1 for r in listed if r["workflow"] == chosen)
        counted_today = sum(1 for r in listed if r["workflow"] == chosen and r["start"]
                            and datetime.fromisoformat(r["start"].replace("Z", "+00:00")).astimezone(here).date() == now.astimezone(here).date())
        check("the workflow chips sit on the Today heading's line",
              page.locator(".day.today .day-head > h2 + .chips .chip").count() == page.locator(".chip[data-workflow]").count() > 1)
        page.focus(f'.chip[data-workflow="{chosen}"]')
        page.keyboard.press("Enter")
        chip = page.locator(f'.chip[data-workflow="{chosen}"]')
        check("a workflow chip counts today's runs of it, and Enter on it narrows the rows of every day to that workflow",
              chip.get_attribute("aria-pressed") == "true" and chip.locator(".count").text_content() == str(counted_today)
              and 0 < counted_today < counted_runs and page.locator("tr[data-run]").count() == counted_runs
              and page.evaluate("document.activeElement.matches('.chip[aria-pressed=true]')"),
              f"{chip.locator('.count').text_content()} {page.locator('tr[data-run]').count()}")
        page.focus('.chip[data-workflow=""]')
        page.keyboard.press("Enter")
        check("... and the chip 'all' gives every run back", page.locator("tr[data-run]").count() == len(listed))

        print("the search")
        def holds(r, q):
            pr = [f'{r["pr"]["repo"]}#{r["pr"]["number"]}', r["pr"]["url"]] if r["pr"] else []
            return any(q.lower() in (t or "").lower() for t in [r["id"], r["workflow"], *r["repos"], *r["agent_names"], *pr])
        for i in range(1, len(days)):   # every earlier day closed again, as on arrival
            toggles.nth(i).click()
        page.keyboard.press("Control+k")
        check("Ctrl+K puts the focus in the search field", page.evaluate("document.activeElement.id") == "search")
        page.keyboard.press("Meta+k")
        check("... and so does ⌘K", page.evaluate("document.activeElement.id") == "search")
        other = next(r for r in listed if r["id"] == other_id)
        repo = next(x for r in listed for x in r["repos"] if sum(holds(o, x) for o in listed) < len(listed))
        agent = next(a for r in listed for a in r["agent_names"] if sum(holds(o, a) for o in listed) < len(listed))
        for kind, query in (("run id", other_id), ("workflow", other["workflow"].replace("workflow:", "")), ("repo", repo), ("agent name", agent)):
            page.fill("#search", "")
            page.keyboard.type(query)
            want = sum(1 for r in listed if holds(r, query))
            check(f"typing a {kind} narrows the rows to the runs that hold it, their days open ({query})",
                  0 < want < len(listed) and page.locator("tr[data-run]").count() == want
                  and page.locator("#runs .found").text_content() == f"{want} of {len(listed)} runs",
                  str(page.locator("tr[data-run]").count()))
        page.fill("#search", "")
        page.evaluate("void (window.__live = document.querySelector('#runs > output.sr'))")
        page.keyboard.type(other_id)
        region = page.evaluate("[document.querySelector('#runs > output.sr') === window.__live, window.__live.isConnected,"
                             " window.__live.textContent, document.querySelectorAll('#runs output').length]")
        check("the count is said by one live region: the same node after a keystroke, still in the page, its text changed",
              region == [True, True, f"1 of {len(listed)} runs", 1], str(region))
        page.fill("#search", "")
        check("... and emptied with the search", page.evaluate("window.__live.isConnected && window.__live.textContent") == "")
        check("clearing the search gives the days back as they were: today open, the earlier ones closed",
              toggles.evaluate_all("(ts) => ts.map((t) => t.getAttribute('aria-expanded'))") == [d[1] for d in days]
              and page.locator("tr[data-run]").count() == int(days[0][2].split()[0]))
        page.keyboard.type("no run holds this")
        check("a search that holds nothing says so", page.locator("tr[data-run]").count() == 0
              and "holds that text" in page.locator("#runs .empty").text_content())
        page.fill("#search", "")
        page.mouse.move(0, 0)
        page.fill("#search", other["workflow"].replace("workflow:", ""))
        page.screenshot(path=os.path.join(os.path.dirname(shot), "1.4-search.png"), full_page=True)
        page.fill("#search", "")
        searched = page.evaluate("""async () => {
            const { renderHome } = await import('/home.js');
            const run = (id, workflow, repos, agent_names, pr) => ({ id, workflow, repos, agent_names, pr, start: new Date().toISOString(),
              duration_ms: 1000, outcome: 'done', agents: 1, tokens: { in: 0, out: 1, cache_read: 0, cache_write: 0 }, bad_lines: 0,
              guard_denied: 0, last: null });
            const runs = [run('feature-build-1', 'workflow:feature:build', ['acme/app'], ['feat-front'], null),
              run('pr-review-2', 'workflow:pr:review', ['acme/api'], ['review-code'],
                { repo: 'acme/api', number: 42, url: 'https://github.com/acme/api/pull/42' })];
            const box = document.createElement('div');
            const view = { workflow: '', query: '', days: {} };
            return ['BUILD-1', 'pr:review', 'acme/app', 'review-code', 'acme/api#42', 'github.com/acme/api/pull/42', 'acme/', 'workflow'].map((q) => {
              view.query = q;
              renderHome(box, runs, Date.now(), view);
              return [...box.querySelectorAll('tr[data-run]')].map((r) => r.dataset.run).join(' ');
            });
        }""")
        check("the search reads a run's id (any case), workflow as the row shows it, repo, agent name and PR (owner/repo#N or its url)",
              searched == ["feature-build-1", "pr-review-2", "feature-build-1", "pr-review-2", "pr-review-2", "pr-review-2",
                           "feature-build-1 pr-review-2", ""], str(searched))
        page.fill("#search", "   ")
        check("a query of spaces is no query: no count, the days as they were",
              page.locator("#runs .found").text_content() == ""
              and page.locator("tr[data-run]").count() == int(days[0][2].split()[0]), str(page.locator("tr[data-run]").count()))
        page.fill("#search", "")
        page.goto(f"{base}/#run={other_id}")
        page.wait_for_selector("#story .story-phase")
        page.focus("#search")
        page.keyboard.type(other_id)
        page.wait_for_selector("#runs:not([hidden])")
        check("typed from a run, the sidebar's search shows the home with that query, the focus kept in the field",
              page.locator("#memory").is_hidden() and page.locator("#runs tr[data-run]").count() == 1
              and page.locator("#runs .found").text_content() == f"1 of {len(listed)} runs"
              and page.evaluate("document.activeElement.id") == "search" and page.input_value("#search") == other_id,
              page.locator("#runs .found").text_content())
        page.fill("#search", "")
        for i in range(1, len(days)):   # every day open again, for what follows
            toggles.nth(i).click()
        bounded = page.evaluate("""async () => {
            const { renderHome } = await import('/home.js');
            const noon = new Date();
            noon.setHours(12, 0, 0, 0);
            const runs = Array.from({ length: 1200 }, (_, i) => ({ id: `r${i}`, workflow: `workflow:w${i % 5}`, repos: ['acme/app'], agent_names: [],
              start: new Date(noon - Math.floor(i / 40) * 86400000 - (i % 40) * 1000).toISOString(), duration_ms: 1000,
              outcome: 'done', agents: 1, tokens: { in: 0, out: 10, cache_read: 0, cache_write: 0 }, bad_lines: 0, guard_denied: 0,
              last: null, pr: null }));
            const box = document.createElement('div');
            const drawn = (query, some = runs) => {
              renderHome(box, some, Date.now(), { workflow: '', query, days: {} });
              return [box.querySelectorAll('.day-toggle[aria-expanded=true]').length, box.querySelectorAll('tr[data-run]').length,
                      [...box.querySelectorAll('.more')].map((b) => b.textContent).join(' ')];
            };
            // what an open day's tbody holds besides its rows (a null child once drew a literal "null" text)
            const stray = () => [...box.querySelectorAll('.day tbody')].flatMap((b) => [...b.childNodes])
              .filter((n) => n.nodeName !== 'TR').map((n) => n.textContent);
            const all = [drawn(''), box.querySelectorAll('.day').length];
            const strays = [stray()];
            const everyRun = drawn('acme');
            const oneDay = drawn('acme', runs.map((r) => ({ ...r, start: new Date(noon).toISOString() })).slice(0, 250));
            strays.push(stray());
            box.querySelector('.more').click();
            strays.push(stray());
            return [all, everyRun, oneDay, box.querySelectorAll('tr[data-run]').length,
                    box.querySelectorAll('.more').length, strays];
        }""")
        check("1200 runs over 30 days: only today's 40 rows are in the page", bounded[0] == [[1, 40, ""], 30], str(bounded))
        check("... a query every run holds draws 200 rows, the days past them collapsed",
              bounded[1] == [5, 200, ""], str(bounded))
        check("... and a day cut by that bound says so, its button drawing the whole day",
              bounded[2] == [1, 200, "Show all 250 runs of this day"] and bounded[3:5] == [250, 0], str(bounded))
        check("an open day's table holds its rows only, no stray text, whether fully drawn, cut, or shown whole",
              bounded[5] == [[], [], []], str(bounded[5]))
        told = page.evaluate("""async () => {
            const { liveness } = await import('/model.js');
            const now = Date.parse('2026-12-16T12:00:00Z');
            const run = (outcome, t, out) => ({ outcome, last: { t, label: '' }, tokens: { in: 0, out, cache_read: 0, cache_write: 0 } });
            return [run('open', '2026-12-16T11:30:00Z', 0), run('open', '2026-12-16T10:00:00Z', 0),
                    run('open', '2026-12-16T10:00:00Z', 5), run('done', '2026-12-16T11:59:00Z', 0)].map((r) => liveness(r, now));
        }""")
        check("live under an hour, silent over it with no token, neither once it spent some or ended",
              told == ["live", "silent", None, None], str(told))
        labels = page.evaluate("""async () => {
            const { dayLabel } = await import('/model.js');
            const now = new Date(2026, 11, 16, 0, 30).getTime();
            return ['2026-12-16', '2026-12-15', '2026-12-14', ''].map((d) => dayLabel(d, now));
        }""")
        check("a day reads Today, Yesterday, its date, or that no start was recorded",
              labels == ["Today · Wed 16 Dec", "Yesterday · Tue 15 Dec", "Mon 14 Dec", "No start recorded"], str(labels))

        print("what needs you, and today")
        local = lambda at: datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(here)
        today = [r for r in listed if r["start"] and local(r["start"]).date() == now.astimezone(here).date()]
        silent = [r["id"] for r in listed if r["outcome"] == "open" and (now - local(r["last"]["t"])).total_seconds() > 3600
                  and sum(r["tokens"].values()) == 0]
        refused = [r for r in today if r["guard_denied"]]
        card = lambda kind: page.locator(f'.need[data-need="{kind}"]')
        said = lambda kind: [card(kind).locator(f".need-{part}").text_content() for part in ("label", "title", "text")]
        stopped = next(r for r in listed if r["id"] == stopped_id)
        short = lambda r: r["workflow"].removeprefix("workflow:")
        check("the stopped run of today has a card: a label with its start, its workflow and repo, one sentence",
              said("stopped")[0] == f"stopped · {local(stopped['start']).strftime('%H:%M')}"
              and said("stopped")[1] == short(stopped) + (f" — {', '.join(stopped['repos'])}" if stopped["repos"] else "")
              and re.fullmatch(r"Stopped after .+, \d+ agents?\.", said("stopped")[2]) is not None, str(said("stopped")))
        week = [i for i in silent if (now - local(next(r for r in listed if r["id"] == i)["last"]["t"])).days < 7]
        check("the silent open runs of the week have a card: their count in the label, a title, their workflows in one sentence",
              said("silent") == [f"{len(week)} open, silent for 1 h +", "Probably abandoned sessions",
                                 f"{short(next(r for r in listed if r['id'] == silent_id))}, no token spent."]
              and week == [silent_id], f"{said('silent')} {silent}")
        check("... and the older ones a '+ N older' control apart",
              card("silent").locator(".older").text_content() == f"+ {len(silent) - len(week)} older" and len(silent) > len(week),
              card("silent").text_content())
        check("today's guard refusals have a card: their count, the run's workflow and repo in its title",
              said("guard") == ["guard · today", f"1 refusal in {short(refused[0])} " + " ".join(f"({r})" for r in refused[0]["repos"]),
                                "Open the moments in the run."]
              and [r["id"] for r in refused] == [live_id] and refused[0]["guard_denied"] == 1, str(said("guard")))
        check("three cards, each one toggle button and no list of runs nor link",
              page.locator(".need").count() == 3 and page.locator(".need > .need-press[aria-pressed=false]").count() == 3
              and page.locator(".needs a, .needs li li").count() == 0)
        before = page.locator("#runs tr[data-run]").count()
        page.focus('.need[data-need="stopped"] .need-press')
        page.keyboard.press("Enter")
        check("Enter on a card presses it, narrows the runs to its own, opens their day and moves the focus to the list",
              card("stopped").locator(".need-press").get_attribute("aria-pressed") == "true"
              and page.locator("#runs tr[data-run]").evaluate_all("(rs) => rs.map((r) => r.dataset.run)") == [stopped_id]
              and page.locator("#runs .found").text_content() == f"1 of {len(listed)} runs"
              and page.evaluate("document.activeElement.getAttribute('href')") == f"#run={stopped_id}",
              page.locator("#runs .found").text_content())
        page.focus('.need[data-need="stopped"] .need-press')
        page.keyboard.press("Enter")
        check("... and pressed again, it clears: every run back, the focus kept on the card",
              card("stopped").locator(".need-press").get_attribute("aria-pressed") == "false"
              and page.locator("#runs tr[data-run]").count() == before and page.locator("#runs .found").text_content() == ""
              and page.evaluate("document.activeElement.matches('.need[data-need=stopped] .need-press')"))
        quiet = page.evaluate("""async () => {
            const { renderHome } = await import('/home.js');
            const now = Date.now();
            const ago = (ms) => new Date(now - ms).toISOString();
            const run = (id, outcome, start, last, out) => ({ id, workflow: 'workflow:w', repos: ['acme/app'], start, duration_ms: 1000,
              outcome, agents: 1, tokens: { in: 0, out, cache_read: 0, cache_write: 0 }, bad_lines: 0, guard_denied: 0,
              last: { t: last, label: '' }, pr: null });
            const box = document.createElement('div');
            renderHome(box, [run('a', 'done', ago(60000), ago(1000), 5), run('b', 'open', ago(60000), ago(1000), 0),
              run('c', 'open', ago(7200000), ago(7200000), 9), run('d', 'stopped', ago(4 * 86400000), ago(4 * 86400000), 0)],
              now, { workflow: '', days: {} });
            return [box.querySelectorAll('.need').length, box.querySelector('.needs').textContent];
        }""")
        check("with no stopped run of today or yesterday, no silent run and no refusal today, the strip says so in a sentence",
              quiet == [0, "Needs youNothing needs you: no run stopped today or yesterday, none silent, no guard refusal today."], str(quiet))
        empty = page.evaluate("""async () => {
            const { renderHome } = await import('/home.js');
            const box = document.createElement('div');
            renderHome(box, [], Date.now(), { workflow: '', query: '', days: {} });
            return [box.querySelectorAll('.needs, .kpis, .day').length, box.querySelector('.chip').textContent, box.querySelector('.empty')?.textContent];
        }""")
        check("with no run at all, the home has no strip, no band and no day, only a sentence saying where journals come from",
              empty == [0, "all 0", "No journal yet: a run opened with run-begin writes one under ~/.adorno/runs."], str(empty))
        needs = page.evaluate("""async () => {
            const { needsYou } = await import('/model.js');
            const { renderHome } = await import('/home.js');
            const now = new Date(2026, 11, 16, 12).getTime();
            const at = (days, hours = 9) => new Date(2026, 11, 16 - days, hours).toISOString();
            const run = (id, outcome, start, guard_denied = 0) => ({ id, workflow: 'workflow:w', repos: [], start, duration_ms: 1000,
              outcome, agents: 0, tokens: { in: 0, out: 1, cache_read: 0, cache_write: 0 }, bad_lines: 0, guard_denied,
              last: { t: start, label: '' }, pr: null });
            const kinds = needsYou([run('a', 'stopped', at(0)), run('b', 'failed', at(1, 23)), run('c', 'stopped', at(2, 23)),
              run('d', 'done', at(0), 2), run('e', 'done', at(1), 3)], now).map((n) => [n.kind, n.runs.map((r) => r.id)]);
            const box = document.createElement('div');
            renderHome(box, Array.from({ length: 7 }, (_, i) => run(`s${i}`, i < 5 ? 'stopped' : 'failed', at(0))).map((r, i) => ({ ...r, workflow: i < 4 ? 'workflow:a' : `workflow:b${i}` })),
              now, { workflow: '', days: {} });
            const card = box.querySelector('.need');
            return [kinds, [...card.querySelectorAll('.need-label, .need-title, .need-text')].map((s) => s.textContent), card.querySelectorAll('a, li').length];
        }""")
        check("stopped or failed today or yesterday, not before; refusals of today only; seven runs make one card of counts and names, no list",
              needs == [[["stopped", ["a", "b"]], ["guard", ["d"]]],
                        ["7 stopped or failed · since yesterday", "7 runs stopped or failed", "a ×4, b4, b5 and 1 more."], 0], str(needs))
        silent_window = page.evaluate("""async () => {
            const { needsYou, SILENT_DAYS } = await import('/model.js');
            const now = new Date(2026, 11, 16, 12).getTime();
            const run = (id, days) => ({ id, workflow: 'workflow:w', outcome: 'open', start: new Date(now - days * 86400000 - 60000).toISOString(),
              tokens: { in: 0, out: 0, cache_read: 0, cache_write: 0 }, guard_denied: 0, last: { t: new Date(now - days * 86400000).toISOString(), label: '' } });
            const only = (runs) => needsYou(runs, now).map((n) => [n.kind, n.runs.map((r) => r.id), (n.older || []).map((r) => r.id)]);
            return [SILENT_DAYS, only([run('new', 0.5), run('edge', 7), run('old', 7.01), run('older', 30)]), only([run('old', 9)])];
        }""")
        check("the silent card counts the runs silent for at most 7 days, the older ones apart; only older ones still make a card",
              silent_window == [7, [["silent", ["new", "edge"], ["old", "older"]]], [["silent", [], ["old"]]]], str(silent_window))
        corner = page.evaluate("""async () => {
            const { renderHome } = await import('/home.js');
            const now = new Date(2026, 11, 16, 12).getTime();
            const run = (id, workflow, outcome, days) => ({ id, workflow, repos: [], start: new Date(now - days * 86400000 - 60000).toISOString(),
              duration_ms: 60000, outcome, agents: 0, tokens: { in: 0, out: 0, cache_read: 0, cache_write: 0 }, bad_lines: 0, guard_denied: 0,
              last: { t: new Date(now - days * 86400000).toISOString(), label: '' }, pr: null });
            const box = document.createElement('div');
            renderHome(box, [run('old', 'workflow:w', 'open', 9), run('ended', 'workflow:v', 'done', 3)], now,
              { workflow: 'workflow:v', query: '', days: {}, need: 'silent', older: true });
            const silent = box.querySelector('.need[data-need=silent]');
            // pressed with no workflow chosen: its own sentence, and the focus kept on the card (no row to take it)
            const pressed = document.body.appendChild(document.createElement('div'));
            renderHome(pressed, [run('old', 'workflow:w', 'open', 9)], now, { workflow: '', query: '', days: {}, need: '', older: false });
            pressed.querySelector('.need[data-need=silent] .need-press').click();
            const kept = [pressed.querySelector('.empty')?.textContent, document.activeElement === pressed.querySelector('.need[data-need=silent] .need-press')];
            // '+ N older' with a workflow chosen that no silent run is of: no row either, the focus stays on the control
            const view = { workflow: 'workflow:v', query: '', days: {}, need: '', older: false };
            renderHome(pressed, [run('old', 'workflow:w', 'open', 9), run('ended', 'workflow:v', 'done', 3)], now, view);
            pressed.querySelector('.need[data-need=silent] .older').click();
            const widened = [view.older, pressed.querySelectorAll('tr[data-run]').length,
              document.activeElement === pressed.querySelector('.need[data-need=silent] .older')];
            pressed.remove();
            return [silent.querySelector('.need-text').textContent, silent.querySelector('.older').textContent, silent.querySelector('.older').getAttribute('aria-pressed'),
                    [...box.querySelectorAll('.chip')].map((c) => [c.textContent, c.getAttribute('aria-pressed')]), box.querySelector('.empty')?.textContent, kept, widened];
        }""")
        check("only older silent runs: the card says none this week; a chosen workflow with no run today keeps its chip at 0; a card and a chip that share no run say so;"
              " the card pressed alone points to '+ N older', the focus kept on it; '+ N older' that leaves no row keeps the focus too",
              corner == ["None silent in the last 7 days.", "+ 1 older", "true", [["all 0", "false"], ["v 0", "true"]],
                         "None of this card's runs is of that workflow.", ["None silent in the last 7 days: + 1 older shows the rest.", True], [True, 0, True]], str(corner))
        band = page.locator(".kpis")
        figures = dict(band.locator(":scope > div").evaluate_all("(ds) => ds.map((d) => [d.querySelector('dt').textContent, d.querySelector('dd').textContent])"))
        outcome = lambda *o: sum(1 for r in today if r["outcome"] in o)
        check("the band shows today's runs, done / stopped / open, median duration and tokens out, each a card",
              list(figures) == ["runs today", "done / stopped / open", "median duration", "tokens out"]
              and band.locator(":scope > div.card").count() == 4
              and figures["runs today"] == str(len(today))
              and figures["done / stopped / open"] == f"{len(today) - outcome('stopped', 'failed', 'open')} / {outcome('stopped', 'failed')} / {outcome('open')}"
              and figures["tokens out"] == str(sum(r["tokens"]["out"] for r in today)) and figures["median duration"] == "5 min 00 s",
              str(figures))
        day_start = now.astimezone(here).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        since = "/api/usage?since=" + day_start.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        check("the cost is asked for the local day; none of today's runs recorded one, so no card and no price, never '$0'",
              f"GET {base}{since}" in methods and api(base, since)["runs"] == 0
              and not any(w in band.text_content().lower() for w in ("$", "usd", "€", "cost", "spent", "price")),
              f"{[m for m in methods if '/api/usage' in m][:2]} {band.text_content()}")
        kpis = page.evaluate("""async () => {
            const { todayKpis } = await import('/model.js');
            const now = new Date(2026, 11, 16, 12).getTime();
            const run = (outcome, start, duration_ms, out) => ({ outcome, start: new Date(start).toISOString(), duration_ms, tokens: { out } });
            const today = new Date(2026, 11, 16, 9).getTime();
            return [todayKpis([run('done', today, 4000, 10), run('draft', today, 1000, 0), run('failed', today, 9000, 5),
                    run('open', today, 99000, 1), run('stopped', today, 2000, 0), run('done', today - 86400000, 7000, 100)], now),
                    todayKpis([run('open', today, 1000, 0)], now)];
        }""")
        check("the band's figures: a draft or ended run is done, a failed one stopped, the median of the ended runs only, a day's tokens",
              kpis == [{"runs": 5, "done": 2, "stopped": 2, "open": 1, "median_ms": 3000, "out": 16},
                       {"runs": 1, "done": 0, "stopped": 0, "open": 1, "median_ms": None, "out": 0}], str(kpis))
        midnight = page.evaluate("""async () => {
            const { byDay, needsYou, todayKpis } = await import('/model.js');
            const now = new Date(2026, 11, 16, 0, 30).getTime();
            const run = (id, outcome, start) => ({ id, outcome, start: new Date(start).toISOString(), duration_ms: 300000,
              tokens: { in: 0, out: 7, cache_read: 0, cache_write: 0 }, guard_denied: 1, last: { t: new Date(start + 300000).toISOString(), label: '' } });
            const runs = [run('after', 'open', new Date(2026, 11, 16, 0, 10).getTime()), run('before', 'stopped', new Date(2026, 11, 15, 23, 50).getTime())];
            return [byDay(runs).map((d) => [d.day, d.runs.map((r) => r.id)]), needsYou(runs, now).map((n) => [n.kind, n.runs.map((r) => r.id)]),
                    todayKpis(runs, now)];
        }""")
        check("at 00:30, a run started at 23:50 belongs to yesterday: its own day, a stopped card, not today's refusals nor figures",
              midnight == [[["2026-12-16", ["after"]], ["2026-12-15", ["before"]]], [["stopped", ["before"]], ["guard", ["after"]]],
                           {"runs": 1, "done": 0, "stopped": 0, "open": 1, "median_ms": None, "out": 7}], str(midnight))

        page.focus(f'tr[data-run="{run_id}"] a')
        page.keyboard.press("Enter")
        page.wait_for_selector("#story .story-phase")

        print("the story")
        story = page.locator("#story")
        check("a run opens on Story, chosen in the switch and in the hash",
              story.is_visible() and page.locator("#diagrams").is_hidden() and page.locator("#log").is_hidden()
              and page.get_attribute("#tab-story", "aria-selected") == "true" and "view=story" in page.url, page.url)
        phases = sorted(run["steps"], key=lambda s: (s["start"], s["index"]))
        sections = [[h.locator("span").text_content(), h.locator(".range").text_content()]
                    for h in story.locator(".story-phase h2").all() if h.locator("span").text_content() != "Outside the phases"]
        check("one section per phase, in order, each with its time range",
              sections == [[s["name"], f'{clock(s["start"])}–{clock(s["end"])}'] for s in phases] and len(sections) == 3, str(sections))
        drawn = story.locator(".story-phase").evaluate_all(DRAWN_STORY)
        folded = [e["i"] for e in run["events"] if e["type"] in ("checkpoint", "answer", "tool.call", "model.turn")]
        check("... each telling its key moments only (delegations, returns, refusals, a PR opening, the end) and its review rounds, "
              "in time order, at most 10, the rest in one '+ N more (M tool calls)' line; a checkpoint folded",
              drawn == story_lines(run) and max(len(s[1]) for s in drawn) == 10 and folded
              and story.locator(", ".join(f'li[data-i="{i}"]' for i in folded)).count() == 0, str(drawn))
        lanes = {lane["id"]: lane for lane in run["lanes"]}
        moment = next(e for e in run["events"] if e["type"] == "agent.spawn")
        row = story.locator(f'.story-lines > li[data-i="{moment["i"]}"]')
        check("a line gives its time, who handed to whom, what it did and the agent's model",
              [row.locator(c).text_content() for c in ("time", ".who", ".what", ".line-model")]
              == [clock(moment["t"]), f'{lanes[moment["from"]]["label"]} → {lanes[moment["to"]]["label"]}', moment["label"], lanes[moment["to"]]["model"]],
              row.text_content())
        metas = story.locator(".story-lines > li[data-i]").evaluate_all("(ls) => ls.map((l) => [+l.dataset.i, l.querySelector('.meta')?.textContent ?? ''])")

        def meta(e):   # story.js › line: the event's model, else its agent's or its actor's lane's, then its tokens
            lane = lanes.get(f'agent:{e["d"]["agent"]["id"]}' if e["d"].get("agent") else e["from"]) or {}
            t = e["tokens"]
            return (e["d"].get("model") or lane.get("model") or "") + (
                f'{figure(t["in"])} in · {figure(t["out"])} out · {figure(t["cache_read"] + t["cache_write"])} cache' if t else "")
        check("... and its model and tokens only when known, never null",
              metas == [[i, meta(run["events"][i])] for i, _ in metas] and "null" not in story.text_content(), str(metas))
        back = next(e for e in run["events"] if e["type"] == "agent.return" and any(w["file"] for w in lanes[e["from"]]["wrote"]))
        link = story.locator(f'.story-lines > li[data-i="{back["i"]}"] .wrote button')
        check("an agent's return links the files of the run it wrote",
              link.all_text_contents() == [w["path"] for w in lanes[back["from"]]["wrote"] if w["file"]], str(link.all_text_contents()))
        link.first.focus()
        page.keyboard.press("Enter")
        check("... Enter on one opens it as text, in its line",
              *retried(lambda: expect(story.locator(f'.story-lines > li[data-i="{back["i"]}"] .file-view')).to_contain_text("paginate the teams list")))
        minimap = story.locator(".minimap")
        refusals = [e for e in run["events"] if e["type"] == "guard" and e["d"].get("decision") == "deny"]
        check("the minimap names the phases and marks the guard's refusals, with their time",
              minimap.locator(".phase").all_text_contents() == [s["name"] for s in run["steps"]]
              and minimap.locator(".refusal-mark").all_text_contents() == [f'guard refusal at {clock(e["t"])}' for e in refusals] != [],
              str(minimap.locator(".refusal-mark").all_text_contents()))
        place = minimap.evaluate("""(m) => { const box = m.getBoundingClientRect();
            return [...m.querySelectorAll('.phase, .refusal-mark')].map((n) => (n.getBoundingClientRect().left - box.left) / box.width); }""")
        width = max(1, run["time"]["width"])
        check("... each where it happens on the run's drawn time",
              all(abs(x - e["u"] / width) < 0.02 for x, e in zip(place[len(run["steps"]):], refusals))
              and place[:len(run["steps"])] == sorted(place[:len(run["steps"])]), str(place))
        minimap.locator(".phase").nth(1).focus()
        page.keyboard.press("Enter")
        check("Enter on a phase of the minimap moves to its section",
              page.evaluate("document.activeElement.matches('.story-phase h2')")
              and page.evaluate("document.activeElement.querySelector('span').textContent") == run["steps"][1]["name"])
        panel = page.locator("#panel")
        check("in Story, no inspector before a line is selected (spec criterion 17)", panel.is_hidden())
        row.locator("button.line").focus()
        page.keyboard.press("Enter")
        check("Enter on a line of Story shows its event in the inspector beside it, still in Story",
              *retried(lambda: (expect(panel).to_have_attribute("data-shows", "event"), expect(panel.locator(".label")).to_have_text(moment["label"]),
                                expect(story).to_be_visible(), expect(page.locator("#tab-story")).to_have_attribute("aria-selected", "true"))))
        check("... docked beside Story, not over it",
              panel.evaluate("(p) => p.classList.contains('docked') && getComputedStyle(p).position") == "static"
              and page.evaluate("document.querySelector('#story').getBoundingClientRect().right <= document.querySelector('#panel').getBoundingClientRect().left"))
        check("... the hash still on Story", "view=story" in page.url, page.url)
        page.keyboard.press("Escape")
        check("... Esc closes it, the focus back on the line",
              *retried(lambda: (expect(panel).to_be_hidden(), expect(row.locator("button.line")).to_be_focused())))
        row.locator("button.line").focus()
        page.keyboard.press("Enter")
        panel.get_by_role("button", name="Text log at this moment").click()
        check("... and 'Text log at this moment' lands on its row of the raw log, focused",
              *retried(lambda: (expect(page.locator("#log")).to_be_visible(),
                                expect(page.locator(f'#log li[data-i="{moment["i"]}"] > button')).to_be_focused())))
        page.keyboard.press("Escape")
        page.locator("#tab-story").click()
        page.wait_for_selector("#story .story-phase")
        cards = story.locator(".review-card").evaluate_all(
            "(cs) => cs.map((c) => [c.querySelector('time').textContent, c.querySelector('.who').textContent, c.querySelector('.verdict')?.textContent ?? null, c.querySelector('.found').textContent])")
        check("each review round is a card: when, its round, its findings by severity, no verdict where none was recorded; "
              "the second, past its phase's 10 lines, is in its '+ N more'",
              cards == [[clock(877100), "Review", None, "1 major · 1 minor · 1 question"]]
              and [r["t"] for r in run["story"]["reviews"]] == [877100, 926100], str(cards))
        card = story.locator(f'.story-lines > li.refusal-card[data-i="{refusals[0]["i"]}"]')
        check("a guard refusal is a highlighted card with its command and its reason",
              card.count() == 1 and card.locator("dd").all_text_contents() == [refusals[0]["d"]["command"], refusals[0]["d"]["reason"]]
              and card.evaluate("(c) => getComputedStyle(c).borderLeftStyle") == "solid", card.text_content())
        card.get_by_role("button", name="Open this moment").focus()
        page.keyboard.press("Enter")
        check("... 'Open this moment' goes to Lanes on that event, selected in the inspector",
              *retried(lambda: (expect(page.locator("#tab-lanes")).to_have_attribute("aria-selected", "true"),
                                expect(page.locator("#diagrams")).to_be_visible(), expect(stage).to_have_attribute("data-index", str(refusals[0]["i"])),
                                expect(panel).to_have_attribute("data-shows", "event"),
                                expect(panel.locator(".refusal")).to_contain_text(refusals[0]["d"]["command"]))))
        check("... the hash on Lanes", "view=lanes" in page.url, page.url)
        page.keyboard.press("Escape")
        check("... Esc closes it, the focus on the lanes", page.evaluate("document.activeElement === document.querySelector('.diagram .scroll')"))
        page.reload()   # the lanes as they open (the hash is already #run=…&view=lanes): the whole run drawn
        page.wait_for_selector(".diagram .mark", state="attached")

        print("the diagram")
        check("one lane per actor", page.locator(".head").count() == len(run["lanes"]), str(page.locator(".head").count()))
        check("each fix round is framed", page.locator("rect.round").count() == len(run["rounds"]) == 2)
        check("the last round is marked", page.locator("rect.round.last").count() == 1)
        check("the owner's decision is a red disc on their lane", page.locator(".t-checkpoint .disc").count() == 1)
        check("the guard's refusal is a cross, its question a ring",
              page.locator(".t-guard .cross").count() == 1 and page.locator(".t-guard .ring").count() == 1)
        groups = [("session", "Session"), ("framing", "Framing"), ("build", "Build"), ("review", "Review"),
                  ("fix-decide", "Fix & decide"), ("other", "Other"), ("system", "System")]   # A14, Other before System
        named = dict(groups)
        present = [g for g, _ in groups if any(lane["group"] == g for lane in run["lanes"])]
        under = page.evaluate("""() => {
            let group = null;
            return [...document.querySelectorAll('.diagram .heads > *')].flatMap((n) => {
              if (n.matches('h3')) { group = n.textContent; return []; }
              return n.matches('.head') ? [[n.dataset.lane, group]] : [];
            });
        }""")
        check("the lanes are grouped under their role, the groups in A14's order, a lane's own order kept inside its group",
              page.locator(".diagram .heads h3").all_text_contents() == [named[g] for g in present] and len(present) >= 5
              and under == [[lane["id"], named[g]] for g in present for lane in run["lanes"] if lane["group"] == g], str(under))
        heads = page.locator(".diagram .head").evaluate_all(
            "(hs) => hs.map((h) => [h.dataset.lane, h.querySelector('strong').textContent, h.querySelector('small').textContent])")
        check("a lane's head gives its name and model",
              sorted(heads) == sorted([lane["id"], lane["label"], lane.get("model") or ""] for lane in run["lanes"])
              and any(h[2] for h in heads if h[0].startswith("agent:")), str(heads))

        def told(facts):   # model.js factsLabel
            found = facts.get("findings", {})
            return " · ".join(([f'round {facts["round"]}'] if "round" in facts else [])
                              + [f"{found[s]} {s}" for s in ("blocker", "major", "minor", "question") if s in found]
                              + ([f'self-review fixed {facts["self_review_fixed"]}'] if "self_review_fixed" in facts else []))
        want = {lane["id"]: told(lane["facts"]) for lane in run["lanes"] if lane["kind"] == "agent" and told(lane["facts"])}
        agents = [lane for lane in run["lanes"] if lane["kind"] == "agent"]
        zoom = (float(page.locator(".diagram .canvas").get_attribute("width")) - 24) / run["time"]["width"]
        of_lane = lambda e: f'agent:{e["d"]["agent"]["id"]}' if e["d"].get("agent") else None
        span = {lane["id"]: [12 + next(e["u"] for e in run["events"] if e["type"] == "agent.spawn" and of_lane(e) == lane["id"]) * zoom,
                             12 + next((e["u"] for e in run["events"] if e["type"] == "agent.return" and of_lane(e) == lane["id"]),
                                       run["time"]["width"]) * zoom] for lane in agents if not lane.get("orphan")}
        bars = page.locator(".diagram .delegation").evaluate_all("""(gs) => gs.map((g) => { const r = g.querySelector('.agent-bar');
            return [g.dataset.lane, g.querySelector('title').textContent, +r.getAttribute('x'), +r.getAttribute('x') + +r.getAttribute('width')]; })""")
        check("one bar per delegation, on its agent's lane, from its spawn to its return (spec criterion 15)",
              [b[0] for b in bars] == [lane["id"] for g, _ in groups for lane in agents if lane["group"] == g] != []
              and all(abs(x0 - span[i][0]) <= 1 and abs(x1 - span[i][1]) <= 1 for i, _, x0, x1 in bars), f"{bars} {span}")
        labels = dict(page.locator(".diagram .bar-label").evaluate_all("(ts) => ts.map((t) => [t.dataset.lane, t.textContent])"))
        titles = {i: title for i, title, _, _ in bars}
        spoken = dict(page.locator(".diagram .head .sr").evaluate_all("(ss) => ss.map((s) => [s.closest('.head').dataset.lane, s.textContent])"))
        check("... named by its agent, then its recorded facts only (round, findings, self-review), whole in its title, read in its head too",
              titles == {lane["id"]: " · ".join(filter(None, [lane["label"], want.get(lane["id"])])) for lane in agents}
              and want == spoken and len(want) < len(agents)
              and any("round" in t for t in want.values()) and any("self-review" in t for t in want.values()), f"{titles} {spoken}")
        check("... inside the bar, cut with an ellipsis when the facts do not fit",
              labels and all(t == titles[i] or (t.endswith("…") and titles[i].startswith(t[:-1])) for i, t in labels.items()), str(labels))
        labelled = page.evaluate("""async () => {
            const { factsLabel } = await import('/model.js');
            return [factsLabel({ round: 1, self_review_fixed: 0, findings: { minor: 1, major: 2 } }), factsLabel({}), factsLabel(undefined),
                    factsLabel({ findings: { question: 3 } })];
        }""")
        check("... a recorded 0 is told, an absent fact left out, never null nor an estimate",
              labelled == ["round 1 · 2 major · 1 minor · self-review fixed 0", "", "", "3 question"], str(labelled))
        grouped = page.evaluate("""async () => {
            const { groupLanes } = await import('/model.js');
            return groupLanes([{ id: 'a', group: 'next-year' }, { id: 'b', group: 'system' }, { id: 'c', group: 'session' }])
              .map((g) => [g.label, g.lanes.map((l) => l.id)]);
        }""")
        check("a lane of a group the viewer does not know goes under Other, an empty group is not drawn",
              grouped == [["Session", ["c"]], ["Other", ["a"]], ["System", ["b"]]], str(grouped))
        strokes = page.evaluate("""() => [...document.querySelectorAll('.diagram .t-guard')].map((m) => [m.classList.contains('refused'),
            getComputedStyle(m.querySelector('.shaft')).stroke, getComputedStyle(m.querySelector('.tip')).fill,
            getComputedStyle(m.querySelector('.cross, .ring')).stroke])""")
        check("a guard refusal is a red mark, shaft and tip in the signal of its cross; a question keeps the accent",
              sorted(s[0] for s in strokes) == [False, True]
              and all(s[1] == s[2] == s[3] for s in strokes if s[0]) and all(s[1] != c[3] for s in strokes if not s[0] for c in strokes if c[0]),
              str(strokes))
        check("the diagram's title names the workflow only: the summary above holds the run's id, time, tokens and outcome",
              page.locator(".diagram h2").inner_text() == run["workflow"] and page.locator(".diagram .badge").count() == 0,
              page.locator(".diagram h2").inner_text())
        check("the idle gap is drawn as a break, with its real length",
              page.locator("rect.gap").count() >= 1 and "12 min" in page.locator(".gap-label").first.text_content())
        check("on arrival the whole run is drawn", page.locator(".mark:not(.drawn)").count() == 0
              and stage.get_attribute("data-state") == "ended")
        page.screenshot(path=shot, full_page=True)

        print("playback, keyboard only")
        page.focus(".diagram .scroll")
        page.keyboard.press("Space")
        page.wait_for_selector('#stage[data-state="playing"]')
        check("Space plays from the start", page.locator(".mark:not(.drawn)").count() > 0)
        check("the Play button says Pause, with no pressed state on top of its label",
              page.locator("#play").text_content() == "Pause" and page.locator("#play").get_attribute("aria-pressed") is None)
        check("the clock and the tokens, rewritten every frame, are not live regions",
              page.locator("#clock").get_attribute("aria-live") == "off" and page.locator("#spent").get_attribute("aria-live") == "off")
        for _ in range(3):
            page.keyboard.press(">")
        check("> speeds up to 8×", page.input_value("#speed") == "8")
        page.wait_for_selector('#stage[data-state="ended"]', timeout=30000)
        check("the replay reaches the end, every mark drawn", page.locator(".mark:not(.drawn)").count() == 0)
        check("the tokens add up to the run's total", page.locator("#spent").text_content() == "33k in · 5.9k out · 91k cache",
              page.locator("#spent").text_content())
        check("the scrubber reads as the clock", page.locator("#scrub").get_attribute("aria-valuetext") == page.locator("#clock").text_content(),
              str(page.locator("#scrub").get_attribute("aria-valuetext")))
        page.keyboard.press("Home")
        check("Home goes back to the start: nothing drawn", page.locator(".mark.drawn").count() == 0
              and stage.get_attribute("data-index") == "-1")
        for _ in range(3):
            page.keyboard.press("ArrowRight")
        check("→ steps one event at a time", stage.get_attribute("data-index") == "2", stage.get_attribute("data-index"))
        check("the current event is announced", page.locator("#live").text_content() == run["events"][2]["label"])
        page.keyboard.press("Enter")
        page.wait_for_selector('#panel[data-shows="event"]')
        check("Enter opens the detail of the current event", page.locator("#panel .label").text_content() == run["events"][2]["label"])
        check("focus moves into the detail", page.evaluate("document.activeElement.closest('#panel') !== null"))
        page.keyboard.press("Escape")
        check("Esc closes it, the inspector back on the run, and gives the focus back to the diagram",
              page.locator("#panel").get_attribute("data-shows") == "run" and page.evaluate("document.activeElement.classList.contains('scroll')"))
        page.keyboard.press("]")
        check("] jumps to the next step", int(stage.get_attribute("data-index")) > 2, stage.get_attribute("data-index"))
        reasoned = next(e["i"] for e in run["events"] if e["d"].get("reasoning"))
        page.keyboard.press("Home")
        for _ in range(reasoned + 1):
            page.keyboard.press("ArrowRight")
        page.keyboard.press("Enter")
        page.wait_for_selector("#panel summary")
        page.focus("#panel summary")
        page.keyboard.press("Enter")
        check("Enter on the reasoning's summary opens it", page.locator("#panel details[open]").count() == 1)
        page.keyboard.press("Space")
        check("... and Space closes it, without playing", page.locator("#panel details[open]").count() == 0
              and stage.get_attribute("data-state") != "playing", stage.get_attribute("data-state"))
        page.keyboard.press("Escape")

        print("detail, views, text log")
        page.keyboard.press("End")
        page.locator(".t-agent-return").first.click()
        page.wait_for_selector('#panel[data-shows="event"]')
        check("a click on a mark opens its detail", "returns" in page.locator("#panel .label").text_content())
        check("... and a part it has nothing for is left out, not printed as null",
              "null" not in page.locator("#panel").text_content(), page.locator("#panel").text_content()[:200])
        lanes = {lane["id"]: lane for lane in run["lanes"]}
        returns = [e for e in run["events"] if e["type"] == "agent.return"]
        planner = lanes[returns[0]["from"]]["wrote"]
        check("an agent's return lists what it wrote, a file of the run as a button",
              page.locator("#panel .wrote li").all_text_contents() == [w["path"] for w in planner]
              and page.locator("#panel .wrote button").count() == sum(1 for w in planner if w["file"]),
              str(page.locator("#panel .wrote li").all_text_contents()))
        page.locator("#panel .wrote button").first.click()
        page.wait_for_selector("#panel .file-view:not([hidden])")
        check("... which opens it in the panel", "paginate the teams list" in page.locator("#panel .file-view").text_content())
        page.keyboard.press("Escape")
        page.keyboard.press("End")   # the click moved the playhead back: a mark not drawn yet has no shaft to click
        page.locator(".t-agent-return").nth(1).click()
        builder = lanes[returns[1]["from"]]["wrote"]
        check("... and a file outside the run as plain text",
              page.locator("#panel .wrote code").all_text_contents() == [w["path"] for w in builder if not w["file"]] != []
              and page.locator("#panel .wrote button").count() == 0, str(builder))
        page.locator(".t-agent-return").first.click()
        page.locator("#panel .files button", has_text="plan.md").click()
        page.wait_for_selector("#panel .file-view:not([hidden])")
        check("a file of the run opens as text in the panel", "paginate the teams list" in page.locator("#panel .file-view").text_content())
        shown_file = page.locator("#panel .file-view").evaluate(f"""(v) => {{ const s = getComputedStyle(v), token = {TOKEN};
            return [s.backgroundColor === token('--color-surface-card', 'backgroundColor'), s.fontFamily.startsWith('ui-monospace'), s.borderRadius, s.whiteSpace,
                    v.scrollWidth <= v.clientWidth]; }}""")
        check("... as mono text on the card surface, wrapped inside the panel, never wider than it", shown_file == [True, True, "8px", "pre-wrap", True], str(shown_file))
        page.keyboard.press("Escape")
        tools = sum(1 for e in run["events"] if e["type"] == "tool.call")
        x_before = page.locator(".t-agent-spawn .shaft").first.get_attribute("x1")
        ticked = page.locator(".mark.t-tool-call").count()
        page.keyboard.press("2")
        check("the agents-only view hides the tool calls 'everything' draws, and moves nothing",
              ticked > 0 and page.locator(".mark.t-tool-call").count() == 0 and page.locator(".t-agent-spawn .shaft").first.get_attribute("x1") == x_before)
        page.keyboard.press("l")
        check("L shows the same events as text, minus what the view hides", *counted(page.locator("#log li"), len(run["events"]) - tools))
        page.keyboard.press("1")
        check("the text log has one row per event", *counted(page.locator("#log li"), len(run["events"])))
        check("... and one current row", page.locator("#log li[aria-current]").count() == 1)
        row_paint = page.evaluate(f"""() => {{ const token = {TOKEN}, row = document.querySelector('#log li[aria-current] > button'), log = document.getElementById('log');
            const main = document.querySelector('.app-body > main').getBoundingClientRect(), pad = parseFloat(getComputedStyle(document.querySelector('.app-body > main')).paddingLeft);
            return [getComputedStyle(row).backgroundColor === token('--color-selected', 'backgroundColor'),
                    getComputedStyle(row.querySelector('time')).fontFamily.startsWith('ui-monospace'),
                    getComputedStyle(row.querySelector('time')).color === token('--color-muted'),
                    Math.round(main.right - pad - log.getBoundingClientRect().right), Math.round(log.getBoundingClientRect().left - main.left - pad)]; }}""")
        check("the raw log on the main's width, its current row on the selected tint, each time in mono and muted",
              row_paint == [True, True, True, 0, 0], str(row_paint))
        page.focus("#tab-log")
        page.keyboard.press("Space")
        check("Space on a focused tab does not play", stage.get_attribute("data-state") != "playing" and page.locator("#log").is_visible(),
              stage.get_attribute("data-state"))
        page.focus("#reload")   # the last control before the content (Compare… and ? are in the header)
        page.keyboard.press("Tab")   # onto the first row: a row clips what it paints outside itself (content-visibility)
        ring = page.locator("#log li").first.locator("button").evaluate(
            "(b) => { const s = getComputedStyle(b); return [b === document.activeElement && b.matches(':focus-visible'),"
            " s.outlineStyle, parseFloat(s.outlineWidth), parseFloat(s.outlineOffset)]; }")
        check("Tab onto a log row draws its focus ring inside the button",
              ring[0] and ring[1] != "none" and ring[2] > 0 and ring[2] + ring[3] <= 0, str(ring))
        page.mouse.move(0, 0)   # no hovered row in the picture
        page.screenshot(path=os.path.join(os.path.dirname(shot), "viewer-log-focus.png"))
        page.evaluate("document.activeElement.blur()")
        page.keyboard.press("Home")
        page.keyboard.press("Space")
        page.wait_for_timeout(400)
        page.keyboard.press("Space")
        marked = page.locator("#log li[aria-current]")
        check("played in the text log, one row is current: the event the playhead is on",
              marked.count() == 1 and marked.get_attribute("data-i") == stage.get_attribute("data-index") != "-1",
              f'{marked.count()} {stage.get_attribute("data-index")}')
        page.keyboard.press("l")
        lane_h = page.evaluate("document.querySelector('.head').offsetHeight")
        page.keyboard.press("3")
        heights = page.evaluate("[...document.querySelectorAll('.head')].map((h) => [h.dataset.lane, h.offsetHeight])")
        tall = dict(heights)
        check("the tokens view sizes a lane by what it spent, never below a lane of the other views (a head's two lines)",
              tall["session"] > tall["agent:a-fix-1"] >= lane_h > 0 and tall["you"] == lane_h, f"{heights}, other views {lane_h}")
        drawn_in = lambda: [page.locator(".diagram .mark.t-tool-call").count(), page.locator(".diagram .delegation").count(),
                            page.locator(".diagram .mark.arrow").count(), page.locator(".diagram .t-guard").count()]
        tokens_view = drawn_in()
        page.keyboard.press("4")
        check("the workflow view shows the steps of the plan", page.locator("rect.step").count() == len(run["steps"]) == 3)
        workflow_view = drawn_in()
        check("tool calls are drawn in 'everything' only: the tokens and workflow views keep the bars, the arrows and the "
              "singular marks without them (spec criterion 16)",
              tokens_view == workflow_view and tokens_view[0] == 0 and all(tokens_view[1:]), f"{tokens_view} {workflow_view}")
        for _ in range(2):   # labels of neighbouring steps and gaps now closer than their text (the lanes beside the sidebar)
            page.keyboard.press("-")
        spans = sorted(page.evaluate("[...document.querySelectorAll('.step-label, .gap-label')]"
                                     ".map((t) => { const b = t.getBBox(); return [b.x, b.x + b.width, t.textContent]; })"))
        check("zoomed out, no label of the ruler (a step, a gap) is drawn over another",
              len(spans) > 1 and all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), str(spans))
        page.keyboard.press("0")
        page.keyboard.press("1")
        turn = max((e for e in run["events"] if e["type"] == "model.turn"), key=lambda e: e["dur"])
        page.focus(".diagram .scroll")
        page.keyboard.press("0")
        size = "[document.querySelector('.diagram .scroll').clientWidth, +document.querySelector('.diagram .canvas').getAttribute('width')]"
        for presses in range(21):   # zoom in until a screen is less than a third of the longest model turn
            seen, canvas = page.evaluate(size)
            zoom = (canvas - 24) / run["time"]["width"]
            if seen / zoom < turn["dur"] / 3 or presses == 20:
                break
            page.keyboard.press("+")
        page.evaluate("(x) => { document.querySelector('.diagram .scroll').scrollLeft = x; }",
                      12 + (turn["u"] + turn["dur"] / 2) * zoom - seen / 2)
        page.wait_for_timeout(200)
        check("zoomed into the middle of a long model turn (a screen under a third of it), its bar is still drawn",
              seen / zoom < turn["dur"] / 3 and page.locator(f'.diagram .mark.bar[data-i="{turn["i"]}"]').count() == 1,
              f"screen {seen / zoom:.0f} ms of {turn['dur']}")
        page.keyboard.press("0")
        page.click("#tab-story")   # the folded window bar of Lanes holds no wordmark: the home link is Story's
        page.focus("#home")
        page.keyboard.press("Enter")
        page.wait_for_timeout(200)
        check("Enter on the home link goes back to the list", page.locator("#runs").is_visible() and page.locator("#stage").is_hidden())

        print("two runs")
        page.goto(f"{base}/#run={run_id}&view=story")
        page.wait_for_selector("#story .story-phase")
        check("Compare… and ? sit in the header in Story too", page.locator("header.top #choose").is_visible() and page.locator("header.top #help-open").is_visible())
        page.click("#choose")
        check("the runs to compare with have no select nor field left: the search and chips replace them",
              page.locator("#picker select, #picker input, [data-filter]").count() == 0 and page.locator("#picker tr[data-run]").count() == len(listed))
        page.click(f'#picker tr[data-run="{other_id}"] .compare')
        expect(page.locator(".diagram")).to_have_count(2)
        check("Compare… then compare on a row, from Story, opens Lanes on the two runs",
              page.locator(".delta tbody tr").count() == 8 and "view=lanes" in page.url and page.get_attribute("#tab-lanes", "aria-selected") == "true"
              and page.locator("#diagrams").is_visible() and page.locator("#uncompare").is_visible(), page.url)
        check("... the comparison table still gives the cache read the run's figures leave out",
              page.locator(".delta tbody th").all_text_contents()[6] == "cache read", str(page.locator(".delta tbody th").all_text_contents()))
        framed = page.evaluate("""() => { const card = document.querySelector('#delta > .card'), stop = document.getElementById('uncompare');
            return [card?.contains(document.querySelector('.delta')), card && getComputedStyle(card).borderRadius,
                    stop.checkVisibility(), stop.querySelector(':scope > svg.icon') !== null, stop.closest('header.top') !== null]; }""")
        check("... in a card above the lanes; 'stop comparing' in the title bar, with its icon (spec criterion 16)",
              framed == [True, "12px", True, True, True], str(framed))
        page.click("#uncompare")
        check("... which goes back to the first run alone, still on Lanes",
              *retried(lambda: (expect(page.locator(".diagram")).to_have_count(1), expect(page.locator("#uncompare")).to_be_hidden(),
                                expect(page.locator("#delta")).to_be_empty(), expect(page).to_have_url(re.compile(rf"#run={run_id}&view=lanes$")))))
        page.keyboard.press("Control+k")
        page.wait_for_selector("#runs:not([hidden])")
        check("Ctrl+K from a run goes back to the home, the focus in its search",
              page.locator("#stage").is_hidden() and page.evaluate("document.activeElement.id") == "search")
        page.goto(f"{base}/#run={run_id}&b={other_id}")
        expect(page.locator(".diagram")).to_have_count(2)
        check("two runs are drawn one next to the other, with what differs", page.locator(".delta tbody tr").count() == 8)
        check("... a hash comparing two runs, without a view, opens on Lanes",   # retried: the last comparison's diagrams are still in the page
              *retried(lambda: (expect(page).to_have_url(re.compile(r"&view=lanes$")), expect(page.locator("#tab-lanes")).to_have_attribute("aria-selected", "true"),
                                expect(page.locator("#tab-strip")).to_be_visible(), expect(page.locator("#story")).to_be_hidden())))
        page.locator(f'.diagram[data-run="{other_id}"] .t-agent-return').first.click()
        check("the detail of the run compared with offers no 'Text log at this moment': the raw log shows the first run only",
              *retried(lambda: (expect(page.locator('#panel[data-shows="event"]')).to_have_count(1),
                                expect(page.get_by_role("button", name="Text log at this moment")).to_have_count(0))))
        page.keyboard.press("Escape")
        check("... each diagram's title naming its run, as the summary holds the first one only",
              page.locator(".diagram h2").all_inner_texts() == [f'{run["workflow"]} {run_id}', f'{other["workflow"]} {other_id}'],
              str(page.locator(".diagram h2").all_inner_texts()))
        page.goto(f"{base}/#run={other_id}&view=lanes")
        expect(page.locator(".diagram")).to_have_count(1)
        page.wait_for_selector("#summary h1:has-text('still open')")
        check("an open run says so, and its rail that its phases are derived",
              "still open" in page.locator("#note").text_content() and "derived" in page.locator(".diagram .rail-note").text_content())
        check("an agent seen without its spawn is marked", page.locator(".head.orphan").count() == 1)
        check("... and an agent of no known family goes under Other, before System",
              page.locator(".diagram .heads h3").all_text_contents()[-2:] == ["Other", "System"]
              and page.evaluate("[...document.querySelectorAll('.diagram .heads h3')].find((h) => h.textContent === 'Other')"
                                ".nextElementSibling.matches('.head.orphan')"),
              str(page.locator(".diagram .heads h3").all_text_contents()))
        opened = api(base, f"/api/runs/{other_id}")
        r2 = next(lane for lane in opened["lanes"] if lane["id"] == "agent:r2")
        delegation = lambda: dict(page.locator("#panel dl").first.evaluate(
            "(dl) => [...dl.querySelectorAll('dt')].map((t) => [t.textContent, t.nextElementSibling.textContent])"))
        unreturned = page.locator('.diagram .delegation[data-lane="agent:r2"]')
        unreturned.click(position=bare(unreturned))
        page.wait_for_selector('#panel[data-shows="delegation"]')
        check("a bar of an agent that never returned runs to the end of the recording, and its delegation says so",
              delegation().get("delegation") == f'{clock(r2["start"])} → end of the recording, no return', str(delegation()))
        page.keyboard.press("Escape")
        orphan = page.locator('.diagram .delegation[data-lane="agent:zz"]')
        orphan.click(position=bare(orphan))
        first_of = next(e["i"] for e in opened["events"] if e["from"] == "agent:zz")
        check("... and one seen without its spawn shows its delegation from the first event it names, said so",
              *retried(lambda: (expect(page.locator("#panel .label")).to_have_text("agent, seen without its spawn"),
                                expect(stage).to_have_attribute("data-index", str(first_of)))))
        page.keyboard.press("Escape")

        print("the inspector")
        page.goto(f"{base}/#run={run_id}&view=lanes")
        page.wait_for_selector(f'.diagram[data-run="{run_id}"] .mark', state="attached")
        panel = page.locator("#panel")
        check("beside the lanes, before any selection, the inspector shows the run's summary and its files",
              panel.is_visible() and panel.get_attribute("data-shows") == "run" and panel.locator("h2").text_content() == "This run"
              and run["workflow"] in panel.text_content() and "null" not in panel.text_content()
              and panel.locator(".files button").count() == len(run["files"]) > 0, panel.text_content()[:200])
        check("... beside them, not over them",
              page.evaluate("document.querySelector('#diagrams').getBoundingClientRect().right <= document.querySelector('#panel').getBoundingClientRect().left"))
        card = page.evaluate("""() => { const r = (s) => document.querySelector(s).getBoundingClientRect(), p = r('#panel');
            return [document.getElementById('panel').classList.contains('docked'), Math.round(p.width), Math.round(p.top - r('#tab-strip').bottom),
                    p.bottom >= r('#statusbar').top, Math.round(innerWidth - p.right), Math.round(r('#panel .panel-header-row').height)]; }""")
        check("... the right panel: a 340 px column docked at the window's right, from the tab strip down to the status bar, under a 40 px "
              "PanelHeader (spec criteria 11, 20)", card == [True, 340, 0, True, 0, 40], str(card))
        check("... whose header for the run is 'This run', no count, and a close action",
              panel.locator(".panel-header .panel-header-count").count() == 0
              and panel.locator(".panel-header button.panel-action").get_attribute("aria-label") == "Close the inspector"
              and panel.locator(".panel-header button.panel-action svg.icon").count() == 1)
        panel.locator(".files button", has_text="plan.md").click()
        page.wait_for_selector("#panel .file-view:not([hidden])")
        check("a file of the run opens as text from the summary", "paginate the teams list" in panel.locator(".file-view").text_content())
        page.keyboard.press("Escape")
        check("Esc with nothing selected hides the summary (spec criterion 20); the toggle shows it again",
              *retried(lambda: expect(panel).to_be_hidden()))
        page.click("#panel-toggle")
        planner_spawn = next(e for e in run["events"] if e["type"] == "agent.spawn")
        planner_lane = lanes[planner_spawn["to"]]
        planner_back = next(e for e in run["events"] if e["type"] == "agent.return" and e["from"] == planner_lane["id"])
        bar = page.locator(f'.diagram .delegation[data-lane="{planner_lane["id"]}"]')
        page.focus(".diagram .scroll")
        bar.click(position=bare(bar))
        told_bar = lambda: dict(panel.locator("dl").first.evaluate("(dl) => [...dl.querySelectorAll('dt')].map((t) => [t.textContent, t.nextElementSibling.textContent])"))
        check("a click on a delegation's bar shows that delegation in the inspector: its agent, from its spawn to its return, "
              "its model, its facts and what it wrote; the playhead on its spawn",
              *retried(lambda: (expect(panel).to_have_attribute("data-shows", "delegation"), expect(panel.locator("h2")).to_have_text(planner_lane["label"]),
                                expect(panel.locator("h2")).to_be_focused(), expect(stage).to_have_attribute("data-index", str(planner_spawn["i"])),
                                expect(panel.locator(".wrote li")).to_have_text([w["path"] for w in planner_lane["wrote"]]))))
        got_bar = told_bar()
        check("... its facts as the journal recorded them, never null",
              got_bar.get("delegation") == f'{clock(planner_spawn["t"])} → {clock(planner_back["t"])}' and got_bar.get("model") == planner_lane["model"]
              and got_bar.get("facts", "") == told(planner_lane["facts"]) and "null" not in panel.text_content(), str(got_bar))
        painted = []
        for scheme in ("dark", "light"):
            page.evaluate(f"document.documentElement.dataset.colorMode = {scheme!r}")
            painted.append(page.evaluate(DIAGRAM_PAINT))
        page.evaluate("document.documentElement.dataset.colorMode = 'dark'")
        check("the diagram on the tokens, in both modes: a delegation's bar on the first accent, its label in the accent's text colour, "
              "the phases on the strong surface, the playhead pink, the ticks in ink, the replay bar a card with an ink track (spec criterion 26)",
              all(p[2:] == [True] * 7 for p in painted), str(painted))
        check("... and the bar the inspector shows outlined in ink, 2 px, the only one",
              all(p[:2] == [[planner_lane["id"]], "2px"] for p in painted) and all(p[2] for p in painted), str(painted))
        page.keyboard.press("Escape")
        check("... Esc gives the run back to the inspector and the focus to the lanes",
              *retried(lambda: (expect(panel).to_have_attribute("data-shows", "run"), expect(page.locator(".diagram .scroll")).to_be_focused())))
        check("... and no bar is outlined any more", page.locator(".diagram .delegation.selected").count() == 0)
        head = page.locator(f'.diagram button.head[data-lane="{planner_lane["id"]}"]')
        head.focus()
        page.keyboard.press("Enter")
        check("from the keyboard, Enter on an agent's lane head shows its delegation in the inspector, the focus on its name",
              *retried(lambda: (expect(panel).to_have_attribute("data-shows", "delegation"), expect(panel.locator("h2")).to_have_text(planner_lane["label"]),
                                expect(panel.locator("h2")).to_be_focused())))
        delegations = sorted((lane for lane in run["lanes"] if lane["kind"] == "agent"), key=lambda lane: lane["start"])
        of_planner = [e for e in run["events"] if planner_lane["id"] in (e["from"], e.get("to"))
                      or (e["d"].get("agent") and f'agent:{e["d"]["agent"]["id"]}' == planner_lane["id"])]
        header = panel.locator(".panel-header").evaluate("""(h) => [h.querySelector('h2').textContent, h.querySelector('.panel-header-count')?.textContent,
            h.querySelector('button.panel-action')?.getAttribute('aria-label')]""")
        listed_events = panel.locator(".panel-events").evaluate("""(s) => [s.querySelector('h3').textContent, s.querySelector('.panel-header-count').textContent,
            [...s.querySelectorAll('li button')].map((b) => [b.querySelector('.event-what').textContent, b.querySelector('time').textContent])]""")
        check("the delegation under its PanelHeader: its agent, '#i / n' among the run's delegations by start, a close action (spec criterion 20)",
              header == [planner_lane["label"], f'#{delegations.index(planner_lane) + 1} / {len(delegations)}', "Close the inspector"], str(header))
        check("... then 'Events' with their count, each with what happened and when, after its fields",
              listed_events == ["Events", str(len(of_planner)), [[e["label"], clock(e["t"])] for e in of_planner]] and len(of_planner) > 1
              and panel.evaluate("(p) => p.querySelector('dl').compareDocumentPosition(p.querySelector('.panel-events')) & Node.DOCUMENT_POSITION_FOLLOWING") > 0,
              str(listed_events))
        page.keyboard.press("Escape")
        check("... Esc gives the focus back to that head", *retried(lambda: expect(head).to_be_focused()))
        page.keyboard.press("Enter")
        panel.locator(".panel-events li button").nth(1).click()
        check("... an event of that list shows it, under its own header: its type and '#i / n' among the run's events",
              *retried(lambda: (expect(panel).to_have_attribute("data-shows", "event"), expect(panel.locator(".label")).to_have_text(of_planner[1]["label"]),
                                expect(panel.locator(".panel-header-count")).to_have_text(f'#{of_planner[1]["i"] + 1} / {len(run["events"])}'))))
        panel.locator(".panel-header button.panel-action").click()
        check("... its close action closes it, the inspector back on the run, the focus back on the head that opened it",
              *retried(lambda: (expect(panel).to_have_attribute("data-shows", "run"), expect(head).to_be_focused())))
        head.focus()
        page.keyboard.press("Enter")
        page.click("#panel-toggle")
        closed = [panel.is_hidden(), page.get_attribute("#panel-toggle", "aria-expanded"), page.locator(".diagram .delegation.selected").count()]
        page.click("#panel-toggle")
        check("... and the title bar's toggle hides it, its bar let go, then shows the run again",
              closed == [True, "false", 0] and panel.get_attribute("data-shows") == "run" and panel.is_visible(), str(closed))
        panel.locator(".panel-header button.panel-action").click()
        check("the run's summary closed by its action hides the panel, the focus on the title bar's toggle that shows it again",
              *retried(lambda: (expect(panel).to_be_hidden(), expect(page.locator("#panel-toggle")).to_be_focused(),
                                expect(page.locator("#panel-toggle")).to_have_attribute("aria-expanded", "false"))))

        def escaped():   # the run's summary shown by the toggle, the focus in it, then Escape
            page.click("#panel-toggle")
            shows = [panel.get_attribute("data-shows"), panel.evaluate("(p) => p.classList.contains('docked')")]
            panel.locator(".panel-header button.panel-action").focus()
            page.keyboard.press("Escape")
            return shows
        shows = escaped()
        hid = retried(lambda: (expect(panel).to_be_hidden(), expect(page.locator("#panel-toggle")).to_be_focused(),
                               expect(page.locator("#panel-toggle")).to_have_attribute("aria-expanded", "false")))
        check("Escape hides the run's summary shown by the toggle, docked, the focus on the toggle",
              shows == ["run", True] and hid[0], f"{shows} {hid[1]}")
        page.click("#panel-toggle")
        page.keyboard.press("?")
        page.wait_for_selector("#help[open]")
        page.keyboard.press("Escape")
        kept = retried(lambda: (expect(page.locator("#help")).to_be_hidden(), expect(panel).to_be_visible()))
        check("... but Escape in the shortcuts' dialog closes the dialog only, the summary kept", *kept)

        def tip_escaped():   # a keyboard tooltip on the zoom, the summary shown, then Escape
            page.keyboard.press("Shift")   # a key last, so the focus below is a keyboard one (:focus-visible)
            page.focus("#zoom-in")
            tipped = page.locator("#tooltip").is_visible()
            page.keyboard.press("Escape")
            kept = retried(lambda: (expect(page.locator("#tooltip")).to_be_hidden(), expect(panel).to_be_visible(),
                                    expect(page.locator("#panel-toggle")).to_have_attribute("aria-expanded", "true"),
                                    expect(page.locator("#zoom-in")).to_be_focused()))
            return tipped and kept[0], f"tooltip shown: {tipped}; {kept[1]}"
        check("Escape on a control's tooltip hides the tooltip only: the summary kept, the focus where it was (WCAG 1.4.13)", *tip_escaped())
        page.click("#sidebar-toggle")   # folded above: shown for its search, folded again after
        page.focus("#search")
        page.keyboard.press("Escape")
        check("Escape in the sidebar's empty search hides the summary as anywhere else, the focus kept in the search",
              *retried(lambda: (expect(panel).to_be_hidden(), expect(page.locator("#search")).to_be_focused(),
                                expect(page.locator("#panel-toggle")).to_have_attribute("aria-expanded", "false"))))
        page.click("#sidebar-toggle")
        page.mouse.move(0, 0)   # off the toggle: its hover tooltip would take the next Escape
        head.focus()
        page.keyboard.press("Enter")
        page.wait_for_selector('#panel[data-shows="delegation"]')
        page.keyboard.press("?")
        page.wait_for_selector("#help[open]")
        page.keyboard.press("Escape")
        check("... and with a delegation shown, Escape in the shortcuts' dialog closes the dialog only, the detail kept",
              *retried(lambda: (expect(page.locator("#help")).to_be_hidden(), expect(panel).to_have_attribute("data-shows", "delegation"))))
        page.keyboard.press("Escape")
        check("... then Escape closes that detail, the focus back on its head",
              *retried(lambda: (expect(panel).to_have_attribute("data-shows", "run"), expect(head).to_be_focused())))
        head.focus()
        page.keyboard.press("Enter")
        page.wait_for_selector('#panel[data-shows="delegation"]')
        page.focus("#scrub")
        page.keyboard.press("Escape")
        check("... and Escape with the focus on the scrubber closes the detail too",
              *retried(lambda: expect(panel).to_have_attribute("data-shows", "run")))
        page.click("#panel-toggle")
        page.click("#panel-toggle")
        page.set_viewport_size({"width": 1000, "height": 800})
        page.locator(f'.diagram .delegation[data-lane="{planner_lane["id"]}"]').click(position=bare(bar))
        over = page.evaluate("""() => { const p = document.getElementById('panel'), r = p.getBoundingClientRect(), t = document.getElementById('panel-toggle').getBoundingClientRect();
            return [p.classList.contains('docked'), getComputedStyle(p).position, Math.round(r.width), Math.round(innerWidth - r.right), Math.round(r.top),
                    document.elementFromPoint(t.left + t.width / 2, t.top + t.height / 2)?.closest('#panel-toggle') !== null]; }""")
        page.click("#panel-toggle")
        check("under 1100 px the panel lies over the content, 340 px at the right, under the title bar, whose toggle stays in reach and closes it",
              over == [False, "fixed", 340, 0, 40, True] and panel.is_hidden(), str(over))
        shows = escaped()
        hid = retried(lambda: (expect(panel).to_be_hidden(), expect(page.locator("#panel-toggle")).to_be_focused()))
        check("... and lying over the content under 1100 px, Escape hides it too, the focus on the toggle",
              shows == ["run", False] and hid[0], f"{shows} {hid[1]}")
        page.click("#panel-toggle")
        check("... and Escape on a tooltip keeps it there too, the focus where it was", *tip_escaped())
        page.click("#panel-toggle")
        page.set_viewport_size({"width": 1280, "height": 800})
        page.click("#panel-toggle")
        refusal = next(e for e in run["events"] if e["type"] == "guard" and e["d"].get("decision") == "deny")
        page.focus(".diagram .scroll")
        page.keyboard.press("Home")
        for _ in range(refusal["i"] + 1):
            page.keyboard.press("ArrowRight")
        page.keyboard.press("Enter")
        page.wait_for_selector('#panel[data-shows="event"]')
        box = panel.locator(".refusal")
        check("a selected refusal shows its command and reason, apart",
              box.count() == 1 and refusal["d"]["command"] in box.text_content() and refusal["d"]["reason"] in box.text_content()
              and panel.locator("h2").text_content() == "guard", panel.text_content()[:300])
        check("... and an event that is no refusal has no such box", *retried(lambda: (
            page.keyboard.press("ArrowRight"), page.keyboard.press("Enter"),
            expect(panel.locator(".label")).to_have_text(run["events"][refusal["i"] + 1]["label"]),
            expect(panel.locator(".refusal")).to_have_count(0))))
        page.keyboard.press("ArrowLeft")
        page.keyboard.press("Enter")
        page.get_by_role("button", name="Text log at this moment").click()
        row = page.locator(f'#log li[data-i="{refusal["i"]}"]')
        check("'Text log at this moment' switches to the raw log, on that row, focused",
              *retried(lambda: (expect(page.locator("#log")).to_be_visible(), expect(page.locator("#tab-log")).to_have_attribute("aria-selected", "true"),
                                expect(row).to_have_attribute("aria-current", "true"), expect(row.locator("button")).to_be_focused())))
        check("... where the detail stays open, the hash on the raw log, and Compare… still offered in the header",
              panel.get_attribute("data-shows") == "event" and "view=log" in page.url and page.locator("header.top #choose").is_visible(), page.url)
        page.keyboard.press("Escape")
        check("Esc in the raw log closes the detail, the focus back on the row",
              panel.is_hidden() and page.evaluate(f"document.activeElement.closest('li')?.dataset.i") == str(refusal["i"]))
        page.keyboard.press("l")
        check("back in the lanes, the inspector shows the run again, and Compare… with it",
              panel.get_attribute("data-shows") == "run" and panel.is_visible() and page.locator("#choose").is_visible()
              and page.locator("#choose").text_content() == "Compare…", page.locator("#choose").text_content())
        page.keyboard.press("End")
        page.locator(".t-agent-return").first.click()
        returned = next(e for e in run["events"] if e["type"] == "agent.return")["d"]
        transcript = (returned.get("ref") or {}).get("file") or returned["transcript"]
        panel.locator("dd", has_text=transcript).locator(".copy").click()
        check("the transcript's path is copied", *retried(lambda: expect(panel.locator("dd", has_text=transcript).locator(".copy")).to_have_text("copied")))
        check("... the path itself, nothing else", page.evaluate("navigator.clipboard.readText()") == transcript)
        path_copy = panel.locator("dd", has_text=transcript).locator(".copy")
        for case, stub in (("refused", "navigator.clipboard.writeText = () => Promise.reject(new DOMException('denied', 'NotAllowedError'))"),
                           ("missing", "Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })")):
            page.evaluate(f"{stub}; null")  # a statement, so Playwright does not call the stub
            path_copy.evaluate("(b) => { b.textContent = 'copy'; }")
            before = len(problems)
            path_copy.click()
            check(f"a clipboard {case} on the path: the button says it, never a silent no-op",
                  *retried(lambda: expect(path_copy).to_have_text("copy refused: select the transcript")))
            check("... and no page error", len(problems) == before, str(problems[before:]))
        page.evaluate("delete navigator.clipboard; delete navigator.clipboard.writeText")  # the real clipboard back
        page.keyboard.press("Escape")
        head.focus()
        page.keyboard.press("Enter")
        page.wait_for_selector('#panel[data-shows="delegation"]')
        page.click("#sidebar-toggle")
        page.eval_on_selector("#search", "(s) => { s.value = 'zz'; }")   # a query kept from the home
        page.focus("#search")
        page.keyboard.press("Escape")
        check("Escape in the search holding a text only clears it: the detail left alone, the focus kept in the search",
              *retried(lambda: (expect(page.locator("#search")).to_have_value(""), expect(page.locator("#search")).to_be_focused())))
        page.go_back()   # the cleared query showed the home: back on the lanes, whose sidebar is folded again
        page.wait_for_selector(".diagram .delegation")
        page.click("#sidebar-toggle")
        page.mouse.move(0, 0)

        print("the summary, the switch")
        summary = page.locator("#summary")
        facts = lambda: dict(summary.locator("dl > div").evaluate_all(
            "(ds) => ds.map((d) => [d.querySelector('dt').textContent, d.querySelector('dd').textContent])"))
        page.goto(f"{base}/#run={run_id}")
        page.wait_for_selector("#story .story-phase")
        began = datetime.fromisoformat(run["t0"].replace("Z", "+00:00")).astimezone(here)
        ended = began + timedelta(milliseconds=run["duration_ms"])
        crumbs = page.locator("header.top #crumbs")
        title = "feature:build ended, reviewed twice"
        check("on a run the title bar reads '<repo> <branch> / <title>', no PR badge for a run without one; the rail stays, Runs marked, "
              "and the search in the sidebar",
              page.evaluate(CRUMBS) == [["crumb", ", ".join(run["repos"])], ["branch-chip", run["branch"]], ["crumb", "/"], ["crumb-title", title]]
              and run["branch"] == "feat/teams-pagination" and run["pr"] is None
              and page.locator(".app-rail").is_visible() and page.locator("#to-runs").get_attribute("aria-current") == "page"
              and page.locator("#sidebar .search").is_visible()
              and page.locator("#theme-button").is_visible(), str(page.evaluate(CRUMBS)))
        chip = crumbs.locator(".branch-chip").evaluate("""(c) => [getComputedStyle(c).fontFamily.startsWith('ui-monospace'), getComputedStyle(c).fontSize,
            c.querySelector('svg.icon')?.getAttribute('width')]""")
        check("... the branch chip in mono 12 px with its git-branch icon", chip == [True, "12px", "12"], str(chip))
        spawns = sum(1 for e in run["events"] if e["type"] == "agent.spawn")
        check("... and the status bar: repo and branch, then the delegations and rounds; no cost, the run having none",
              page.evaluate(STATUS) == [[", ".join(run["repos"]), run["branch"]],
                                         [f"{spawns} delegation{'' if spawns == 1 else 's'} · {len(run['rounds'])} round{'' if len(run['rounds']) == 1 else 's'}"]]
              and run["usd"] is None and spawns > 0, str(page.evaluate(STATUS)))
        toggle = page.locator("#panel-toggle")
        tools = [page.locator("#run-tools > button:not([hidden])").evaluate_all("(bs) => bs.map((b) => b.getAttribute('aria-label') || b.textContent)"),
                 toggle.get_attribute("aria-controls"), toggle.get_attribute("aria-expanded"), page.locator("#panel").is_hidden()]
        toggle.click()
        shown = [toggle.get_attribute("aria-expanded"), page.locator("#panel").is_visible(), page.locator("#panel").get_attribute("data-shows")]
        toggle.click()
        check("at the right of the title bar: Compare…, the keys and the inspector's toggle, which shows the run in the panel and hides it",
              tools == [["Compare…", "Keyboard shortcuts", "Inspector"], "panel", "false", True] and shown == ["true", True, "run"]
              and toggle.get_attribute("aria-expanded") == "false" and page.locator("#panel").is_hidden(), f"{tools} {shown}")
        page.locator("#story .story-lines .line").first.click()
        picked = [page.locator("#panel").get_attribute("data-shows"), toggle.get_attribute("aria-expanded")]
        toggle.click()
        hidden = [page.locator("#panel").is_hidden(), toggle.get_attribute("aria-expanded")]
        toggle.click()
        check("... with a line selected, the toggle hides its detail, and shows the run again, not that line",
              picked == ["event", "true"] and hidden == [True, "false"] and page.locator("#panel").get_attribute("data-shows") == "run", f"{picked} {hidden}")
        toggle.click()
        check("above the content, the run's time range and its id",
              summary.locator(".when").text_content() == f"{began:%Y-%m-%d %H:%M} → {ended:%H:%M} · {run_id}", summary.locator(".when").text_content())
        check("... then a title sentence: the workflow, how it ended, how often it was reviewed (no PR named here)",
              summary.locator("h1").text_content() == "feature:build ended, reviewed twice" and run["outcome"] == "ended" and run["pr"] is None,
              summary.locator("h1").text_content())
        got = facts()
        check("... beside it five figures but the PR the run does not name: duration, agents, tokens out, guard refusals; no cache read",
              got == {"duration": clock(run["duration_ms"]), "agents": str(sum(1 for lane in run["lanes"] if lane["kind"] == "agent")),
                      "tokens out": figure(run["totals"]["tokens"]["out"]), "guard refusals": str(run["guard_denied"])}
              and summary.locator("a").count() == 0, str(got))
        signal = page.evaluate("""() => [getComputedStyle(document.querySelector('#summary .signal dd')).color,
            getComputedStyle(document.querySelector('#story .refusal-mark')).borderLeftColor]""")
        check("... its refusals above 0 in the signal colour of the refusal marks", run["guard_denied"] > 0 and signal[0] == signal[1], str(signal))
        page.focus("#to-runs")
        page.keyboard.press("Enter")
        check("... and Enter on Runs in the rail goes to the home: 'Runs / Today', the run's tools gone, the search still in the sidebar",
              *retried(lambda: (expect(page.locator("#runs")).to_be_visible(), expect(crumbs).to_have_text("Runs/Today"),
                                expect(page.locator("#sidebar .search")).to_be_visible(), expect(page.locator("#run-tools")).to_be_hidden())))
        check("... and the home has no tab strip", page.locator("#tab-strip").is_hidden())
        page.goto(f"{base}/#run={run_id}")
        page.wait_for_selector("#story .story-phase")
        switch = page.locator("#tab-strip[role=tablist] [role=tab]")
        check("the switch is a tablist, Story, Lanes then Raw log, Story chosen, only the chosen tab in the Tab order",
              switch.all_text_contents() == ["Story", "Lanes", "Raw log"]
              and switch.evaluate_all("(ts) => ts.map((t) => [t.getAttribute('aria-selected'), t.tabIndex])") == [["true", 0], ["false", -1], ["false", -1]],
              str(switch.all_text_contents()))
        strip = page.evaluate("""() => { const s = document.getElementById('tab-strip').getBoundingClientRect();
            const top = document.querySelector('header.top').getBoundingClientRect(), main = document.querySelector('.app-main').getBoundingClientRect();
            return [Math.round(s.height), Math.round(s.top - top.bottom), Math.round(s.left - main.left), Math.round(main.right - s.right),
                    [...document.querySelectorAll('#tab-strip [role=tab]')].map((t) => t.querySelector(':scope > svg.icon')?.getAttribute('width'))]; }""")
        check("... a 36 px strip right under the title bar, across the main column, each tab with its 16 px icon (spec criteria 11, 17)",
              strip == [36, 0, 0, 0, ["16", "16", "16"]], str(strip))
        column = page.evaluate("""() => { const r = (s) => document.querySelector(s).getBoundingClientRect();
            const [story, summary, main] = [r('#story'), r('#summary'), r('main')];
            return [Math.round(story.width), Math.round(story.left - main.left - (main.right - story.right)), Math.round(summary.width), Math.round(summary.left - story.left)]; }""")
        check("Story and the run's head above it in the 820 px content column, centred in the main area (spec criterion 18)",
              column == [820, 0, 820, 0], str(column))
        worked = page.locator("#story > details.worked")
        opening = worked.evaluate("""(d) => { const s = d.querySelector(':scope > summary');
            return [d.parentElement.firstElementChild === d, d.open, s.firstChild.textContent, s.querySelector('svg.icon')?.getAttribute('width'),
                    s.querySelector('.worked-cost') !== null]; }""")
        check("Story opens on 'Worked for <duration>' with its chevron, open; no cost for a run that has none, never '$0' nor null",
              opening == [True, True, f'Worked for {duration(run["duration_ms"])}', "12", False] and run["usd"] is None
              and "$" not in worked.locator("summary").text_content(), str(opening))
        worked.locator("summary").focus()
        page.keyboard.press("Enter")
        folded = [worked.evaluate("(d) => d.open"), page.locator("#story .story-main").is_visible(), page.locator("#tab-story").get_attribute("aria-selected")]
        page.keyboard.press("Enter")
        check("... Enter on it folds the story under that line, and again opens it, still in Story",
              folded == [False, False, "true"] and worked.evaluate("(d) => d.open") and page.locator("#story .story-main").is_visible(), str(folded))
        check("... Story offers no replay controls: they drive the lanes and the raw log",
              page.locator("#stage [role=toolbar][aria-label=Playback]").is_hidden() and page.locator("#zoom-in").is_hidden()
              and page.locator("#reload").is_visible())
        page.click("#tab-lanes")
        between = page.evaluate("""() => {
            const summary = document.querySelector('#summary'), content = document.querySelector('#diagrams');
            const after = (a, b) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
            const tops = [...document.querySelectorAll('#stage button, #stage select, #stage input')]
              .filter((c) => c.getClientRects().length && after(summary, c) && after(c, content))
              .map((c) => c.getBoundingClientRect()).map((r) => r.top + r.height / 2);
            const playback = document.querySelector('#stage [role=toolbar][aria-label=Playback]');
            return [tops.length, Math.max(...tops) - Math.min(...tops), after(content, playback)];
        }""")
        check("one toolbar row at most between the summary and the content, the playback controls after it",
              between[0] > 0 and between[1] < 12 and between[2], str(between))
        at = stage.get_attribute("data-index")
        page.focus("#tab-lanes")
        page.keyboard.press("ArrowRight")
        check("→ on the switch moves to Raw log and shows it, the mode in the hash, the replay where it was",
              page.evaluate("document.activeElement.id") == "tab-log" and page.get_attribute("#tab-log", "aria-selected") == "true"
              and page.locator("#log").is_visible() and page.locator("#diagrams").is_hidden()
              and "view=log" in page.url and stage.get_attribute("data-index") == at, f"{page.url} {stage.get_attribute('data-index')}")
        page.keyboard.press("ArrowLeft")
        check("... ← goes back to Lanes", page.evaluate("document.activeElement.id") == "tab-lanes"
              and page.locator("#diagrams").is_visible() and "view=lanes" in page.url, page.url)
        page.keyboard.press("End")
        check("... End to the last tab, the replay where it was",
              page.evaluate("document.activeElement.id") == "tab-log" and stage.get_attribute("data-index") == at, page.url)
        page.keyboard.press("Home")
        check("... Home to the first, Story", page.evaluate("document.activeElement.id") == "tab-story"
              and page.locator("#story").is_visible() and page.locator("#log").is_hidden() and "view=story" in page.url, page.url)
        page.keyboard.press("End")
        page.reload()
        page.wait_for_selector("#log li")
        check("view=log survives a reload", page.get_attribute("#tab-log", "aria-selected") == "true"
              and page.locator("#log").is_visible() and page.locator("#diagrams").is_hidden())
        page.goto(f"{base}/#run={run_id}&view=story")
        page.reload()
        check("... and so does view=story", *retried(lambda: (expect(page.locator("#story .story-phase").first).to_be_visible(),
                                                              expect(page.locator("#tab-story")).to_have_attribute("aria-selected", "true"),
                                                              expect(page.locator("#diagrams")).to_be_hidden())))
        page.goto(f"{base}/#run={run_id}&view=lanes")   # the diagram is in the page, hidden, while Story shows
        check("... and so does view=lanes", *retried(lambda: (expect(page.locator("#diagrams")).to_be_visible(),
                                                              expect(page.locator("#tab-lanes")).to_have_attribute("aria-selected", "true"),
                                                              expect(page.locator("#log")).to_be_hidden())))
        on_lanes = page.evaluate(FOLDED)
        wide = page.evaluate("""() => { const work = document.getElementById('work').getBoundingClientRect(), main = document.querySelector('main');
            const pad = parseFloat(getComputedStyle(main).paddingLeft), box = main.getBoundingClientRect();
            return [Math.round(work.left - box.left - pad), Math.round(box.right - pad - work.right)]; }""")
        check("opening Lanes folds the sidebar: the rail stays, the window bar shrinks to 108 px, and the lanes and their inspector "
              "take the main's whole width, from the rail (spec criteria 18, 19)",
              on_lanes == ["false", False, True, 108, 52, True] and wide == [0, 0], f"{on_lanes} {wide}")
        sidebar_toggle, side_shown = page.locator("#sidebar-toggle"), lambda: page.evaluate("document.getElementById('sidebar').checkVisibility()")
        sidebar_toggle.click()
        shown_on_lanes = [side_shown(), sidebar_toggle.get_attribute("aria-expanded"), sidebar_toggle.get_attribute("data-tip")]
        page.click("#tab-story")
        on_story = side_shown()
        page.click("#tab-lanes")
        kept = side_shown()
        sidebar_toggle.click()
        page.click("#tab-story")
        story_after = side_shown()
        page.click("#tab-lanes")
        check("... the window bar's toggle shows it there; that choice is kept for Lanes, and folding it again on Lanes leaves "
              "Story's sidebar shown",
              shown_on_lanes == [True, "true", "Hide the sidebar"] and on_story and kept and story_after and not side_shown(),
              f"{shown_on_lanes} {on_story} {kept} {story_after}")
        glyphs = page.evaluate("""() => ['back', 'forward', 'zoom-out', 'zoom-in', 'help-open'].map((id) => { const b = document.getElementById(id);
            return [b.getAttribute('aria-label'), b.textContent, b.querySelector(':scope > svg.icon')?.getAttribute('width')]; })""")
        check("the toolbars' ◂ ▸ − + ? are icons, each with its accessible name (spec criterion 9)",
              glyphs == [["Previous event", "", "16"], ["Next event", "", "16"], ["Zoom out", "", "16"], ["Zoom in", "", "16"],
                         ["Keyboard shortcuts", "", "16"]], str(glyphs))

        print("the phase rail, the controls under the lanes")
        rail = page.locator(".diagram .rail button")
        seen = "(() => { const s = document.querySelector('.diagram .scroll'); return [s.scrollLeft, s.scrollLeft + s.clientWidth]; })()"
        spans = "(b) => [b.offsetLeft, b.offsetLeft + b.offsetWidth]"
        check("the rail names the steps the run marked, in order, and does not call them derived",
              *retried(lambda: expect(rail).to_have_text([s["name"] for s in run["steps"]])))
        check("... marked by the run itself (source: journal), so no derived sentence",
              {s["source"] for s in run["steps"]} == {"journal"} and page.locator(".diagram .rail-note").count() == 0
              and "derived" not in page.locator(".diagram").text_content())
        page.keyboard.press("4")
        axis = page.evaluate("""() => [
            [...document.querySelectorAll('.diagram rect.step')].map((r) => [+r.getAttribute('x'), +r.getAttribute('x') + +r.getAttribute('width')]),
            [...document.querySelectorAll('.diagram .rail button')].map((b) => [b.offsetLeft, b.offsetLeft + b.offsetWidth])]""")
        check("... each phase on the lanes' time axis: where its step starts and ends in the workflow view",
              len(axis[0]) == len(axis[1]) == 3 and all(abs(a - b) <= 1 for s, p in zip(*axis) for a, b in zip(s, p)), str(axis))
        page.keyboard.press("1")
        before, at = page.evaluate(seen), stage.get_attribute("data-index")
        rail.nth(1).focus()
        page.keyboard.press("Enter")
        after, phase = page.evaluate(seen), rail.nth(1).evaluate(spans)
        check("Enter on a phase zooms the lanes to it, the replay where it was, the focus on the phase",
              after != before and all(abs(a - b) <= 2 for a, b in zip(after, phase)) and stage.get_attribute("data-index") == at
              and page.evaluate("document.activeElement.textContent") == run["steps"][1]["name"], f"{before} → {after}, phase {phase}")
        page.keyboard.press("0")
        check("... and 0 fits the whole run again", page.evaluate(seen) == before, str(page.evaluate(seen)))
        derived = api(base, f"/api/runs/{other_id}")
        page.goto(f"{base}/#run={other_id}&view=lanes")
        check("on a run that marked no step, the rail names the phases derived by the server",
              *retried(lambda: expect(rail).to_have_text([s["name"] for s in derived["steps"]])))
        check("... and says they are derived from the delegations",
              {s["source"] for s in derived["steps"]} == {"derived"}
              and "derived from the delegations" in page.locator(".diagram .rail-note").text_content())
        rail.last.click()
        after, phase = page.evaluate(seen), rail.last.evaluate(spans)
        check("a click on a phase zooms the lanes to it", all(abs(a - b) <= 2 for a, b in zip(after, phase)), f"{after}, phase {phase}")
        placed = page.evaluate("""() => {
            const content = document.querySelector('#diagrams'), bar = document.querySelector('#stage [role=toolbar][aria-label=Playback]');
            return ['back', 'play', 'forward', 'speed', 'scrub', 'clock', 'view'].filter((id) => { const c = document.getElementById(id);
              return !(bar.contains(c) && content.compareDocumentPosition(c) & Node.DOCUMENT_POSITION_FOLLOWING); });
        }""")
        check("play, step, speed, scrub, clock and view sit in the playback bar, after the lanes", placed == [], str(placed))
        page.focus("#view")
        page.keyboard.press("a")   # type-ahead: ArrowDown opens the list on macOS instead of choosing
        check("... the view select still works from the keyboard",
              page.input_value("#view") == "agents" and page.locator(".diagram .mark.t-tool-call").count() == 0, page.input_value("#view"))
        page.evaluate("document.activeElement.blur()")
        page.keyboard.press("1")
        check("... and follows the 1-4 shortcuts", page.input_value("#view") == "everything")
        page.keyboard.press("End")
        at = int(stage.get_attribute("data-index"))
        page.focus("#back")
        page.keyboard.press("Enter")
        check("... Enter on the previous-event button steps back", int(stage.get_attribute("data-index")) < at, stage.get_attribute("data-index"))
        page.focus("#scrub")
        page.keyboard.press("Home")
        check("... Home on the scrubber goes to the start", page.input_value("#scrub") == "0" and int(stage.get_attribute("data-index")) <= 0,
              f'{page.input_value("#scrub")} {stage.get_attribute("data-index")}')
        page.focus("#play")
        page.keyboard.press("Enter")
        check("... Enter on Play plays", stage.get_attribute("data-state") == "playing", stage.get_attribute("data-state"))
        page.keyboard.press("Enter")
        check("... and pauses", stage.get_attribute("data-state") == "paused", stage.get_attribute("data-state"))

        live = api(base, f"/api/runs/{live_id}")
        page.goto(f"{base}/#run={live_id}")
        page.wait_for_selector(f'.diagram[data-run="{live_id}"]', state="attached")
        link = summary.locator("a")
        check("a run that names a PR links it in its figures; an open run's title says 'still open' and the PR its open_pr event names",
              live["pr"] is not None and link.get_attribute("href") == live["pr"]["url"]
              and link.text_content() == f'{live["pr"]["repo"]}#{live["pr"]["number"]}' and list(facts())[-1] == "PR"
              and summary.locator("h1").text_content() == f'feature:build still open, PR #{live["pr"]["number"]} opened'
              and facts()["guard refusals"] == "1", summary.text_content())
        when = page.evaluate("""async () => {
            const { renderSummary } = await import('/ui.js');
            const box = document.createElement('div');
            const run = (t0, duration_ms) => ({ id: 'r', t0, duration_ms, open: false, outcome: 'done', lanes: [], guard_denied: 0,
              pr: null, events: [], story: {}, totals: { tokens: { in: 0, out: 0, cache_read: 0, cache_write: 0 } } });
            const told = (r) => { renderSummary(box, r); return box.querySelector('.when').textContent; };
            return [told(run(null, 0)), told(run(new Date(2026, 0, 1, 23, 50).toISOString(), 20 * 60000)), box.querySelectorAll('.signal').length];
        }""")
        check("a run with no recorded start shows its id alone; one that ends on another day dates its end too; no refusal, no signal",
              when == ["r", "2026-01-01 23:50 → 2026-01-02 00:10 · r", 0], str(when))
        titles = page.evaluate("""async () => {
            const { runTitle } = await import('/model.js');
            const run = (outcome, rounds, events = [], pr = null) => ({ workflow: 'workflow:feature:build', outcome, pr, events,
              story: rounds ? { reviews: Array.from({ length: rounds }, (_, t) => ({ t })) } : {} });
            const github = (action, d) => ({ type: 'github', d: { action, ...d } });
            const opened = github('open_pr', { target: 'acme/app@feat/x', url: 'https://github.com/acme/app/pull/12' });
            const pushed = github('push', { target: 'acme/app@feat/x', url: 'https://github.com/acme/app/tree/feat/x' });
            const pr = { repo: 'acme/app', number: 12, url: 'https://github.com/acme/app/pull/12' };
            const same = run('done', 2, [opened], pr);
            return [runTitle(run('done', 0)), runTitle(run('stopped', 1)), runTitle(run('open', 2)), runTitle(run('draft', 3)),
              runTitle(run('failed', 0, [], pr)), runTitle(run('done', 2, [pushed, opened], pr)),
              runTitle(run('ended', 0, [github('open_pr', { target: 'acme/app#5' })], { ...pr, number: 5 })), runTitle(run('ended', 0, [github('open_pr', { target: 'acme/app@b' })])),
              runTitle({ ...run('done', 0), workflow: null }), runTitle(same) === runTitle(same)];
        }""")
        check("the title is a pure function of the run: done / stopped / still open, reviewed once / twice / N times, "
              "the PR the run names (run.pr, the server's reading), 'opened' when it holds an open_pr event; an unknown part left out",
              titles == ["feature:build done", "feature:build stopped, reviewed once", "feature:build still open, reviewed twice",
                         "feature:build ended as a draft, reviewed 3 times", "feature:build failed, PR #12",
                         "feature:build done, reviewed twice, PR #12 opened", "feature:build ended, PR #5 opened", "feature:build ended",
                         "done", True], str(titles))

        print("a large run")
        page.goto(f"{base}/#run={large_id}&view=lanes")
        page.wait_for_selector(f'.diagram[data-run="{large_id}"] .mark', state="attached")
        nodes = page.evaluate("document.querySelectorAll('.diagram .marks *').length")
        check("thousands of events stay within the drawing budget", 0 < nodes <= 1500, str(nodes))
        # once the buckets widen (a run zoomed out), a question and a refusal on the same lanes are one mark
        shapes = page.evaluate("""async (id) => {
            const { Diagram } = await import('/diagram.js');
            const run = await (await fetch('/api/runs/' + id)).json();
            const guards = run.events.filter((e) => e.type === 'guard' && e.from === 'session').map((e) => e.i);
            const box = document.createElement('div');
            document.body.append(box);
            const d = new Diagram(box, run, () => {});
            d.layout();
            const shapes = [...d.node({ kind: 'arrow', type: 'guard', from: 'session', to: 'guard', x: 0, width: 0, events: guards })
              .querySelectorAll('.cross, .ring')].map((n) => n.getAttribute('class'));
            box.remove();
            return [guards.map((i) => run.events[i].d.decision), shapes];
        }""", large_id)
        check("a guard mark that stands for a question then a refusal shows the refusal's cross",
              shapes == [["ask", "deny"], ["cross"]], str(shapes))
        railed = page.evaluate("""async (id) => {
            const { Diagram } = await import('/diagram.js');
            const run = await (await fetch('/api/runs/' + id)).json();
            const box = document.createElement('div');
            document.body.append(box);
            const told = (steps) => {
              const d = new Diagram(box, { ...run, steps }, () => {});
              d.layout();
              const got = [[...d.root.querySelectorAll('.rail button')].map((b) => b.textContent), d.root.querySelectorAll('.rail-head, .rail-note').length];
              d.root.remove();
              return got;
            };
            const got = [told([{ index: 2, name: null, start: 0, end: 10, source: 'journal' }]), told([])];
            box.remove();
            return got;
        }""", large_id)
        check("a marked step with no name is called by its number on the rail; a run with no phase has no rail",
              railed == [[["step 2"], 1], [[], 0]], str(railed))
        page.keyboard.press("+")
        page.keyboard.press("+")
        nodes = page.evaluate("document.querySelectorAll('.diagram .marks *').length")
        check("... zoomed in too: only what is near the window is in the page", 0 < nodes <= 1500, str(nodes))
        big = api(base, f"/api/runs/{large_id}")
        last_tool = max(e["i"] for e in big["events"] if e["type"] == "tool.call")
        page.focus(".diagram .scroll")
        page.keyboard.press("End")
        for _ in range(len(big["events"]) - 1 - last_tool):
            page.keyboard.press("ArrowLeft")
        page.keyboard.press("Enter")
        page.keyboard.press("2")   # the agents-only view hides the tool call the detail is on
        # a slow CI runner, made reproducible: the CPU throttled while 10,000 rows go in
        cdp = page.context.new_cdp_session(page)
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 6})
        page.get_by_role("button", name="Text log at this moment").click()
        # 10,000 rows to add first: waited for with a selector, as an expect() polling a row not there yet takes an aria
        # snapshot of the whole page at each try and starves the chunks that would add it
        page.wait_for_selector(f'#log li[data-i="{last_tool}"]', state="attached", timeout=30000)
        check("'Text log at this moment' on an event the view hides, past the log's first chunk: every event shown, its row focused",
              *retried(lambda: (expect(page.locator(f'#log li[data-i="{last_tool}"] button')).to_be_focused(),
                                expect(page.locator("#view")).to_have_value("everything"))))
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
        cdp.detach()
        page.keyboard.press("Escape")
        page.keyboard.press("l")
        # played fast in its text log, the current row runs ahead of the log's throttled scroll
        page.keyboard.press("l")
        page.wait_for_selector("#log li", state="attached")
        counted(page.locator("#log li"), int(page.get_attribute("#log", "data-rows")))   # every chunk is in
        page.evaluate("document.activeElement.blur()")
        for _ in range(4):
            page.keyboard.press(">")
        page.keyboard.press("Home")
        page.keyboard.press("Space")
        page.wait_for_timeout(1500)
        page.keyboard.press("Space")
        marked = page.locator("#log li[aria-current]")
        check("paused in the text log of a large run, the current row is on screen",
              stage.get_attribute("data-state") == "paused" and retried(lambda: expect(marked).to_be_in_viewport())[0],
              f'{stage.get_attribute("data-state")} at {stage.get_attribute("data-index")}')

        page.evaluate("document.querySelector('#story').replaceChildren()")   # what another run drew there is gone
        page.goto(f"{base}/#run={large_id}&view=story")
        page.wait_for_selector("#story .story-phase", timeout=30000)
        drawn = page.locator("#story .story-phase").evaluate_all(DRAWN_STORY)
        check("Story tells a large run in a few lines, never one per event: at most 10 a section, the rest counted in its '+ N more'",
              drawn == story_lines(big) and max(len(s[1]) for s in drawn) <= 10
              and page.locator("#story .story-lines > li").count() <= 11 * len(drawn) < len(big["events"]) / 100, str(drawn)[:300])
        check("... the minimap marking each refusal of the large run",
              page.locator("#story .minimap .refusal-mark").count()
              == sum(1 for e in big["events"] if e["type"] == "guard" and e["d"].get("decision") == "deny") > 0)

        print("the story's boxes")
        facts_id = next(r["id"] for r in listed if r["id"].startswith("facts-"))
        facts_story = api(base, f"/api/runs/{facts_id}")["story"]
        page.goto(f"{base}/#run={facts_id}")   # a hash change: the previous run's Story stays until this one is drawn
        page.wait_for_selector("#story .review-card")
        side = page.locator("#story .story-side")
        verdicts = page.locator("#story .review-card").evaluate_all(
            "(cs) => cs.map((c) => [c.querySelector('.who').textContent, c.querySelector('.verdict').textContent, c.querySelector('.found').textContent])")
        check("a round's card gives its verdict and its findings by severity",
              verdicts == [["Review", "fix", "2 major"], ["Review, round 1", "block", "1 blocker · 1 major · 1 minor"]], str(verdicts))
        outcome = side.locator(".outcome dl > div").evaluate_all("(ds) => ds.map((d) => [d.querySelector('dt').textContent, d.querySelector('dd').textContent])")
        check("Outcome: the PR, the findings decided and left, the tokens",
              outcome == [["PR", "acme/app#21"], ["findings decided", "2 major · 1 minor"], ["findings left", "1 blocker · 1 major · 1 minor"],
                          ["tokens", "2.0k in · 450 out · 4.5k cache"]]
              and side.locator(".outcome a").get_attribute("href") == facts_story["outcome"]["pr"]["url"], str(outcome))
        shares = side.locator(".time-share li").evaluate_all("(ls) => ls.map((l) => [l.querySelector('.who').textContent, l.querySelector('.share').textContent])")
        check("'Where the time went': each agent's share, the largest first",
              shares == [["review-code", "57%"], ["fix-patch", "43%"]], str(shares))
        cited = side.locator(".rules-cited a")
        check("'Rules cited': each id a link to that rule in the memory view",
              cited.all_text_contents() == facts_story["rules_cited"]
              and cited.first.get_attribute("href") == "#memory&rule=" + facts_story["rules_cited"][0].replace("#", "%23"),
              str(cited.all_text_contents()))
        cited.nth(2).focus()
        page.keyboard.press("Enter")
        page.wait_for_selector("#memory tr[data-rule]", state="attached")
        check("... Enter on one opens the memory with that rule's panel open, its title focused",
              *retried(lambda: (expect(page.locator("#rule-panel")).to_be_visible(),
                                expect(page.locator("#rule-panel")).to_have_attribute("data-rule", facts_story["rules_cited"][2]),
                                expect(page.locator("#rule-panel h2")).to_be_focused())))
        page.goto(f"{base}/#run={run_id}")
        page.wait_for_selector("#story .story-side")
        check("a run with no PR nor rule cited: Outcome holds its tokens only, no 'Rules cited', never null",
              page.locator("#story .outcome dt").all_text_contents() == ["tokens"] and page.locator("#story .rules-cited").count() == 0
              and "null" not in page.locator("#story").text_content())
        broken_id = next(r["id"] for r in listed if r["id"].startswith("broken-"))
        page.goto(f"{base}/#run={broken_id}")
        # the previous run's Story is still in the page until this one is read: wait for this run's, not for any
        told = retried(lambda: (expect(page.locator("#summary .when code")).to_have_text(broken_id),
                                expect(page.locator("#story .story-phase h2 span")).to_have_text(["The run"])))
        check("a run with no phase is told in one section, 'The run', with no minimap",
              told[0] and page.locator("#story .minimap").count() == 0, told[1])

        print("the imported skills")
        fake = {"imports": [
            {"name": "up", "source": "github:o/r", "commit": "a" * 40, "fetched": "2026-01-01T00:00:00Z", "checked": "2026-01-02T00:00:00Z",
             "why": None, "behind": "3 commit(s) behind main", "compare": "https://github.com/o/r/compare/a...b",
             "items": [{"id": "skill/fresh", "state": "current"}, {"id": "skill/stale", "state": "outdated"}]},
            {"name": "never", "source": "github:o/n", "commit": "b" * 40, "fetched": None, "checked": None,
             "why": "never checked", "behind": None, "compare": None, "items": [{"id": "skill/dunno", "state": "unknown"}]}]}
        page.route("**/api/skills", lambda route: route.fulfill(json=fake))
        page.goto(base + "/")
        page.wait_for_selector("#runs .day")
        page.focus("#to-skills")
        page.keyboard.press("Enter")
        page.wait_for_selector("#skills tr[data-skill]")
        check("Enter on the rail's Skills opens the view in place of the runs, its title focused",
              page.locator("#runs").is_hidden() and page.locator("#to-skills").get_attribute("aria-current") == "page"
              and page.evaluate("document.activeElement.matches('#skills h2')"))
        told = page.locator("#skills tr[data-skill]").evaluate_all("(rows) => rows.map((r) => [...r.cells].map((c) => c.textContent))")
        check("each skill with its status in words, the outdated ones first",
              told == [["stale", "↑ outdated"], ["fresh", "✓ up to date"], ["dunno", "? unknown"]], str(told))
        check("the tally, why a status is unknown, and the upstream diff",
              page.locator("#skills .tally").text_content() == "1 up to date · 1 outdated · 1 unknown"
              and "never checked" in page.locator("#skills [data-import=never]").text_content()
              and page.locator("#skills [data-import=up] a").get_attribute("href") == fake["imports"][0]["compare"])
        check("... the title bar 'Skills / Imported', no run tool; the status bar the count of skills and imports, the last check",
              page.evaluate(CRUMBS) == [["crumb", "Skills"], ["crumb", "/"], ["crumb-title", "Imported"]] and page.locator("#run-tools").is_hidden()
              and page.evaluate(STATUS) == [["3 skills · 2 imports"], ["last checked 2026-01-02 00:00 UTC"]],
              f"{page.evaluate(CRUMBS)} {page.evaluate(STATUS)}")
        badges = page.locator("#skills tr[data-skill] td.state > .badge").evaluate_all("(bs) => bs.map((b) => b.className)")
        check("... each status a Badge in its tone, its words in it: outdated warning, up to date success, unknown neutral",
              badges == ["badge badge-warning", "badge badge-success", "badge"], str(badges))
        cols = page.evaluate("""() => { const m = document.getElementById('skills').getBoundingClientRect(), main = document.querySelector('main').getBoundingClientRect();
            const room = main.width - parseFloat(getComputedStyle(document.querySelector('main')).paddingLeft) * 2;
            return [Math.round(m.width), Math.round(Math.min(820, room)), Math.round(m.left - main.left - (main.right - m.right))]; }""")
        check("... in the content column: 820 px at most, centred in the main area", cols[0] == cols[1] and abs(cols[2]) <= 1, str(cols))
        page.unroute("**/api/skills")
        told = {}
        for name, body in (("never", {"imports": fake["imports"][1:]}), ("none", {"imports": []})):
            answer = (lambda b: lambda route: route.fulfill(json=b))(body)   # one parameter: a second one would get the request
            page.route("**/api/skills", answer)
            page.reload()   # the page is on #skills: drawn again from this answer
            page.wait_for_selector("#skills h2")
            told[name] = [page.evaluate(STATUS), page.locator("#skills .empty").all_text_contents()]
            page.unroute("**/api/skills")
        check("... no import checked yet: 'never checked'; no import at all: the page says so, the status bar no check",
              told == {"never": [[["1 skill · 1 import"], ["never checked"]], []],
                       "none": [[["0 skills · 0 imports"], []], ["No import in kit.lock: this repo pins no skill from another one."]]}, str(told))

        print("the memory, keyboard only")
        memory = api(base, "/api/memory")
        view = page.locator("#memory")
        drafts = page.locator("#panel")   # the right panel: the memory's draft
        page.goto(base + "/")
        page.wait_for_selector("#runs .day")
        page.focus("#to-memory")
        page.keyboard.press("Enter")
        page.wait_for_selector("#memory li.point")
        check("Enter on the header's memory link opens the view, in place of the runs, its title focused",
              page.locator("#runs").is_hidden() and page.locator("#stage").is_hidden()
              and page.locator("#to-runs").get_attribute("aria-current") is None
              and page.locator("#to-memory").get_attribute("aria-current") == "page"
              and page.evaluate("document.activeElement.matches('#memory h2')"))
        check("... the title bar reads 'Memory / Inbox', of the run's tools only the panel's toggle; the status bar its rules and points and where"
              " the draft is kept",
              page.evaluate(CRUMBS) == [["crumb", "Memory"], ["crumb", "/"], ["crumb-title", "Inbox"]]
              and page.locator("#run-tools > button:not([hidden])").evaluate_all("(bs) => bs.map((b) => b.id)") == ["panel-toggle"]
              and page.evaluate(STATUS) == [[f'{len(memory["rules"])} rules · {len(memory["candidates"]["items"])} points'], ["Draft kept in this browser"]],
              f"{page.evaluate(CRUMBS)} {page.evaluate(STATUS)}")
        print("the memory's sidebar and its tabs")
        m_items = memory["candidates"]["items"]
        m_ordered = [c["key"] for c in m_items if c["ready"]] + [c["key"] for c in m_items if not c["ready"]]
        m_state = lambda r: "cited" if r["cited"]["count"] else "loaded" if r["loaded"]["count"] else "unloaded"
        m_files = {}
        for r in memory["rules"]:
            if r.get("kind") != "repository":
                m_files.setdefault(r["file"], []).append(r)
        m_pair = page.locator("#side-for-memory .side-duo button")
        pair_of = lambda: m_pair.evaluate_all("(bs) => bs.map((b) => [b.textContent, b.getAttribute('aria-pressed'), b.querySelector('svg.icon') !== null])")
        check("the sidebar is the memory's: 'Memory', 'Inbox · N' pressed beside 'Rules · N', N from /api/memory; the runs' search and list hidden",
              page.locator("#side-title").inner_text() == "Memory" and page.locator("#sidebar .search").is_hidden() and page.locator("#side-runs").is_hidden()
              and pair_of() == [[f"Inbox · {len(m_items)}", "true", True], [f"Rules · {len(memory['rules'])}", "false", True]], str(pair_of()))
        side_files = page.locator("#side-for-memory .side-file").evaluate_all("""(bs) => bs.map((b) => [b.dataset.file,
            b.querySelector('.side-time').textContent, [...b.querySelectorAll('.health-strip > i')].map((i) => i.className),
            b.querySelector('.side-label').textContent + b.querySelector('.sr').textContent, b.getAttribute('aria-pressed'),
            b.querySelector('.health-strip').getAttribute('aria-hidden')])""")
        check("... 'Profile files': each profile file with its rule count and a strip of one cell per rule in its state, said in the button's name",
              side_files == [[f, str(len(of)), [m_state(r) for r in of],
                              f"{f}, {len(of)} rule{'' if len(of) == 1 else 's'}, {sum(1 for r in of if r['cited']['count'])} cited", "false", "true"]
                             for f, of in m_files.items()] and len(side_files) == 3, str(side_files))
        top = [r for r in sorted(memory["rules"], key=lambda r: (-r["cited"]["count"], -r["loaded"]["count"])) if r["cited"]["count"]][:3]
        side_top = page.locator("#side-for-memory .side-rule").evaluate_all(
            "(bs) => bs.map((b) => [b.dataset.rule, b.querySelector('.side-label').textContent, b.querySelector('.side-time').textContent])")
        check("... 'Most cited': the three most cited rules, with their counts", page.locator("#side-for-memory .side-eyebrow").all_inner_texts()
              == ["PROFILE FILES", "MOST CITED"] and side_top == [[r["id"], r["lead"], f"{r['cited']['count']}×"] for r in top], str(side_top))
        strip = page.locator("#side-for-memory .side-file .health-strip").first.evaluate("(s) => Math.round(s.getBoundingClientRect().height)")
        check("... the strip 8 px high", strip == 8, str(strip))
        tablist = page.locator("#memory-tabs")
        tabs_of = lambda: tablist.locator("[role=tab]").evaluate_all(
            "(ts) => ts.map((t) => [t.textContent, t.getAttribute('aria-selected'), t.tabIndex, t.querySelector('svg.icon') !== null, t.getAttribute('aria-controls')])")
        panels_shown = lambda: [page.locator("#memory-inbox-panel").is_visible(), page.locator("#memory-rules-panel").is_visible()]
        check("the tab strip: Inbox and Rule health, each with its icon, Inbox selected, its panel shown; no run tab",
              tablist.is_visible() and tablist.get_attribute("role") == "tablist" and page.locator("#tab-strip").is_hidden()
              and tabs_of() == [["Inbox", "true", 0, True, "memory-inbox-panel"], ["Rule health", "false", -1, True, "memory-rules-panel"]]
              and panels_shown() == [True, False], str(tabs_of()))
        page.focus("#tab-inbox")
        page.keyboard.press("ArrowRight")
        check("ArrowRight selects Rule health: its panel, 'Memory / Rules' in the title bar, the sidebar's Rules pressed, the focus on the tab",
              tabs_of()[1][1:3] == ["true", 0] and panels_shown() == [False, True]
              and page.evaluate(CRUMBS) == [["crumb", "Memory"], ["crumb", "/"], ["crumb-title", "Rules"]]
              and [p[1] for p in pair_of()] == ["false", "true"] and page.evaluate("document.activeElement.id") == "tab-rules",
              f"{tabs_of()} {page.evaluate(CRUMBS)}")
        cramped = page.locator("#memory section[aria-labelledby=memory-rules] thead th").first.evaluate("(t) => Math.round(t.getBoundingClientRect().width)")
        check("... the rules by use in the content column, its rule column no longer cramped (at least 280 px at 1280)", cramped >= 280, str(cramped))
        page.keyboard.press("ArrowLeft")
        check("... ArrowLeft back to Inbox", tabs_of()[0][1] == "true" and panels_shown() == [True, False]
              and page.evaluate(CRUMBS)[-1] == ["crumb-title", "Inbox"])
        m_pair.nth(1).click()
        by_pair = [tabs_of()[1][1], panels_shown()]
        m_pair.nth(0).click()
        check("the sidebar's 'Rules · N' shows the same tab, and 'Inbox · N' the other",
              by_pair == ["true", [False, True]] and tabs_of()[0][1] == "true" and panels_shown() == [True, False], str(by_pair))
        narrow_to = next(f for f in m_files if any(c["target"].split("#")[0] == f for c in m_items))
        page.locator(f'#side-for-memory .side-file[data-file="{narrow_to}"]').click()
        kept_cards = view.locator("li.point").evaluate_all("(cs) => cs.map((c) => c.dataset.key)")
        page.click("#tab-rules")
        kept_groups = view.locator(".rule-file:not([hidden])").evaluate_all("(gs) => gs.map((g) => g.dataset.file)")
        kept_rows = view.locator("tr[data-rule]:not([hidden])").evaluate_all("(rs) => rs.map((r) => r.dataset.rule)")
        check(f"a click on a profile file ({narrow_to}) narrows the view to it, pressed: the points landing in it, its group of squares, its rows",
              page.locator(f'#side-for-memory .side-file[data-file="{narrow_to}"]').get_attribute("aria-pressed") == "true"
              and kept_cards == [k for k in m_ordered if next(c for c in m_items if c["key"] == k)["target"].split("#")[0] == narrow_to] != []
              and kept_groups == [narrow_to]
              and sorted(kept_rows) == sorted(r["id"] for r in m_files[narrow_to]), f"{kept_cards} {kept_groups} {kept_rows}")
        page.locator(f'#side-for-memory .side-file[data-file="{narrow_to}"]').click()
        page.click("#tab-inbox")
        check("... pressed again, everything back",
              page.locator("#side-for-memory .side-file[aria-pressed=true]").count() == 0
              and view.locator("li.point").count() == len(m_items) and view.locator("tr[data-rule][hidden], .rule-file[hidden]").count() == 0)
        page.focus("#memory h2")
        rows = view.locator("tr[data-rule]")
        repo_rules = [r["id"] for r in memory["rules"] if r.get("kind") == "repository"]
        by_usage = [r["id"] for r in sorted(memory["rules"], key=lambda r: (-r["cited"]["count"], -r["loaded"]["count"]))]
        shown = rows.evaluate_all("(rows) => rows.map((r) => r.dataset.rule)")
        check("the rules, most cited first, then most loaded, equals in the profile's order", shown == by_usage, str(shown))
        check("the most-cited table: rule, cited, loaded, ratio, tag for --review",
              view.locator("section[aria-labelledby=memory-rules] thead th").all_text_contents()
              == ["rule", "cited", "loaded", "ratio", "tag for --review"],
              str(view.locator("section[aria-labelledby=memory-rules] thead th").all_text_contents()))
        usage = {r["id"]: (r["cited"]["count"], r["loaded"]["count"]) for r in memory["rules"]}
        ratios = rows.evaluate_all("(rows) => rows.map((r) => [r.cells[1].firstChild.textContent, r.cells[2].textContent, r.cells[3].textContent])")
        check("... each row its counts and the share of its loads that cited it, '–' when never loaded, never above 100 %",
              ratios == [[str(usage[i][0]), str(usage[i][1]), f"{round(100 * usage[i][0] / usage[i][1])}%" if usage[i][1] else "–"] for i in shown]
              and any(c for c, _ in usage.values()) and all(c <= n for c, n in usage.values()), str(ratios))
        flagged = view.locator("tr[data-rule]:has(.flag)")
        runs_counted = memory["window"]["runs"]
        check("a never-cited rule is flagged with the window it is counted over",
              sorted(flagged.evaluate_all("(rows) => rows.map((r) => r.dataset.rule)")) == sorted(memory["never_cited"]) != []
              and set(view.locator(".flag").all_text_contents()) == {f"never cited in {runs_counted} runs"},
              str(view.locator(".flag").all_text_contents()[:2]))
        controls = view.locator("button, a, input, select, textarea, form").evaluate_all(
            "(nodes) => nodes.map((n) => n.matches('button.pick') ? 'pick' : n.matches('button.sq') ? 'square'"
            " : n.matches('button.chip') ? 'chip' : n.matches('button.copy') ? 'copy' : n.matches('textarea.decisions[readonly]') ? 'block'"
            " : n.matches('button.show-more') ? 'more' : n.closest('li.point .triage') ? 'triage' : n.closest('td.tag .triage') ? 'tag' : n.tagName)")
        check("... and nothing in the view acts: a rule's square or row only opens its panel, the inbox is only narrowed or drawn"
              " further, its command copied, a card's choice or a rule's tag put in the draft (the decisions block is in the right panel)",
              set(controls) == {"pick", "square", "chip", "copy", "triage", "tag", "more"}
              and controls.count("pick") == controls.count("square") == len(memory["rules"])
              and view.locator("td.tag select.tag").count() == len(memory["rules"]) - len(repo_rules)
              and view.locator("li.point .triage").count() == len(memory["candidates"]["items"]),
              str(sorted(set(controls))))
        bar = drafts.locator(".decide-bar")
        docked = page.evaluate("""() => { const p = document.getElementById('panel'), t = document.getElementById('panel-toggle');
            return [p.checkVisibility(), p.classList.contains('docked'), Math.round(p.getBoundingClientRect().width), p.dataset.shows,
                    t.getAttribute('aria-expanded'), t.getAttribute('aria-label'), [...document.querySelectorAll('#run-tools > button')].filter((b) => !b.hidden).map((b) => b.id)]; }""")
        check("from 1100 px the right panel holds the draft, docked, 340 px; the title bar's toggle, alone in its tools, names it and says it is shown",
              docked == [True, True, 340, "draft", "true", "Draft", ["panel-toggle"]], str(docked))
        head = drafts.locator(".panel-header")
        check("... under its PanelHeader: 'Draft', the count of decisions, its close button",
              head.locator("h2").text_content() == "Draft" and head.locator(".panel-header-count").text_content() == "0 decisions"
              and head.locator("button.panel-action").get_attribute("aria-label") == "Close the draft", head.text_content())
        order = bar.evaluate("(b) => [...b.children].map((c) => c.className)")
        check("... in order: the tally, the choices, the block, Copy decisions, the line that nothing is written here",
              order == ["decide-tally", "draft", "preview", "decisions-copy", "said"], str(order))
        ink = bar.locator("button.copy").evaluate(f"""(b) => [getComputedStyle(b).backgroundColor === ({TOKEN})('--color-ink', 'backgroundColor'),
            Math.round(b.getBoundingClientRect().width) === Math.round(b.parentElement.getBoundingClientRect().width), b.matches('.btn:not([class*=btn-])')]""")
        check("... Copy decisions ink-filled (the default button), on the panel's width", ink == [True, True, True], str(ink))
        check("'0 decisions drafted', the tally by verb and rule tags, that nothing is written here, and Copy decisions",
              bar.get_attribute("role") == "region" and bar.locator(".drafted").text_content() == "0 decisions drafted"
              and bar.locator(".by-verb").text_content() == "0 accept · 0 reject · 0 later · 0 rephrase · 0 rule tags"
              and bar.locator(".said").text_content() == "Nothing is written here: the command shows each diff, then applies."
              and bar.locator("button.copy").text_content() == "Copy decisions", bar.text_content())
        cols = page.evaluate("""() => { const m = document.getElementById('memory').getBoundingClientRect(), main = document.querySelector('main').getBoundingClientRect();
            const room = main.width - parseFloat(getComputedStyle(document.querySelector('main')).paddingLeft) * 2;
            return [Math.round(m.width), Math.round(Math.min(820, room)), Math.round(m.left - main.left - (main.right - m.right))]; }""")
        check("the memory in the content column: 820 px at most, the main area's room beside the panel, centred", cols[0] == cols[1] and abs(cols[2]) <= 1, str(cols))
        panels = page.evaluate("""() => ['memory-inbox-panel', 'memory-rules-panel'].map((id) =>
            [...document.getElementById(id).children].map((s) => s.getAttribute('aria-labelledby')))""")
        check("... the tabs' panels: Inbox holds the inbox; Rule health the health, the rules by use, the memory files",
              panels == [["memory-inbox"], ["memory-health", "memory-rules", "memory-files"]], str(panels))
        check("... the draft is not in the memory's column", view.locator(".decide-bar, .draft, .preview").count() == 0)

        print("the learn inbox")
        waiting = memory["candidates"]["items"]
        inbox = view.locator("section[aria-labelledby=memory-inbox]")
        cards = inbox.locator("li.point")
        check("the inbox comes first in the view, titled with the count of every waiting point",
              view.locator("section").first.get_attribute("aria-labelledby") == "memory-inbox"
              and inbox.locator("#memory-inbox").text_content() == f"{len(waiting)} points waiting" and len(waiting) == 6,
              inbox.locator("#memory-inbox").text_content())
        ordered = [c for c in waiting if c["ready"]] + [c for c in waiting if not c["ready"]]
        check("... one card per point, the ready ones first, each part in the server's order",
              cards.evaluate_all("(cs) => cs.map((c) => c.dataset.key)") == [c["key"] for c in ordered] != [c["key"] for c in waiting]
              and {c["key"] for c in waiting} >= {"no-any", "rare-idea", "later-thing"} and inbox.locator(".show-more").is_hidden())
        kinds = {}
        for c in waiting:
            kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
        chips = inbox.locator(".chip")
        listed_chips = chips.evaluate_all("(cs) => cs.map((c) => [c.dataset.kind, c.textContent, c.getAttribute('aria-pressed')])")
        check("kind chips with their counts, most first, after 'all', toggle buttons with 'all' pressed",
              listed_chips == [["", f"all {len(waiting)}", "true"],
                               *[[k, f"{k} {n}", "false"] for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])]]
              and inbox.locator("[role=group] > .chip").count() == len(listed_chips), str(listed_chips))
        card = lambda key: inbox.locator(f'li.point[data-key="{key}"]')
        seen = lambda key: card(key).evaluate("(c) => [c.querySelector('h4').textContent, c.querySelector('.route').textContent,"
                                              " c.querySelector('.facts').textContent, c.querySelector('.proposal').textContent,"
                                              " c.querySelector('details > .observation').textContent, c.querySelector('.readiness').textContent]")
        check("a ready card: kind → target and seen N×, strength, first → last date, ready, on one line; a title from its key, the key"
              " beside it; the proposal; the observation",
              seen("no-any") == ["No any no-any", "code → engineering-types.md", "seen 1× · explicit · 2026-01-26 → 2026-01-26 · ready to propose",
                                 "No any, ever.", "Said: never any.", "ready to propose"]
              and card("no-any").evaluate("(c) => c.querySelector('.route').parentElement === c.querySelector('.facts').parentElement"),
              str(seen("no-any")))
        check("... the observation folded, its summary named",
              card("no-any").locator("details").get_attribute("open") is None and card("no-any").locator(".observation").is_hidden()
              and card("no-any").locator("summary").text_content() == "observation")
        check("a point seen once: 'one more sighting'",
              seen("rare-idea")[1:3] == ["product → product.md", "seen 1× · inferred · 2026-01-27 → 2026-01-27 · one more sighting"]
              and seen("rare-idea")[5] == "one more sighting", str(seen("rare-idea")))
        check("a postponed point is not ready either, and says it was postponed",
              seen("later-thing")[5] == "one more sighting" and " · postponed · " in seen("later-thing")[2], str(seen("later-thing")))
        check("... each card's readiness is the server's `ready`",
              cards.evaluate_all("(cs) => cs.map((c) => c.querySelector('.readiness').textContent)")
              == ["ready to propose" if c["ready"] else "one more sighting" for c in ordered])
        origins = cards.evaluate_all("(cs) => cs.map((c) => c.querySelector('.origin').textContent)")
        check("... and where each proposal came from: a learned one, exactly once, not the agent default",
              origins == [f"proposed by {c.get('origin') or 'agent'}" for c in ordered] and origins.count("proposed by learn-diff") == 1)
        aligned = {}
        for scheme in ("dark", "light"):
            page.evaluate(f"document.documentElement.dataset.colorMode = {scheme!r}")
            for draft_shown in (True, False):
                if page.locator("#panel").is_visible() != draft_shown:
                    page.click("#panel-toggle")
                aligned[(scheme, draft_shown)] = page.evaluate(TRIAGE_ROW)
        page.evaluate("document.documentElement.dataset.colorMode = 'dark'")
        page.click("#panel-toggle")   # the draft shown again, as it was
        every = [row for rows in aligned.values() for row in rows]
        check("in every Inbox card, Accept (outline, check), Reject (destructive, x), Later (ghost, clock) and Rephrase (ghost) on one row:"
              " the same height, the same top and bottom (0.5 px), that height (28 px) in every card, dark and light, the draft beside or not",
              *triage_aligned(every))
        check("... measured on cards whose meta line wraps and on cards whose meta line does not",
              {w for _, w, _ in every} == {True, False} and len(every) == 4 * len(ordered) and {b[3] for _, _, bs in every for b in bs} == {28},
              str(sorted({(k, w) for k, w, _ in every})))
        view.locator("h2").focus()
        page.keyboard.press("Tab")
        check("Tab from the title reaches the first chip", page.evaluate("document.activeElement.matches('#memory .chip[data-kind=\"\"]')"))
        page.focus('#memory .chip[data-kind="code"]')
        page.keyboard.press("Enter")
        shown_keys = lambda: cards.evaluate_all("(cs) => cs.map((c) => c.dataset.key)")   # only the cards drawn are in the page
        check("Enter on a kind chip narrows the cards to that kind, it alone pressed, the focus kept",
              shown_keys() == [c["key"] for c in ordered if c["kind"] == "code"]
              and inbox.locator('.chip[aria-pressed="true"]').evaluate_all("(cs) => cs.map((c) => c.dataset.kind)") == ["code"]
              and page.evaluate("document.activeElement.matches('#memory .chip[data-kind=\"code\"]')"), str(shown_keys()))
        page.focus('#memory .chip[data-kind=""]')
        page.keyboard.press("Space")
        check("... and 'all' gives every card back", shown_keys() == [c["key"] for c in ordered]
              and inbox.locator('.chip[aria-pressed="true"]').evaluate_all("(cs) => cs.map((c) => c.dataset.kind)") == [""])
        for _ in range(chips.count()):
            page.keyboard.press("Tab")
        check("Tab past the chips reaches the first card's choice, nothing pressed yet",
              page.evaluate("document.activeElement.matches('#memory li.point:first-child button.verb[value=accept]')")
              and view.locator('button.verb[aria-pressed="true"]').count() == 0)
        for _ in range(5 * len(waiting)):   # five stops per card while nothing is chosen: its four verbs and its folded observation
            page.keyboard.press("Tab")
        check("... and five stops per card later, the command's copy button",
              page.evaluate("document.activeElement.matches('#memory .copy')")
              and inbox.locator(".command code").text_content() == memory["candidates"]["command"] == "/adorno-profile-learn")
        page.keyboard.press("Enter")
        check("the command is copied", *retried(lambda: expect(inbox.locator(".copy")).to_have_text("copied")))
        check("... the command itself, nothing else", page.evaluate("navigator.clipboard.readText()") == "/adorno-profile-learn")
        for case, stub in (("refused", "navigator.clipboard.writeText = () => Promise.reject(new DOMException('denied', 'NotAllowedError'))"),
                           ("missing", "Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })")):
            page.evaluate(f"{stub}; document.querySelector('#memory .command .copy').textContent = 'copy'")
            before = len(problems)
            page.keyboard.press("Enter")
            check(f"a clipboard {case}: the button says it, never a silent no-op",
                  *retried(lambda: expect(inbox.locator(".copy")).to_have_text("copy refused: select the command")))
            check("... and no page error", len(problems) == before, str(problems[before:]))
        page.evaluate("delete navigator.clipboard; delete navigator.clipboard.writeText")  # the real clipboard back
        empty = page.evaluate("""async () => {
            const { renderMemory } = await import('/memory.js');
            const box = document.createElement('div');
            renderMemory(box, { profile: true, window: { runs: 0, runs_with_rules: 0, first: '', last: '' }, bad_lines: 0, rules: [],
              never_cited: [], unknown: [], files: [], candidates: { command: '/adorno-profile-learn', items: [] }, graph: { nodes: [], edges: [] } });
            return [box.querySelector('#memory-inbox').textContent, box.querySelectorAll('.chip, .point').length,
                    box.querySelector('[aria-labelledby=memory-inbox] .empty')?.textContent || ''];
        }""")
        check("no waiting point: '0 points waiting', no chip, no card, and says so", empty[:2] == ["0 points waiting", 0] and empty[2], str(empty))
        one = page.evaluate("""async () => {
            const { renderMemory } = await import('/memory.js');
            const box = document.createElement('div');
            renderMemory(box, { profile: true, window: { runs: 0, runs_with_rules: 0, first: '', last: '' }, bad_lines: 0, rules: [],
              never_cited: [], unknown: [], files: [], graph: { nodes: [], edges: [] }, candidates: { command: '/adorno-profile-learn',
              items: [{ key: 'k', kind: 'code', target: 't.md', proposal: 'p', observation: 'o', strength: 'inferred', seen: 1,
                        first: '2026-01-01T00:00:00Z', last: '2026-01-01T00:00:00Z', status: 'pending', ready: false }] } });
            return [box.querySelector('#memory-inbox').textContent, box.querySelectorAll('.point').length];
        }""")
        check("... one: '1 point waiting'", one == ["1 point waiting", 1], str(one))
        print("rule health")
        page.click("#tab-rules")
        health = view.locator("section[aria-labelledby=memory-health]")
        w = memory["window"]
        cited_n = sum(1 for r in memory["rules"] if r["cited"]["count"])
        check("'R rules · C cited', from the profile and the journals",
              health.locator(".tally").text_content() == f"{len(memory['rules'])} rules · {cited_n} cited" and 0 < cited_n < len(memory["rules"]),
              health.locator(".tally").text_content())
        check("fewer runs recorded citations than were counted: the 'measure still filling' box, with both numbers",
              w["runs_with_rules"] < w["runs"] and health.locator(".filling").is_visible()
              and f"{w['runs_with_rules']} of {w['runs']} runs" in health.locator(".filling").text_content(),
              health.locator(".filling").all_text_contents())
        state = lambda r: "cited" if r["cited"]["count"] else "loaded" if r["loaded"]["count"] else "unloaded"
        groups = health.locator(".rule-file").evaluate_all(
            "(gs) => gs.map((g) => [g.dataset.file, [...g.querySelectorAll('.sq')].map((s) => [s.dataset.rule, s.classList[1]])])")
        group = lambda r: r.get("file", r["id"].partition("#")[0])
        files_of = list(dict.fromkeys(group(r) for r in memory["rules"]))
        check("one square per rule, grouped by profile file or repository, each in its state",
              groups == [[f, [[r["id"], state(r)] for r in memory["rules"] if group(r) == f]] for f in files_of], str(groups))
        squares = page.evaluate("""async () => {
            const { renderMemory } = await import('/memory.js');
            const rule = (id, cited, loaded) => ({ id: `p#${id}`, file: 'p.md', line: 1, lead: id, cited: { count: cited, by: [] },
              loaded: { count: loaded } });
            const memory = (runs, withRules) => ({ profile: true, window: { runs, runs_with_rules: withRules, first: '', last: '' }, bad_lines: 0,
              rules: [rule('a', 2, 3), rule('b', 0, 3), rule('c', 0, 0)], never_cited: ['p#b', 'p#c'], unknown: [], files: [],
              candidates: { command: '/adorno-profile-learn', items: [] },
              graph: { nodes: ['a', 'b', 'c'].map((id) => ({ id: `rule:p#${id}`, kind: 'rule', label: id })), edges: [] } });
            const box = document.createElement('div');
            renderMemory(box, memory(4, 4));
            const full = [[...box.querySelectorAll('.rule-file .sq')].map((s) => [s.classList[1], s.textContent]),
              [...box.querySelectorAll('.legend li')].map((l) => [l.querySelector('.sq').classList[1], l.textContent]),
              box.querySelector('.tally').textContent, box.querySelectorAll('.filling').length];
            renderMemory(box, memory(4, 1));
            return [...full, box.querySelector('.filling')?.textContent || ''];
        }""")
        check("a cited rule, a rule loaded but not cited, a rule never loaded: three states, each said in words, not only drawn",
              squares[0] == [["cited", "a: cited"], ["loaded", "b: loaded, not cited"], ["unloaded", "c: not loaded"]], str(squares[0]))
        check("... the legend names the three, each beside its square", squares[1] == [["cited", "cited"], ["loaded", "loaded, not cited"],
                                                                                    ["unloaded", "not loaded"]], str(squares[1]))
        check("every run recorded citations: no 'measure still filling' box", squares[2:4] == ["3 rules · 1 cited", 0], str(squares[2:4]))
        check("... one of four did: the box says so", "1 of 4 runs" in squares[4], str(squares[4]))
        rule_text = " ".join(health.all_text_contents() + [view.locator("section[aria-labelledby=memory-rules]").evaluate(
            "(s) => { const c = s.cloneNode(true); c.querySelectorAll('td.tag').forEach((t) => t.remove()); return c.textContent; }")])
        check("never-cited rules: no 'remove' nor 'obsolete' next to them, outside the tag every rule is offered alike",
              not re.search(r"remov|obsolet", rule_text, re.I))
        per_row = rows.evaluate_all("(rs) => rs.map((r) => [r.matches(':has(.flag)'), r.dataset.rule, r.querySelectorAll('button, a, input, select').length])")
        check("... no control of their own: the same on every profile row, never-cited or not; a repository rule has no tag control,"
              " no sort nor filter in the table or the squares",
              repo_rules != [] and all(n == (1 if i in repo_rules else 3) for _, i, n in per_row)
              and {f for f, _, _ in per_row} == {True, False}
              and health.locator("button, a, input, select, textarea, [tabindex]").evaluate_all("(ns) => ns.map((n) => n.matches('button.sq'))")
              == [True] * len(memory["rules"])
              and view.locator("section[aria-labelledby=memory-rules] th[aria-sort], section[aria-labelledby=memory-rules] th button").count() == 0)

        print("the memory files")
        files = view.locator("section[aria-labelledby=memory-files]")
        file_kinds = list(dict.fromkeys(f["kind"] for f in memory["files"]))
        check("the memory files: profile, voice and auto-memory",
              files.locator("tr[data-kind]").evaluate_all("(rows) => rows.map((r) => r.dataset.kind)") == [f["kind"] for f in memory["files"]]
              and set(file_kinds) == {"profile", "voice", "auto-memory"})
        check("... listed by kind, each with its count",
              files.locator("h4").all_text_contents() == [f"{k} {sum(1 for f in memory['files'] if f['kind'] == k)}" for k in file_kinds],
              str(files.locator("h4").all_text_contents()))
        check("... read only: nothing there takes an input or acts",
              files.locator("button, a, input, select, textarea, form, [contenteditable]").count() == 0)
        panel = page.locator("#rule-panel")
        check("no rule panel on arrival, and no graph drawn: no SVG in the memory view but the buttons' icons",
              panel.is_hidden() and view.locator("svg:not(.icon)").count() == 0 and view.locator("[aria-expanded=true]").count() == 0)
        view.locator('button.pick[data-rule="app/rules#amount"]').focus()
        page.keyboard.press("Enter")
        check("repository rules show only the ID, counts and runs, without profile triage or a private path",
              panel.locator("h2").text_content() == "app/rules#amount" and "cited 2, loaded 2" in panel.text_content()
              and panel.locator(".rule-runs a").count() == 1 and panel.locator(".rule-at, .triage").count() == 0
              and "undefined" not in view.text_content())
        page.keyboard.press("Escape")
        without_profile = page.evaluate("""async (memory) => {
            const { renderMemory } = await import('/memory.js');
            const box = document.createElement('div');
            renderMemory(box, { ...memory, profile: false, rules: memory.rules.filter(r => r.kind === 'repository') });
            return [...box.querySelectorAll('tr[data-rule]')].map(r => r.dataset.rule);
        }""", memory)
        check("without a profile the repository rules still have rows", without_profile == ["app/rules#amount", "app/rules#tax"])
        chosen = "engineering-scale#tenant-key-first"   # a candidate landed on it, the first memory run cited it
        chosen_rule = next(r for r in memory["rules"] if r["id"] == chosen)
        labels = {n["id"]: n["label"] for n in memory["graph"]["nodes"]}
        near = [e["from"] for e in memory["graph"]["edges"] if e["to"] == f"rule:{chosen}"]
        square = view.locator(f'button.sq[data-rule="{chosen}"]')
        square.focus()
        page.keyboard.press("Enter")

        def opened(opener):
            return retried(lambda: (expect(panel).to_be_visible(), expect(panel).to_have_attribute("data-rule", chosen),
                                    expect(panel.locator("h2")).to_be_focused(), expect(opener).to_have_attribute("aria-expanded", "true")))
        check("Enter on a rule's square opens its panel, its title focused", *opened(square))
        parts = panel.locator("h3").all_text_contents()
        ran = panel.locator(".rule-runs a").evaluate_all("(as) => as.map((a) => [a.textContent, a.getAttribute('href')])")
        check("... in three parts: the runs that cited it, each a link to its replay; the candidates that landed on it; its file:line",
              parts == ["Cited in runs", "Candidates that landed on it", "Where it is"]
              and ran == [[labels[n], "#" + urlencode({"run": labels[n]})] for n in near if n.startswith("run:")] != []
              and panel.locator(".rule-candidates li").all_text_contents() == [labels[n] for n in near if n.startswith("candidate:")] != []
              and panel.locator(".rule-at").text_content() == f"{chosen_rule['file']}:{chosen_rule['line']}"
              and "null" not in panel.text_content(),
              str([parts, ran, panel.locator(".rule-candidates li").all_text_contents(), panel.locator(".rule-at").text_content()]))
        check("... and the hash names it, as the link 'Rules cited' does", page.evaluate("location.hash") == "#memory&" + urlencode({"rule": chosen}),
              page.evaluate("location.hash"))
        page.keyboard.press("Escape")
        check("Escape closes it and gives the focus back to the square, the hash back to the memory",
              *retried(lambda: (expect(panel).to_be_hidden(), expect(square).to_be_focused(), expect(square).to_have_attribute("aria-expanded", "false"),
                                expect(page).to_have_url(base + "/#memory"))))
        row_pick = view.locator(f'.pick[data-rule="{chosen}"]')
        row_pick.focus()
        page.keyboard.press("Enter")
        check("Enter on its row in the most-cited table opens the same panel", *opened(row_pick))
        page.keyboard.press("Escape")
        check("... and Escape gives the focus back to that row", *retried(lambda: expect(row_pick).to_be_focused()))
        page.locator("#side-for-memory .side-rule").first.click()
        opened_from_side = retried(lambda: (expect(page.locator("#rule-panel")).to_have_attribute("data-rule", top[0]["id"]),
                                            expect(page.locator("#side-for-memory .side-rule").first).to_have_attribute("aria-expanded", "true")))
        page.keyboard.press("Escape")
        check("the sidebar's most cited rules: one opens its rule's panel; Escape closes it, the focus back on it",
              opened_from_side[0] and page.locator("#rule-panel").is_hidden()
              and page.evaluate("document.activeElement.matches('#side-for-memory .side-rule')"), opened_from_side[1])
        never = memory["never_cited"][0]
        view.locator(f'button.sq[data-rule="{never}"]').focus()
        page.keyboard.press("Enter")
        page.wait_for_selector(f'#rule-panel[data-rule="{never}"]')
        facts = panel.text_content()
        check("a never-cited rule's panel tells facts only: cited in no run, nothing about removing it; no tag control there",
              "No run cited it" in facts and not re.search(r"remov|obsolet|unused|delete", facts, re.I)
              and panel.locator("input, select, textarea").count() == 0, facts)
        tags = lambda rule: view.locator(f'tr[data-rule="{rule}"] select.tag').evaluate(
            "(s) => [s.value, s.getAttribute('aria-label'), [...s.options].map((o) => [o.value, o.textContent])]")
        check("... its tag, in its row of the table, is offered as on any rule, none chosen: never a preselected tag (C21)",
              tags(never) == ["", f"Tag {never} for --review", [["", "none"], ["duplicate-of", "duplicate of…"], ["contradicts", "contradicts…"],
                                                                ["obsolete", "obsolete"]]], str(tags(never)))
        page.keyboard.press("Escape")
        capped = page.evaluate("""async () => {
            const { renderMemory } = await import('/memory.js');
            const runs = Array.from({ length: 25 }, (_, i) => ({ id: `run:r${i}`, kind: 'run', label: `r${i}` }));
            const nodes = [{ id: 'rule:p#a', kind: 'rule', label: 'A' }, ...runs, { id: 'candidate:c', kind: 'candidate', label: 'c' }];
            const box = document.createElement('div');
            renderMemory(box, { profile: true, window: { runs: 25, runs_with_rules: 25, first: '', last: '' }, bad_lines: 0,
              rules: [{ id: 'p#a', file: 'p.md', line: 1, lead: 'A', cited: { count: 25, by: [] }, loaded: { count: 0, by: [] } }],
              never_cited: [], unknown: [], files: [], candidates: { command: '/adorno-profile-learn', items: [] },
              graph: { nodes, edges: nodes.slice(1).map((n) => ({ from: n.id, to: 'rule:p#a' })) } }, 'p#a');
            const p = box.querySelector('#rule-panel');
            return [p.querySelectorAll('.rule-candidates li').length, p.querySelectorAll('.rule-runs li').length, p.querySelector('.more').textContent];
        }""")
        check("a rule with more than 20 neighbours lists 20, its candidates first, then says how many more", capped == [1, 19, "+6 more"], str(capped))
        lone = page.evaluate("""async () => {
            const { renderMemory } = await import('/memory.js');
            const box = document.createElement('div');
            renderMemory(box, { profile: true, window: { runs: 1, runs_with_rules: 1, first: '', last: '' }, bad_lines: 0,
              rules: [{ id: 'p#a', file: 'p.md', line: 1, lead: 'A', cited: { count: 1, by: [] }, loaded: { count: 1, by: [] } }],
              never_cited: [], unknown: [], files: [], candidates: { command: '/adorno-profile-learn', items: [] },
              graph: { nodes: [{ id: 'rule:p#a', kind: 'rule', label: 'A' }, { id: 'run:r0', kind: 'run', label: 'r0' }],
                       edges: [{ from: 'run:r0', to: 'rule:p#a' }] } }, 'p#a');
            const p = box.querySelector('#rule-panel');
            const said = p.querySelector('h3:nth-of-type(2)').nextElementSibling;
            return [p.querySelectorAll('.rule-candidates').length, said.textContent, p.querySelectorAll('.rule-runs li').length];
        }""")
        check("a rule no candidate landed on: its panel says 'None recorded.' under the candidates, its runs still listed",
              lone == [0, "None recorded.", 1], str(lone))
        page.goto(base + "/")
        page.wait_for_selector("#runs .day")
        page.goto(base + "/#memory&" + urlencode({"rule": "nowhere#no-such-rule"}))
        page.wait_for_selector("#memory tr[data-rule]", state="attached")
        check("arriving on a rule the profile does not hold: no panel opens, the memory's title holds the focus",
              *retried(lambda: (expect(view.locator("> h2")).to_be_focused(), expect(panel).to_be_hidden(),
                                expect(view.locator("[aria-expanded=true]")).to_have_count(0))))

        print("the triage, keyboard only")
        DRAFT = "adorno-viewer-triage"
        stored = lambda: page.evaluate(f"JSON.parse(localStorage.getItem({DRAFT!r}))")
        verb_of = lambda box, verb: box.locator(f'button.verb[value="{verb}"]')
        pressed = lambda box: box.locator('button.verb[aria-pressed="true"]').evaluate_all("(bs) => bs.map((b) => b.value)")
        focused = lambda sel: page.evaluate(f"document.activeElement.matches({sel!r})")
        page.goto(base + "/#memory")
        page.wait_for_selector("#memory li.point .triage", state="attached")
        page.click("#tab-inbox")
        tri = card("no-any").locator(".triage")
        note, said = tri.locator(".note-field"), tri.locator(".problem")
        check("a card offers accept, reject, later, rephrase as toggle buttons in a labelled group, none pressed, no note field"
              " before a choice, no draft stored",
              tri.locator("button.verb").evaluate_all("(bs) => bs.map((b) => [b.value, b.textContent, b.getAttribute('aria-pressed')])")
              == [[v, v.capitalize(), "false"] for v in ("accept", "reject", "later", "rephrase")]
              and tri.locator("[role=group]").get_attribute("aria-label") == "Your choice for no-any"
              and note.is_hidden() and tri.locator(".clear").count() == 0 and page.evaluate(f"localStorage.getItem({DRAFT!r})") is None)
        check("... its problem, empty, stays rendered: a live region in the accessibility tree before any text comes",
              said.get_attribute("aria-live") == "polite" and said.evaluate("(p) => getComputedStyle(p).display") != "none")
        verb_of(tri, "accept").focus()
        page.keyboard.press("Space")
        check("Space on accept presses it, saved in the draft at once; accept takes no note: none shown, the focus kept",
              stored()["points"] == {"no-any": {"verb": "accept"}} and pressed(tri) == ["accept"] and note.is_hidden()
              and focused('li.point[data-key="no-any"] button.verb[value=accept]'), str(stored()))
        page.keyboard.press("Tab")
        page.keyboard.press("Enter")
        check("Tab, Enter on reject: it alone pressed, its note shown, optional",
              stored()["points"] == {"no-any": {"verb": "reject"}} and pressed(tri) == ["reject"] and note.is_visible()
              and note.evaluate("(n) => [n.labels[0].textContent.trim(), n.required]") == ["note (optional)", False], str(stored()))
        for _ in range(3):   # later, rephrase, then the note
            page.keyboard.press("Tab")
        page.keyboard.type("too strict for generated code")
        check("Tab reaches the note, and what is typed goes with reject", focused(".note-field")
              and stored()["points"]["no-any"] == {"verb": "reject", "note": "too strict for generated code"}, str(stored()))
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Enter")
        check("Shift+Tab back to later, Enter: later, the note kept",
              stored()["points"]["no-any"] == {"verb": "later", "note": "too strict for generated code"} and pressed(tri) == ["later"], str(stored()))
        page.keyboard.press("Tab")
        page.keyboard.press("Enter")
        page.keyboard.press("Tab")
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.press("Backspace")
        check("rephrase with its note emptied: kept in the draft, and said: the note, now 'your wording', marked required and invalid",
              stored()["points"]["no-any"] == {"verb": "rephrase"} and said.text_content() == "rephrase needs a note"
              and note.get_attribute("aria-invalid") == "true" and note.evaluate("(n) => [n.required, n.labels[0].textContent.trim()]") == [True, "your wording"]
              and note.get_attribute("aria-describedby") == said.get_attribute("id")
              and drafts.locator('.draft-entries li[data-id="no-any"]').text_content() == "point no-any rephrase rephrase needs a note",
              str([stored(), said.text_content(), drafts.locator(".draft-entries").all_text_contents()]))
        page.keyboard.type("Batch the reads of a loop in one query, then a map.")
        check("... a note typed: nothing more to say",
              stored()["points"]["no-any"] == {"verb": "rephrase", "note": "Batch the reads of a loop in one query, then a map."}
              and said.text_content() == "" and note.get_attribute("aria-invalid") == "false", str(stored()))
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Enter")
        check("Enter on the pressed rephrase clears the choice: none pressed, the note emptied and hidden, the point out of the draft,"
              " the focus kept",
              pressed(tri) == [] and note.input_value() == "" and note.is_hidden() and stored()["points"] == {}
              and focused('li.point[data-key="no-any"] button.verb[value=rephrase]'), str(stored()))

        page.click("#tab-rules")
        rtri = view.locator(f'tr[data-rule="{chosen}"] td.tag .triage')
        rtag, rnote, rsaid = rtri.locator("select.tag"), rtri.locator(".note-field"), rtri.locator(".problem")
        rof = rtri.locator(".of-rule")
        target = next(r["id"] for r in memory["rules"] if r["id"] != chosen and r["id"].startswith("process#"))
        check("a rule's row offers its tag, none chosen, and nothing else until a tag asks for it: no other rule, no note",
              rtag.input_value() == "" and rof.count() == 0 and rnote.is_hidden() and rtag.get_attribute("aria-describedby") == rsaid.get_attribute("id"))
        rtag.focus()
        page.keyboard.type("d")
        check("typing on the tag: duplicate of…; the other rule is asked for, said and marked invalid",
              *retried(lambda: expect(rof).to_be_visible()))
        check("... among every profile rule but itself, labelled, the note still hidden",
              stored()["rules"] == {chosen: {"verb": "duplicate-of"}} and rsaid.text_content() == "choose the other rule"
              and rof.get_attribute("aria-invalid") == "true" and rnote.is_hidden()
              and rof.locator("option").evaluate_all("(os) => os.map((o) => o.value)") == [
                  "", *[r["id"] for r in memory["rules"] if r["id"] != chosen and r.get("kind") != "repository"]]
              and rof.evaluate("(s) => s.labels[0].textContent.startsWith('other rule')"), str(stored()))
        page.keyboard.press("Tab")
        page.keyboard.type(target)
        check("Tab to the other rule, its id typed: that rule chosen", *retried(lambda: expect(rof).to_have_value(target)))
        check("... saved in the draft, nothing more to say",
              focused(".of-rule") and stored()["rules"][chosen] == {"verb": "duplicate-of", "of": target} and rsaid.text_content() == "",
              str(stored()))
        page.keyboard.press("Shift+Tab")
        page.keyboard.type("c")
        check("Shift+Tab, 'c': contradicts, the same other rule",
              *retried(lambda: expect(rtag).to_have_value("contradicts")))
        check("... saved", stored()["rules"][chosen] == {"verb": "contradicts", "of": target}, str(stored()))
        page.wait_for_timeout(1100)   # a select's type-ahead joins the keys typed within a second: "co" would stay on contradicts
        page.keyboard.type("o")
        check("'o': obsolete, which names no rule and takes a note: the other rule hidden, the note shown",
              *retried(lambda: (expect(rtag).to_have_value("obsolete"), expect(rof).to_be_hidden(), expect(rnote).to_be_visible())))
        check("... saved without the other rule", stored()["rules"][chosen] == {"verb": "obsolete"} and rsaid.text_content() == "", str(stored()))
        page.keyboard.press("Tab")
        page.keyboard.type("said twice")
        check("Tab reaches the note, and it goes with obsolete", focused(".note-field")
              and stored()["rules"][chosen] == {"verb": "obsolete", "note": "said twice"}, str(stored()))
        page.keyboard.press("Shift+Tab")
        page.wait_for_timeout(1100)
        page.keyboard.type("n")
        check("Shift+Tab, 'n': none, the rule out of the draft, its note emptied and hidden, the focus kept on the tag",
              *retried(lambda: (expect(rtag).to_have_value(""), expect(rnote).to_be_hidden(), expect(rtag).to_be_focused())))
        check("... the draft holds no rule", stored()["rules"] == {} and rnote.input_value() == "", str(stored()))

        rtag.select_option("obsolete")
        rnote.focus()
        page.keyboard.type("said twice")
        page.click("#tab-inbox")
        verb_of(tri, "reject").focus()
        page.keyboard.press("Enter")
        note.focus()
        page.keyboard.type("too strict for generated code")
        page.evaluate(f"""() => {{ const d = JSON.parse(localStorage.getItem({DRAFT!r}));
            d.points['gone-point'] = {{ verb: 'accept' }};
            d.rules['nowhere#gone'] = {{ verb: 'obsolete' }};
            d.rules[{target!r}] = {{ verb: 'contradicts', of: 'nowhere#gone' }};
            localStorage.setItem({DRAFT!r}, JSON.stringify(d)); }}""")
        page.reload()
        page.wait_for_selector("#panel .draft", state="attached")
        check("after a reload the draft is back: the card's choice and its note, the rule's tag and its note",
              pressed(tri) == ["reject"] and note.input_value() == "too strict for generated code"
              and rtag.input_value() == "obsolete" and rnote.input_value() == "said twice", str(stored()))
        page.screenshot(path=os.path.join(os.path.dirname(shot), "viewer-memory-triage.png"), full_page=True)
        drafted = drafts.locator(".draft-entries li").evaluate_all(
            "(ls) => ls.map((l) => [l.dataset.kind, l.dataset.id, l.classList.contains('stale'), l.textContent])")
        check("the draft lists every choice, points then rules, each by key; one no longer waiting, or naming a rule no longer in the"
              " profile, is marked stale with why, with its own clear (A25)",
              drafts.locator("#memory-draft").text_content() == "Your draft: 5 choices" and "null" not in drafts.locator(".draft").text_content()
              and drafted == [["point", "gone-point", True, "point gone-point acceptstale no longer waiting clear"],
                              ["point", "no-any", False, "point no-any reject: too strict for generated code"],
                              *sorted([["rule", chosen, False, f"rule {chosen} obsolete: said twice"],
                                       ["rule", "nowhere#gone", True, "rule nowhere#gone obsoletestale no longer in the profile clear"],
                                       ["rule", target, True, f"rule {target} contradicts nowhere#gonestale nowhere#gone is no longer in the profile clear"]],
                                      key=lambda e: e[1])], str(drafted))
        marks = drafts.locator(".draft-entries li").evaluate_all("(ls) => ls.map((l) => l.firstElementChild.matches('svg.icon[aria-hidden=true]'))")
        stored_keys = page.evaluate("Object.keys(localStorage)")
        check("... each choice a card with its mark first; the whole draft one localStorage entry under its key, nothing else stored"
              " but the theme", marks == [True] * 5 and DRAFT in stored_keys and set(stored_keys) <= {DRAFT, "adorno-viewer-theme"},
              f"{marks} {stored_keys}")
        drafts.locator('.draft-entries li[data-id="gone-point"] .clear').focus()
        page.keyboard.press("Enter")
        check("Enter on a stale entry's clear takes it out of the draft and the list, the focus on the draft's title",
              "gone-point" not in stored()["points"] and drafts.locator('.draft-entries li[data-id="gone-point"]').count() == 0
              and focused("#memory-draft") and drafts.locator("#memory-draft").text_content() == "Your draft: 4 choices", str(stored()))
        page.evaluate(f"localStorage.setItem({DRAFT!r}, '{{not json')")
        page.reload()
        page.wait_for_selector("#panel .draft", state="attached")
        check("an unreadable draft: said, the page starts with none chosen, never a silent reset",
              "could not be read" in drafts.locator(".draft .problem").text_content() and view.locator('button.verb[aria-pressed="true"]').count() == 0
              and set(view.locator("select.tag").evaluate_all("(ss) => ss.map((s) => s.value)")) == {""}
              and drafts.locator("#memory-draft").text_content() == "Your draft: 0 choices" and "null" not in drafts.locator(".draft").text_content())
        helpers = page.evaluate("""async () => {
            const t = await import('/triage.js');
            const p = (e) => t.problem(e);
            return [p({ verb: 'rephrase' }), p({ verb: 'rephrase', note: '  ' }), p({ verb: 'reject', note: '  ' }), p({ verb: 'later', note: '--force' }),
                    p({ verb: 'obsolete', note: 'a\\nb' }), p({ verb: 'obsolete', note: 'a\\u0085b' }),
                    p({ verb: 'obsolete', note: 'a\\u2028b' }), p({ verb: 'obsolete', note: 'a\\u2029b' }),
                    p({ verb: 'contradicts' }), p({ verb: 'contradicts', of: 'p#b' }), p({ verb: 'accept' }),
                    t.read({ getItem: () => { throw new Error('denied'); } }).error, t.write({ setItem: () => { throw new Error('full'); } }, t.empty()),
                    t.read({ getItem: () => JSON.stringify({ points: { a: { verb: 'obsolete' } }, rules: {} }) }).error !== ''];
        }""")
        check("the draft's rules: rephrase needs a note, a note is never only spaces, never starts with --, is one line (no CR, LF,"
              " NEL, LS nor PS); a duplicate-of or contradicts names a rule; a storage that refuses is said; a point holding a rule's verb is unreadable",
              helpers == ["rephrase needs a note", "rephrase needs a note", "a note is not only spaces", "a note does not start with --",
                          "a note is one line", "a note is one line", "a note is one line", "a note is one line",
                          "choose the other rule", "", "", "This browser keeps no draft here (denied).",
                          "The draft was not saved (full).", True], str(helpers))
        grammar = page.evaluate("""async () => {
            const { problem } = await import('/triage.js');
            return [problem({ verb: 'accept', note: 'x' }, 'no-any'), problem({ verb: 'duplicate-of', of: 'p#a' }, 'p#a'),
                    problem({ verb: 'obsolete', of: 'p#b' }, 'p#a'), problem({ verb: 'accept' }, 'No Key'), problem({ verb: 'obsolete' }, 'no-hash'),
                    problem({ verb: 'contradicts', of: 'P#B' }, 'p#a'), problem({ verb: 'contradicts', of: 'p#b' }, 'p#a')];
        }""")
        check("... and the block's grammar: no note where the verb takes none, a tag never names its own rule, only a tag names one,"
              " a key or a rule id the block can carry, the other rule's id too",
              grammar == ["accept takes no note", "choose another rule than itself", "obsolete names no other rule",
                          "not a key the block can carry", "not a rule id the block can carry", "not a rule id the block can carry", ""],
              str(grammar))

        print("the decisions block")
        page.evaluate(f"localStorage.removeItem({DRAFT!r})")
        page.reload()
        page.wait_for_selector("#panel .decide-bar .copy", state="attached")
        copy, copy_said = drafts.locator(".decide-bar .copy"), drafts.locator("#decisions-said")
        block, drafted_n, by_verb = drafts.locator(".preview textarea.decisions"), drafts.locator(".decide-bar .drafted"), drafts.locator(".decide-bar .by-verb")
        check("an empty draft: Copy decisions is disabled, and why is said next to it",
              copy.text_content() == "Copy decisions" and copy.is_disabled() and copy.get_attribute("aria-describedby") == "decisions-said"
              and copy_said.text_content() == "Nothing to copy: no valid choice yet.")
        check("... and the preview, 'Copied for the command', says what to do instead of an empty block",
              drafts.locator("#memory-preview").text_content() == "Copied for the command" and block.is_hidden()
              and drafts.locator(".preview .empty").text_content() == "Nothing yet: choose for a point, or tag a rule in the table.")
        check("... the draft says where it is kept, and that with two tabs open the last change wins",
              drafts.locator(".draft p.note").text_content()
              == "Kept in this browser only, never sent: /adorno-profile-learn decides. With two tabs open, the last change wins.",
              drafts.locator(".draft p.note").text_content())
        copy_result = drafts.locator(".decide-bar .copy-result")
        check("... and a status region next to the button, there before any copy, empty",
              copy_result.get_attribute("role") == "status" and copy_result.text_content() == "")
        page.evaluate(f"localStorage.setItem({DRAFT!r}, JSON.stringify({{ points: {{ 'gone-point': {{ verb: 'accept' }} }}, rules: {{}} }}))")
        page.reload()
        page.wait_for_selector("#panel .decide-bar .copy", state="attached")
        check("... a stale choice alone: still nothing to copy", copy.is_disabled() and copy_said.text_content() == "Nothing to copy: no valid choice yet.")

        def tag(rule, verb, of=None, text=None):   # the keyboard on the tag is proven once, above
            page.click("#tab-rules")
            cell = view.locator(f'tr[data-rule="{rule}"] td.tag')
            cell.locator("select.tag").select_option(verb)
            if of:
                cell.locator(".of-rule").select_option(of)
            if text:
                cell.locator(".note-field").focus()
                page.keyboard.type(text)

        def pick(key, verb, text=None):
            page.click("#tab-inbox")
            verb_of(card(key), verb).focus()
            page.keyboard.press("Enter")
            if text:
                card(key).locator(".note-field").focus()
                page.keyboard.type(text)

        # the choices tests/fixtures/memory/decisions.txt describes, made in another order than its lines, and one with a problem
        tag("process#challenge-the-input-2-2", "obsolete", text="the first rule says it already")
        pick("page-size", "later", "after the pagination work")
        pick("cursor-tests", "rephrase")
        tag("process#challenge-the-input-2", "duplicate-of", of="process#challenge-the-input")
        pick("batch-reads", "rephrase", "Batch the reads of a loop in one query, then a map.")
        tag("personality#opinion-after-the-source", "contradicts", of="process#verifier-d-abord-la-source")
        pick("no-any", "reject", "too strict for generated code")
        pick("later-thing", "accept")
        tagged = {"process#challenge-the-input-2-2", "process#challenge-the-input-2", "personality#opinion-after-the-source"}
        spare = [r["id"] for r in memory["rules"] if r["id"] not in tagged][:2]
        page.evaluate(f"""() => {{ const d = JSON.parse(localStorage.getItem({DRAFT!r}));
            d.rules['nowhere#gone'] = {{ verb: 'obsolete' }};
            d.rules[{spare[0]!r}] = {{ verb: 'contradicts', of: 'nowhere#gone' }};
            d.rules[{spare[1]!r}] = {{ verb: 'duplicate-of' }};
            localStorage.setItem({DRAFT!r}, JSON.stringify(d)); }}""")
        page.reload()
        page.wait_for_selector("#panel .decide-bar .copy", state="attached")
        expected = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "memory", "decisions.txt"), "rb").read()
        check("the seven choices of the block, three stale (a point, a rule, a tag naming a gone rule) and two with a problem (a"
              " rephrase without its note, a duplicate-of naming no rule): said next to the button, with their counts",
              drafts.locator("#memory-draft").text_content() == "Your draft: 12 choices" and copy.is_enabled()
              and copy_said.text_content() == "Left out of the copy: 2 with a problem, 3 stale.", str([stored(), copy_said.text_content()]))
        check("... the bar counts the seven, by verb and rule tags, and the preview already shows the block",
              drafted_n.text_content() == "7 decisions drafted" and by_verb.text_content() == "1 accept · 1 reject · 1 later · 1 rephrase · 3 rule tags"
              and block.is_visible() and block.input_value().encode() == expected, str([drafted_n.text_content(), by_verb.text_content()]))
        copy.focus()
        page.keyboard.press("Enter")
        check("Enter on Copy decisions copies, said in the status region too",
              *retried(lambda: (expect(copy).to_have_text("copied"), expect(copy_result).to_have_text("copied"))))
        check("... said once on screen: the status region is visually hidden, the button shows the same words",
              copy_result.evaluate("(s) => s.getBoundingClientRect().width") <= 1)
        copied = page.evaluate("navigator.clipboard.readText()")
        check("... the block equals tests/fixtures/memory/decisions.txt byte for byte: points as the inbox lists them, then rules in"
              " the profile's order, LF on every line", copied.encode() == expected, repr(copied))
        check("... the very text the preview shows", copied == block.input_value())
        check("... without the stale choices nor the ones with a problem",
              all(k not in copied for k in ("gone-point", "cursor-tests", "nowhere#gone", *spare))
              and stored()["points"]["cursor-tests"] == {"verb": "rephrase"} and stored()["rules"][spare[1]] == {"verb": "duplicate-of"})
        told = [t for c in memory["candidates"]["items"] for t in (c["observation"], c["proposal"]) if t in copied]
        check("... never a point's observation or proposal", told == [], str(told))
        reordered = page.evaluate(f"""async () => {{
            const t = await import('/triage.js');
            const memory = await (await fetch('/api/memory')).json();
            const d = JSON.parse(localStorage.getItem({DRAFT!r}));
            const flip = (m) => Object.fromEntries(Object.entries(m).reverse());
            return t.decisions({{ points: flip(d.points), rules: flip(d.rules) }}, memory).text;
        }}""")
        check("the same choices in another order give the same text", reordered == copied and list(stored()["points"])[1] == "page-size",
              repr(reordered))
        page.locator("#panel .preview").screenshot(path=os.path.join(os.path.dirname(shot), "viewer-memory-decisions.png"))
        for case, stub in (("refused", "navigator.clipboard.writeText = () => Promise.reject(new DOMException('denied', 'NotAllowedError'))"),
                           ("missing", "Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true })")):
            page.evaluate(f"{stub}; document.querySelector('#panel .decide-bar .copy').textContent = 'Copy decisions';"
                          " document.querySelector('#panel .decide-bar .copy-result').textContent = ''")
            copy.focus()
            page.keyboard.press("Enter")
            check(f"a clipboard {case}: said on the button and in the status region, the preview's block read-only and focused,"
                  " never a silent no-op",
                  *retried(lambda: (expect(copy).to_have_text("copy refused: select the block"),
                                    expect(copy_result).to_have_text("copy refused: select the block"), expect(block).to_be_visible(),
                                    expect(block).to_be_focused(), expect(block).to_have_value(copied),
                                    expect(block).to_have_attribute("readonly", ""))))
            check(f"... its visible label names it, and the block alone is selected, ready to copy ({case})",
                  block.evaluate("(t) => t.labels[0].textContent") == "Copied for the command"
                  and block.evaluate("(t) => t.labels[0].checkVisibility()")
                  and block.evaluate("(t) => t.value.slice(t.selectionStart, t.selectionEnd)").encode() == expected,
                  repr(block.evaluate("(t) => [t.selectionStart, t.selectionEnd]")))
            page.evaluate("delete navigator.clipboard; delete navigator.clipboard.writeText")  # the real clipboard back
        verb_of(card("later-thing"), "accept").focus()
        page.keyboard.press("Enter")
        check("pressing the pressed accept clears that choice: the bar and the preview follow at once",
              drafted_n.text_content() == "6 decisions drafted" and by_verb.text_content() == "0 accept · 1 reject · 1 later · 1 rephrase · 3 rule tags"
              and block.input_value().encode() == expected.replace(b"point later-thing accept\n", b""), block.input_value())
        copy.focus()
        page.keyboard.press("Enter")
        check("one choice cleared, copied again", *retried(lambda: expect(copy).to_have_text("copied")))
        again = page.evaluate("navigator.clipboard.readText()")
        check("... the block without it, the rest unchanged", again.encode() == expected.replace(b"point later-thing accept\n", b"")
              and copy_said.text_content() == "Left out of the copy: 2 with a problem, 3 stale.", repr(again))

        def untag(rule):
            page.click("#tab-rules")
            view.locator(f'tr[data-rule="{rule}"] select.tag').select_option("")

        page.click("#tab-inbox")
        for key in ("no-any", "batch-reads", "page-size", "cursor-tests"):
            card(key).locator('button.verb[aria-pressed="true"]').focus()
            page.keyboard.press("Enter")
        for rule in (*sorted(tagged), spare[1]):
            untag(rule)
        for stale in ("gone-point", "nowhere#gone", spare[0]):
            drafts.locator(f'.draft-entries li[data-id="{stale}"] .clear').focus()
            page.keyboard.press("Enter")
        check("every choice cleared: the draft empty, Copy decisions disabled again, and why is said",
              stored() == {"points": {}, "rules": {}} and drafts.locator("#memory-draft").text_content() == "Your draft: 0 choices"
              and copy.is_disabled() and copy_said.text_content() == "Nothing to copy: no valid choice yet." and block.is_hidden()
              and drafted_n.text_content() == "0 decisions drafted", str(stored()))
        check("... a stale tag cleared from the draft leaves its rule's row on none",
              view.locator(f'tr[data-rule="{spare[0]}"] select.tag').input_value() == "")
        page.evaluate(f"localStorage.removeItem({DRAFT!r})")

        print("the draft's panel")
        toggle_d = page.locator("#panel-toggle")
        page.click("#tab-inbox")
        drafts.locator(".panel-header button.panel-action").focus()
        page.keyboard.press("Enter")
        closed = [drafts.is_hidden(), toggle_d.get_attribute("aria-expanded"), page.evaluate("document.activeElement.id")]
        toggle_d.click()
        check("its close button hides the draft, the focus on the title bar's toggle, which shows it again",
              closed == [True, "false", "panel-toggle"] and drafts.is_visible() and toggle_d.get_attribute("aria-expanded") == "true", str(closed))
        view.locator("> h2").focus()
        page.keyboard.press("Escape")
        check("... Escape hides it too, the focus on the toggle", drafts.is_hidden() and page.evaluate("document.activeElement.id") == "panel-toggle"
              and toggle_d.get_attribute("aria-expanded") == "false")
        main_before = page.evaluate("Math.round(document.querySelector('main').getBoundingClientRect().width)")
        toggle_d.click()
        page.click("#tab-rules")
        square.focus()
        page.keyboard.press("Enter")
        page.wait_for_selector("#rule-panel:not([hidden])")
        over = page.evaluate("""() => { const r = document.getElementById('rule-panel').getBoundingClientRect(), d = document.getElementById('panel').getBoundingClientRect();
            return [Math.round(r.left) === Math.round(d.left), Math.round(r.right) === innerWidth, Math.round(document.querySelector('main').getBoundingClientRect().width),
                    document.elementFromPoint(Math.round(d.left + d.width / 2), 300)?.closest('#rule-panel') !== null]; }""")
        page.keyboard.press("Escape")
        check("a rule's panel lies over the docked draft, the main column's width kept; Escape closes the rule's panel first, the draft stays",
              over == [True, True, main_before - 340, True] and page.locator("#rule-panel").is_hidden() and drafts.is_visible(), f"{over} {main_before}")
        view.locator("select.tag").first.focus()
        on_tag = page.evaluate("document.activeElement.matches('#memory select.tag')")
        page.keyboard.press("Escape")
        check("... and Escape from a rule's tag field closes the draft as well",
              on_tag and retried(lambda: expect(drafts).to_be_hidden())[0], f"focus on a tag: {on_tag}")
        page.set_viewport_size({"width": 1000, "height": 800})
        page.goto(base + "/")
        page.wait_for_selector("#runs .day")
        page.goto(base + "/#memory")
        page.wait_for_selector("#memory li.point")
        rest = [drafts.is_hidden(), toggle_d.get_attribute("aria-expanded")]
        toggle_d.click()
        narrow_draft = page.evaluate("""() => { const p = document.getElementById('panel'), r = p.getBoundingClientRect();
            return [p.classList.contains('docked'), getComputedStyle(p).position, Math.round(r.width), Math.round(r.right) === innerWidth]; }""")
        page.keyboard.press("Escape")
        check("under 1100 px the draft is closed at rest; the toggle opens it over the content, 340 px at the right, Escape closes it",
              rest == [True, "false"] and narrow_draft == [False, "fixed", 340, True] and drafts.is_hidden(), f"{rest} {narrow_draft}")
        page.set_viewport_size({"width": 1280, "height": 800})
        page.click("#tab-rules")

        print("from the memory to a run, and a finding's rules")
        square.focus()
        page.keyboard.press("Enter")
        run_link = panel.locator(".rule-runs a").first
        cited_in = run_link.get_attribute("href").removeprefix("#run=")
        run_link.focus()
        page.keyboard.press("Enter")
        page.wait_for_selector("#story .story-phase")
        check("Enter on a run of the panel opens it, on Story", view.is_hidden() and page.locator("#to-memory").get_attribute("aria-current") is None
              and page.locator("#story").is_visible() and page.evaluate("location.hash").startswith(f"#run={cited_in}"))
        page.click("#tab-lanes")
        cited = api(base, f"/api/runs/{cited_in}")
        finding = next(e for e in cited["events"] if e["type"] == "finding" and chosen in e["d"].get("rules", []))
        page.focus(".diagram .scroll")
        page.keyboard.press("Home")
        for _ in range(finding["i"] + 1):
            page.keyboard.press("ArrowRight")
        page.keyboard.press("Enter")
        page.wait_for_selector('#panel[data-shows="event"]')
        detail = page.locator("#panel dl").evaluate("(dl) => [...dl.querySelectorAll('dt')].map((t) => [t.textContent, t.nextElementSibling.textContent])")
        check("the detail of a finding lists the profile rules it names", ["rules", ", ".join(finding["d"]["rules"])] in detail, str(detail))
        page.keyboard.press("Escape")
        plain = next(e for e in cited["events"] if e["type"] == "finding" and "rules" not in e["d"])
        page.keyboard.press("Home")
        for _ in range(plain["i"] + 1):
            page.keyboard.press("ArrowRight")
        page.keyboard.press("Enter")
        page.wait_for_selector('#panel[data-shows="event"]')
        check("... and a finding that names none has no rules row",
              "rules" not in page.locator("#panel dl dt").all_text_contents() and plain["d"]["title"] in page.locator("#panel").text_content())
        page.keyboard.press("Escape")

        print("reduced motion, forced colours, narrow window")
        calm = watch(browser.new_page(timezone_id=zone, viewport={"width": 1280, "height": 800}, reduced_motion="reduce"))
        calm.goto(f"{base}/#run={run_id}&view=lanes")
        calm.wait_for_selector(".diagram .mark", state="attached")
        calm.focus(".diagram .scroll")
        calm.keyboard.press("Space")   # right after opening: the playhead is at the end
        calm_stage = calm.locator("#stage")
        check("with reduced motion, Space starts over from the first event and nothing animates",
              calm_stage.get_attribute("data-index") == "0" and calm_stage.get_attribute("data-state") == "paused",
              f'{calm_stage.get_attribute("data-index")} {calm_stage.get_attribute("data-state")}')
        calm.keyboard.press("Space")
        check("... then advances one event at a time", calm_stage.get_attribute("data-index") == "1",
              calm_stage.get_attribute("data-index"))
        # the open run, served as if it were still going and its last events were tool calls
        def ends_on_tools(r):
            while r["events"][-1]["type"] != "tool.call":
                r["events"].pop()
            return r
        calm.route(f"{base}/api/runs/{other_id}", lambda route: route.fulfill(json=ends_on_tools(route.fetch().json())))
        shown = [e["i"] for e in ends_on_tools(api(base, f"/api/runs/{other_id}"))["events"] if e["type"] != "tool.call"]
        calm.goto(f"{base}/#run={other_id}&view=lanes")
        calm.wait_for_selector(f'.diagram[data-run="{other_id}"] .mark', state="attached")
        calm.focus(".diagram .scroll")
        calm.keyboard.press("2")
        calm.keyboard.press("Home")
        for _ in shown:
            calm.keyboard.press("ArrowRight")
        at_last = calm_stage.get_attribute("data-index")
        calm.keyboard.press("Space")
        check("... and at the last event a view shows, with hidden ones after it, Space starts over",
              at_last == str(shown[-1]) and calm_stage.get_attribute("data-index") == str(shown[0])
              and calm_stage.get_attribute("data-state") == "paused",
              f'{at_last} → {calm_stage.get_attribute("data-index")} {calm_stage.get_attribute("data-state")}')
        contrast = watch(browser.new_page(timezone_id=zone, viewport={"width": 1280, "height": 800}, forced_colors="active"))
        contrast.goto(f"{base}/#run={run_id}&view=lanes")
        contrast.wait_for_selector(".diagram .mark", state="attached")
        refusal = contrast.locator(".diagram .mark.refused .cross")
        check("in forced colours, a guard refusal keeps its cross, stroked",
              refusal.count() == 1 and refusal.evaluate("(c) => getComputedStyle(c).stroke") != "none")
        system = contrast.evaluate("""() => { const probe = document.createElement('i'); document.body.append(probe);
            const read = (c) => { probe.style.color = c; return getComputedStyle(probe).color; };
            const out = [read('Canvas'), read('CanvasText')]; probe.remove(); return out; }""")
        bands = contrast.locator(".diagram .group-band").evaluate_all("(rs) => rs.map((r) => getComputedStyle(r).fill)")
        labels = contrast.locator(".diagram .bar-label").evaluate_all("(ts) => ts.map((t) => getComputedStyle(t).fill)")
        edged = contrast.locator(".diagram .agent-bar").evaluate_all("(rs) => rs.map((r) => [getComputedStyle(r).fill, getComputedStyle(r).stroke])")
        check("in forced colours, the group bands and the delegations' bars are the forced Canvas, never a theme fill over the arrows, "
              "a bar edged and labelled in CanvasText",
              bands and labels and edged and set(bands) == {system[0]} and set(labels) == {system[1]} and {tuple(e) for e in edged} == {tuple(system)},
              f"{system} {bands} {labels} {edged[:2]}")
        halos = contrast.locator(".diagram .halo").evaluate_all("(hs) => hs.map((h) => getComputedStyle(h).stroke)")
        check("... and the halo of the pink marks is the forced Canvas too", len(halos) > 2 and set(halos) == {system[0]}, f"{system[0]} {set(halos)}")
        inks = contrast.evaluate("""() => { const ink = '.mark.arrow:not(.t-guard, .t-checkpoint, .t-answer, .refused)';
            const read = (sel, prop) => [...document.querySelectorAll(`.diagram ${sel}`)].map((e) => getComputedStyle(e)[prop]);
            return [document.documentElement.dataset.colorMode, read(`${ink} .shaft`, 'stroke'), read(`${ink} .tip`, 'fill'), read('.turn', 'fill'), read('.tick-line', 'stroke'), read('.tool:not(.failed)', 'stroke')]; }""")
        check("... and the ink marks (an exchange's shaft and tip, a model turn, a tick, a tool call's edge) are CanvasText, in the dark theme too",
              inks[0] == "dark" and all(v and set(v) == {system[1]} for v in inks[1:]), f"{system[1]} {[inks[0]] + [set(v) for v in inks[1:]]}")
        contrast.evaluate("document.activeElement && document.activeElement.blur()")
        selected = contrast.locator('#tab-strip [role=tab][aria-selected="true"]')
        check("in forced colours, the selected view tab keeps a mark",
              selected.count() == 1 and selected.evaluate("(t) => getComputedStyle(t).outlineStyle") != "none")
        contrast.keyboard.press("l")
        current = contrast.locator("#log li[aria-current] > button")
        found = retried(lambda: expect(current).to_have_count(1))
        check("in forced colours, where the tint is replaced, the current row of the text log keeps a mark",
              found[0] and current.evaluate("(b) => getComputedStyle(b).outlineStyle") != "none", found[1])
        contrast.goto(f"{base}/#memory")
        contrast.wait_for_selector("#memory button.sq.loaded", state="attached")
        contrast.click("#tab-rules")
        for scheme in ("dark", "light"):
            contrast.evaluate(f"document.documentElement.dataset.colorMode = {scheme!r}")
            edges = contrast.locator("#memory .sq.loaded, #memory .sq.unloaded").evaluate_all(
                "(ss) => ss.map((s) => [s.classList[1], getComputedStyle(s).borderTopColor])")
            check(f"in forced colours ({scheme}), a loaded and an unloaded square are edged in CanvasText, never a theme colour",
                  {k for k, _ in edges} == {"loaded", "unloaded"} and {c for _, c in edges} == {system[1]}, f"{system[1]} {edges}")
        square = contrast.locator("#memory button.sq.loaded").first
        contrast.keyboard.press("Shift")   # a key last, so the focus below shows its ring (:focus-visible)
        square.focus()
        mark = contrast.evaluate("""() => { const probe = document.createElement('i'); document.body.append(probe);
            probe.style.color = 'Highlight'; const out = getComputedStyle(probe).color; probe.remove(); return out; }""")
        ring = square.evaluate("(s) => [s.matches(':focus-visible'), getComputedStyle(s).outlineColor]")
        check("... a focused square's ring is Highlight, the accent replaced", ring == [True, mark], f"{mark} {ring}")
        square.hover()
        check("... and a hovered one keeps its CanvasText edge", square.evaluate("(s) => getComputedStyle(s).borderTopColor") == system[1])
        contrast.click("#tab-inbox")
        choice = contrast.locator("#memory li.point").first.locator("button.verb[value=reject]")
        contrast.keyboard.press("Shift")
        choice.focus()
        ring = choice.evaluate("(r) => [r.matches(':focus-visible'), getComputedStyle(r).outlineStyle, getComputedStyle(r).outlineColor]")
        contrast.keyboard.press("Enter")
        shown_note = contrast.locator("#memory li.point").first.locator(".note-field")
        edge = shown_note.evaluate("(n) => [n.checkVisibility(), getComputedStyle(n).borderTopStyle, getComputedStyle(n).borderTopColor]")
        contrast.evaluate("document.activeElement.blur()")   # the outline below is the pressed one's, not a focus ring
        weights = contrast.locator("#memory li.point").first.locator("button.verb").evaluate_all(
            "(bs) => bs.map((b) => [b.getAttribute('aria-pressed'), getComputedStyle(b).fontWeight, getComputedStyle(b).outlineStyle !== 'none'])")
        check("in forced colours, a card's choice shows its focus ring in Highlight, its note field keeps an edge, and the pressed"
              " one is told by its weight (600, the others the buttons' 500) and an outline, not by a colour",
              ring == [True, "solid", mark] and edge[:2] == [True, "solid"] and edge[2] != "rgba(0, 0, 0, 0)"
              and {p: (w, o) for p, w, o in weights} == {"true": ("600", True), "false": ("500", False)}, f"{ring} {edge} {mark} {weights}")
        contrast.evaluate("localStorage.removeItem('adorno-viewer-triage')")
        small = watch(browser.new_page(timezone_id=zone, viewport={"width": 480, "height": 800}))
        small.goto(f"{base}/#run={run_id}")
        small.wait_for_selector("#story .story-lines > li")
        check("on a narrow window Story comes first too, no inspector before a selection",
              small.locator("#story").is_visible() and small.locator("#diagrams").is_hidden() and small.locator("#log").is_hidden()
              and small.locator("#panel").is_hidden())
        check("... and the page never scrolls sideways",
              small.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
              str(small.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")))
        small.goto(f"{base}/#run={run_id}&view=lanes")
        check("... unless the hash asks for the lanes", *retried(lambda: (expect(small.locator("#diagrams")).to_be_visible(),
                                                                         expect(small.locator("#log")).to_be_hidden())))
        small.wait_for_selector(".diagram .delegation", state="attached")
        hidden_at_rest = small.locator("#panel").is_hidden()
        small.locator(".diagram .delegation").first.click(position=bare(small.locator(".diagram .delegation").first))
        check("under 1100 px the lanes have no inspector at rest; a bar opens it over the bottom of the window, not as a card",
              hidden_at_rest and small.locator("#panel").get_attribute("data-shows") == "delegation"
              and small.locator("#panel").evaluate("(p) => [p.classList.contains('docked'), getComputedStyle(p).position]") == [False, "fixed"])
        small.keyboard.press("Escape")
        check("... and Esc closes it", small.locator("#panel").is_hidden())
        small.set_viewport_size({"width": 320, "height": 800})
        small.goto(f"{base}/#run={run_id}")
        small.wait_for_selector("#story .story-lines > li")
        check("the run's summary and its Story at 320 px never scroll sideways",
              small.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
              str(small.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")))
        edges = small.locator(f'#story .story-lines > li[data-i="{back["i"]}"]').evaluate(
            "(l) => [Math.round(l.querySelector('.wrote button').getBoundingClientRect().right), Math.round(l.getBoundingClientRect().right)]")
        check("... and a file a line links wraps inside its line, never clipped", edges[0] <= edges[1], str(edges))
        small.goto(f"{base}/#run={run_id}&view=log")
        small.wait_for_selector("#log li")
        small.locator("#log li button").first.click()
        small.wait_for_selector("#panel:not([hidden])")
        hit = small.evaluate("""() => { const r = document.getElementById('scrub').getBoundingClientRect();
            const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            return [at && at.id, Math.round(r.bottom), Math.round(document.getElementById('panel').getBoundingClientRect().top)]; }""")
        check("... and with an event selected, the inspector never covers the playback bar", hit[0] == "scrub" and hit[1] <= hit[2], str(hit))
        small.goto(f"{base}/#run={other_id}&view=lanes")
        small.wait_for_selector(".diagram .rail-note")
        small.screenshot(path=os.path.join(os.path.dirname(shot), "viewer-lanes-320.png"), full_page=True)
        check("... nor do its lanes, the derived rail and the playback bar included",
              small.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
              str(small.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")))
        small.goto(base + "/")
        small.wait_for_selector("#runs tr[data-run]")
        check("the home at 320 px never scrolls sideways, its header included",
              small.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
              str(small.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")))
        small.goto(base + "/#memory")
        small.wait_for_selector("#memory li.point", state="attached")
        check("the memory and its inbox at 320 px never scroll sideways",
              small.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
              str(small.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")))
        small.goto(base + "/#memory&" + urlencode({"rule": "engineering-scale#tenant-key-first"}))
        small.wait_for_selector("#rule-panel:not([hidden])", state="attached")
        spans = small.evaluate("""() => { const r = document.getElementById('rule-panel').getBoundingClientRect();
            return [Math.round(r.left), Math.round(r.right), Math.round(r.bottom), window.innerWidth, window.innerHeight,
                    document.documentElement.scrollWidth]; }""")
        check("... nor with a rule's panel open, which takes the bottom of the window above the bottom tabs (56 px), full width, like the inspector",
              spans[0] == 0 and spans[1] == spans[3] and spans[2] == spans[4] - 56 and spans[5] <= spans[3], str(spans))
        small.goto(base + "/")
        small.wait_for_selector("#runs tr[data-run]")
        cells = small.locator("#runs tr[data-run]").first.locator("td")
        check("... and with no column heads, a row says what its agents and tokens out are",
              cells.nth(5).inner_text().endswith((" agent", " agents")) and cells.nth(6).inner_text().endswith(" out"),
              f"{cells.nth(5).inner_text()!r} {cells.nth(6).inner_text()!r}")

        print("mobile, 390 x 800")
        phone = watch(browser.new_page(timezone_id=zone, viewport={"width": 390, "height": 800}))
        phone.goto(base + "/")
        phone.wait_for_selector("#runs tr[data-run]")
        top = phone.evaluate("""() => { const bar = document.querySelector('.mobile-bar'), r = bar.getBoundingClientRect();
            return [Math.round(r.top), Math.round(r.height), Math.round(r.width),
                    [...bar.children].map((c) => [c.id || c.className, c.getAttribute('aria-label') || c.textContent]),
                    ['.window-bar', '.app-rail-item', '#crumbs'].map((s) => [...document.querySelectorAll(s)].some((e) => e.checkVisibility()))]; }""")
        check("at 390 px a top bar 48 px high across the window: the menu, the wordmark, the view's title, the search; no window bar, rail nor crumbs",
              top[:3] == [0, 48, 390] and top[3] == [["menu-open", "Menu"], ["wordmark", "adorno"], ["bar-title", "Today"], ["search-open", "Find a run"]]
              and top[4] == [False, False, False], str(top))
        TABS = """() => { const nav = document.querySelector('.mobile-tabs'), r = nav.getBoundingClientRect();
            return [Math.round(r.bottom - innerHeight), Math.round(r.height), Math.round(r.width), nav.getAttribute('aria-label'),
                    [...nav.children].map((t) => [t.textContent, t.getAttribute('aria-current'), t.querySelector(':scope > svg.icon') !== null,
                                                  Math.round(t.getBoundingClientRect().height), Math.round(t.getBoundingClientRect().width)])]; }"""
        tabs = phone.evaluate(TABS)
        check("... and at the bottom, tabs 56 px high across the window: Runs, Needs you, Memory, Theme, each an icon over its label,"
              " Runs the current one (aria-current)",
              tabs[:4] == [0, 56, 390, "Views"]
              and [[t[0], t[1], t[2]] for t in tabs[4]] == [["Runs", "page", True], ["Needs you", None, True], ["Memory", None, True], ["Theme", None, True]]
              and all(t[3] >= 44 and t[4] >= 44 for t in tabs[4]), str(tabs))
        current = phone.locator(".mobile-tabs [aria-current=page]").evaluate("(t) => getComputedStyle(t).fontWeight")
        check("... the current tab told by its weight too, not by its colour alone; Needs you carries the pink dot and its count in its name",
              current == "600" and phone.locator("#mob-needs .app-rail-dot").is_visible()
              and phone.locator("#mob-needs").get_attribute("aria-label").startswith("Needs you, "), current)
        phone.click("#mob-theme")
        menu_at = phone.evaluate("""() => { const m = document.getElementById('theme-menu').getBoundingClientRect(), t = document.querySelector('.mobile-tabs').getBoundingClientRect();
            return [document.getElementById('theme-menu').checkVisibility(), m.bottom <= t.top, m.right <= innerWidth, document.activeElement.getAttribute('role'),
                    document.getElementById('mob-theme').getAttribute('aria-expanded')]; }""")
        phone.keyboard.press("Escape")
        back_on = phone.evaluate("document.activeElement.id")
        check("the tab Theme opens the rail's own menu, above the tabs and in the window, on its current choice; Escape gives the focus back to the tab",
              menu_at == [True, True, True, "menuitemradio", "true"] and back_on == "mob-theme" and phone.locator("#theme-menu").is_hidden(), f"{menu_at} {back_on}")
        phone.click("#mob-theme")
        phone.get_by_role("menuitemradio", name="Light").click()
        check("... and a choice there sets the theme, the tab showing its icon",
              phone.evaluate("document.documentElement.dataset.colorMode") == "light" and phone.locator("#mob-theme svg.icon").count() == 1)
        phone.click("#mob-theme")
        phone.get_by_role("menuitemradio", name="System").click()
        phone.click("#mob-memory")
        phone.wait_for_selector("#memory li.point")
        tabs = phone.evaluate(TABS)
        check("on the memory the tab Memory is the current one, and the top bar names the memory's tab",
              [t[1] for t in tabs[4]] == [None, None, "page", None] and phone.locator("#bar-title").inner_text() == "Inbox", str(tabs[4]))
        phone.click("#mob-needs")
        phone.wait_for_selector("#runs tr[data-run]")
        needs_at = phone.evaluate("""() => { const h = document.getElementById('needs-title').getBoundingClientRect();
            return [document.activeElement.id, Math.round(h.top) >= 48, h.bottom <= innerHeight - 56, location.hash]; }""")
        check("the tab Needs you shows the home with its Needs you cards in view under the top bar, their heading focused",
              needs_at == ["needs-title", True, True, ""], str(needs_at))
        phone.click("#menu-open")
        check("the menu button opens the sidebar over the page and says so (aria-expanded)",
              phone.locator("#sidebar").is_visible() and phone.locator("#menu-open").get_attribute("aria-expanded") == "true"
              and phone.locator("#sidebar").evaluate("(s) => getComputedStyle(s).position") == "fixed")
        opened = phone.evaluate("""() => { const s = document.getElementById('sidebar').getBoundingClientRect(), scrim = document.getElementById('scrim');
            const r = scrim.getBoundingClientRect();
            return [Math.round(s.left), Math.round(s.top), Math.round(s.bottom) === innerHeight, scrim.checkVisibility(), [r.left, r.top, r.right, r.bottom].map(Math.round),
                    document.elementFromPoint(innerWidth - 10, innerHeight / 2) === scrim, document.activeElement.id]; }""")
        check("... as a drawer down the whole window's left, over a scrim covering the rest, the focus on its first target (the search)",
              opened == [0, 0, True, True, [0, 0, 390, 800], True, "search"], str(opened))
        held = []
        for _ in range(12):
            phone.keyboard.press("Tab")
            held.append(phone.evaluate("document.getElementById('sidebar').contains(document.activeElement)"))
        phone.keyboard.press("Shift+Tab")
        phone.locator("#search").focus()
        phone.keyboard.press("Shift+Tab")
        last = phone.evaluate("document.getElementById('sidebar').contains(document.activeElement) && document.activeElement !== document.getElementById('search')")
        check("... the focus held in it: Tab goes round its targets, Shift+Tab from the first lands on its last", all(held) and last, str(held))
        phone.keyboard.press("Escape")
        check("... Escape closes it, the scrim gone, the focus back on the menu button",
              phone.locator("#sidebar").is_hidden() and phone.locator("#scrim").is_hidden()
              and phone.evaluate("document.activeElement.id") == "menu-open" and phone.locator("#menu-open").get_attribute("aria-expanded") == "false")
        phone.click("#menu-open")
        phone.mouse.click(370, 400)
        check("... and so does a tap on the scrim", phone.locator("#sidebar").is_hidden() and phone.evaluate("document.activeElement.id") == "menu-open")
        phone.click("#menu-open")
        foot = phone.evaluate("""() => { const s = document.getElementById('sidebar').getBoundingClientRect(), v = document.querySelector('#sidebar .side-views');
            const r = v.getBoundingClientRect();
            return [v.getAttribute('aria-label'), [...v.querySelectorAll('a')].map((a) => [a.textContent, a.getAttribute('href'), a.querySelector(':scope > svg.icon') !== null]),
                    Math.round(s.bottom - r.bottom)]; }""")
        check("the drawer holds Skills at its foot (the bottom tabs stay Runs, Needs you, Memory, Theme), an icon before its name",
              foot == ["More views", [["Skills", "#skills", True]], 0], str(foot))
        phone.click("#side-skills")
        phone.wait_for_selector("#skills tr[data-skill]")
        tabs = phone.evaluate(TABS)
        check("... choosing it: the skills shown, the drawer closed, Skills the current view there, the top bar naming it, the title focused",
              phone.locator("#sidebar").is_hidden() and phone.locator("#side-skills").get_attribute("aria-current") == "page"
              and [t[1] for t in tabs[4]] == [None, None, None, None] and phone.locator("#bar-title").inner_text() == "Imported"
              and phone.evaluate("document.activeElement.matches('#skills h2')"), str(tabs[4]))
        phone.click("#menu-open")
        chosen = phone.locator("#sidebar a.side-run").first
        chosen_id = chosen.get_attribute("href")
        chosen.click()
        phone.wait_for_selector("#stage:not([hidden])")
        check("... and choosing a run in it: the run shown, the drawer closed, the focus back on the menu button",
              phone.evaluate("location.hash").startswith(chosen_id + "&") and phone.locator("#sidebar").is_hidden() and phone.evaluate("document.activeElement.id") == "menu-open",
              f"{phone.evaluate("location.hash")} {chosen_id}")
        phone.goto(f"{base}/#run={run_id}&view=log")
        phone.wait_for_selector("#log li")
        room = phone.evaluate("document.querySelector('.app-body > main').getBoundingClientRect().width")
        phone.locator("#log li button").first.click()
        phone.wait_for_selector("#panel:not([hidden])")
        over = phone.evaluate("""() => { const p = document.getElementById('panel'), r = p.getBoundingClientRect();
            return [getComputedStyle(p).position, Math.round(r.left), Math.round(r.right), Math.round(r.bottom), innerHeight,
                    document.querySelector('.app-body > main').getBoundingClientRect().width]; }""")
        check("the right panel lies over the content, across the window above the bottom tabs, the content keeping its width",
              over[:4] == ["fixed", 0, 390, over[4] - 56] and over[5] == room, f"{over} {room}")
        phone.keyboard.press("Escape")
        phone.click("#mob-memory")
        phone.wait_for_selector("#memory li.point")
        phone.click("#search-open")
        phone.wait_for_selector("#runs tr[data-run]")
        check("the top bar's search, from the memory, opens the sidebar on the runs' search field, focused",
              phone.evaluate("document.activeElement.id") == "search" and phone.locator("#search").is_visible())
        phone.keyboard.press("Escape")
        phone.click("#search-open")
        check("... and from the home, straight on that field", phone.evaluate("document.activeElement.id") == "search")
        phone.keyboard.press("Escape")
        phone.click("#mob-memory")
        phone.wait_for_selector("#memory li.point")
        phone.click("#menu-open")
        phone.locator("#sidebar .side-rule").first.click()
        phone.wait_for_selector("#rule-panel:not([hidden])")
        check("a rule opened from the memory's drawer closes it, the focus left on the rule's panel, not on the menu button",
              phone.locator("#sidebar").is_hidden() and phone.evaluate("document.getElementById('rule-panel').contains(document.activeElement)"))
        phone.keyboard.press("Escape")
        phone.click("#menu-open")
        phone.set_viewport_size({"width": 1280, "height": 800})
        phone.locator("#menu-open[aria-expanded=false]").wait_for(state="attached")   # the media change lands after the resize
        wide_again = phone.evaluate("[document.querySelector('.app').classList.contains('drawer-open'), document.getElementById('menu-open').getAttribute('aria-expanded')]")
        skills_wide = [phone.locator("#side-skills").is_hidden(), phone.locator("#to-skills").is_visible()]
        phone.set_viewport_size({"width": 390, "height": 800})
        check("the drawer closes once the window is wide again: no scrim, no focus held in the desktop sidebar",
              wide_again == [False, "false"] and phone.locator("#sidebar").is_hidden(), str(wide_again))
        check("... and on a wide window the drawer's Skills is left out, the rail holding it", skills_wide == [True, True], str(skills_wide))
        # every drawn target under 44 x 44: its id or class, its size; a link laid out inline (inside a sentence) aside, and a
        # minimap's phase (as wide as its share of the run) measured on its height only
        SMALL = """() => [...document.querySelectorAll('a[href], button, input, select, textarea, summary')].filter((e) => e.checkVisibility())
            .filter((e) => getComputedStyle(e).display !== 'inline').map((e) => { const r = e.getBoundingClientRect();
              return [e.id || e.className || e.tagName, Math.round(r.width), Math.round(r.height), e.matches('.phase')]; })
            .filter(([, w, h, phase]) => (w || h) && (h < 44 || (!phase && w < 44)))"""   # 0 x 0: inside a closed <details>, not drawn
        widths, small = {}, {}
        for name, url, ready in (("home", "/", "#runs tr[data-run]"), ("Story", f"/#run={run_id}", "#story .story-lines > li"),
                                 ("Lanes", f"/#run={run_id}&view=lanes", ".diagram .delegation"), ("Raw log", f"/#run={run_id}&view=log", "#log li"),
                                 ("Memory Inbox", "/#memory", "#memory li.point"), ("Memory Rules", "/#memory", "#memory li.point"),
                                 ("Skills", "/#skills", "#skills tr[data-skill]")):
            phone.goto(base + url)
            phone.wait_for_selector(ready, state="attached")
            if name == "Memory Rules":
                phone.click("#tab-rules")
            widths[name] = phone.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            small[name] = phone.evaluate(SMALL)
            if name == "home":
                phone.click("#menu-open")
                small["drawer"] = phone.evaluate(SMALL)
                phone.keyboard.press("Escape")
                phone.click("#mob-theme")
                small["theme menu"] = phone.evaluate(SMALL)
                phone.keyboard.press("Escape")
            if name == "Memory Inbox":
                rows = {}
                for scheme in ("dark", "light"):
                    phone.evaluate(f"document.documentElement.dataset.colorMode = {scheme!r}")
                    rows[scheme] = phone.evaluate(TRIAGE_ROW)
                phone.evaluate("document.documentElement.dataset.colorMode = 'dark'")
        check("at 390 px none of the seven screens scrolls sideways (home, Story, Lanes, Raw log, Memory Inbox and Rules, Skills)",
              all(w <= c for w, c in widths.values()), str(widths))
        check("... and every target on them, the drawer and the theme menu is at least 44 x 44 (a link inside a sentence aside;"
              " a minimap's phase, as wide as its share of the run, at least 44 high)",
              all(not found for found in small.values()), str({k: v for k, v in small.items() if v}))
        every = rows["dark"] + rows["light"]
        check("at 390 px, dark and light, every Inbox card's Accept, Reject, Later and Rephrase still share one height (44 px), top and bottom",
              *triage_aligned(every))
        check("... that height 44 px in every card, on cards whose meta line wraps", {b[3] for _, _, bs in every for b in bs} == {44}
              and any(w for _, w, _ in every), str(sorted({(k, w) for k, w, _ in every})))

        print("the components")
        parts = watch(browser.new_page(timezone_id=zone, viewport={"width": 1280, "height": 800}))
        # a token as the browser computes it for a property, through a probe, for comparing with an element's own value
        # every button of the page whose fill is the brand pink: none, pink marks attention only
        PINK = f"""() => {{ const pink = ({TOKEN})('--color-primary', 'backgroundColor');
            return [...document.querySelectorAll('button')].filter((b) => getComputedStyle(b).backgroundColor === pink).map((b) => b.id || b.className); }}"""
        pink = {}
        parts.goto(base + "/")
        parts.wait_for_selector(f'#runs tr[data-run="{live_id}"]')
        pink["home"] = parts.evaluate(PINK)
        sizes = parts.evaluate("""() => { const out = {};
            for (const cls of ['btn', 'btn btn-xs', 'btn btn-sm', 'btn btn-lg', 'btn btn-icon', 'btn btn-icon-xs', 'btn btn-icon-sm', 'btn btn-icon-lg']) {
              const b = document.createElement('button'); b.className = cls; b.textContent = 'x'; document.body.append(b);
              const s = getComputedStyle(b), r = b.getBoundingClientRect();
              out[cls] = [r.height, cls.includes('icon') ? r.width : null, s.borderTopLeftRadius, s.fontWeight]; b.remove(); }
            return out; }""")
        check("a button is 32 px high by default, 24 xs, 28 sm, 36 lg, an icon button as wide as it is high; 8 px corners, weight 500",
              sizes == {"btn": [32, None, "8px", "500"], "btn btn-xs": [24, None, "8px", "500"], "btn btn-sm": [28, None, "8px", "500"],
                        "btn btn-lg": [36, None, "8px", "500"], "btn btn-icon": [32, 32, "8px", "500"], "btn btn-icon-xs": [24, 24, "8px", "500"],
                        "btn btn-icon-sm": [28, 28, "8px", "500"], "btn btn-icon-lg": [36, 36, "8px", "500"]}, str(sizes))
        variants = parts.evaluate(f"""() => {{ const token = {TOKEN}; const out = {{}};
            for (const v of ['', 'btn-outline', 'btn-secondary', 'btn-ghost', 'btn-destructive', 'btn-link']) {{
              const b = document.createElement('button'); b.className = `btn ${{v}}`; b.textContent = 'x'; document.body.append(b);
              const s = getComputedStyle(b); out[v || 'default'] = [s.backgroundColor, s.color, s.borderTopColor]; b.remove(); }}
            return [out, {{ ink: token('--color-ink', 'backgroundColor'), surface: token('--color-surface'), body: token('--color-body'),
              outline: token('--outline-fill', 'backgroundColor'), edge: token('--outline-edge', 'borderTopColor'),
              card: token('--color-surface-card', 'backgroundColor'), danger: token('--color-danger'),
              fill: token('--danger-fill', 'backgroundColor'), link: token('--color-attention-ink'), none: 'rgba(0, 0, 0, 0)' }}]; }}""")
        got, t = variants
        check("its variants: default ink-filled with surface text, outline on its edge, secondary on the card fill, ghost bare, "
              "destructive the danger on its 20 % fill (dark), link in the attention ink",
              got["default"][:2] == [t["ink"], t["surface"]] and got["btn-outline"] == [t["outline"], t["body"], t["edge"]]
              and got["btn-secondary"][0] == t["card"] and got["btn-ghost"][:2] == [t["none"], t["body"]]
              and got["btn-destructive"][:2] == [t["fill"], t["danger"]] and got["btn-link"][:2] == [t["none"], t["link"]], f"{got} {t}")
        inert = parts.evaluate("""() => { const b = document.createElement('button'); b.className = 'btn'; b.disabled = true; b.textContent = 'x';
            let clicked = false; b.addEventListener('click', () => { clicked = true; }); document.body.append(b);
            const r = b.getBoundingClientRect(), s = getComputedStyle(b);
            document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.click();
            const out = [s.opacity, s.pointerEvents, clicked]; b.remove(); return out; }""")
        check("... and disabled, at half opacity and inert: a click on it reaches nothing", inert == ["0.5", "none", False], str(inert))
        row = parts.locator(f'tr[data-run="{live_id}"]')
        marks = row.evaluate(f"""(r) => {{ const token = {TOKEN}; const b = r.querySelector('.badge-status'), d = r.querySelector('.status-dot');
            const s = getComputedStyle(b), after = getComputedStyle(d, '::after'), before = getComputedStyle(d, '::before');
            const guard = r.querySelector('.guard'), g = getComputedStyle(guard);
            return {{ badge: [b.getBoundingClientRect().height, s.borderTopLeftRadius, s.fontSize, s.textTransform, s.letterSpacing,
                             s.fontFamily.startsWith('ui-monospace'), s.color === token('--color-success-ink'), b.textContent],
                     guard: [guard.getBoundingClientRect().height, g.fontSize, g.fontWeight, g.color === token('--color-error-ink')],
                     dot: [d.getBoundingClientRect().width, d.getBoundingClientRect().height, after.width, after.height, before.opacity,
                           after.opacity, d.getAttribute('aria-hidden'), d.classList.contains('dot-good'), getComputedStyle(d).animationName] }}; }}""")
        check("a run's state is a status badge, 20 px, 8 px corners, mono capitals 11 px tracked 0.02em, live in the success ink",
              marks["badge"] == [20, "8px", "11px", "uppercase", "0.22px", True, True, "live"], str(marks["badge"]))
        check("... a count beside it a 20 px badge of 12 px weight 500, refusals in the error ink",
              marks["guard"] == [20, "12px", "500", True], str(marks["guard"]))
        check("... and before it a status dot: a 12 px ring at 20 % around a 6 px dot at 70 %, the good tone and a pulse for a live run, "
              "hidden from assistive technology (the badge says the state)",
              marks["dot"] == [12, 12, "6px", "6px", "0.2", "0.7", "true", True, "pulse"], str(marks["dot"]))
        need = parts.locator("#runs .need").first.evaluate(f"""(c) => {{ const s = getComputedStyle(c);
            return [s.borderTopLeftRadius, s.boxShadow === ({TOKEN})('--shadow-card-edge', 'boxShadow'), s.backgroundColor === ({TOKEN})('--color-surface', 'backgroundColor')]; }}""")
        check("a card is the surface on its edge shadow, 12 px corners", need == ["12px", True, True], str(need))
        field = parts.locator("#search").evaluate(f"""(f) => {{ const s = getComputedStyle(f);
            return [f.getBoundingClientRect().height, s.borderTopLeftRadius, s.borderTopColor === ({TOKEN})('--edge', 'borderTopColor')]; }}""")
        check("the search is an input: 32 px, 8 px corners, edged to pass 3:1", field == [32, "8px", True], str(field))
        boxes = parts.evaluate("""() => { const host = document.createElement('div'); document.body.append(host);
            const make = (cls) => { const e = document.createElement('div'); e.className = cls; host.append(e); return e; };
            const row = make('panel-header-row'), empty = make('empty-state'), action = document.createElement('button');
            action.className = 'panel-action'; host.append(action);
            const out = [row.getBoundingClientRect().height, getComputedStyle(empty).padding, action.getBoundingClientRect().width,
                         action.getBoundingClientRect().height]; host.remove(); return out; }""")
        check("a panel header's row is 40 px, its icon action 28 x 28; an empty state is padded 16 px", boxes == [40, "16px", 28, 28], str(boxes))
        calm_parts = watch(browser.new_page(timezone_id=zone, viewport={"width": 1280, "height": 800}, reduced_motion="reduce"))
        calm_parts.goto(base + "/")
        calm_parts.wait_for_selector(f'#runs tr[data-run="{live_id}"] .status-dot')
        check("under reduced motion the live dot does not pulse",
              calm_parts.locator(f'tr[data-run="{live_id}"] .status-dot').evaluate("(d) => getComputedStyle(d).animationName") == "none")
        calm_parts.close()
        parts.goto(f"{base}/#run={run_id}")
        parts.wait_for_selector("#story .story-lines > li")
        pink["story"] = parts.evaluate(PINK)
        tabs = parts.locator("#tab-strip [role=tab]").evaluate_all(f"""(ts) => ts.map((t) => {{ const a = getComputedStyle(t, '::after');
            return [t.getAttribute('aria-selected'), a.height, a.opacity, a.backgroundColor === ({TOKEN})('--color-ink', 'backgroundColor'),
                    getComputedStyle(t).backgroundColor]; }})""")
        check("the tabs are labels, the selected one over a 2 px ink underline, none filled",
              tabs == [["true", "2px", "1", True, "rgba(0, 0, 0, 0)"], ["false", "2px", "0", True, "rgba(0, 0, 0, 0)"],
                       ["false", "2px", "0", True, "rgba(0, 0, 0, 0)"]], str(tabs))
        parts.keyboard.press("Shift")   # a key last, so the focus below is a keyboard one (:focus-visible)
        parts.locator("#choose").focus()
        ring = parts.locator("#choose").evaluate(f"""(b) => {{ const s = getComputedStyle(b);
            return [b.matches(':focus-visible'), s.outlineStyle, s.outlineColor === ({TOKEN})('--focus', 'outlineColor')]; }}""")
        check("a button focused from the keyboard shows the focus ring", ring == [True, "solid", True], str(ring))
        parts.goto(f"{base}/#run={run_id}&view=lanes")
        parts.wait_for_selector(".diagram .delegation", state="attached")
        pink["lanes"] = parts.evaluate(PINK)
        parts.locator("#play").hover()
        hovered = parts.locator("#play").evaluate(f"""async (b) => {{
            await Promise.all(b.getAnimations().map((a) => a.finished.catch(() => null)));   // its colour transition
            return getComputedStyle(b).backgroundColor === ({TOKEN})('--ink-hover', 'backgroundColor'); }}""")
        tip = parts.locator("#tooltip")
        shown = tip.evaluate(f"""(t) => {{ const s = getComputedStyle(t), token = {TOKEN};
            return [t.checkVisibility(), t.getAttribute('role'), t.textContent, document.getElementById('play').getAttribute('aria-describedby'),
                    s.backgroundColor === token('--color-ink', 'backgroundColor'), s.color === token('--color-surface'), s.fontSize,
                    s.borderTopLeftRadius, t.getBoundingClientRect().bottom <= document.getElementById('play').getBoundingClientRect().top]; }}""")
        check("hovered, the default button lightens to 85 % ink, and its tooltip shows above it: ink, surface text, 12 px, 8 px corners, "
              "describing it", hovered and shown == [True, "tooltip", "Play or pause (Space)", "tooltip", True, True, "12px", "8px", True], str(shown))
        parts.keyboard.press("Escape")
        check("... Escape dismisses it", tip.is_hidden() and parts.locator("#play").get_attribute("aria-describedby") is None)
        parts.mouse.move(0, 0)
        parts.keyboard.press("Shift")
        parts.locator("#zoom-fit").focus()
        focused = [tip.is_visible(), tip.text_content()]
        parts.locator("#zoom-fit").blur()
        check("a tooltip shows on keyboard focus too, and goes with the focus",
              focused == [True, "Fit the whole run (0)"] and tip.is_hidden(), str(focused))
        parts.locator("#zoom-fit").hover()
        hovered = tip.is_visible()
        parts.locator("#zoom-fit").click()
        check("... and pressing its control dismisses it, so the next Escape is the page's", hovered and tip.is_hidden(), f"shown on hover: {hovered}")
        parts.mouse.move(0, 0)
        parts.goto(base + "/#memory")
        parts.wait_for_selector("#memory li.point")
        pink["memory"] = parts.evaluate(PINK)
        check("no button is filled with the brand pink, on the home, Story, the lanes and the memory",
              pink == {"home": [], "story": [], "lanes": [], "memory": []}, str(pink))
        parts.close()

        print("the theme, the icon")
        themed = watch(browser.new_page(timezone_id=zone, viewport={"width": 1280, "height": 800}, color_scheme="light"))
        # the mode the page holds when its <body> is parsed, before anything of it is painted: a flash would show there
        themed.add_init_script("""new MutationObserver((_, seen) => { if (document.body) {
            window.modeAtBody = document.documentElement.dataset.colorMode ?? null; seen.disconnect(); } })
            .observe(document, { childList: true, subtree: true })""")
        themed.goto(base + "/")
        themed.wait_for_selector("#runs .need")
        button, menu = themed.locator("#theme-button"), themed.locator("#theme-menu")
        checked = lambda: menu.locator("[role=menuitemradio][aria-checked=true]").evaluate_all("(is) => is.map((i) => i.dataset.choice)")

        def colours():
            """The computed colours the reader reads: page, card, body text, soft text, accent, signal; and what marks a
            control: the search field's edge, the chosen chip, the focus ring. Each one painted on a 1 px canvas over
            what it sits on, as [r, g, b] (oklch() and an alpha are what the tokens hold): a text or a mark over the
            page ("bg") and over a card ("card"); and "canvas", the --color-canvas token itself."""
            return themed.evaluate("""async () => {   // once the colours a mode change transitions have landed
                await Promise.all(document.getAnimations().filter((a) => a instanceof CSSTransition).map((a) => a.finished.catch(() => null)));
                const css = (sel, prop) => getComputedStyle(document.querySelector(sel))[prop];
                const probe = document.createElement('i'); document.body.append(probe);
                probe.style.color = 'var(--color-canvas)'; const canvas = getComputedStyle(probe).color;
                probe.style.color = 'var(--color-attention-ink)'; const accent = getComputedStyle(probe).color; probe.remove();
                const paint = (...cs) => { const x = document.createElement('canvas').getContext('2d');
                    x.canvas.width = x.canvas.height = 1;
                    for (const c of cs) { x.fillStyle = c; x.fillRect(0, 0, 1, 1); }
                    return [...x.getImageData(0, 0, 1, 1).data.slice(0, 3)]; };
                const field = document.querySelector('#search');
                field.focus();
                const ring = css('#search', 'outlineColor');
                field.blur();
                const under = { bg: css('body', 'backgroundColor'), card: css('.need', 'backgroundColor') };
                const over = { ink: css('body', 'color'), soft: css('.kpis dt', 'color'), accent,
                               signal: css('.need[data-need=stopped] .need-label', 'color'), edge: css('#search', 'borderTopColor'),
                               chip: css('.chip[aria-pressed=true]', 'backgroundColor'), ring };
                const out = { canvas: paint(canvas), bg: paint(under.bg), card: paint(under.bg, under.card), css: { ...under, canvas } };
                for (const [k, c] of Object.entries(over)) { out[k] = { bg: paint(under.bg, c), card: paint(under.bg, under.card, c) }; }
                return out;
            }""")

        def ratio(a, b):
            lum = lambda rgb: sum(w * (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
                                  for w, v in zip((0.2126, 0.7152, 0.0722), (x / 255 for x in rgb)))
            hi, lo = sorted((lum(a), lum(b)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)

        def readable(c):
            got = {f"{t} on {g}": round(ratio(c[t][g], c[g]), 2) for t in ("ink", "soft", "accent", "signal") for g in ("bg", "card")}
            return all(v >= 4.5 for v in got.values()), str(got)

        def marked(c):   # WCAG 1.4.11: what tells a control apart passes 3:1 against what is next to it
            got = {f"{t} on {g}": round(ratio(c[t][g], c[g]), 2) for t in ("edge", "chip", "ring") for g in ("bg", "card")}
            return all(v >= 3 for v in got.values()), str(got)

        def page_is(c, mode):   # the page is the --color-canvas token, dark (or light) by its luminance
            lum = ratio(c["bg"], [0, 0, 0])
            return c["css"]["bg"] == c["css"]["canvas"] and c["bg"] == c["canvas"] and (lum < 3 if mode == "dark" else lum > 15)

        def mode():   # the resolved mode, the one before the first paint, and whether the previous data-theme is set
            return themed.evaluate("""() => [document.documentElement.dataset.colorMode, window.modeAtBody,
                document.documentElement.hasAttribute('data-theme')]""")

        def reload():
            themed.reload()
            themed.wait_for_selector("#runs .need")

        dark = colours()
        check("with nothing stored the page is dark from its first paint, even when the system asks for light",
              mode() == ["dark", "dark", False] and page_is(dark, "dark") and checked() == ["dark"], f'{mode()} {dark["css"]}')
        themed.emulate_media(color_scheme="dark")
        reload()
        check("... and when it asks for dark", mode() == ["dark", "dark", False] and page_is(colours(), "dark"), str(mode()))
        themed.emulate_media(color_scheme="light")
        check("dark: body text, soft text, accent and signal pass 4.5:1 on the page and on a card", *readable(dark))
        check("dark: the search field's edge, the chosen chip and the focus ring pass 3:1 on the page and on a card", *marked(dark))
        check("the signal is not the accent", dark["signal"]["bg"] != dark["accent"]["bg"])
        check("the window bar opens on the wordmark, plain text; no image in the page",
              themed.locator(".window-bar > :first-child").evaluate("(e) => e.matches('a.wordmark') && e.textContent === 'adorno' && !e.children.length")
              and themed.locator("img").count() == 0)
        check("... and the page's icon is empty data, so the browser asks for none", themed.evaluate(
            "[...document.querySelectorAll('link[rel=icon]')].map((l) => l.getAttribute('href'))") == ["data:,"])
        check("the old two-state theme button is gone", themed.locator("#theme, [aria-pressed]#theme-button").count() == 0)
        foot = themed.evaluate("""() => { const b = document.getElementById('theme-button'), rail = document.querySelector('.app-rail');
            return [b.getAttribute('aria-label'), b.getAttribute('aria-haspopup'), b.getAttribute('aria-expanded'), b.getAttribute('aria-controls'),
                    b.closest('.app-rail') === rail, Math.round(rail.getBoundingClientRect().bottom - b.getBoundingClientRect().bottom),
                    b.querySelector(':scope > svg.icon')?.getAttribute('width')]; }""")
        check("the theme is the rail's last button, at its foot: a menu button named Theme, closed, its icon 18 px",
              foot == ["Theme", "menu", "false", "theme-menu", True, 12, "18"], str(foot))
        button.focus()
        themed.keyboard.press("Enter")
        opened = themed.evaluate("""() => { const m = document.getElementById('theme-menu');
            return [m.checkVisibility(), m.getAttribute('role'), document.getElementById('theme-button').getAttribute('aria-expanded'),
                    [...m.children].map((i) => [i.getAttribute('role'), i.textContent, i.querySelector('svg.icon')?.getAttribute('width'),
                                                i.getAttribute('aria-checked')]),
                    document.activeElement.dataset.choice]; }""")
        check("Enter opens its menu: System, Light, Dark as menuitemradio with their 16 px icons, the current one checked and focused",
              opened == [True, "menu", "true", [["menuitemradio", "System", "16", "false"], ["menuitemradio", "Light", "16", "false"],
                                                ["menuitemradio", "Dark", "16", "true"]], "dark"], str(opened))
        moved = []
        for key in ("ArrowDown", "ArrowDown", "ArrowUp", "End", "Home"):
            themed.keyboard.press(key)
            moved.append(themed.evaluate("document.activeElement.dataset.choice"))
        check("... ↓ ↑ Home End move along it, round from the last to the first", moved == ["system", "light", "system", "dark", "system"], str(moved))
        themed.keyboard.press("Escape")
        check("... Escape closes it, the choice unchanged and the focus back on the button",
              menu.is_hidden() and button.get_attribute("aria-expanded") == "false" and checked() == ["dark"]
              and themed.evaluate("document.activeElement.id") == "theme-button", str(checked()))
        button.click()
        themed.locator("#runs h2").first.click()
        check("... and a click elsewhere closes it", menu.is_hidden() and button.get_attribute("aria-expanded") == "false")
        button.focus()
        themed.keyboard.press("Enter")
        themed.keyboard.press("ArrowUp")
        themed.keyboard.press("Enter")
        back = themed.evaluate("document.activeElement.id")   # before colours(), which focuses the search
        light = colours()
        check("Light chosen from the menu by keyboard turns the page light: Light checked, the menu closed, the focus back on the button",
              mode()[0] == "light" and not mode()[2] and page_is(light, "light") and checked() == ["light"] and menu.is_hidden()
              and back == "theme-button", f'{back} {light["css"]}')
        check("light: body text, soft text, accent and signal pass 4.5:1 on the page and on a card", *readable(light))
        check("light: the search field's edge, the chosen chip and the focus ring pass 3:1 on the page and on a card", *marked(light))
        themed.screenshot(path=os.path.join(os.path.dirname(shot), "viewer-home-light.png"), full_page=True)
        reload()
        check("the choice survives a reload, light from the first paint",
              mode() == ["light", "light", False] and page_is(colours(), "light") and checked() == ["light"], str(mode()))
        button.focus()
        themed.keyboard.press("Space")
        themed.keyboard.press("ArrowDown")
        themed.keyboard.press("Space")
        reload()
        check("... and so does going back to dark, under a light system",
              themed.evaluate("localStorage.getItem('adorno-viewer-theme')") == "dark" and mode() == ["dark", "dark", False]
              and page_is(colours(), "dark") and checked() == ["dark"], str(mode()))
        themed.evaluate("localStorage.setItem('adorno-viewer-theme', 'light')")   # what the previous viewer stored
        themed.emulate_media(color_scheme="dark")
        reload()
        check("a 'light' stored by the previous viewer is honoured, under a dark system",
              mode() == ["light", "light", False] and page_is(colours(), "light"), str(mode()))
        button.focus()
        themed.keyboard.press("Enter")
        themed.keyboard.press("Home")
        themed.keyboard.press("Enter")
        check("System chosen from the menu is stored as 'system', and checked",
              themed.evaluate("localStorage.getItem('adorno-viewer-theme')") == "system" and checked() == ["system"], str(checked()))
        reload()
        followed = [mode()[:2]]
        themed.emulate_media(color_scheme="light")
        followed.append(retried(lambda: expect(themed.locator("html")).to_have_attribute("data-color-mode", "light"))[0])
        followed.append(page_is(colours(), "light"))
        themed.emulate_media(color_scheme="dark")
        followed.append(retried(lambda: expect(themed.locator("html")).to_have_attribute("data-color-mode", "dark"))[0])
        followed.append(page_is(colours(), "dark") and not mode()[2])
        check("'system' follows the OS: dark under dark, then light and dark again live, without a reload",
              followed == [["dark", "dark"], True, True, True, True], str(followed))
        themed.emulate_media(color_scheme="light")
        reload()
        check("... and from the first paint under light", mode() == ["light", "light", False], str(mode()))
        themed.evaluate("localStorage.setItem('adorno-viewer-theme', 'banana')")
        reload()
        check("any other stored value gives the dark mode, Dark checked in the menu",
              mode() == ["dark", "dark", False] and page_is(colours(), "dark") and checked() == ["dark"], f'{mode()} {colours()["css"]}')

        print("the pink marks: 3:1 on what they are drawn over, in dark and in light (WCAG 1.4.11, spec criterion 36)")
        for mode in ("dark", "light"):
            marks = browser.new_context(timezone_id=zone, viewport={"width": 1280, "height": 800}, device_scale_factor=4)
            if mode == "light":
                marks.add_init_script("localStorage.setItem('adorno-viewer-theme', 'light')")
            p = watch(marks.new_page())
            p.goto(f"{base}/#run={run_id}&view=lanes")
            p.wait_for_selector(".diagram .mark .tool", state="attached")
            # each pink part as [its colour, the backgrounds under it from the page down], painted on a 1 px canvas
            # (the current mark's stroke read on a tool call made current for the measure)
            painted = p.evaluate("""() => { const paint = (...cs) => { const x = document.createElement('canvas').getContext('2d');
                    x.canvas.width = x.canvas.height = 1;
                    for (const c of cs) { x.fillStyle = c; x.fillRect(0, 0, 1, 1); }
                    return [...x.getImageData(0, 0, 1, 1).data.slice(0, 3)]; };
                const under = (e) => { const bs = []; for (let a = e.parentElement; a; a = a.parentElement) bs.unshift(getComputedStyle(a).backgroundColor); return bs; };
                const tool = document.querySelector('.diagram .mark .tool'); tool.closest('.mark').classList.add('current');
                const parts = { playhead: ['.diagram .playhead', 'stroke'], 'last round': ['.diagram .round.last', 'stroke'],
                    'guard shaft': ['.diagram :is(.t-guard, .t-checkpoint, .t-answer):not(.refused) .shaft', 'stroke'],
                    'guard tip': ['.diagram :is(.t-guard, .t-checkpoint, .t-answer):not(.refused) .tip', 'fill'],
                    'checkpoint disc': ['.diagram .disc', 'fill'], 'current mark': ['.diagram .mark.current .tool', 'stroke'],
                    'rail dot': ['#to-runs .app-rail-dot', 'backgroundColor'] };
                const out = {};
                for (const [name, [sel, prop]] of Object.entries(parts)) {
                    const e = document.querySelector(sel);
                    out[name] = e ? [paint(...under(e), getComputedStyle(e)[prop]), paint(...under(e))] : null; }
                tool.closest('.mark').classList.remove('current');
                return [document.documentElement.dataset.colorMode, out]; }""")
            got = {name: round(ratio(*pair), 2) if pair else None for name, pair in painted[1].items()}
            check(f"{mode}: the playhead, the last round, a guard's (or checkpoint's, answer's) shaft and tip, a checkpoint, the current mark and the rail's dot pass 3:1",
                  painted[0] == mode and all(v is not None and v >= 3 for v in got.values()), f"drawn in {painted[0]}; {got}")
            # the current ring is its 2 px stroke whole on a model turn, a merged tick and a message, as on a tool call: no
            # fill painted over its inner half
            orders = p.evaluate("""() => Object.fromEntries(['.tool', '.turn', '.many', '.said'].map((sel) => {
                const e = document.querySelector(`.diagram .mark ${sel}`); if (!e) return [sel, null];
                e.closest('.mark').classList.add('current'); const o = getComputedStyle(e).paintOrder;
                e.closest('.mark').classList.remove('current'); return [sel, o]; }))""")
            check(f"{mode}: ... the current mark's ring drawn over its fill on every shape", orders[".turn"] and all(v in ("normal", None) for v in orders.values()), str(orders))
            # over a delegation's bar: one bar stretched under the whole drawing, the labels, the gaps and the other
            # marks hidden, then each part as the browser paints it, 4 device px for one: its colour against what
            # touches it (the pixels 3 device px away from it; a colour counts from a tenth of them), read from a
            # screenshot decoded on a blank page
            over, reader = {}, marks.new_page()
            # [name, selector, the property that paints it, where it is read in its box: its middle, the playhead in the
            # ruler, the round on its top edge]
            middle = [0.5, 0, 0.5, 0]
            for name, sel, prop, at in (("playhead", ".playhead", "stroke", [0.5, 0, 0, 8]), ("last round", ".round.last", "stroke", [0.5, 0, 0, 0]),
                                        ("arrow shaft", ":is(.t-guard, .t-checkpoint, .t-answer):not(.refused) .shaft", "stroke", middle),
                                        ("arrow tip", ":is(.t-checkpoint, .t-answer) .tip", "fill", middle), ("checkpoint disc", ".disc", "fill", middle),
                                        ("current mark", ".mark .tool", "stroke", middle),
                                        # the ink marks: an exchange's shaft and tip, a model turn, a tick
                                        ("ink shaft", ".mark.arrow:not(.t-guard, .t-checkpoint, .t-answer, .refused) .shaft", "stroke", middle),
                                        ("ink tip", ".mark.arrow:not(.t-guard, .t-checkpoint, .t-answer, .refused) .tip", "fill", middle),
                                        ("turn", ".turn", "fill", middle), ("tick", ".tick-line", "stroke", middle),
                                        # a round's box that is not the last, on its left edge
                                        ("round", ".round:not(.last)", "stroke", [0, 0, 0.5, 0]),
                                        # the spawn's tip at the start of the bar drawn first, on that bar as drawn, its label shown
                                        ("spawn tip, labelled", "labelled", "fill", middle)):
                spot = p.evaluate("""async ([sel, prop, at, current]) => {
                    const frame = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
                    const labelled = sel === 'labelled';
                    // each bar's start as drawn, before a measure stretched it; the labelled measure on the bar drawn first
                    const bars = [...document.querySelectorAll('.diagram .delegation')];
                    for (const g of bars) g.querySelector('.agent-bar').dataset.x ??= g.querySelector('.agent-bar').getAttribute('x');
                    const drawnAt = (g) => +g.querySelector('.agent-bar').dataset.x;
                    const first = labelled ? bars.reduce((a, g) => (drawnAt(g) < drawnAt(a) ? g : a)) : bars[0], start = drawnAt(first);
                    const find = () => labelled
                        ? document.querySelector(`.diagram .bar-label[data-lane="${first.dataset.lane}"]`)
                          && [...document.querySelectorAll('.diagram .t-agent-spawn .tip')].find((t) => Math.abs(+t.getAttribute('points').split(/[ ,]/)[0] - start) < 0.5)
                        : document.querySelector(`.diagram ${sel}`);
                    if (!find()) return null;
                    find().scrollIntoView({ block: 'center', inline: 'center' });
                    await frame();   // the scroll draws the marks again
                    if (!labelled) for (const [k, v] of Object.entries({ x: 0, y: 0, width: 100000, height: 100000 })) first.querySelector('.agent-bar').setAttribute(k, v);
                    first.parentNode.append(first);   // over the lanes' rules and lifelines
                    const e = find();
                    for (const other of document.querySelectorAll('.diagram :is(.gaps, .labels, .round-label, .mark)')) {
                        other.style.visibility = other.contains(e) || (labelled && other.matches('.labels')) ? '' : 'hidden'; }
                    if (current) e.closest('.mark').classList.add('current');
                    await new Promise((done) => setTimeout(done, 400));   // the marks' fade and the shafts' draw-in (viewer.css)
                    const x = document.createElement('canvas').getContext('2d');
                    x.canvas.width = x.canvas.height = 1; x.fillStyle = getComputedStyle(e)[prop]; x.fillRect(0, 0, 1, 1);
                    const r = e.getBoundingClientRect();
                    return { rgb: [...x.getImageData(0, 0, 1, 1).data.slice(0, 3)], x: r.left + at[0] * r.width + at[1], y: r.top + at[2] * r.height + at[3] }; }""",
                                  [sel, prop, at, name == "current mark"])
                if not spot:
                    over[name] = None
                    continue
                p.mouse.move(0, 0)
                shot_png = p.screenshot(clip={"x": spot["x"] - 7, "y": spot["y"] - 7, "width": 14, "height": 14})
                near = reader.evaluate("""async ([png, rgb]) => {
                    const image = await createImageBitmap(new Blob([Uint8Array.from(atob(png), (c) => c.charCodeAt(0))], { type: 'image/png' }));
                    const x = document.createElement('canvas').getContext('2d', { colorSpace: 'srgb' }), w = image.width, h = image.height;
                    x.canvas.width = w; x.canvas.height = h; x.drawImage(image, 0, 0);
                    const d = x.getImageData(0, 0, w, h).data;
                    const mark = (i, j) => i >= 0 && j >= 0 && i < w && j < h && rgb.every((v, k) => Math.abs(d[4 * (j * w + i) + k] - v) <= 2);
                    const within = (i, j, n) => { for (let a = -n; a <= n; a++) for (let b = -n; b <= n; b++) if (mark(i + a, j + b)) return true; return false; };
                    const seen = {}; let total = 0;
                    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
                        if (!within(i, j, 3) || within(i, j, 2)) continue;
                        const key = [...d.slice(4 * (j * w + i), 4 * (j * w + i) + 3)].join(',');
                        seen[key] = (seen[key] || 0) + 1; total++; }
                    return Object.entries(seen).filter(([, n]) => n >= total / 10).map(([key]) => key.split(',').map(Number)); }""",
                                       [base64.b64encode(shot_png).decode(), spot["rgb"]])
                over[name] = round(min(ratio(spot["rgb"], c) for c in near), 2) if near else None
            check(f"{mode}: ... and 3:1 too against what touches them where they cross a delegation's bar",
                  all(v is not None and v >= 3 for v in over.values()), str(over))
            marks.close()

        print("accessibility: axe on every screen, in dark and in light (spec criterion 36)")

        def lanes_inspector(p):   # by the keyboard: at 390 px the sticky lane heads cover the bars' start
            p.goto(f"{base}/#run={run_id}&view=lanes")
            p.locator(f'.diagram button.head[data-lane="{planner_lane["id"]}"]').focus()
            p.keyboard.press("Enter")
            p.wait_for_selector('#panel[data-shows="delegation"]:not([hidden]) .panel-header')

        def picker(p):
            p.goto(f"{base}/#run={run_id}")
            p.wait_for_selector("#story .story-phase")
            p.click("#rail-compare")
            p.wait_for_selector("#picker:not([hidden])")

        def inbox_draft(p):
            p.goto(base + "/#memory")
            p.wait_for_selector("#memory li.point")
            if p.locator("#panel").is_hidden():
                p.click("#panel-toggle")
            p.wait_for_selector("#panel:not([hidden]) .decide-bar")

        def rule_panel(p):   # the draft as the width leaves it at rest: docked at 1280, closed at 390 (it would lie over the tabs)
            p.goto(base + "/#memory")
            p.wait_for_selector("#memory li.point")
            if p.viewport_size["width"] >= 1100:
                p.wait_for_selector("#panel:not([hidden]) .decide-bar")
            p.click("#tab-rules")
            p.locator("#memory button.sq").first.click()
            p.wait_for_selector("#rule-panel:not([hidden])")

        def phone_home(p, then=None):
            p.goto(base + "/")
            p.wait_for_selector("#runs tr[data-run]")
            if then:
                p.click(then[0])
                p.wait_for_selector(then[1])

        def shown(route, drawn):
            def go(p):
                p.goto(base + route)
                p.wait_for_selector(drawn)
            return go

        screens = [("the home", 1280, shown("/", "#runs .day")),
                   ("Story", 1280, shown(f"/#run={run_id}", "#story .story-phase")),
                   ("Lanes, a delegation in the inspector", 1280, lanes_inspector),
                   ("the raw log", 1280, shown(f"/#run={run_id}&view=log", "#log li")),
                   ("Compare's picker", 1280, picker),
                   ("Compare, two runs", 1280, shown(f"/#run={run_id}&b={other_id}", ".delta tbody tr")),
                   ("the memory's Inbox, the draft docked", 1280, inbox_draft),
                   ("Rule health, a rule's panel open", 1280, rule_panel),
                   ("the imported skills", 1280, shown("/#skills", "#skills tr[data-skill]")),
                   ("390 px: the top bar and the bottom tabs", 390, phone_home),
                   ("390 px: Needs you", 390, lambda p: phone_home(p, ("#mob-needs", "#needs-title"))),
                   ("390 px: the drawer open", 390, lambda p: phone_home(p, ("#menu-open", "#sidebar:not([hidden])"))),
                   ("390 px: the memory", 390, shown("/#memory", "#memory li.point")),
                   ("390 px: Story", 390, shown(f"/#run={run_id}", "#story .story-phase")),
                   ("390 px: Lanes, a delegation in the inspector", 390, lanes_inspector),
                   ("390 px: the raw log", 390, shown(f"/#run={run_id}&view=log", "#log li")),
                   ("390 px: Rule health, a rule's panel open", 390, rule_panel),
                   ("390 px: the imported skills", 390, shown("/#skills", "#skills tr[data-skill]"))]
        for mode in ("dark", "light"):
            seen = browser.new_context(timezone_id=zone)
            if mode == "light":   # what the theme menu stores (viewer/theme.js); nothing stored is dark
                seen.add_init_script("localStorage.setItem('adorno-viewer-theme', 'light')")
            for name, width, reach in screens:
                p, own = watch(seen.new_page()), []
                p.on("console", lambda m: own.append(m.text) if m.type == "error" else None)
                p.on("pageerror", lambda e: own.append(str(e)))
                p.set_viewport_size({"width": width, "height": 800})
                reach(p)
                p.mouse.move(0, 0)
                drawn_in = p.evaluate("document.documentElement.dataset.colorMode")
                found = axe_violations(p)
                check(f"axe: no violation on {name}, {mode}", drawn_in == mode and not found,
                      f"drawn in {drawn_in}; " + "\n       ".join(found[:12]))
                check(f"... no error in its console, the content policy included", not own, "; ".join(own[:3]))
                unreached, unseen = keyboard_reach(p)
                check(f"... the keyboard reaches each of its controls, each focus visible",
                      not unreached and not unseen, f"not reached: {unreached[:6]}; focus not visible: {unseen[:6]}")
                if name == "the home" and mode == "dark":   # the check sees a violation when there is one
                    p.evaluate("document.body.append(Object.assign(document.createElement('button'), { className: 'axe-probe' }))")
                    check("... and axe names a violation put in the page (a button without a name)",
                          any(f.startswith("button-name .axe-probe") for f in axe_violations(p)))
                p.close()
            seen.close()
        calm = browser.new_context(timezone_id=zone, reduced_motion="reduce")
        for name, width, reach in screens:
            p = watch(calm.new_page())
            p.set_viewport_size({"width": width, "height": 800})
            reach(p)
            moving = p.evaluate(MOVING)
            check(f"under reduced motion nothing moves on {name}: no transition, no animation, no smooth scroll",
                  not moving, "; ".join(moving[:6]))
        calm.close()

        print("hygiene")
        check("no error in the console, the content policy included", not problems, "; ".join(problems[:3]))
        check("nothing was asked from another origin", not elsewhere, "; ".join(elsewhere[:3]))
        iconed = [m for m in methods if m.split("?")[0].endswith(("/icon.svg", "/favicon.ico"))]
        check("no page asked for /icon.svg nor /favicon.ico", methods and not iconed, "; ".join(iconed[:3]))
        sent = [m for m in methods if not m.startswith("GET ")]
        check("every request of the whole test was a GET: the page never sends anything (C24)", methods and not sent, "; ".join(sent[:3]))
        browser.close()
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


# --volume URL BIG_RUN: the screens on the big synthetic volume (tests/fixtures/journal/gen-volume.py, served by its
# own kit serve) at 1440x1000, the mockups' size (spec criterion 25).
VOLUME_VIEWPORT = {"width": 1440, "height": 1000}


def bare(bar):
    """A point of a delegation's bar no mark covers (the tool calls, the arrows are drawn over it), for click(position=)."""
    bar.scroll_into_view_if_needed()
    return bar.evaluate("""(g) => { const rect = g.querySelector('.agent-bar'), r = rect.getBoundingClientRect();
        for (let x = 4; x < r.width - 2; x += 2) for (const y of [4, r.height - 4])
          if (document.elementFromPoint(r.left + x, r.top + y) === rect) return { x, y };
        return null; }""")


def axe_violations(page):
    """What axe-core (axe-playwright-python, pinned above; every rule axe runs by default) finds in the page as drawn,
    one line per element: "rule-id selector: what failed", the measured values included (a contrast's ratio and colours)."""
    from axe_playwright_python.sync_playwright import Axe
    found = Axe().run(page).response["violations"]
    return [f'{v["id"]} {" ".join(map(str, n["target"]))}: {" ".join(n.get("failureSummary", "").split())}'
            for v in found for n in v["nodes"]]


# an element as a reader of a failure finds it: its tag, id or first class, and its name
DESCRIBE = """(e) => e === document.body || !e ? 'body' : e.tagName.toLowerCase() + (e.id ? '#' + e.id : e.classList[0] ? '.' + e.classList[0] : '')
    + ' "' + (e.getAttribute('aria-label') || e.textContent).trim().replace(/\\s+/g, ' ').slice(0, 40) + '"'"""

# what still moves: each element (or its ::before, ::after) drawn with a transition, a running animation or a smooth scroll
MOVING = f"""() => {{ const describe = {DESCRIBE}, moving = [];
    const timed = (durations) => durations.split(',').some((d) => parseFloat(d) > 0);
    for (const e of document.querySelectorAll('*')) {{
      if (!e.checkVisibility()) continue;
      for (const pseudo of [null, '::before', '::after']) {{
        const s = getComputedStyle(e, pseudo);
        if (s.transitionProperty !== 'none' && timed(s.transitionDuration)) moving.push(`${{describe(e)}}${{pseudo || ''}} transition ${{s.transitionProperty}} ${{s.transitionDuration}}`);
        if (s.animationName !== 'none' && timed(s.animationDuration) && s.animationPlayState === 'running') moving.push(`${{describe(e)}}${{pseudo || ''}} animation ${{s.animationName}}`);
      }}
      if (getComputedStyle(e).scrollBehavior === 'smooth') moving.push(`${{describe(e)}} scroll-behavior smooth`);
    }}
    return moving; }}"""


def keyboard_reach(page):
    """Tab from where the page left the focus, round the page and back: the controls shown that Tab never reached, and the
    ones it reached without a visible focus (an outline or a ring under :focus-visible). A control is anything focusable
    by Tab, shown and not inert (a roving tab list's other tabs, tabindex -1, are reached by the arrows, not by Tab). The
    open drawer holds the focus (its trap is checked at 390 px): its own controls are the ones to reach then."""
    controls = page.evaluate(f"""() => {{ const describe = {DESCRIBE};
        const scope = document.querySelector('.app.drawer-open #sidebar') || document;
        window.tabbable = [...scope.querySelectorAll('a[href], button, input, select, textarea, summary, [tabindex]')]
          .filter((e) => e.tabIndex >= 0 && !e.disabled && !e.closest('[inert]') && e.checkVisibility({{ visibilityProperty: true }}));
        return window.tabbable.map(describe); }}""")
    reached, unseen = set(), []
    for _ in range(2 * len(controls) + 10):
        page.keyboard.press("Tab")
        at, shown, who = page.evaluate(f"""() => {{ const a = document.activeElement, s = getComputedStyle(a);
            return [window.tabbable.indexOf(a), a.matches(':focus-visible') && ((s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0)
                    || s.boxShadow !== 'none'), ({DESCRIBE})(a)]; }}""")
        if at >= 0 and at not in reached:
            reached.add(at)
            if not shown:
                unseen.append(who)
        if len(reached) == len(controls):
            break
    return [c for i, c in enumerate(controls) if i not in reached], unseen


def in_viewport(locator):
    """(ok, detail): the element is drawn whole inside the viewport, the page not scrolled."""
    if locator.count() == 0:
        return False, "not in the page"
    box, size = locator.first.bounding_box(), locator.page.viewport_size
    scrolled = locator.page.evaluate("[scrollX, scrollY]")
    ok = (box is not None and scrolled == [0, 0] and box["x"] >= 0 and box["y"] >= 0
          and box["x"] + box["width"] <= size["width"] and box["y"] + box["height"] <= size["height"])
    return ok, f"box {box}, scrolled {scrolled}, viewport {size}"


def volume_home(page, base):
    from playwright.sync_api import expect
    got, usage = api(base, "/api/runs"), api(base, "/api/usage")   # the volume's usage.json are all of today's runs
    now = datetime.fromisoformat(got["now"].replace("Z", "+00:00"))
    ago = lambda r: now - datetime.fromisoformat(r["last"]["t"].replace("Z", "+00:00"))
    silent = [r["id"] for r in got["runs"] if r["outcome"] == "open" and ago(r) > timedelta(hours=1) and sum(r["tokens"].values()) == 0]
    fresh = [r["id"] for r in got["runs"] if r["id"] in silent and ago(r) <= timedelta(days=7)]
    page.goto(base + "/")
    page.wait_for_selector("#runs .day")
    kpis = page.locator("#runs .kpis > div")
    ok, detail = True, ""
    try:
        expect(kpis).to_have_count(5)   # the cost card comes when /api/usage answers
    except AssertionError as e:
        ok, detail = False, str(e).strip().splitlines()[0]
    check("the home opens on the volume, today's day first",
          page.locator(".day-toggle").first.inner_text().startswith("Today") and page.locator("tr[data-run]").count() > 0)
    check("the sidebar's search is inside the viewport", *in_viewport(page.locator("#search")))
    since = now - timedelta(days=7)
    recent = [r for r in got["runs"] if r["start"] and datetime.fromisoformat(r["start"].replace("Z", "+00:00")) >= since]
    check("the sidebar draws the runs of the last 7 days only, the older ones counted under 'Older · N', drawn on demand",
          page.locator("#sidebar .side-run").count() == len(recent) < len(got["runs"])
          and page.locator("#sidebar .side-older").text_content() == f"Older · {len(got['runs']) - len(recent)}"
          and page.locator("#side-older").evaluate("(b) => b.hidden && !b.firstChild"), f"{page.locator('#sidebar .side-run').count()} {len(recent)}")
    check("the KPI row is inside the viewport", *in_viewport(page.locator("#runs .kpis")))
    check("the first run row of today is inside the viewport, without scrolling",
          *in_viewport(page.locator(".day").first.locator("tr[data-run]")))
    tops = kpis.evaluate_all("(ds) => ds.map((d) => Math.round(d.getBoundingClientRect().top))")
    cost = kpis.last
    check("five KPI cards in one row at 1440 px, the last today's ended runs' cost as GET /api/usage sums it",
          ok and len(tops) == 5 and len(set(tops)) == 1 and usage["runs"] == 10 and cost.locator("dt").text_content() == "spent today"
          and cost.locator("dd").first.text_content() == f"${usage['usd']:.2f}", f"{detail} {tops} {cost.text_content()} {usage['usd']}")
    today_runs = page.evaluate("""async () => {
        const { dayOf } = await import('/model.js');
        const got = await (await fetch('/api/runs')).json();
        const counts = {};
        for (const r of got.runs.filter((r) => r.start && dayOf(r.start) === dayOf(Date.parse(got.now)))) counts[r.workflow] = (counts[r.workflow] || 0) + 1;
        return counts;
    }""")
    chips = page.locator(".day.today .day-head .chip").evaluate_all("(cs) => cs.map((c) => [c.dataset.workflow, Number(c.querySelector('.count').textContent)])")
    check("the chips of the day sit on Today's line, 'all' first, then today's workflows most frequent first, with today's counts",
          chips[0] == ["", sum(today_runs.values())] and dict(chips[1:]) == today_runs
          and [n for _, n in chips[1:]] == sorted(today_runs.values(), reverse=True), f"{chips} {today_runs}")

    offset = 12 - datetime.now(timezone.utc).hour   # the page's zone (volume()): the bars' days are its days
    here = timezone(timedelta(hours=offset))
    days = [(now.astimezone(here) - timedelta(days=back)).date() for back in range(6, -1, -1)]
    sums = [sum(r["usd"] for r in got["runs"] if r["usd"] is not None
                and datetime.fromisoformat((r["end"] or r["start"]).replace("Z", "+00:00")).astimezone(here).date() == d) for d in days]
    try:
        expect(page.locator("#side-usage")).to_be_visible()
    except AssertionError:
        pass
    foot = page.evaluate("""() => [document.getElementById('side-usage').checkVisibility(), document.querySelector('#side-usage .side-usage-name').textContent,
        document.querySelector('#side-usage .side-usage-name > svg.icon') !== null, document.getElementById('side-spent').textContent,
        [...document.querySelectorAll('#side-bars > i')].map((i) => i.getBoundingClientRect().height),
        document.getElementById('side-bars').getBoundingClientRect().height]""")
    want = [max(1, foot[5] * v / max(sums)) for v in sums] if max(sums) else []
    check("the sidebar's foot: Usage, seven bars (each day's cost against the largest), and today's cost as GET /api/usage sums it",
          foot[:4] == [True, "Usage", True, f"${usage['usd']:.2f} today"] and len(foot[4]) == 7 and len(want) == 7
          and all(abs(a - b) <= 1 for a, b in zip(foot[4], want)), f"{foot} {sums}")

    print("  needs you, on the volume")
    need = lambda kind: page.locator(f'.need[data-need="{kind}"]')
    parts = page.locator(".need").evaluate_all(
        "(cs) => cs.map((c) => [c.dataset.need, ...['label', 'title', 'text'].map((p) => c.querySelector('.need-' + p).textContent.trim().length > 0), c.querySelectorAll('a, li').length])")
    check("three summary cards, each a label, a title and one sentence, no list of runs nor link",
          parts == [[k, True, True, True, 0] for k in ("stopped", "silent", "guard")], str(parts))
    check("the silent card counts the runs silent for at most 7 days, and offers the older ones apart",
          need("silent").locator(".need-label").text_content() == f"{len(fresh)} open, silent for 1 h +"
          and need("silent").locator(".older").text_content() == f"+ {len(silent) - len(fresh)} older" and len(silent) > len(fresh) > 0,
          need("silent").text_content())
    heights = page.evaluate("""async () => {
        const { renderHome } = await import('/home.js');
        const { liveness } = await import('/model.js');
        const got = await (await fetch('/api/runs')).json();
        const now = Date.parse(got.now);
        const many = got.runs.flatMap((r) => (liveness(r, now) === 'silent' ? Array.from({ length: 10 }, (_, i) => ({ ...r, id: `${r.id}-${i}` })) : [r]));
        const box = document.createElement('div');
        document.querySelector('#runs').append(box);   // in the home's column, as wide as its strip
        renderHome(box, many, now, { workflow: '', query: '', days: {} });
        const tenfold = box.querySelector('.needs').getBoundingClientRect().height;
        box.remove();
        return [document.querySelector('#runs .needs').getBoundingClientRect().height, tenfold, many.length];
    }""")
    check("the strip is as tall with 100+ silent runs as with ten times as many", heights[0] == heights[1] and heights[0] < 240, str(heights))
    shown = lambda: sorted(page.locator("tr[data-run]").evaluate_all("(rs) => rs.map((r) => r.dataset.run)"))
    before = page.locator("tr[data-run]").count()
    page.focus('.need[data-need="silent"] .need-press')
    page.keyboard.press("Enter")
    check("Enter on the silent card narrows the list to its runs, opens their days and moves the focus to the list",
          need("silent").locator(".need-press").get_attribute("aria-pressed") == "true" and shown() == sorted(fresh)
          and page.locator(".day-toggle[aria-expanded=false]").count() == 0
          and page.evaluate("document.activeElement.matches('#runs tr[data-run] a')"), f"{len(shown())} of {len(fresh)}")
    page.focus('.need[data-need="silent"] .older')
    page.keyboard.press("Enter")
    check("'+ N older' widens the list to every silent run",
          need("silent").locator(".older").get_attribute("aria-pressed") == "true" and shown() == sorted(silent), f"{len(shown())} of {len(silent)}")
    page.focus('.need[data-need="silent"] .need-press')
    page.keyboard.press("Enter")
    check("... and the card pressed again clears it: today open as before, every other day collapsed",
          need("silent").locator(".need-press").get_attribute("aria-pressed") == "false"
          and need("silent").locator(".older").get_attribute("aria-pressed") == "false"
          and page.locator("tr[data-run]").count() == before, str(page.locator("tr[data-run]").count()))

    print("  the cost card when /api/usage has no cost")

    def cards_with(answer):
        """The KPI cards drawn when /api/usage answers `answer` (a route handler), the page's errors, and the sidebar's
        foot (its text, None when left out)."""
        other = page.context.browser.new_page(viewport=VOLUME_VIEWPORT)
        errors = []
        other.on("pageerror", lambda e: errors.append(str(e)))
        other.route(lambda url: "/api/usage" in url, answer)
        other.goto(base + "/", wait_until="networkidle")   # /api/usage answered, the band filled or not
        cards = other.locator("#runs .kpis > div").evaluate_all("(ds) => ds.map((d) => d.innerText)")
        foot = other.locator("#side-usage").inner_text() if other.locator("#side-usage").is_visible() else None
        warning = other.locator("#runs .kpis details summary")
        if warning.count():   # folded: Enter on its summary unfolds it
            warning.focus()
            other.keyboard.press("Enter")
            cards = other.locator("#runs .kpis > div").evaluate_all("(ds) => ds.map((d) => d.innerText)")
        other.close()
        return cards, errors, foot

    failed, errors, failed_foot = cards_with(lambda route: route.abort())
    check("the request fails: four cards, no price, no error thrown", len(failed) == 4 and "$" not in "".join(failed) and not errors, f"{failed} {errors}")
    null, errors, null_foot = cards_with(lambda route: route.fulfill(json={**usage, "usd": None}))
    check("its usd is null (an unpriced model): four cards", len(null) == 4 and not errors, str(null))
    no_cost, errors, no_cost_foot = cards_with(lambda route: route.fulfill(json={**usage, "runs": 0, "usd": 0}))
    check("no run of the day recorded a usage (usd 0): four cards, never '$0'", len(no_cost) == 4 and "$" not in "".join(no_cost), str(no_cost))
    cent, errors, cent_foot = cards_with(lambda route: route.fulfill(json={**usage, "usd": 0.003}))
    check("a cost under half a cent reads '< $0.01', never '$0.00'", len(cent) == 5 and "< $0.01" in cent[4] and "$0.00" not in cent[4], str(cent))
    warned, errors, _ = cards_with(lambda route: route.fulfill(json={**usage, "warning": "Overlapping runs may include the same messages."}))
    check("a report's warning is on the card, folded, and Enter unfolds it", len(warned) == 5
          and "Overlapping runs may include the same messages." in warned[4], str(warned))
    check("the sidebar's foot is left out, never '$0', when the request fails, its usd is null or no run recorded a usage",
          [failed_foot, null_foot, no_cost_foot] == [None, None, None], str([failed_foot, null_foot, no_cost_foot]))
    check("... and under half a cent it reads '< $0.01 today'", (cent_foot or "").endswith("< $0.01 today"), str(cent_foot))
    held = []
    other = page.context.browser.new_page(viewport=VOLUME_VIEWPORT)
    other.route(lambda url: "/api/usage" in url, lambda route: held.append(route))
    other.goto(base + "/")
    other.wait_for_selector("#sidebar .side-run")
    for _ in range(50):
        if held:
            break
        other.wait_for_timeout(100)
    waiting = [len(held), other.locator("#runs .kpis > div").count(), other.locator("#side-usage").is_hidden()]
    held[0].fulfill(json=usage) if held else None
    try:
        expect(other.locator("#side-usage")).to_be_visible()
        expect(other.locator("#runs .kpis > div")).to_have_count(5)
        answered = True
    except AssertionError:
        answered = False
    other.close()
    check("the first paint waits for no usage: the runs, four cards and no foot drawn, then the card and the foot once /api/usage answers",
          waiting == [1, 4, True] and answered, f"{waiting} {answered}")


def volume_run(page, base, big):
    priced = next(r for r in api(base, "/api/runs")["runs"] if r["usd"] is not None)
    page.goto(f"{base}/#run={priced['id']}")
    page.wait_for_selector("#story .worked .worked-cost")
    cost = page.locator("#story .worked-cost").evaluate("""(c) => { const line = c.closest('summary').getBoundingClientRect();
        return [c.textContent, getComputedStyle(c).fontFamily.startsWith('ui-monospace'), Math.round(line.right - c.getBoundingClientRect().right)]; }""")
    check("a run with a cost: its 'Worked for …' line ends on it, in mono, at the right (spec criterion 18)",
          cost == [f"${priced['usd']:.2f}", True, 0] and priced["usd"] >= 0.01, str(cost))
    run = api(base, f"/api/runs/{big}")
    page.goto(f"{base}/#run={big}")
    page.wait_for_selector(f'#summary .when code:text-is("{big}")')   # the run opened before stays until this one is drawn
    page.wait_for_selector("#story .story-phase .story-lines > li")
    check("the 600-event run opens on Story, one section per marked phase",
          page.locator("#story .story-phase").count() >= 4, str(page.locator("#story .story-phase").count()))
    badge = page.locator("#crumbs a.badge")
    parts = page.evaluate(CRUMBS)
    check("the title bar: acme/app, its branch when the journal names one, '/', the title sentence, then the PR badge",
          parts == [["crumb", "acme/app"], *([["branch-chip", run["branch"]]] if run["branch"] else []), ["crumb", "/"],
                    ["crumb-title", "feature:build done, reviewed twice, PR #77 opened"], ["badge", "#77"]], str(parts))
    check("... the badge a link to the PR, opened apart with rel='noopener noreferrer'",
          badge.get_attribute("href") == run["pr"]["url"] and badge.get_attribute("rel") == "noopener noreferrer"
          and badge.get_attribute("target") == "_blank", str(badge.get_attribute("href")))
    what = page.evaluate(STATUS)[1]
    check("the status bar ends on the run's cost when it has one, never '$0'",
          what[-1] == (f"${run['usd']:.2f}" if run["usd"] is not None else what[-1]) and (run["usd"] is not None or "$" not in "".join(what)), str(what))
    check("the title sentence: done, reviewed twice, the PR its open_pr event names",
          page.locator("#summary h1").text_content() == "feature:build done, reviewed twice, PR #77 opened", page.locator("#summary h1").text_content())
    figures = page.locator("#summary .figures > div").evaluate_all(
        "(ds) => ds.map((d) => [d.querySelector('dt').textContent, d.querySelector('dd').textContent])")
    check("five figures beside it: duration, agents, tokens out, guard refusals, PR",
          figures == [["duration", clock(run["duration_ms"])], ["agents", str(sum(1 for lane in run["lanes"] if lane["kind"] == "agent"))],
                      ["tokens out", figure(run["totals"]["tokens"]["out"])], ["guard refusals", "10"], ["PR", "acme/app#77"]], str(figures))
    check("... the title, the figures and the Story switch inside the viewport",
          all(in_viewport(page.locator(s))[0] for s in ("#summary h1", "#summary .figures", "#tab-story")))
    lines = page.locator("#story .story-lines").evaluate_all(
        "(lists) => lists.map((ol) => [...ol.children].filter((li) => !/^\\+ ?\\d+ more/.test(li.textContent.trim())).length)")
    check("no Story phase holds more than 10 lines before its '+ N more' line", bool(lines) and max(lines) <= 10, f"lines per phase: {lines}")
    check("... its sections as the key moments tell them", page.locator("#story .story-phase").evaluate_all(DRAWN_STORY) == story_lines(run))
    check("... the minimap still marking every refusal",
          page.locator("#story .minimap .refusal-mark").count() == sum(1 for e in run["events"] if e["type"] == "guard" and e["d"].get("decision") == "deny") == 10)
    build = page.locator("#story .story-phase").nth(1)
    more = build.locator(".story-lines > .more button")
    check("Build, with its 10 refusals, ends on '+ N more (M tool calls)', named as it reads and where it goes",
          build.locator("h2 span").text_content() == "Build" and re.fullmatch(r"\+ \d+ more \(108 tool calls\)", more.text_content()) is not None
          and more.get_attribute("aria-label") == f"{more.text_content()}, in Lanes",
          more.text_content())
    more.focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#diagrams:not([hidden]) .diagram .rail button")
    seen = page.evaluate("(() => { const s = document.querySelector('.diagram .scroll'); return [s.scrollLeft, s.scrollLeft + s.clientWidth]; })()")
    phase = page.locator(".diagram .rail button").nth(1).evaluate("(b) => [b.offsetLeft, b.offsetLeft + b.offsetWidth]")
    check("... Enter on it opens Lanes (&view=lanes) zoomed on that phase, the focus on the lanes",
          "view=lanes" in page.url and page.get_attribute("#tab-lanes", "aria-selected") == "true"
          and all(abs(x - y) <= 2 for x, y in zip(seen, phase))
          and page.evaluate("document.activeElement === document.querySelector('.diagram .scroll')"), f"{page.url} {seen} {phase}")
    agents = [lane for lane in run["lanes"] if lane["kind"] == "agent"]
    bars = page.locator(".diagram .delegation").evaluate_all("(gs) => gs.map((g) => [g.dataset.lane, g.querySelector('title').textContent])")
    check("Lanes: one bar per delegation, named by its agent", len(bars) == len(agents) > 10
          and all(title.startswith(next(a["label"] for a in agents if a["id"] == lane)) for lane, title in bars), str(bars[:3]))
    titles = dict(bars)
    labels = page.locator(".diagram .bar-label").evaluate_all("(ts) => ts.map((t) => [t.dataset.lane, t.textContent])")
    check("... zoomed on Build, each bar's label its title, or cut with an ellipsis where it does not fit",
          labels and all(t == titles[i] or (t.endswith("…") and titles[i].startswith(t[:-1])) for i, t in labels), str(labels[:4]))
    panel = page.locator("#panel")
    card = page.evaluate("""() => { const p = document.querySelector('#panel');
        return [p.classList.contains('docked'), Math.round(p.getBoundingClientRect().width),
                p.getBoundingClientRect().left >= document.querySelector('#diagrams').getBoundingClientRect().right]; }""")
    facts = dict(panel.locator("dl").evaluate("(dl) => [...dl.querySelectorAll('dt')].map((t) => [t.textContent, t.nextElementSibling.textContent])"))
    check("... the inspector the 340 px right panel docked beside them, showing the run: workflow, mode, level, repos",
          panel.get_attribute("data-shows") == "run" and card == [True, 340, True]
          and facts == {"workflow": run["workflow"], "mode": run["mode"], "level": run["level"], "repos": ", ".join(run["repos"])}, f"{card} {facts}")
    page.click("#tab-story")
    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    check("... Story scrolled down, for the memory to open from", page.evaluate("scrollY") > 0)


def volume_memory(page, base):
    page.goto(base + "/#memory")   # a hash change from the run left scrolled down
    page.wait_for_selector("#memory-inbox")
    check("from a run scrolled down, the memory opens at its top", page.evaluate("scrollY") == 0, str(page.evaluate("scrollY")))
    check("the memory view opens on the 90 waiting points", page.locator("#memory-inbox").inner_text() == "90 points waiting",
          page.locator("#memory-inbox").inner_text())
    check("the 'Rule health' tab is inside the viewport", *in_viewport(page.get_by_role("tab", name="Rule health")))
    copy = page.get_by_role("button", name="Copy decisions")
    check("the draft's Copy decisions button, in the right panel, is inside the viewport", *in_viewport(copy))
    cols = page.evaluate("""() => { const main = document.querySelector('main'), room = main.clientWidth - 2 * parseFloat(getComputedStyle(main).paddingLeft);
        return [...[document.querySelector('#memory .inbox'), document.getElementById('memory-rules-panel')].map((s) =>
          [Math.round(s.getBoundingClientRect().width), s.checkVisibility()]), Math.round(Math.min(820, room))]; }""")
    check("the inbox on the content column's width (820 px at most, beside the draft's panel), the rules on their own tab, not beside it",
          cols == [[cols[2], True], [0, False], cols[2]], str(cols))
    page.evaluate("window.scrollTo(0, 3000)")
    held = page.evaluate("""() => { const b = document.querySelector('#panel .panel-in').getBoundingClientRect();
        const c = document.querySelector('#panel .decide-bar .copy').getBoundingClientRect();
        return [Math.round(scrollY), Math.round(b.top), c.top >= 0 && c.bottom <= innerHeight]; }""")
    check("... scrolled down, the draft's panel is held at the top, Copy decisions still in the viewport", held[0] > 0 and held[1] == 0 and held[2], str(held))
    page.evaluate("window.scrollTo(0, 0)")

    memory = api(base, "/api/memory")
    items = memory["candidates"]["items"]
    ordered = [c["key"] for c in items if c["ready"]] + [c["key"] for c in items if not c["ready"]]
    cards = page.locator("#memory li.point")
    keys = lambda: cards.evaluate_all("(cs) => cs.map((c) => c.dataset.key)")
    more = page.locator("#memory .show-more")
    check("20 cards drawn, the ready ones first, then 'Show N more' for the rest",
          keys() == ordered[:20] and ordered[:20] != [c["key"] for c in items][:20] and more.is_visible()
          and more.text_content() == f"Show {len(items) - 20} more", str(keys()[:3]))
    first = cards.first
    group = first.locator("[role=group]")
    check("a compact card: kind → target and its facts on one line, a title, the proposal, four toggles in a labelled group,"
          " no note field before a choice",
          group.get_attribute("aria-label") == f"Your choice for {ordered[0]}"
          and group.locator("button.verb").evaluate_all("(bs) => bs.map((b) => [b.value, b.getAttribute('aria-pressed')])")
          == [[v, "false"] for v in ("accept", "reject", "later", "rephrase")]
          and first.locator(".note-field").is_hidden() and first.locator("details:not([open])").count() == 1)
    first.locator("button.verb[value=later]").click()
    later = first.locator(".note-field").is_visible()
    first.locator("button.verb[value=accept]").click()
    check("... 'later' shows its note, 'accept' hides it again",
          later and first.locator(".note-field").is_hidden() and first.locator('button.verb[aria-pressed="true"]').text_content() == "Accept")
    page.click("#tab-rules")
    rows = page.locator("#memory tr[data-rule]")
    repo_rules = [r["id"] for r in memory["rules"] if r.get("kind") == "repository"]
    check("the rules table has a 'tag for --review' column, a labelled select in every profile rule's row and none on a repository rule",
          page.locator("#memory section[aria-labelledby=memory-rules] thead th").last.text_content() == "tag for --review"
          and rows.locator("td.tag select.tag[aria-label]").count() == rows.count() - len(repo_rules) == len(memory["rules"]) - len(repo_rules) > 0)
    tagged = page.locator("#memory tr[data-rule]:has(select.tag)").first
    rule = tagged.get_attribute("data-rule")
    tagged.locator("select.tag").select_option("obsolete")
    block = page.locator("#panel .preview textarea.decisions")
    check("the bar and the preview follow at once: two decisions, by verb and rule tag",
          page.locator("#panel .decide-bar .drafted").text_content() == "2 decisions drafted"
          and page.locator("#panel .decide-bar .by-verb").text_content() == "1 accept · 0 reject · 0 later · 0 rephrase · 1 rule tag"
          and block.input_value() == f"adorno-decisions v1\npoint {ordered[0]} accept\nrule {rule} obsolete\n", block.input_value())
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    copy.click()
    page.locator("#panel .decide-bar .copy", has_text="copied").wait_for()   # wait_for_function evaluates a string: the CSP refuses it
    check("Copy decisions copies the very text of the preview", page.evaluate("navigator.clipboard.readText()") == block.input_value())

    page.click("#tab-inbox")
    more.focus()
    page.keyboard.press("Enter")
    check("Enter on 'Show N more' draws the rest, the focus on the first card it drew",
          keys() == ordered and more.is_hidden()
          and page.evaluate(f"document.activeElement.closest('li.point')?.dataset.key") == ordered[20], str(len(keys())))
    kind = items[-1]["kind"]
    page.locator(f'#memory .chip[data-kind="{kind}"]').click()
    of_kind = [k for k in ordered if next(c for c in items if c["key"] == k)["kind"] == kind]
    check("a kind chip narrows every point of that kind, before the cap: not only the ones drawn first",
          keys() == of_kind[:20] and len([k for k in ordered[:20] if k in of_kind]) < min(len(of_kind), 20), str(len(keys())))
    page.evaluate("localStorage.removeItem('adorno-viewer-triage')")


def volume(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    base, big = argv
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return NO_BROWSER
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Error as e:
            print(f"no browser: {str(e).splitlines()[0]}", file=sys.stderr)
            return NO_BROWSER
        problems = []
        offset = 12 - datetime.now(timezone.utc).hour   # about noon, as in main(): gen-volume.py's today is that day
        page = browser.new_page(timezone_id=f"Etc/GMT{-offset:+d}", viewport=VOLUME_VIEWPORT)
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: problems.append(str(e)))
        print("the home, on the volume")
        volume_home(page, base)
        print("a run of 600 events")
        volume_run(page, base, big)
        print("the memory, on the volume")
        volume_memory(page, base)
        check("no error in the console on the volume", not problems, "; ".join(problems[:3]))
        browser.close()
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


# --states URL EMPTY_URL BROKEN_RUN: the empty and error states (spec criterion 37). EMPTY_URL is a kit serve of an empty
# runs folder with no profile; URL the main fixtures, BROKEN_RUN their run with an unreadable line. Each state, in dark
# and in light: what the frame says, then axe, no exception thrown and no refusal of the content policy. The browser's
# own "Failed to load resource" line for a request made to fail is expected; any other console error is not.
USAGE_UNREAD = r"(usage|cost)[^.]*could not be read|could not be read[^.]*(usage|cost)"
STATES = [
    ("an empty runs folder: the home", "{empty}/", None, None, "#runs .empty",
     r"No journal yet: a run opened with run-begin writes one under ~/\.adorno/runs\."),
    ("... the sidebar", "{empty}/", None, None, "#side-runs .empty", r"No run yet\."),
    ("... the memory's Inbox", "{empty}/#memory", None, None, "#memory .empty", r"No point waits"),
    ("no profile: Rule health", "{empty}/#memory", None, "#tab-rules", "#memory .empty", r"No profile found where kit serve reads it"),
    ("an unknown run id", "{base}/#run=nope-20260101T000000-1-1", None, None, "#status",
     r"That run could not be read \(404 on /api/runs/nope-20260101T000000-1-1\)"),
    ("a run with an unreadable line: Story with no side box", "{base}/#run={broken}", None, None, "main",
     r"1 unreadable line\(s\) of the journal were skipped"),
    ("/api/runs failing", "{base}/", "/api/runs", None, "#status", r"The runs could not be read"),
    ("/api/memory failing", "{base}/#memory", "/api/memory", None, "#status", r"The memory could not be read"),
    ("an empty kit.lock: the skills", "{base}/#skills", ("/api/skills", {"imports": []}), None, "#skills .empty", r"No import in kit\.lock"),
    ("/api/skills failing", "{base}/#skills", "/api/skills", None, "#status", r"The skills could not be read"),
    ("/api/usage failing: the home says the cost could not be read", "{base}/", "/api/usage", None, ".app", USAGE_UNREAD),
]


def states(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    base, empty, broken = argv
    try:
        from playwright.sync_api import Error, expect, sync_playwright
    except ImportError:
        return NO_BROWSER
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Error as e:
            print(f"no browser: {str(e).splitlines()[0]}", file=sys.stderr)
            return NO_BROWSER
        for mode in ("dark", "light"):
            print(f"the empty and error states, {mode}")
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            if mode == "light":   # what the theme menu stores (viewer/theme.js); nothing stored is dark
                context.add_init_script("localStorage.setItem('adorno-viewer-theme', 'light')")
            for name, url, failing, then, where, said in STATES:
                page, problems = context.new_page(), []
                page.on("pageerror", lambda e: problems.append(str(e)))
                page.on("console", lambda m: problems.append(m.text)
                        if m.type == "error" and not m.text.startswith("Failed to load resource") else None)
                if isinstance(failing, tuple):   # a request answered with this body, not made to fail
                    body = failing[1]   # a handler of two parameters would get the request as the second one
                    page.route(lambda url, f=failing[0]: url.split("?")[0].endswith(f), lambda route: route.fulfill(json=body))
                elif failing:
                    page.route(lambda url, f=failing: url.split("?")[0].endswith(f), lambda route: route.abort())
                page.goto(url.format(base=base, empty=empty, broken=broken))
                if then:
                    page.click(then)
                try:
                    expect(page.locator(where).filter(has_text=re.compile(said)).first).to_be_visible()
                    told = ""
                except AssertionError as e:
                    told = str(e).strip().splitlines()[0]
                check(f"{name}: says so in the frame", not told, told)
                if failing == "/api/runs":   # a failed read, never drawn as an empty folder
                    said_empty = page.locator(".app").filter(has_text=re.compile(r"No journal yet|No run yet")).count()
                    check(f"{name}: not drawn as an empty folder (no 'No journal yet', no 'No run yet.')",
                          not said_empty and page.locator("#side-runs .empty").filter(has_text="could not be read").is_visible(),
                          page.locator("#runs").inner_text()[:200])
                drawn_in = page.evaluate("document.documentElement.dataset.colorMode")
                found = axe_violations(page)
                check(f"{name}: axe finds no violation, nothing thrown, the content policy kept",
                      drawn_in == mode and not found and not problems,
                      f"drawn in {drawn_in}; " + "\n       ".join(found[:8] + problems[:3]))
                page.close()
            for usd in (0, None):   # no cost today, an unpriced model: the card left out, and nothing failed to say
                page = context.new_page()
                answer = {"usd": usd}   # a handler of two parameters would get the request as the second one
                page.route(lambda url: url.split("?")[0].endswith("/api/usage"),
                           lambda route: route.fulfill(json={**route.fetch().json(), **answer}))
                with page.expect_response(lambda r: "/api/usage" in r.url):
                    page.goto(base + "/")
                page.wait_for_selector("#runs .kpis")
                page.evaluate("() => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)))")
                check(f"a usage report with usd {json.dumps(usd)}: no cost card and no 'could not be read'",
                      page.locator('#runs .kpis [data-kpi="spent today"]').count() == 0
                      and page.locator(".app").filter(has_text=re.compile(USAGE_UNREAD)).count() == 0, page.locator("#status").inner_text())
                page.close()
            context.close()
        browser.close()
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
