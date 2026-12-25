"""Do the fixed statements in the site's notes still match the data, and do all files add up?

Run on pull requests (python tests/check_statements.py). Its name keeps it out of
"unittest discover", so a sentence that has gone stale never blocks the monthly data update.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    return json.loads((ROOT / "data" / path).read_text(encoding="utf-8"))


class Statements(unittest.TestCase):
    """If one of these fails after a data update, correct the sentence in index.html."""
    html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_state_coverage(self):
        years = {y["fiscalYear"]: y["departments"] for y in load("state/index.json")["years"]}
        self.assertIn(f"{years['2016-17']} business units in 2016–17, against about 180 from 2020–21 on", self.html)
        self.assertTrue(all(175 <= n <= 185 for fy, n in years.items() if fy >= "2020-21"), years)

    def test_departments_described_as_missing_are_missing(self):
        for path in (ROOT / "data/state").glob("fy*.json"):
            doc = json.loads(path.read_text(encoding="utf-8"))
            codes = {d[0] for d in doc["departments"]}
            # Caltrans, Motor Vehicles, Corrections and Rehabilitation, Justice
            self.assertFalse(codes & {"2660", "2740", "5225", "0820"}, path.name)

    def test_no_university_payments_in_the_lab_view(self):
        for path in (ROOT / "data/lab").glob("fy*.json"):
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse([d for d in doc["departments"] if "univ" in d[1].lower()], path.name)

    def test_low_coverage_years(self):
        years = [y for y in load("state/index.json")["years"]]
        latest = next(y for y in years if y["complete"])
        low = {y["fiscalYear"] for y in years if y["departments"] < 0.75 * latest["departments"]}
        self.assertEqual(max(low), "2018-19", "the lab notes say 'before 2019–20'")

    def test_cities_without_fire_spending(self):
        doc = load("local/cities-2024-25.json")
        fire = doc["groups"].index("fire")
        none = sum(e[3][fire] == 0 for e in doc["entities"])
        self.assertIn(f"In 2024–25, {none} of {len(doc['entities'])} cities reported no fire spending", self.html)

    def test_unemployment_swing(self):
        def edd(fy):
            doc = load(f"state/fy{fy}.json")
            x = next(i for i, d in enumerate(doc["departments"]) if d[0] == "7100")
            return sum(f[3] for f in doc["flows"] if f[1] == x) / 1e11
        self.assertIn(f"rose ${edd('2020-21') - edd('2019-20'):.1f} billion in 2020–21 and fell "
                      f"${edd('2020-21') - edd('2021-22'):.1f} billion in 2021–22", self.html)

    def test_population_agreement(self):
        checks = load("local/index.json")["cities"]["populationCheck"]["years"]
        recent = [v for fy, v in checks.items() if fy >= "2020-21"]
        share = sum(v["within3"] for v in recent) / sum(v["compared"] for v in recent)
        self.assertIn(f"{share * 100:.0f}% of cities and nearly every county are within 3%", self.html)

    def test_population_swaps(self):
        fixes = load("local/index.json")["cities"]["corrections"]
        years = {n: {c["fiscalYear"] for c in fixes if c["entity"] == n} for n in ("Mountain View", "Imperial")}
        self.assertEqual(years["Mountain View"], {"2017-18", "2020-21", "2021-22", "2022-23", "2023-24"})
        self.assertEqual(years["Imperial"], {"2018-19", "2020-21", "2022-23"})
        wrong = []
        for c in fixes:
            if c["entity"] == "Mountain View":
                row = next(e for e in load(f"local/cities-{c['fiscalYear']}.json")["entities"] if e[0] == "Mountain View")
                wrong.append(sum(row[3]) / c["reportedPopulation"])
        self.assertIn(f"${round(min(wrong), -3):,.0f} to ${round(max(wrong), -3):,.0f} per resident", self.html)

    def test_totals_agree_across_files(self):
        for entry in load("state/index.json")["years"]:
            doc = load("state/" + entry["file"])
            total = doc["totals"]["netCents"]
            self.assertEqual(sum(f[3] for f in doc["flows"]), total, entry["file"])
            self.assertEqual(sum(f[3] for f in doc["fundDetail"]), total, entry["file"])
            self.assertEqual(len(doc["departments"]), entry["departments"])
        for entry in load("lab/index.json")["years"]:
            doc = load("lab/" + entry["file"])
            for rows, column in ((doc["flows"], 3), (doc["vendors"], 2), (doc["accounts"], 4)):
                self.assertEqual(sum(r[column] for r in rows), entry["cents"], entry["file"])
        index = load("local/index.json")
        for kind in ("cities", "counties"):
            for fy in index[kind]["years"]:
                doc = load(f"local/{kind}-{fy}.json")
                for e in doc["entities"]:
                    sums = dict.fromkeys(doc["groups"], 0)
                    for line, value in e[6]:
                        sums[doc["lines"][line][0]] += value
                    self.assertEqual(list(sums.values()), e[3], f"{e[0]} {fy}")


if __name__ == "__main__":
    unittest.main()
