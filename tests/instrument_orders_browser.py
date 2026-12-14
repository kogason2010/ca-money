"""Exercise historical, annual and local procurement views on the served site."""
import csv
import sys
from playwright.sync_api import sync_playwright


def check_payments(page, index, category):
    page.select_option("#pay-type", category)
    page.wait_for_selector("#pay-table tfoot")
    year = page.locator("#pay-year").input_value()
    entry = next(e for e in index["years"] if e["fiscalYear"] == year)
    source = page.request.get(sys.argv[1] + "data/lab/" + entry["file"]).json()
    vendors = page.locator("#pay-table thead th").all_text_contents()[1:]
    expected = []
    for vendor in vendors:
        values = [cents for _, company, kind, cents in source["flows"]
                  if source["companies"][company][0] == vendor
                  and (not category or index["purchaseTypes"][kind][0] == category)]
        total = sum(values)
        expected.append("—" if not values else f"${total / 100:,.2f}" if total >= 0 else f"-${-total / 100:,.2f}")
    assert page.locator("#pay-table tfoot td").all_text_contents() == expected, (year, category)


def exported_row(page):
    with page.expect_download() as download:
        page.click("#download")
    with download.value.path().open(encoding="utf-8", newline="") as handle:
        row, = csv.DictReader(handle)
        return row


def check_local_procurement(page):
    page.click('a[href="local-procurement.html"]')
    page.wait_for_selector("#matrix tbody tr")
    data = page.request.get(sys.argv[1] + "data/lab/local-procurement.json").json()
    rows = data["records"]
    assert len(rows) == page.locator(".entry").count()
    assert f"{sum(row['systems'] for row in rows)} new systems" in page.locator("#counts").inner_text()

    # Verify both measures for every cell, including zeros and absent records.
    for axis in ("buyer", "family"):
        page.select_option("#axis", axis)
        for metric in ("systems", "records"):
            page.click("#" + metric)
            vendors = page.locator("#matrix thead th").all_text_contents()[1:]
            assert vendors == sorted({row["vendor"] for row in rows})
            groups = sorted({row[axis] for row in rows})
            assert page.locator("#matrix tbody th").all_text_contents() == groups
            expected = []
            for group in groups:
                for vendor in vendors:
                    matches = [r for r in rows if r[axis] == group and r["vendor"] == vendor]
                    value = len(matches) if metric == "records" else sum(r["systems"] for r in matches)
                    expected.append(str(value) if matches else "—")
            assert page.locator("#matrix tbody td").all_text_contents() == expected

    page.select_option("#axis", "buyer")
    assert page.get_by_role("button", name="Metropolitan, Agilent, 1 record", exact=True).count() == 1
    page.click("#systems")
    page.get_by_role("button", name="Metropolitan, Agilent, 4 new systems", exact=True).click()
    assert "Item 7-1 (1)" in page.locator(".entry[open]").inner_text()
    assert page.locator("#vendor").input_value() == "Agilent"
    page.click("#example")
    entry = page.locator(".entry[open]")
    assert "Mar 25, 2022" in entry.inner_text()
    for price in ("$359,784.28", "$579,837.13", "$624,774.51", "$630,000.00"):
        assert price in entry.inner_text()
    row = exported_row(page)
    assert row["New systems"] == "1" and row["Supplier"] == "Shimadzu"
    assert row["Document amount USD"] == "579837.13"
    assert row["Separate agreement ceiling USD"] == "630000.00"
    assert "359784.28" in row["Breakdown USD"] and row["Supporting document"].endswith("#page=13")
    page.fill("#query", "QTRAP 6500")
    assert "Price unstated" in entry.inner_text()
    assert exported_row(page)["Document amount USD"] == ""
    page.fill("#query", "no-matching-record")
    assert page.locator("#download").is_disabled()
    assert not page.locator("#matrix tbody tr").count()
    page.click("#filters [type=reset]")
    page.select_option("#kind", "Service")
    page.select_option("#vendor", "Shimadzu")
    page.select_option("#year", "2026")
    page.get_by_role("button", name="Contra Costa, Shimadzu, 0 new systems", exact=True).click()
    assert "Maximum" in entry.inner_text() and "$107,184.00" in entry.inner_text()
    page.set_viewport_size({"width": 360, "height": 800})
    page.click("#filters [type=reset]")
    page.wait_for_selector("#matrix tbody tr")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.click("#example")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.route("**/local-procurement.json", lambda route: route.fulfill(status=503))
    page.reload()
    page.get_by_text("Local records could not be loaded.", exact=False).wait_for()
    assert not page.is_visible("#explorer")


