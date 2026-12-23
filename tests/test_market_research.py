"""Offline checks for annual filings (millions of issuer currency) and lab evidence."""
import json
import unittest
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit


DATA = Path(__file__).resolve().parents[1] / "data/lab/market-research.json"


class MarketResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads(DATA.read_text(encoding="utf-8"), parse_float=Decimal)
        cls.issuers = {item["name"]: item for item in data["companies"]}
        cls.facilities = data["facilities"]

    def test_annual_reconciliations(self):
        for issuer in self.issuers.values():
            self.assertTrue(issuer["sources"])
            for label, url in issuer["sources"]:
                self.assertEqual(urlsplit(url).scheme, "https", label)
            for group in issuer["groups"]:
                basis = group.get("basis", "segment")
                self.assertIn(basis, ("company", "segment"))
                for year, expected in enumerate(issuer[basis]):
                    with self.subTest(issuer=issuer["name"], group=group["name"], year=year):
                        actual = sum(row[year + 1] for row in group["rows"])
                        if group.get("partial"):
                            overseas = issuer["groups"][1]["rows"][1][year + 1]
                            self.assertLess(actual, overseas)
                        else:
                            step = group.get("roundingMillions", 0)
                            self.assertLessEqual(2 * abs(actual - expected), step * len(group["rows"]))

    def test_shimadzu_annual_presentation(self):
        # FY2025 slides 7 and 35. The wrong product split can still sum to the right total.
        issuer = self.issuers["Shimadzu"]
        self.assertEqual((issuer["period"], issuer["currency"]), ("March 31, 2026", "JPY"))
        self.assertEqual(issuer["company"], [539047, 560728])
        self.assertEqual(issuer["segment"], [347915, 364908])
        product, territory, markets = (group["rows"] for group in issuer["groups"])
        self.assertEqual(product[0], ["LC, MS and GC combined", 190500, 203000])
        self.assertEqual(product[1][1:], [157400, 161900])
        self.assertEqual(territory, [["Japan", 131029, 138002], ["Outside Japan", 216886, 226906]])
        self.assertEqual(round(100 * sum(row[2] for row in markets) / territory[1][2], 1), 91.3)
        self.assertEqual(markets, [
            ["North America", 39000, 42300], ["Europe", 40900, 45800],
            ["China", 67800, 67300], ["Other Asian countries excluding India", 28600, 30900],
            ["India", 19300, 20900],
        ])

    def test_vendor_reporting_boundaries(self):
        # Thermo Fisher's customer and product tables both include intersegment sales.
        thermo = self.issuers["Thermo Fisher"]
        self.assertEqual(thermo["company"], [42879, 44556])
        self.assertEqual(thermo["segment"], [7463, 7554])
        self.assertEqual(thermo["external"], [7267, 7353])
        self.assertEqual(thermo["groups"][1]["rows"][0][1:], thermo["external"])
        self.assertEqual(thermo["groups"][0]["rows"][0][1:], [3278, 3360])
        # Waters' filing reports thousands. Retain all three decimal places in millions.
        waters = self.issuers["Waters"]
        self.assertEqual(waters["company"], [Decimal("2958.387"), Decimal("3165.286")])
        self.assertEqual(waters["groups"][1]["rows"][0][1:], waters["segment"])
        self.assertEqual(waters["groups"][0]["rows"][0][1:], [Decimal("1032.493"), Decimal("1101.826")])
        agilent = self.issuers["Agilent"]
        self.assertEqual(agilent["company"], [6948, 7551])
        self.assertEqual(agilent["groups"][0]["rows"][1][1:], [2908, 3102])

    def test_distinct_facilities_and_linked_models(self):
        labs = set()
        for site in self.facilities:
            identity = (site["campus"], site["lab"])
            self.assertNotIn(identity, labs)
            labs.add(identity)
            self.assertTrue(site["county"] and site["models"])
            seen = set()
            for vendor, technique, model, *override in site["models"]:
                self.assertTrue(vendor and technique and model)
                if technique == "LC-MS":
                    self.assertIsInstance(vendor, dict)
                    self.assertLessEqual(vendor.keys(), {"LC", "MS"})
                    # Pumps and an autosampler can have different LC suppliers.
                    for part, value in vendor.items():
                        if isinstance(value, list):
                            self.assertEqual(part, "LC")
                            self.assertGreater(len(value), 1)
                            self.assertEqual(len(value), len(set(value)))
                            self.assertTrue(all(isinstance(v, str) and v.strip() for v in value))
                        else:
                            self.assertTrue(isinstance(value, str) and value.strip())
                else:
                    self.assertIsInstance(vendor, str)
                key = (technique, model.casefold(), str(vendor))
                self.assertNotIn(key, seen)
                seen.add(key)
                self.assertLessEqual(len(override), 2)
                url = urlsplit(override[0] if override and override[0] else site["url"])
                self.assertEqual(url.scheme, "https")
                self.assertTrue(url.hostname.endswith(".edu"), model)

    def test_geography_and_one_record_per_model(self):
        topology = json.loads((DATA.parents[1] / "geo/ca-counties.topo.json").read_text(encoding="utf-8"))
        counties = {g["properties"]["name"] for g in topology["objects"]["counties"]["geometries"]}
        self.assertEqual(len(counties), 58)
        for site in self.facilities:
            self.assertIn(site["county"], counties, site["campus"])
            keys = [(tech, model.casefold()) for _, tech, model, *_ in site["models"]]
            self.assertEqual(len(keys), len(set(keys)), site["lab"])
        self.assertEqual(len({site["county"] for site in self.facilities}), 18)
        self.assertEqual(len(self.facilities), 40)
        self.assertEqual(sum(len(site["models"]) for site in self.facilities), 235)

    def test_campus_purchase_evidence(self):
        purchases = {}
        upgrades = []
        for site in self.facilities:
            for _, _, model, *extra in site["models"]:
                if len(extra) < 2:
                    continue
                report = extra[1]
                if report["type"] == "Purchase or upgrade":
                    upgrades.append(site["campus"])
                    self.assertNotIn("years", report)
                    continue
                self.assertEqual(report["type"], "Purchase reported")
                years = report["years"]
                self.assertTrue(years or report.get("note"))
                self.assertEqual(years, sorted(set(years)))
                for year in years:
                    self.assertIs(type(year), int)
                    self.assertTrue(1900 <= year <= 2026)
                purchases[site["campus"], model] = years
        self.assertEqual(upgrades, ["Cal State Bakersfield"] * 3)
        self.assertEqual(len(purchases), 20)
        self.assertEqual(purchases["Cal State San Bernardino", "GC-2014"], [2004, 2013])
        self.assertEqual(purchases["Cal State San Bernardino", "GCMS-QP2010S"], [2009])
        self.assertEqual(purchases["Stanford", "6495C triple quadrupole"], [2023])
        # An installation year alone cannot supply a purchase year.
        self.assertEqual(purchases["Stanford", "7500+ triple quadrupole"], [])
        self.assertNotIn(("Stanford", "timsTOF Ultra nanoLC-MS"), purchases)

    def test_source_specific_component_assignment(self):
        def models(campus, lab):
            site, = [s for s in self.facilities if s["campus"] == campus and lab in s["lab"]]
            return site["models"]

        def find(rows, name):
            row, = [r for r in rows if name in r[2]]
            return row

        nexera = models("UC Santa Barbara", "BioPACIFIC")
        for role, detector in [("analytical", "LCMS-2050"), ("preparative", "LCMS-2020")]:
            supplier, technique, model, source = find(nexera, role)
            self.assertEqual((supplier, technique), ({"LC": "Shimadzu", "MS": "Shimadzu"}, "LC-MS"))
            self.assertIn(detector, model)
            self.assertTrue(source.endswith(f"nexera-{role}-hplc-ms"))
        ucsd = models("UC San Diego", "Molecular Mass")
        self.assertEqual(find(ucsd, "LCQdeca")[0], {"LC": "HP", "MS": "Thermo Fisher"})
        self.assertEqual(find(ucsd, "Quattro Ultima")[1], "MS")
        self.assertEqual(find(ucsd, "LTQ XL")[:2],
                         [{"LC": "Thermo Fisher", "MS": "Thermo Fisher"}, "LC-MS"])
        ucla = models("UCLA", "Molecular Instrumentation")
        for model in ("6460", "QTRAP 4000"):
            self.assertEqual(find(ucla, model)[1], "MS")
        self.assertEqual(find(ucla, "6545")[1], "LC-MS")
        # The Chapman listing identifies the MS but never names a coupled LC.
        self.assertEqual(find(models("Chapman University", "Pharmacy"), "LCMS-2020")[0], {"MS": "Shimadzu"})
        ucsf = models("UC San Francisco", "Hair Analytical")
        self.assertEqual(find(ucsf, "Quattro Ultima")[0], {"LC": ["Shimadzu", "Waters"], "MS": "Waters"})
        # A list of separate LC and MS instruments is insufficient evidence for a pairing.
        self.assertEqual({r[1] for r in models("UC San Francisco", "Sandler-Moore")}, {"LC", "MS"})
