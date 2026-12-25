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
    # --- the rows of "What changed most" add up, and match the data files
    years = {y["fiscalYear"]: y for y in get_json("data/state/index.json")["years"]}
    complete = [y for y in years.values() if y["complete"]]
    cur, prev = complete[0], complete[1]
    def by_unit(entry):
        doc, out = get_json("data/state/" + entry["file"]), {}
        for f in doc["flows"]:
            bu = doc["departments"][f[1]][0]
            out[bu] = out.get(bu, 0) + f[3]
        return out
    now, was = by_unit(cur), by_unit(prev)
    diffs = sorted((now.get(k, 0) - was.get(k, 0) for k in now.keys() | was.keys()), key=lambda v: -abs(v))
    page.goto(base + "#view=state&fy=" + cur["fiscalYear"])
    page.wait_for_selector("#state-movers:not([hidden])")
    def amount(text):
        text = text.replace("−", "-").replace("+", "").replace("$", "")
        return float(text.rstrip("BMK")) * {"B": 1e9, "M": 1e6, "K": 1e3}.get(text[-1], 1)
    shown = [amount(t) for t in page.locator("#state-movers tbody td.num").all_inner_texts()]
    near = lambda a, b: abs(a - b) <= max(0.06 * 10 ** (len(str(int(abs(b)))) - 1), 1)
    check(near(shown[-1], sum(diffs) / 100) and near(shown[0], diffs[0] / 100) and near(shown[-2] + sum(shown[:-2]), shown[-1]),
          f"the largest changes match the data and add up ({shown[0]:.3g} … {shown[-1]:.3g})")

    # --- like-for-like comparison, recomputed here
    lidx = get_json("data/local/index.json")
    fy = lidx["cities"]["years"][0]
    doc = get_json(f"data/local/cities-{fy}.json")
    from statistics import median
    rows = [(e[0], e[1], [v / e[2] for v in e[3]]) for e in doc["entities"] if e[2]]
    def fair(me):
        rest = [r for r in rows if r[1] == me[1] and r[0] != me[0]]
        if len(rest) < 2:
            return None
        drop = []
        for i in range(len(doc["groups"])):
            has = me[2][i] > 0
            if sum((r[2][i] > 0) != has for r in rest) * 3 < len(rest):
                continue
            size = me[2][i] if has else median([r[2][i] for r in rest if r[2][i] > 0])
            if size >= 0.05 * sum(me[2]):
                drop.append(i)
        left = lambda r: sum(v for i, v in enumerate(r[2]) if i not in drop)
        return (left(me), median(left(r) for r in rest)) if drop else None
    # half-dollar results can round either way, so skip those
    clear = lambda v: abs(v % 1 - 0.5) > 0.01
    picks = [(r, f) for r in rows if (f := fair(r)) and all(map(clear, f))][:4]
    plain = next(r for r in rows if not fair(r) and sum(q[1] == r[1] for q in rows) > 3)
    for r, (own, med) in picks:
        page.goto(base + "#view=local&" + urllib.parse.urlencode({"kind": "cities", "fy": fy, "e": r[0], "s": "total", "cmp": "county"}))
        page.wait_for_function("n => document.querySelector('#local-headline').textContent.startsWith(n + ' spent')", arg=r[0])
        text = page.locator("#local-fair").inner_text()
        check(f"${own:,.0f} per resident" in text and f"${med:,.0f}." in text, f"{r[0]} is compared on the same services ({text[-70:]})")
    page.goto(base + "#view=local&" + urllib.parse.urlencode({"kind": "cities", "fy": fy, "e": plain[0], "s": "total", "cmp": "county"}))
    page.wait_for_function("n => document.querySelector('#local-headline').textContent.startsWith(n + ' spent')", arg=plain[0])
    check(page.locator("#local-fair").is_hidden(), f"{plain[0]} needs no such note")

    # --- phones: year labels don't touch, and the report-line table fits
    phone = browser.new_page(viewport={"width": 390, "height": 850})
    clash = """(sel) => { const b = [...document.querySelectorAll(sel + ' .tick-label')].filter((t) => /–/.test(t.textContent)).map((t) => t.getBoundingClientRect()).sort((a, b) => a.left - b.left);
      return b.length > 2 && b.every((r, i) => !i || r.left >= b[i - 1].right); }"""
    for entry in years:
        phone.goto(base + "#view=state&fy=" + entry)
        phone.wait_for_selector("#trend-chart svg")
        phone.wait_for_timeout(150)
        check(phone.evaluate(clash, "#trend-chart"), f"year labels don't overlap on a phone ({entry})")
    phone.goto(base + "#view=local&kind=cities", wait_until="networkidle")
    check(phone.evaluate("(() => { const w = document.querySelector('#lines-table .table-wrap'); return w.scrollWidth <= w.clientWidth; })()"), "the report-line table fits a phone")
    browser.close()
print("all page checks passed")
