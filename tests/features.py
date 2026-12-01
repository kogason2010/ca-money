"""Check the over-time charts, CSV downloads and full department names in a browser.

    python tests/features.py http://127.0.0.1:8899/

Exits non-zero if a check fails. Works with the real data or the fixture data.
"""
import csv
import io
import json
import sys
import urllib.parse
import urllib.request
from decimal import Decimal
from playwright.sync_api import sync_playwright

base = sys.argv[1]
failures, errors = [], []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


def get_json(path):
    with urllib.request.urlopen(base + path) as r:
        return json.loads(r.read())


index = get_json("data/state/index.json")
default = index["default"]

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1366, "height": 900}, accept_downloads=True)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))

    # --- state: CSV adds up to the year's total, to the cent
    page.goto(base + "#view=state")
    page.wait_for_selector("#sankey .node")
    with page.expect_download() as dl:
        page.click("#state-csv")
    text = open(dl.value.path(), encoding="utf-8").read()
    rows = list(csv.DictReader(io.StringIO(text)))
    doc = get_json(f"data/state/fy{default}.json")
    total = sum(Decimal(r["amount"]) for r in rows)
    check(len(rows) == len(doc["flows"]), f"state CSV has one row per flow ({len(rows)})")
    if doc.get("unit") == "cents":
        check(total * 100 == doc["totals"]["netCents"], f"state CSV amounts add up to the year's net total ({total})")
    check(all(r["business_unit"] and r["department"] for r in rows), "every CSV row has a business unit and department")

    # --- state: over-time chart has one column per year, current year emphasized
    page.wait_for_selector("#trend-chart svg")
    cols = page.locator("#trend-chart .bar-row")
    check(cols.count() == len(index["years"]), f"state trend shows {cols.count()} years")

    # --- zoom into the largest department, check names and tooltip
    page.goto(base + "#view=state")
    page.wait_for_selector("#sankey .node")
    depts = page.evaluate("""() => [...document.querySelectorAll('#sankey .node[role=button]')]
        .map((n) => n.getAttribute('aria-label'))""")
    try:
        names = get_json("data/state/department-names.json")
    except Exception:
        names = {"names": {}}
        print("     (no department-names.json; Open FI$Cal names are used)")
    official = set(names["names"].values())
    if official:
        check(any(label.split(",")[0] in official for label in depts), "overview labels use official department names")

    # --- year switch keeps the zoom
    agency = doc["agencies"][max(range(len(doc["agencies"])), key=lambda a: sum(
        f[3] for f in doc["flows"] if doc["departments"][f[1]][2] == a))]
    page.goto(base + f"#view=state&fy={default}&agency={urllib.parse.quote_plus(agency)}")
    page.wait_for_selector("#trend-chart svg")
    page.wait_for_timeout(600)
    other = [y["fiscalYear"] for y in index["years"] if y["fiscalYear"] != default][0]
    page.locator("#trend-chart .bar-row", has=page.locator("text=" + other.replace("-", "–"))).first.click()
    page.wait_for_timeout(800)
    h = page.evaluate("location.hash")
    check(f"fy={other}" in h and "agency=" in h, f"clicking a year column switches year and keeps the agency ({h})")
    page.select_option("#state-year", default)
    page.wait_for_timeout(800)
    h = page.evaluate("location.hash")
    check(f"fy={default}" in h and "agency=" in h, "the year menu keeps the zoom too")

    # --- department tooltip mentions the Open FI$Cal name when it differs
    page.goto(base + "#view=state&dept=4260")
    page.wait_for_selector("#sankey .node")
    page.wait_for_timeout(400)
    head = page.locator("#state-headline").inner_text()
    if "4260" in names["names"] and any(d[0] == "4260" for d in doc["departments"]):
        check(head.startswith(names["names"]["4260"]), f"department heading uses the full name ({head[:50]})")
        page.locator(f'#sankey .node[aria-label^="{names["names"]["4260"]}"]').first.focus()
        page.wait_for_timeout(200)
        tip = page.locator("#tooltip").inner_text()
        print("     tooltip:", tip.replace("\n", " | "))
        check("Open FI$Cal name" in tip and "business unit 4260" in tip, "department tooltip shows the Open FI$Cal name and code")

    # --- local: line chart and CSV
    page.goto(base + "#view=local&kind=cities&e=Mountain+View&s=police&cmp=near")
    page.wait_for_selector("#trend-local svg")
    page.wait_for_timeout(500)
    lidx = get_json("data/local/index.json")
    ticks = page.evaluate("() => [...document.querySelectorAll('#trend-local text.tick-label')].map((t) => t.textContent)")
    years = lidx["cities"]["years"]
    check(sum(1 for t in ticks if t.rstrip("*").replace("–", "-") in years) == len(years), "city trend has one point per year")
    corrected = {c["fiscalYear"] for c in lidx["cities"].get("corrections", []) if c["entity"] == "Mountain View"}
    marked = {t.rstrip("*").replace("–", "-") for t in ticks if t.endswith("*")}
    check(marked == corrected, f"corrected years are marked ({sorted(marked)})")
    with page.expect_download() as dl:
        page.click("#local-csv")
    rows = list(csv.DictReader(io.StringIO(open(dl.value.path(), encoding="utf-8").read())))
    ldoc = get_json(f"data/local/cities-{years[0]}.json")
    check(len(rows) == len(ldoc["entities"]), f"city CSV has every city ({len(rows)})")
    mv = next((r for r in rows if r["city"] == "Mountain View"), None)
    if mv and corrected and years[0] in corrected:
        check(mv["population_note"].startswith("corrected"), "corrected population is flagged in the CSV")
    page.close()
    b.close()

print("\n".join(errors) if errors else "no console errors")
sys.exit(1 if failures or errors else 0)
