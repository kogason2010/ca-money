"""The company profile page joins four sources by name, so every name must be accounted for."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import lab_companies as lc  # noqa: E402


def load(name):
    return json.loads((ROOT / "data" / "lab" / f"{name}.json").read_text(encoding="utf-8"))


class CompanyNameTests(unittest.TestCase):
    def test_every_name_in_the_research_files_is_joined_once(self):
        names = load("company-names")
        market = load("market-research")
        used = {c["name"] for c in market["companies"]} | {r["vendor"] for r in load("local-procurement")["records"]}
        used |= set(load("instrument-orders")["vendors"])
        for site in market["facilities"]:
            for vendor, *_ in site["models"]:
                for v in (vendor.values() if isinstance(vendor, dict) else [vendor]):
                    used |= set(v if isinstance(v, list) else [v])
        for name in used:
            homes = [name in lc.COMPANIES, name in names["names"], name in names["older"], name in names["unlisted"]]
            self.assertEqual(sum(homes), 1, name)
        for group in ("names", "older"):
            self.assertLessEqual(set(names[group].values()), set(lc.COMPANIES))
            self.assertLessEqual(set(names[group]), used, "a joined name is no longer used")
        self.assertLessEqual(set(names["unlisted"]), used)

    def test_product_lines_use_known_companies_techniques_and_sources(self):
        doc = load("product-lines")
        keys = [t[0] for t in doc["techniques"]]
        families = [f for t in doc["techniques"] for f in t[2]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(families), len(set(families)), "a technique belongs to one row")
        self.assertLessEqual({m[1] for s in load("market-research")["facilities"] for m in s["models"]}, set(families))
        for name, maker in doc["companies"].items():
            self.assertIn(name, lc.COMPANIES)
            self.assertTrue(maker["scope"], name)
            self.assertTrue(all(s["url"].startswith("https://") for s in maker["sources"]), name)
            self.assertLessEqual(set(maker["lines"]), set(maker.get("checked", keys)), name)
            used = {source for models in maker["lines"].values() for _, source in models}
            self.assertLessEqual(used, set(range(1, len(maker["sources"]) + 1)), name)
            for technique, models in maker["lines"].items():
                self.assertEqual(len(models), len({m for m, _ in models}), (name, technique))


if __name__ == "__main__":
    unittest.main()
