"""Verify procurement scope and price bases against the cited local actions."""
import json
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit


class LocalProcurementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "data/lab/local-procurement.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        cls.buyers = data["buyers"]
        cls.rows = data["records"]
        cls.sites = data["sites"]

    def record(self, buyer, ref):
        row, = [r for r in self.rows if r["buyer"] == buyer and r["ref"] == ref]
        return row

    def test_unique_actions_with_first_party_evidence(self):
        hosts = {
            "EBMUD": {"www.ebmud.com"},
            "Contra Costa": {"contra-costa.legistar.com"},
            "OCWD": {"www.ocwd.com"},
            "San Diego": {"www.sandiego.gov", "apps.sandiego.gov"},
            "Metropolitan": {"www.mwdh2o.com"},
        }
        self.assertEqual(set(self.buyers), {r["buyer"] for r in self.rows})
        keys = set()
        for row in self.rows:
            with self.subTest(ref=row["ref"]):
                key = row["buyer"], row["ref"], row["vendor"]
                self.assertNotIn(key, keys)
                keys.add(key)
                self.assertEqual(date.fromisoformat(row["date"]).isoformat(), row["date"])
                self.assertIn(row["stage"], {"Approval", "Award", "Order", "Agreement"})
                for field in ("ref", "title", "vendor", "family", "note", "source"):
                    self.assertTrue(row[field].strip())
                sources = [row[field] for field in ("source", "context", "locationSource") if field in row]
                if "followUp" in row:
                    sources.append(row["followUp"]["source"])
                if row["site"] and self.sites[row["site"]].get("citySource"):
                    sources.append(self.sites[row["site"]]["citySource"])
                for source in sources:
                    url = urlsplit(source)
                    self.assertEqual(url.scheme, "https")
                    self.assertIn(url.netloc, hosts[row["buyer"]])
                    self.assertTrue(url.path)

    def test_location_provenance(self):
        self.assertEqual(set(self.sites), {r["site"] for r in self.rows if r["site"]})
        for row in self.rows:
            with self.subTest(ref=row["ref"]):
                evidence = row["locationBasis"]
                if evidence == "Buyer only":
                    self.assertIsNone(row["site"])
                    self.assertNotIn("locationSource", row)
                    continue
                place = self.sites[row["site"]]
                self.assertEqual(place["buyer"], row["buyer"])
                self.assertTrue(place["city"] and place["name"])
                if evidence in ("PO ship-to", "Contract delivery"):
                    self.assertEqual(row["stage"], "Order" if evidence == "PO ship-to" else "Agreement")
                    self.assertTrue(place["address"])
                    if evidence == "Contract delivery":
                        self.assertTrue(row["locationSource"].endswith("#page=9"))
                else:
                    self.assertIn(evidence, ("Staff report", "Named in decision"))
                    self.assertIn(row["stage"], ("Approval", "Award"))
                    self.assertTrue(place["citySource"])
                    if evidence == "Staff report":
                        self.assertIn("locationSource", row)

    def test_do_not_infer_destinations_from_buyer_or_other_contracts(self):
        self.assertIsNone(self.record("EBMUD", "Motion 038-21")["site"])
        self.assertIsNone(self.record("Contra Costa", "File 26-3619")["site"])
        self.assertEqual(self.record("EBMUD", "Motion 144-26")["site"], "sd1")
        self.assertEqual(self.sites["sd1"]["city"], "Oakland")
        self.assertEqual(self.sites["anthony"]["city"], "Fountain Valley")
        self.assertEqual(self.sites["mwd"]["city"], "La Verne")
        self.assertEqual({r["site"] for r in self.rows if r["buyer"] == "Metropolitan"}, {"mwd"})
        expected = {"Order": 4, "Agreement": 1, "Award": 12, "Approval": 5}
        for stage, total in expected.items():
            self.assertEqual(sum(r["systems"] for r in self.rows if r["stage"] == stage), total)
        self.assertEqual(sum(r["systems"] for r in self.rows if r["site"] is None), 1)

    def test_san_diego_ship_to_and_service(self):
        for ref, site, count in [
            ("PO 4500098564", "alvarado", 0), ("PO 4500077764", "crime", 1),
            ("PO 4500058489", "alvarado", 2), ("PO 4500049462", "alvarado", 1),
            ("PO 4500042158", "mwpe", 0), ("Agreement 87 SS 4280", "alvarado", 1)
        ]:
            row = self.record("San Diego", ref)
            self.assertEqual((row["site"], row["systems"]), (site, count))
        self.assertEqual(self.sites["alvarado"]["city"], "La Mesa")
        self.assertEqual(self.sites["crime"]["city"], "San Diego")
        self.assertEqual(self.sites["mwpe"]["address"], self.sites["alvarado"]["address"])

    def test_units_and_amounts_reconcile(self):
        for row in self.rows:
            with self.subTest(ref=row["ref"]):
                self.assertIs(type(row["systems"]), int)
                self.assertIn(row["kind"], {"System", "System + service", "Accessory", "Service"})
                if row["kind"] in ("Service", "Accessory"):
                    self.assertEqual(row["systems"], 0)
                else:
                    self.assertGreater(row["systems"], 0)
                if "systemModels" in row:
                    self.assertTrue(row["systemModels"])
                    self.assertEqual(len(row["systemModels"]), row["systems"])
                    self.assertTrue(all(label.strip() for label in row["systemModels"]))
                amount = row["amountCents"]
                if amount is not None:
                    self.assertIs(type(amount), int)
                    self.assertGreaterEqual(amount, 0)
                if row.get("ceiling"):
                    self.assertIsNotNone(amount)
                if "capCents" in row:
                    self.assertTrue(row["lines"])
                    self.assertFalse(row.get("ceiling"))
                    self.assertIs(type(row["capCents"]), int)
                    self.assertGreaterEqual(row["capCents"], amount)
                if "lines" in row:
                    for label, cents in row["lines"]:
                        self.assertTrue(label.strip())
                        self.assertIs(type(cents), int)
                    self.assertEqual(sum(cents for _, cents in row["lines"]), amount)

    def test_san_diego_hardware_support_and_limit(self):
        row = self.record("San Diego", "Agreement 87 SS 4280")
        self.assertEqual((row["vendor"], row["systems"], row["family"]), ("Shimadzu", 1, "LC-MS"))
        self.assertEqual([c for _, c in row["lines"]], [35978428, 10136325, 11868960])
        self.assertEqual((row["amountCents"], row["capCents"]), (57983713, 63000000))
        toc = self.record("San Diego", "PO 4500058489")
        self.assertEqual((toc["systems"], toc["amountCents"]), (2, 6161964))
        self.assertEqual(self.record("San Diego", "PO 4500042158")["systems"], 0)

    def test_metropolitan_three_awards_nine_systems(self):
        rows = [r for r in self.rows if r["buyer"] == "Metropolitan" and r["date"] == "2024-04-09"
                and r["ref"].startswith("Item 7-1 ")]
        self.assertEqual(len(rows), 3)
        self.assertEqual({r["vendor"]: (r["family"], r["systems"]) for r in rows},
                         {"Agilent": ("GC-MS", 4), "SCIEX": ("LC-MS", 1), "Thermo Fisher": ("IC", 4)})
        self.assertEqual(sum(r["amountCents"] for r in rows), 290475500)

    def test_decisions_control_over_quotes_and_add_ons(self):
        unpriced = self.record("OCWD", "Resolution 21-11-167")
        self.assertIsNone(unpriced["amountCents"])
        self.assertNotIn("systemModels", unpriced)
        self.assertNotIn("systemModels", self.record("EBMUD", "Motion 144-26"))
        self.assertEqual(unpriced["followUp"]["ceilingCents"], 49654000)
        self.assertEqual(unpriced["systems"], 1)
        ic = self.record("OCWD", "Resolution 24-10-127")
        self.assertEqual((ic["family"], ic["systems"], ic["amountCents"]), ("IC-MS", 1, 33484500))
        for ref in ("Resolution 25-10-184", "Resolution 26-2-37"):
            self.assertEqual(self.record("OCWD", ref)["kind"], "Accessory")
        for buyer, ref, limit in [
            ("OCWD", "Resolution 25-7-116", 46668200),
            ("OCWD", "Resolution 23-8-108", 23257700),
            ("Contra Costa", "File 26-3619", 10718400),
        ]:
            row = self.record(buyer, ref)
            self.assertEqual((row["kind"], row["ceiling"], row["amountCents"]), ("Service", True, limit))
