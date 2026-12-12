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

    def record(self, buyer, ref):
        row, = [r for r in self.rows if r["buyer"] == buyer and r["ref"] == ref]
        return row

    def test_unique_actions_with_first_party_evidence(self):
        hosts = {
            "EBMUD": {"www.ebmud.com"},
            "Contra Costa": {"contra-costa.legistar.com"},
            "OCWD": {"www.ocwd.com"},
            "San Diego": {"www.sandiego.gov", "apps.sandiego.gov"},
            "Metropolitan": {"www-admin.mwdh2o.com"},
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
                for field in ("source", "context"):
                    if field in row:
                        url = urlsplit(row[field])
                        self.assertEqual(url.scheme, "https")
                        self.assertIn(url.netloc, hosts[row["buyer"]])
                        self.assertTrue(url.path)

    def test_units_and_amounts_reconcile(self):
        for row in self.rows:
            with self.subTest(ref=row["ref"]):
                self.assertIs(type(row["systems"]), int)
                self.assertIn(row["kind"], {"System", "System + service", "Accessory", "Service"})
                if row["kind"] in ("Service", "Accessory"):
                    self.assertEqual(row["systems"], 0)
                else:
                    self.assertGreater(row["systems"], 0)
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
