"""Checks shared by every page: menu, theme, headings, layout and JavaScript errors.

    python tests/pages_browser.py http://127.0.0.1:8000/
"""
import json
import sys
import urllib.parse
import urllib.request
from playwright.sync_api import sync_playwright

base = sys.argv[1]
PAGES = ["#view=state", "#view=local", "#view=lab", "company.html", "compare.html", "chemistry-market.html",
         "instrument-orders.html", "local-procurement.html"]


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        sys.exit(1)


def get_json(path):
    with urllib.request.urlopen(base + path) as r:
        return json.load(r)


with sync_playwright() as p:
    browser = p.chromium.launch()
    for scheme, width in (("light", 1200), ("dark", 390)):
        for name in PAGES:
            ctx = browser.new_context(viewport={"width": width, "height": 850}, color_scheme=scheme)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base + name, wait_until="networkidle")
            r = page.evaluate("""() => {
              const vis = (e) => e.offsetParent !== null;
              return {
                h1: [...document.querySelectorAll('h1')].filter(vis).length,
                over: document.documentElement.scrollWidth - innerWidth,
                small: [...document.querySelectorAll('main button, main select, main summary, .subnav a')].filter(vis)
                  .filter((e) => e.getBoundingClientRect().height < 24).map((e) => e.textContent.trim()).slice(0, 5),
                current: [...document.querySelectorAll('.subnav a[aria-current=page]')].filter(vis).map((e) => e.getAttribute('href')),
                hyphens: (document.querySelector('main').innerText.match(/(^|[\\s(])-[$¥]?\\d[\\d.,]*/g) || []).slice(0, 3),
              };
            }""")
            check(not errors and r["h1"] == 1 and r["over"] <= 0 and not r["small"] and not r["hyphens"],
                  f"{name} at {width}px: one heading, no overflow, no errors, usable targets, true minus signs {errors or ''} {r}")
            if name == "#view=lab" or name.endswith(".html"):
                check(r["current"] == [name if name.endswith(".html") else "./#view=lab"], f"{name} is marked in the chemistry menu")
            # the switch changes the page and the choice carries to the next page
            bg = "getComputedStyle(document.body).backgroundColor"
            before = page.evaluate(bg)
            page.click(".theme-toggle")
            after = page.evaluate(bg)
            page.goto(base + ("compare.html" if name != "compare.html" else "company.html"))
            check(after != before and page.evaluate(bg) == after, f"{name}: the theme switch works and is remembered")
            ctx.close()

    # switching the theme redraws every chart on the state page
    page = browser.new_page(viewport={"width": 1200, "height": 850}, color_scheme="light")
    page.goto(base + "#view=state", wait_until="networkidle")
    grid = "document.querySelector('#trend-chart svg line').getAttribute('stroke')"
    before = page.evaluate(grid)
    page.click(".theme-toggle")
    page.wait_for_function(f"{grid} !== '{before}'")
    check(True, "the yearly chart is redrawn in the new theme")

    # a counted company stays open in a year without payments
    index = get_json("data/lab/index.json")
    oldest = index["years"][-1]
    paid = {c[0] for c in get_json("data/lab/" + oldest["file"])["companies"]}
    default = next(y for y in index["years"] if y["fiscalYear"] == index["default"])
    missing = next(c[0] for c in get_json("data/lab/" + default["file"])["companies"] if c[0] not in paid)
    page.goto(base + "#view=lab&" + urllib.parse.urlencode({"c": missing, "fy": index["default"]}), wait_until="networkidle")
    page.select_option("#lab-year", oldest["fiscalYear"])
    page.wait_for_function("document.querySelector('#lab-headline').textContent.startsWith('No state payments to')")
    check(missing in page.locator("#lab-headline").inner_text() and page.locator("#lab-detail").is_visible(), f"{missing} stays open in {oldest['fiscalYear']}")
    browser.close()
print("all page checks passed")
