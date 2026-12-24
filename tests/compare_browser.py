"""Product line comparison page. Usage: python tests/compare_browser.py http://127.0.0.1:8000/"""
import csv
import itertools
import sys

from playwright.sync_api import sync_playwright

base = sys.argv[1]
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1100, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    doc = page.request.get(base + "data/lab/product-lines.json").json()
    market = page.request.get(base + "data/lab/market-research.json").json()
    page.goto(base + "compare.html")
    page.wait_for_selector("#lines tbody")
    assert page.input_value("#a") == "Shimadzu" and page.input_value("#b") == "Agilent Technologies"
    gc = page.locator('[data-line="GC"] td')
    for i, name in enumerate(("Shimadzu", "Agilent Technologies")):
        shown = gc.nth(i).locator(":scope > ul > li").all_inner_texts()
        assert shown == [m for m, _ in doc["companies"][name]["lines"]["GC"]], shown
    listed = sum(m[0] == "Shimadzu" and m[1] == "TOC" for s in market["facilities"] for m in s["models"])
    toc = page.locator('[data-line="TOC"] td').first
    assert toc.locator("summary").inner_text() == f"In California: {listed + 1}"      # plus San Diego's 2014 order
    assert "None in the pages checked" in page.locator('[data-line="TOC"] td').nth(1).inner_text()
    assert "Offered. No model named" in page.locator('[data-line="RAMAN"] td').first.inner_text()

    page.click('[data-show="both"]')
    both = page.locator("#lines tbody").count()
    page.click('[data-show="differ"]')
    lines = [set(doc["companies"][c]["lines"]) for c in ("Shimadzu", "Agilent Technologies")]
    assert page.locator("#lines tbody").count() == len(lines[0] ^ lines[1]) and "show=differ" in page.url
    assert both == len(lines[0] & lines[1]) and f"both sell {both} of" in page.locator("#overlap").inner_text()
    assert "NMR" not in page.locator("#overlap").inner_text()       # only older units in labs
    page.click('[data-show="all"]')

    with page.expect_download() as d:
        page.click("#csv")
    rows = list(csv.DictReader(open(d.value.path(), encoding="utf-8")))
    sold = [r for r in rows if r["Company"] == "Shimadzu" and r["Type"] == "Sold by maker"]
    assert len(sold) == sum(map(len, doc["companies"]["Shimadzu"]["lines"].values())) and all(r["Source"] for r in sold)

    for a, b in itertools.permutations(doc["companies"], 2):
        page.goto(f"{base}compare.html#a={a.replace(' ', '+')}&b={b.replace(' ', '+')}")
        page.wait_for_function("([a, b]) => document.querySelector('#a').value === a && document.querySelector('#b').value === b", arg=[a, b])
        text = page.locator("#result").inner_text()
        assert page.locator("#lines tbody").count() and "undefined" not in text, (a, b)
    page.goto(base + "compare.html#a=Thermo+Fisher+Scientific&b=Bruker")
    page.wait_for_function("document.querySelector('#b').value === 'Bruker'")
    assert "Current models not checked" in page.locator('[data-line="XRF"] td').first.inner_text()
    assert "weren't checked" in page.locator("#overlap").inner_text()
    page.click("#swap")
    assert page.input_value("#a") == "Bruker"
    page.click("#to-profile")
    page.wait_for_selector("#trend svg")
    assert page.input_value("#company") == "Bruker" and page.input_value("#versus") == "Thermo Fisher Scientific"
    page.set_viewport_size({"width": 360, "height": 800})
    page.goto(base + "compare.html")
    page.wait_for_selector("#lines tbody")
    page.evaluate("document.querySelectorAll('details').forEach((d) => { d.open = true; })")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    browser.close()
print("product lines ok")
