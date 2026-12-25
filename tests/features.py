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

    # Test signed values independently of which fiscal year is the current default.
    signed = page.evaluate("""async () => {
        const {moneyWords, pct} = await import('./js/util.js');
        const {stackedBars, lineChart} = await import('./js/charts.js');
        const host = document.createElement('div');
        const types = ['equipment', 'service', 'other'].map(key => ({key, color: 'blue'}));
        stackedBars(host, [{label: 'Example', total: -20,
            parts: {equipment: 10, service: -25, other: -5}, tip: []}], types);
        const segments = [...host.querySelectorAll('.bar-segment')].map(rect => ({
            x: Number(rect.getAttribute('x')), w: Number(rect.getAttribute('width'))
        }));
        const [credit, debit, secondDebit] = segments;
        const near = (a, b) => Math.abs(a - b) < 0.0001;
        lineChart(host, ['2022-23', '2023-24'], [{name: 'Example', color: 'blue', values: [-20, 10]}]);
        const [low, high] = [...host.querySelectorAll('circle')].map(c => Number(c.getAttribute('cy')));
        return {
            headline: moneyWords(-920), zero: pct(0), share: pct(-0.25),
            diverging: near(debit.x + debit.w, credit.x) && near(secondDebit.x + secondDebit.w, debit.x)
                && near(debit.w, credit.w * 2.5) && near(secondDebit.w, credit.w / 2),
            inPlot: low <= 200 && high >= 16 && low > high
        };
    }""")
    check(signed["headline"] == "−$920" and signed["zero"] == "0%" and signed["share"] == "−25%",
          "headlines and percentage shares preserve direction and zero")
    check(signed["diverging"], "negative payment segments stack left of zero at their true widths")
    check(signed["inPlot"], "both positive and negative per-resident trend points fit inside the plot")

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

    # --- finder: by name, by business-unit code, and a miss
    page.goto(base + "#view=state")
    page.wait_for_selector("#sankey .node")
    some = doc["departments"][len(doc["departments"]) // 2]
    page.fill("#state-find", some[0])
    page.press("#state-find", "Enter")
    page.wait_for_timeout(500)
    check(f"dept={some[0]}" in urllib.parse.unquote(page.evaluate("location.hash")), f"finder opens a department by business-unit code ({some[0]})")
    page.fill("#state-find", some[1])
    page.press("#state-find", "Enter")
    page.wait_for_timeout(500)
    check(f"dept={some[0]}" in urllib.parse.unquote(page.evaluate("location.hash")), "finder opens a department by its Open FI$Cal name")
    page.fill("#state-find", "zzqx no such place")
    page.press("#state-find", "Enter")
    check("Nothing called" in page.locator("#state-find-status").inner_text(), "finder says when nothing matches")

    # --- "Other departments" lists its members, and each opens
    page.goto(base + f"#view=state&fy={default}")
    page.wait_for_selector("#sankey .node")
    other = page.locator('#sankey .node[aria-label^="Other departments"]')
    if other.count():
        n = int(other.first.get_attribute("aria-label").split("(")[1].split(")")[0])
        other.first.focus()
        page.keyboard.press("Enter")
        page.wait_for_selector("#others-panel")
        rows = page.locator("#others-panel tbody tr")
        check(rows.count() == n, f"Other departments lists all {n} members")
        first = page.locator("#others-panel button.link").first
        name = first.inner_text()
        first.click()
        page.wait_for_timeout(500)
        check(page.locator("#state-headline").inner_text().startswith(name), f"a listed department opens ({name[:40]})")

    # --- change from the previous year
    page.goto(base + f"#view=state&fy={default}")
    page.wait_for_selector("#trend-chart svg")
    page.wait_for_timeout(600)
    change = page.locator("#state-change").inner_text()
    print("     change:", change)
    check(change.startswith("That's") or change.startswith("Not compared"), "headline says how the year compares with the last")
    years_sorted = sorted(y["fiscalYear"] for y in index["years"])
    joined = [y for y in index["years"] if y["complete"]]
    for ya, yb in zip(sorted(joined, key=lambda y: y["beginYear"]), sorted(joined, key=lambda y: y["beginYear"])[1:]):
        if yb["departments"] - ya["departments"] >= 10:
            page.goto(base + f"#view=state&fy={yb['fiscalYear']}")
            page.wait_for_selector("#trend-chart svg")
            page.wait_for_timeout(600)
            check(page.locator("#state-change").inner_text().startswith("Not compared"),
                  f"{yb['fiscalYear']} isn't compared with {ya['fiscalYear']} ({ya['departments']} -> {yb['departments']} departments)")
            break

    # --- inflation adjustment and the table
    cpi = None
    try:
        cpi = get_json("data/cpi.json")["california"]
    except Exception:
        pass
    page.goto(base + f"#view=state&fy={default}")
    page.wait_for_selector("#trend-chart svg")
    page.wait_for_timeout(400)
    page.locator("#trend-tools button", has_text="Show as table").click()
    page.wait_for_timeout(300)
    trs = page.locator("#trend-table tbody tr")
    check(trs.count() == len(index["years"]), f"over-time table has one row per year ({trs.count()})")
    if cpi:
        page.locator("#trend-tools button", has_text="Adjusted for inflation").click()
        page.wait_for_timeout(400)
        check("adj=1" in page.evaluate("location.hash"), "inflation setting is kept in the link")
        base_year = max(cpi)
        check(f"{base_year.replace('-', '–')} dollars" in page.locator("#trend-sub").inner_text(), f"subtitle names the {base_year} dollars")
        cells = page.evaluate("""() => [...document.querySelectorAll('#trend-table tbody tr')].map((tr) => [...tr.children].map((c) => c.textContent))""")
        byyear = {c[0].replace("–", "-"): c for c in cells}
        if base_year in byyear:
            check(byyear[base_year][1] == byyear[base_year][2], "the base year is the same in both columns")
        earlier = [y for y in byyear if y < base_year and y in cpi and byyear[y][1] != "—"]
        if earlier:
            y = earlier[0]
            def num(t): return float(t.replace("$", "").replace("B", "e9").replace("M", "e6").replace("K", "e3").replace("−", "-"))
            ratio = num(byyear[y][2]) / num(byyear[y][1])
            want = cpi[base_year] / cpi[y]
            check(abs(ratio - want) < 0.01, f"{y} is scaled by the CPI ratio ({ratio:.3f} vs {want:.3f})")

    # --- keyboard on the line chart
    page.goto(base + "#view=local&kind=cities&e=Mountain+View&s=police&cmp=near")
    page.wait_for_selector("#trend-local svg")
    page.wait_for_timeout(500)
    page.locator("#trend-local .plot-hit").focus()
    page.keyboard.press("ArrowLeft")
    tip = page.locator("#tooltip").inner_text()
    check(not page.locator("#tooltip").is_hidden() and "–" in tip, f"arrow keys read the line chart ({tip.splitlines()[0] if tip else ''})")
    check(page.locator("#local-change").inner_text().startswith("Per resident"), "city headline compares with the previous year")

    # --- local: a year far above its neighbors is explained, an ordinary one isn't
    hb = next((e for e in get_json("data/local/cities-2020-21.json")["entities"] if e[0] == "Huntington Beach"), None)
    if hb and sum(hb[3]) > 5e8:
        page.goto(base + "#view=local&kind=cities&e=Huntington+Beach&fy=2020-21&s=total")
        page.wait_for_selector("#local-notice:not([hidden])")
        note = page.locator("#local-notice").inner_text()
        check("2.5 times the year before" in note and "2.3 times the year after" in note and "Other Expenditures 2" in note, f"a one-year jump is explained ({note[:90]})")
        page.wait_for_function("[...document.querySelectorAll('#trend-local text.tick-label')].some((t) => t.textContent === '2020–21†')")
        page.select_option("#local-year", "2022-23")
        page.wait_for_function("document.querySelector('#local-headline').textContent.includes('2022–23')")
        page.wait_for_timeout(400)
        check(page.locator("#local-notice").is_hidden(), "an ordinary year has no such note")
        page.fill("#entity-input", "Atlantis")
        page.keyboard.press("Enter")
        check("No city called" in page.locator("#local-find-status").inner_text(), "an unknown city name gets an answer")

    # --- amounts choose their unit after rounding
    shown = page.evaluate("async () => { const u = await import('./js/util.js'); return [999499, 999500, 999.96e6, 99.96e6, 100e9].map((v) => u.money(v)).concat(u.moneyWords(999.96e6)); }")
    check(shown == ["$999K", "$1.0M", "$1.0B", "$100M", "$100B", "$1.0 billion"], f"amounts round up into the next unit ({shown})")

    # --- local: line chart and CSV
    page.goto(base + "#view=local&kind=cities&e=Mountain+View&s=police&cmp=near")
    page.wait_for_selector("#trend-local svg")
    page.wait_for_timeout(500)
    lidx = get_json("data/local/index.json")
    ticks = page.evaluate("() => [...document.querySelectorAll('#trend-local text.tick-label')].map((t) => t.textContent)")
    years = lidx["cities"]["years"]
    check(sum(1 for t in ticks if t.rstrip("*†").replace("–", "-") in years) == len(years), "city trend has one point per year")
    corrected = {c["fiscalYear"] for c in lidx["cities"].get("corrections", []) if c["entity"] == "Mountain View"}
    marked = {t.rstrip("*†").replace("–", "-") for t in ticks if "*" in t}
    check(marked == corrected, f"corrected years are marked ({sorted(marked)})")
    with page.expect_download() as dl:
        page.click("#local-csv")
    rows = list(csv.DictReader(io.StringIO(open(dl.value.path(), encoding="utf-8").read())))
    ldoc = get_json(f"data/local/cities-{years[0]}.json")
    check(len(rows) == len(ldoc["entities"]), f"city CSV has every city ({len(rows)})")
    mv = next((r for r in rows if r["city"] == "Mountain View"), None)
    if mv and corrected and years[0] in corrected:
        check(mv["population_note"].startswith("corrected"), "corrected population is flagged in the CSV")
    # A reported zero is common in the libraries category. All cities at zero
    # in the same county must get the same rank, regardless of display order.
    if "libraries" in ldoc["groups"]:
        col = ldoc["groups"].index("libraries")
        peers = [e for e in ldoc["entities"] if e[1] == "Los Angeles" and e[2] > 0]
        zeros = [e for e in peers if e[3][col] == 0]
        if len(zeros) > 1:
            rank = 1 + sum(e[3][col] > 0 for e in peers)
            city = urllib.parse.quote_plus(zeros[-1][0])
            page.goto(base + f"#view=local&kind=cities&e={city}&s=libraries&cmp=county&fy={years[0]}")
            page.wait_for_function("document.querySelector('#rank-sub').textContent.includes('tied for ')")
            check(f"tied for {rank}" in page.locator("#rank-sub").inner_text(),
                  "cities with zero reported library spending share their competition rank")
    # --- population corrections and the check against the Department of Finance
    pcheck = lidx["cities"].get("populationCheck")
    dof_fixes = [c for c in lidx["cities"].get("corrections", []) if c.get("basis") == "dof"]
    if dof_fixes:
        c = dof_fixes[0]
        page.goto(base + f"#view=local&kind=cities&e={urllib.parse.quote_plus(c['entity'])}&fy={c['fiscalYear']}")
        page.wait_for_selector("#profile-chart svg")
        page.wait_for_timeout(300)
        sub = page.locator("#local-sub").inner_text()
        check(f"{c['usedPopulation']:,}" in sub and "Department of Finance" in sub and c["swappedWith"] in sub,
              f"{c['entity']} {c['fiscalYear']} explains the corrected population")
    if pcheck and pcheck.get("outliers"):
        o = pcheck["outliers"][-1]
        page.goto(base + f"#view=local&kind=cities&e={urllib.parse.quote_plus(o['entity'])}&fy={o['fiscalYear']}")
        page.wait_for_selector("#profile-chart svg")
        page.wait_for_timeout(300)
        check(f"{o['dofEstimate']:,}" in page.locator("#local-sub").inner_text(), f"{o['entity']} {o['fiscalYear']} notes the DOF estimate")
        check("Department of Finance" in page.locator("#local-source").inner_text(), "source note gives the population check")

    # --- analytical chemistry view
    try:
        lab_index = get_json("data/lab/index.json")
    except Exception:
        lab_index = None
    if lab_index:
        page.goto(base + "#view=lab")
        page.wait_for_selector("#lab-main-chart svg")
        page.wait_for_timeout(500)
        lfy = lab_index["default"]
        ldoc = get_json(f"data/lab/fy{lfy}.json")
        segs_on = {k for k, v in lab_index["segments"].items() if v.get("default", True)}
        on_cents = sum(f[3] for f in ldoc["flows"] if ldoc["companies"][f[1]][1] in segs_on)
        check(page.locator("#lab-headline").inner_text().startswith(("In ", "So far in ")), "analytical chemistry headline renders")
        with page.expect_download() as dl:
            page.click("#lab-csv")
        rows = list(csv.DictReader(io.StringIO(open(dl.value.path(), encoding="utf-8").read())))
        check(sum(Decimal(r["amount"]) for r in rows) * 100 == ldoc["totals"]["cents"], "analytical chemistry CSV adds up to the year's total")
        left_out = lab_index.get("leftOut", [])
        page.evaluate("() => { document.querySelector('#lab-view details.about').open = true; }")
        check(page.locator("#lab-left-out tbody tr").count() == len(left_out)
              and page.locator("#lab-left-out-item").is_visible() == bool(left_out), f"payees not counted are listed ({len(left_out)})")
        repeated = lab_index["stats"].get("repeatedRows", 0)
        check(("repeat another line" in page.locator("#lab-checks").inner_text()) == bool(repeated), "repeated lines are disclosed when there are any")
        bars = page.locator("#lab-main-chart .bar-row")
        n_companies = len({f[1] for f in ldoc["flows"] if ldoc["companies"][f[1]][1] in segs_on})
        check(bars.count() == min(20, n_companies), f"company chart shows the top companies ({bars.count()} of {n_companies})")
        # open the largest company and check the vendor-name table adds up
        first = bars.first.get_attribute("aria-label").split(":")[0]
        bars.first.click()
        page.wait_for_timeout(600)
        check(f"c={urllib.parse.quote_plus(first)}" in page.evaluate("location.hash"), f"clicking a company opens it ({first})")
        ci = next(i for i, c in enumerate(ldoc["companies"]) if c[0] == first)
        names = [v[1] for v in ldoc["vendors"] if v[0] == ci]
        shown = page.evaluate("() => [...document.querySelectorAll('#lab-detail-tables table')[0].querySelectorAll('tbody td:first-child')].map((td) => td.textContent)")
        check(sorted(shown) == sorted(names), f"company page lists every vendor name counted ({len(names)})")
        repeats = any(r[0] == ci for r in ldoc.get("repeated", []))
        check((page.locator("#lab-repeated").count() == 1) == repeats, "a company's repeated lines are disclosed when there are any")
        # turning a kind of company off removes its companies
        page.goto(base + "#view=lab")
        page.wait_for_selector("#lab-main-chart svg")
        page.locator("#lab-segs button", has_text="Contract labs").click()
        page.wait_for_timeout(500)
        labels = page.evaluate("() => [...document.querySelectorAll('#lab-main-chart .bar-row')].map((r) => r.getAttribute('aria-label').split(':')[0])")
        lab_names = {c[0] for c in ldoc["companies"] if c[1] == "labs"}
        check(not (set(labels) & lab_names) and "segs=" in page.evaluate("location.hash"), "turning off contract labs hides them")
        page.goto(base + "#view=lab")
        page.wait_for_selector("#lab-years table")
        rows = page.locator("#lab-years tbody tr")
        check(1 <= rows.count() <= 15, f"companies-over-time table lists up to 15 companies ({rows.count()})")
        first = page.locator("#lab-years tbody th button").first
        name = first.inner_text()
        first.click()
        page.wait_for_timeout(500)
        check(page.locator("#lab-headline").inner_text().startswith(name), f"a company in the table opens ({name})")

    # Simulate a reporting gap and missing map point independently of which
    # snapshot CI serves. Fresh page loads also exercise bookmarked selections.
    gap_page = b.new_page()
    gap_page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    latest, earlier = years[:2]
    earlier_path = f"data/local/cities-{earlier}.json"
    earlier_doc = get_json(earlier_path)
    latest_names = {e[0] for e in get_json(f"data/local/cities-{latest}.json")["entities"]}
    city = next(e[0] for e in earlier_doc["entities"] if e[0] in latest_names)
    earlier_doc["entities"] = [e for e in earlier_doc["entities"] if e[0] != city]
    gap_page.route("**/" + earlier_path, lambda route: route.fulfill(json=earlier_doc))
    points = get_json("data/geo/city-points.json")
    points["points"] = {k: v for k, v in points["points"].items() if k.lower() != city.lower()}
    gap_page.route("**/data/geo/city-points.json", lambda route: route.fulfill(json=points))
    target = urllib.parse.urlencode({"view": "local", "kind": "cities", "e": city, "fy": latest, "cmp": "near"})
    gap_page.goto(base + "#" + target)
    gap_page.wait_for_selector("#rank-chart .bar-row")
    check(gap_page.locator("#rank-chart .bar-row").count() == 1
          and "map location is unavailable" in gap_page.locator("#local-sub").inner_text(),
          "a missing city location does not substitute county peers for nearest cities")
    gap_page.select_option("#local-year", earlier)
    gap_page.wait_for_function("document.querySelector('#local-headline').textContent.startsWith('No spending record')")
    gap_page.wait_for_selector("#trend-local svg")
    check(city in gap_page.locator("#local-headline").inner_text()
          and gap_page.locator("#entity-input").input_value() == city
          and gap_page.locator("#profile-chart .bar-row").count() == 0,
          "changing to a missing year keeps the city and clears annual spending")
    gap_page.reload()
    gap_page.wait_for_selector("#trend-local svg")
    check(city in gap_page.locator("#local-headline").inner_text()
          and city in gap_page.locator("#trend-local-sub").inner_text(),
          "a bookmarked reporting gap still shows the selected city's history")
    gap_page.select_option("#local-year", latest)
    gap_page.wait_for_selector("#profile-chart .bar-row")
    check(city in gap_page.locator("#local-headline").inner_text(), "returning to a reporting year restores the same city")
    gap_page.close()

    page.close()
    b.close()

print("\n".join(errors) if errors else "no console errors")
sys.exit(1 if failures or errors else 0)
