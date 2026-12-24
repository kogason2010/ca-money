"""Company profile page, checked against the data files. Usage: python tests/company_browser.py http://127.0.0.1:8000/"""
import csv
import sys

from playwright.sync_api import sync_playwright

base = sys.argv[1]


def text(page, sel):
    return page.locator(sel).inner_text()


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1200, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    get = lambda f: page.request.get(f"{base}data/lab/{f}").json()  # noqa: E731
    index, market, local = get("index.json"), get("market-research.json"), get("local-procurement.json")
    years = [get(y["file"]) for y in index["years"]]

    def cents(company, fy=None):
        return sum(f[3] for d in years if fy in (None, d["fiscalYear"]) for f in d["flows"] if d["companies"][f[1]][0] == company)

    def listings(name):
        def uses(v):
            return name in [x for part in (v.values() if isinstance(v, dict) else [v]) for x in (part if isinstance(part, list) else [part])]
        return [(s["campus"], m) for s in market["facilities"] for m in s["models"] if uses(m[0])]

    page.goto(base + "company.html")
    page.wait_for_selector("#trend svg")
    assert page.input_value("#company") == "Shimadzu" and page.input_value("#versus") == "Agilent Technologies"
    row = page.locator("#summary tr", has_text="Instruments listed by campuses").locator("td").all_inner_texts()
    for cell, name in zip(row, ("Shimadzu", "Agilent")):
        found = listings(name)
        assert cell == f"{len(found)} at {len({c for c, _ in found})} campuses", cell
    row = page.locator("#summary tr", has_text="Local agency purchase records").locator("td").all_inner_texts()
    assert row == [str(sum(r["vendor"] == n for r in local["records"])) for n in ("Shimadzu", "Agilent")]
    assert page.locator("#trend path").count() == 2
    assert "HP (" in text(page, "#campus-text")
    assert page.locator("#local .records li").count() == sum(r["vendor"] in ("Shimadzu", "Agilent") for r in local["records"])

    # the export carries every payment group and adds up to the source
    with page.expect_download() as d:
        page.click("#csv")
    rows = list(csv.DictReader(open(d.value.path(), encoding="utf-8")))
    for company in ("Shimadzu", "Agilent Technologies"):
        got = sum(round(float(r["Amount USD"]) * 100) for r in rows if r["Company"] == company and r["Source"].startswith("State payments"))
        assert got == cents(company), (company, got, cents(company))

    # overlap counts departments with net payments, for the chosen year too
    for fy in (None, index["default"]):
        page.select_option("#period", fy or "")
        sets = []
        for company in ("Shimadzu", "Agilent Technologies"):
            by = {}
            for doc in years:
                if fy in (None, doc["fiscalYear"]):
                    for f in doc["flows"]:
                        if doc["companies"][f[1]][0] == company:
                            by[doc["departments"][f[0]][0]] = by.get(doc["departments"][f[0]][0], 0) + f[3]
            sets.append({k for k, v in by.items() if v > 0})
        a, b = sets
        said = text(page, "#overlap")
        assert said.startswith(f"{len(a & b)} department") and f"{len(a - b)} paid only Shimadzu" in said and f"{len(b - a)} paid only Agilent" in said, said

    # links carry the selection; back/forward and bad links work
    page.select_option("#company", "Waters")
    page.select_option("#versus", "")
    assert "c=Waters" in page.url and "vs=" not in page.url
    assert page.locator("#summary thead th").count() == 2 and not page.locator("#overlap").is_visible()
    page.goto(base + "company.html#c=SCIEX&vs=Bruker&fy=2024-25")
    page.wait_for_function("document.querySelector('#company').value === 'SCIEX'")
    assert page.input_value("#versus") == "Bruker" and page.input_value("#period") == "2024-25"
    page.click("#swap")
    assert page.input_value("#company") == "Bruker" and page.input_value("#versus") == "SCIEX"
    page.goto("about:blank")
    page.goto(base + "company.html#c=Nobody")
    page.wait_for_selector("#trend svg")
    assert page.input_value("#company") == "Shimadzu"

    # every company opens, including makers without counted payments
    names = page.locator("#company option").evaluate_all("(o) => o.map((x) => x.value)")
    assert len(names) == len(set(names)) and len(names) > 80
    page.select_option("#versus", "")
    for name in names:
        page.select_option("#company", name)
        assert name in text(page, "#summary thead") and "NaN" not in text(page, "#profile") and "undefined" not in text(page, "#profile"), name
    page.select_option("#company", "JEOL")
    assert "No state payments to JEOL were found" in text(page, "#pay-text")
    page.select_option("#company", "Bio-Rad")
    assert "Not counted" in text(page, "#summary") and "isn't among the companies" in text(page, "#pay-text")

    # the payments tab links here
    page.goto(base + "#view=lab&c=Waters")
    page.wait_for_selector("#lab-profile-link")
    page.click("#lab-profile-link")
    page.wait_for_selector("#trend svg")
    assert page.input_value("#company") == "Waters" and page.input_value("#versus") == ""

    page.set_viewport_size({"width": 360, "height": 800})
    page.goto(base + "company.html#c=Thermo+Fisher+Scientific&vs=Agilent+Technologies")
    page.reload()
    page.wait_for_selector("#trend svg")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.route("**/market-research.json", lambda r: r.fulfill(status=503))
    page.reload()
    page.wait_for_function("document.querySelector('#status').textContent.includes('could not be loaded')")
    assert not page.locator("#profile").is_visible()
    assert not errors, errors
    browser.close()
print("company profiles ok")
