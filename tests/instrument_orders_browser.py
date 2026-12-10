"""Exercise the historical and annual matrices on the served real site."""
import sys
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page()
    page.goto(sys.argv[1] + "instrument-orders.html")
    page.get_by_role("button", name="Shimadzu, Atomic absorption,", exact=False).click()
    assert "SFC 12-001" in page.locator("#detail").inner_text()
    page.select_option("#metric", "amount")
    assert "$4,825.00" in page.locator("#detail").inner_text()
    page.select_option("#year", "2012-2013")
    assert page.get_by_role("button", name="Shimadzu, Atomic absorption,", exact=False).count() == 0
    page.wait_for_selector("#pay-table tfoot")
    page.select_option("#pay-type", "equipment")
    page.wait_for_selector("#pay-table tfoot")
    year = page.locator("#pay-year").input_value()
    source = page.request.get(sys.argv[1] + f"data/lab/fy{year}.json").json()
    vendors = page.locator("#pay-table thead th").all_text_contents()[1:]
    expected = [sum(f[3] for f in source["flows"] if f[2] == 0 and source["companies"][f[1]][0] == v) for v in vendors]
    shown = page.locator("#pay-table tfoot td").all_text_contents()
    assert shown == [f"${v / 100:,.2f}" if v >= 0 else f"-${-v / 100:,.2f}" for v in expected]
    browser.close()