def check_facility_matrix(page, sites, axis):
    """Reconcile cells to distinct source labs, including the two-brand LC."""
    page.select_option("#axis", axis)
    expected = {}
    for site in sites:
        lab = site["campus"], site["lab"]
        for vendor, tech, *_ in site["models"]:
            if axis == "pair" and tech != "LC-MS":
                continue
            if tech == "LC-MS":
                lc = vendor.get("LC", [])
                lc = lc if isinstance(lc, list) else [lc]
                ms = vendor.get("MS")
                brands = lc + ([ms] if ms else [])
            else:
                brands = [vendor]
            if axis == "pair":
                row = " + ".join(lc) or "Unspecified"
                brands = [ms or "Unspecified"]
            else:
                row = site["county"] if axis == "county" else tech
            for col in brands:
                expected.setdefault((row, col), set()).add(lab)
    columns = page.locator("#geo thead th").all_text_contents()[1:]
    groups = page.locator("#geo tbody th").all_text_contents()
    assert sorted(groups) == sorted({r for r, _ in expected})
    assert sorted(columns) == sorted({c for _, c in expected})
    values = [str(len(expected.get((r, c), set())) or "—") for r in groups for c in columns]
    assert page.locator("#geo tbody td").all_text_contents() == values, axis


def check_facilities(page):
    page.wait_for_selector("#county-map path")
    sites = page.request.get(sys.argv[1] + "data/lab/market-research.json").json()["facilities"]
    assert "216 model listings across 37 facilities in 18 counties" in page.locator("#count").inner_text()
    assert page.locator("#county-map path").count() == 58
    assert page.locator("#county-map [role=button]").count() == 18
    for name in {s["county"] for s in sites}:
        labs = [s for s in sites if s["county"] == name]
        row = page.locator("#county-list tbody tr").filter(has=page.get_by_role("button", name=name, exact=True))
        assert row.locator("td").all_text_contents() == [str(len(labs)), str(sum(len(s["models"]) for s in labs))]
        assert page.locator(f'#county-map [data-county="{name}"]').get_attribute("data-level") == str(min(len(labs), 5))
    for axis in ("county", "tech", "pair"):
        check_facility_matrix(page, sites, axis)
    assert page.locator("#tech").input_value() == "LC-MS"
    page.get_by_role("button", name="Shimadzu LC, SCIEX MS, listed facilities: 2", exact=True).click()
    assert page.locator("#models tbody tr").count() == 2
    assert "API 5000" in page.locator("#models tbody").inner_text()
    assert "QTRAP 6500" in page.locator("#models tbody").inner_text()
    page.click("#clear-pair")
    page.get_by_role("button", name="Shimadzu + Waters LC, Waters MS, listed facilities: 1", exact=True).click()
    with page.expect_download() as download:
        page.click("#export-models")
    with download.value.path().open(encoding="utf-8", newline="") as handle:
        row, = csv.DictReader(handle)
    assert row["LC suppliers in LC-MS"] == "Shimadzu | Waters"
    assert row["MS supplier in LC-MS"] == "Waters"
    assert row["Source"] == "https://hairlab.ucsf.edu/tour-our-lab"
    page.select_option("#tech", "IC")
    assert page.locator("#axis").input_value() == "county"
    assert not page.is_visible("#clear-pair")
    page.select_option("#vendor", "Thermo Fisher")
    assert page.locator("#models tbody tr").count() == 3
    assert page.get_by_role("button", name="Santa Clara, Thermo Fisher, listed facilities: 1").count() == 1
    assert page.locator('#county-map [data-county="San Francisco"].no-match').count() == 1
    assert not page.locator('#county-map [data-county="Inyo"].no-match').count()
    page.locator('#county-map [data-county="Santa Clara"]').press("Enter")
    assert page.locator("#county").input_value() == "Santa Clara"
    assert "2 model listings across 1 facility" in page.locator("#count").inner_text()
    page.locator("#county-list").get_by_role("button", name="Sacramento").click()
    assert "ICS-1100" in page.locator("#models tbody").inner_text()
    page.locator('#county-map [data-county="Sacramento"]').press("Space")
    assert page.locator("#county").input_value() == ""
    page.click("#reset")
    page.select_option("#axis", "tech")
    page.get_by_role("button", name="LC-MS, Waters, listed facilities: 5", exact=True).click()
    assert page.locator("#models tbody tr").count() == 10
    assert "5 facilities" in page.locator("#count").inner_text()
    page.select_option("#component", "MS")
    assert page.locator("#models tbody tr").count() == 7
    page.select_option("#vendor", "Shimadzu")
    assert "LCMS-2050" in page.locator("#models tbody").inner_text()
    assert page.locator("#models tbody tr").count() == 3
    page.select_option("#component", "LC")
    assert page.locator("#models tbody tr").count() == 6
    assert "Micromass (MS)" in page.locator("#models tbody").inner_text()
    assert "Hair Analytical Lab" in page.locator("#models tbody").inner_text()
    page.select_option("#vendor", "")
    assert "Excluded 6 with no named LC supplier" in page.locator("#count").inner_text()
    assert page.locator("#models tbody tr").count() == 40
    page.select_option("#component", "")
    assert page.locator("#models tbody tr").count() == 46
    assert page.get_by_role("button", name="LC-MS, Evosep, listed facilities: 1", exact=True).count() == 1
    page.select_option("#tech", "GC")
    assert not page.locator("#component").is_visible()
    page.click("#reset")
    for query in ["LCMS-2020", "shimadzu LCMS2020", "LCMS 2020"]:
        page.fill("#query", query)
        assert page.locator("#models tbody tr").count() == 2
        links = page.locator("#models tbody a").evaluate_all("links => links.map(a => a.hostname)")
        assert sorted(links) == ["www.chapman.edu", "www.sharedinstrumentation.ucsb.edu"]
    page.fill("#query", "UCSB 2050")
    assert page.locator("#models tbody tr").count() == 1
    assert "Nexera analytical" in page.locator("#models tbody").inner_text()
    page.fill("#query", "no-such-model-here")
    assert "0 model listings" in page.locator("#count").inner_text()
    assert page.locator("#export-models").is_disabled()
    assert not page.locator("#county-map [role=button]").count()
    page.click("#reset")
    page.set_viewport_size({"width": 360, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.route("**/ca-counties.topo.json", lambda route: route.fulfill(status=503))
    page.reload()
    page.get_by_text("County map unavailable.", exact=False).wait_for()
    assert page.locator("#models tbody tr").count() == 216
    assert page.locator("#county-list tbody tr").count() == 18
    assert page.locator("#filing tbody tr").count()


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(sys.argv[1] + "instrument-orders.html")
    page.wait_for_selector("#matrix tbody tr")
    assert "25 of 142" in page.locator("#coverage").inner_text()
    assert "$1,372,002.99" in page.locator("#coverage").inner_text()
    assert "2.7%" in page.locator("#coverage").inner_text()
    assert page.get_by_role("button", name="Thermo Fisher Scientific, Raman, 100%, 1 of 1 lines").count() == 1
    page.get_by_role("button", name="Shimadzu, Atomic absorption, 50%, 1 of 2 lines").click()
    assert "SFC 12-001" in page.locator("#detail").inner_text()
    page.select_option("#metric", "amount")
    assert "$4,825.00" in page.locator("#detail").inner_text()
    page.select_option("#year", "2012-2013")
    assert page.get_by_role("button", name="Shimadzu, Atomic absorption,", exact=False).count() == 0
    assert not page.locator("#detail").inner_text()
    page.select_option("#dept", "California Emergency Management Agency")
    assert "No supplier lines" in page.locator("#coverage").inner_text()
    assert not page.locator("#matrix tbody tr").count()
    page.select_option("#year", "")
    assert "2 of 2" in page.locator("#coverage").inner_text()
    assert "$49,990.25" in page.locator("#coverage").inner_text()
    page.wait_for_selector("#pay-table tfoot")
    assert page.locator("#matrix thead th").all_text_contents()[1:] == page.locator("#pay-table thead th").all_text_contents()[1:]
    index = page.request.get(sys.argv[1] + "data/lab/index.json").json()
    check_payments(page, index, "equipment")
    for entry in index["years"]:
        page.select_option("#pay-year", entry["fiscalYear"])
        check_payments(page, index, "")
    page.set_viewport_size({"width": 360, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.route("**/instrument-orders.json", lambda route: route.fulfill(status=503))
    page.reload()
    page.wait_for_selector("#pay-table tfoot")
    assert "could not be loaded" in page.locator("#coverage").inner_text()

    page.goto(sys.argv[1] + "chemistry-market.html")
    page.wait_for_selector("#filing table")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1280, "height": 900})
    first = page.locator("#filing tbody tr").first
    assert first.locator("td").all_text_contents() == ["¥190.5B", "¥203B", "6.6%", "55.6%", "+0.9 pp"]
    assert "¥42.3B" in page.locator("#filing tr").filter(has_text="North America").inner_text()
    for issuer, amount in [("Waters", "$1.102B"), ("Thermo Fisher", "$3.36B"), ("Agilent", "$3.102B")]:
        page.select_option("#issuer", issuer)
        assert amount in page.locator("#filing").inner_text()
    page.select_option("#issuer", "Thermo Fisher")
    assert "$7.353B" in page.locator(".totals").inner_text()
    assert "16.5% of company revenue" in page.locator(".totals").inner_text()
    assert "44.5%" in first.inner_text()
    page.select_option("#unit", "millions")
    page.select_option("#issuer", "Waters")
    assert "$1,101.826M" in first.inner_text()
    assert "39.2%" in first.inner_text()
    assert "59.2%" in page.locator("#filing tr").filter(has_text="Pharmaceutical").inner_text()
    check_facilities(page)
    check_local_procurement(page)
    assert not errors, errors
    browser.close()
