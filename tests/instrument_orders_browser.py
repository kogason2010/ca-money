"""Exercise the historical and annual matrices on the served real site."""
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
    page.select_option("#vendor", "Thermo Fisher")
    page.select_option("#tech", "IC")
    assert page.locator("#models tbody tr").count() == 3
    assert page.get_by_role("button", name="Santa Clara, Thermo Fisher, listed facilities: 1").count() == 1
    page.click("#reset")
    page.select_option("#axis", "tech")
    page.get_by_role("button", name="LC-MS, Waters, listed facilities: 2", exact=True).click()
    assert page.locator("#models tbody tr").count() == 6
    assert "2 facilities" in page.locator("#count").inner_text()
    page.select_option("#component", "MS")
    assert page.locator("#models tbody tr").count() == 5
    page.select_option("#vendor", "Shimadzu")
    assert "LCMS-2020" in page.locator("#models tbody").inner_text()
    assert page.locator("#models tbody tr").count() == 1
    page.select_option("#component", "LC")
    assert page.locator("#models tbody tr").count() == 2
    assert "Micromass (MS)" in page.locator("#models tbody").inner_text()
    page.select_option("#vendor", "")
    assert "Excluded 3 with no named LC supplier" in page.locator("#count").inner_text()
    assert page.locator("#models tbody tr").count() == 16
    page.select_option("#component", "")
    assert page.locator("#models tbody tr").count() == 19
    assert page.get_by_role("button", name="LC-MS, Evosep, listed facilities: 1", exact=True).count() == 1
    page.select_option("#tech", "GC")
    assert not page.locator("#component").is_visible()
    page.click("#reset")
    for query in ["LCMS-2020", "shimadzu LCMS2020", "LCMS 2020"]:
        page.fill("#query", query)
        assert page.locator("#models tbody tr").count() == 1
        assert "sharedinstrumentation.ucsb.edu" in page.locator("#models tbody a").get_attribute("href")
    page.fill("#query", "no-such-model-here")
    assert "0 model listings" in page.locator("#count").inner_text()
    assert not errors, errors
    browser.close()
