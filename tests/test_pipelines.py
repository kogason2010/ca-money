"""Offline tests for the data pipelines (no network). Run: python -m unittest discover tests"""
import io
from collections import defaultdict
import json
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cpi  # noqa: E402
import population_check as popc  # noqa: E402
import lab_companies as lc  # noqa: E402
import compare_lab_data as compare  # noqa: E402
import lab_pipeline as lab  # noqa: E402
import department_names as dn  # noqa: E402
import local_pipeline as lp  # noqa: E402
import state_pipeline as sp  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "spending_sample.csv"


class StatePipelineTests(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(sp.fy_label(2025), "2025-26")
        self.assertEqual(sp.fy_label(2099), "2099-00")
        self.assertEqual(sp.period_month(2025, 1), "July 2025")
        self.assertEqual(sp.period_month(2025, 6), "December 2025")
        self.assertEqual(sp.period_month(2025, 7), "January 2026")
        self.assertEqual(sp.period_month(2025, 12), "June 2026")

    def test_to_milli_is_exact(self):
        self.assertEqual(sp.to_milli("-606.770"), -606770)
        self.assertEqual(sp.to_milli("20809.400"), 20809400)
        self.assertEqual(sp.to_milli(""), 0)
        self.assertEqual(sp.to_milli("12345678901.235"), 12345678901235)

    def test_pointer_parsing(self):
        text = ('FileName,UploadDate,FileSize,Download\n'
                '"Spending_FY25P11.csv","2026-08-01","1 GB","https://x/Spending_FY25P11.csv"\n'
                '"README.txt","2026-08-01","1 KB","https://x/readme"\n')
        self.assertEqual([(f["fileYear"], f["period"]) for f in sp.read_pointer(text)], [(2025, 11)])

    def test_discovery_finds_unlisted_files(self):
        exists = {sp.FILE_URL.format(yy=y % 100, pp=p) for y in (2016, 2025) for p in range(1, 13)}
        exists |= {sp.FILE_URL.format(yy=26, pp=1), sp.FILE_URL.format(yy=26, pp=2)}
        probe = lambda url: {"lastModified": "Sat, 07 Nov 2026 18:05:04 GMT", "size": 10} if url in exists else None  # noqa: E731
        pointer = [{"file": "Spending_FY25P11.csv", "fileYear": 2025, "period": 11}]
        found = sp.discover_files(pointer, probe=probe)
        names = [f["file"] for f in found]
        self.assertIn("Spending_FY25P12.csv", names)  # not listed, but exists
        self.assertIn("Spending_FY26P02.csv", names)
        self.assertNotIn("Spending_FY26P03.csv", names)
        self.assertEqual(len(found), 26)

    def test_plan_rereads_everything_when_anything_changes(self):
        files = [{"file": f"Spending_FY{y % 100}P{p:02d}.csv", "fileYear": y, "period": p,
                  "lastModified": "a", "size": 1} for y in (2023, 2024) for p in range(1, 13)]
        index = {"schema": sp.SCHEMA, "sourceFiles": {f["file"]: ["a", 1] for f in files}}
        self.assertEqual(sp.plan_years(files, index, full=False), [])
        self.assertEqual(sp.plan_years(files, index, full=True), [2023, 2024])
        files[3]["lastModified"] = "b"
        self.assertEqual(sp.plan_years(files, index, full=False), [2023, 2024])
        self.assertEqual(sp.plan_years(files[:3], {"schema": 1}, full=False), [2023])

    def test_state_plan_rejects_a_missing_published_month_even_on_full_rebuild(self):
        files = [{"file": "P01", "fileYear": 2025, "lastModified": "today", "size": 10}]
        previous = {"sourceFiles": {"P01": ["old", 9], "P02": ["old", 8]}}
        for full in (True, False):
            with self.assertRaisesRegex(ValueError, "missing monthly files: P02"):
                sp.plan_years(files, previous, full)

    def test_state_index_checks_planned_months_before_writing(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            incoming = root / "parts"
            incoming.mkdir()
            snapshot = root / "fy2025-26.json"
            snapshot.write_text("previously published data")
            index = root / "index.json"
            index.write_text('{"sourceFiles":{"P01":["old",1]}}')
            args = SimpleNamespace(incoming=str(incoming), expected="[2025]", expected_files='["P01","P02"]')
            with patch.object(sp, "DATA_DIR", root):
                for names, error in [(["P01"], "missing monthly files: P02"),
                                     (["P01", "P01", "P02"], "duplicate monthly file: P01")]:
                    doc = {"years": {}, "files": [{"file": n} for n in names], "stats": {}}
                    (incoming / "part-2025.json").write_text(json.dumps(doc))
                    with self.assertRaisesRegex(ValueError, error):
                        sp.cmd_index(args)
                    self.assertEqual(snapshot.read_text(), "previously published data")
                    self.assertIn("P01", json.loads(index.read_text())["sourceFiles"])

    def test_rows_are_assigned_to_their_own_fiscal_year(self):
        with open(FIXTURE, newline="") as fh:
            agg = sp.aggregate_rows(fh, file_year=2025)
        self.assertEqual(agg["rows"], 10)
        self.assertEqual(agg["bad"], 0)
        self.assertEqual(agg["otherYear"], 1)
        self.assertEqual(sorted(agg["years"]), [2024, 2025])
        late = sp.build_summary(2024, agg["years"][2024], [])
        self.assertEqual(late["totals"]["netCents"], 5635000)
        self.assertEqual(late["periods"], [12])

    def test_summary_is_exact_in_cents(self):
        with open(FIXTURE, newline="") as fh:
            agg = sp.aggregate_rows(fh, file_year=2025)
        src = [{"file": "Spending_FY25P11.csv", "lastModified": "Sat, 07 Nov 2026 18:05:04 GMT"}]
        doc = sp.build_summary(2025, agg["years"][2025], src)
        self.assertEqual(doc["fiscalYear"], "2025-26")
        self.assertEqual(doc["unit"], "cents")
        self.assertFalse(doc["complete"])
        self.assertEqual(doc["through"], "May 2026")
        self.assertIn("Legislative, Judicial, & Exec", doc["agencies"])
        expected_milli = 24350 - 606770 + 319080 + 9435000 + 20809400 + 33243430 - 36050 + 1000004 + 10005
        self.assertEqual(doc["totals"]["netCents"], round(expected_milli / 10))
        # per-flow cents can differ from the exact total by a fraction of a cent each
        self.assertLessEqual(abs(sum(f[3] for f in doc["flows"]) - doc["totals"]["netCents"]), len(doc["flows"]))
        self.assertIn(sp.FUND_MISSING, doc["funds"])
        self.assertIn(sp.TYPE_MISSING, doc["spendTypes"])
        # departments are keyed by business unit (one entry each)
        bus = [d[0] for d in doc["departments"]]
        self.assertEqual(len(bus), len(set(bus)))
        sch = bus.index("0954")
        self.assertEqual(sum(v for _f, d, _t, v in doc["flows"] if d == sch), round((319080 + 1000004) / 10))

    def test_part_round_trip_and_merge(self):
        with open(FIXTURE, newline="") as fh:
            agg = sp.aggregate_rows(fh, file_year=2025)
        doc = sp.part_to_json(2025, [], agg["years"], {"rows": 10})
        back = sp.part_from_json(json.loads(json.dumps(doc)))
        merged = {}
        sp.merge_into(merged, back)
        sp.merge_into(merged, back)
        self.assertEqual(merged[2024]["rows"], 2)
        self.assertEqual(sum(merged[2025]["flows"].values()), 2 * sum(agg["years"][2025]["flows"].values()))

    def test_missing_column_is_an_error(self):
        with self.assertRaises(ValueError):
            sp.aggregate_rows(io.StringIO("business_unit,monetary_amount\n1,2\n"))


class LocalPipelineTests(unittest.TestCase):
    def test_reconciliation_requires_both_totals_and_exact_amounts(self):
        published = [{"entity_name": k, "total_expenditures": v} for k, v in
                     [("match", "0"), ("missing", "0"), ("different", "100"), ("null", None)]]
        calculated = [{"entity_name": k, "v": v} for k, v in
                      [("match", "0.00"), ("extra", "10"), ("different", "99.99"), ("null", "0")]]
        with patch.object(lp, "get_json", side_effect=[published, calculated]):
            check, = lp.reconcile_totals("cities", [2024])
        self.assertEqual((check["entities"], check["matched"]), (5, 1))
        self.assertEqual(check["mismatched"], ["different", "extra", "missing", "null"])
        self.assertEqual(check["largestGap"], {"name": "different", "percent": 0.01})

    def test_city_buckets(self):
        b = lambda cat, s1, line: lp.bucket_for("cities", cat, s1, line)  # noqa: E731
        gg = "General Government and Public Safety"
        self.assertEqual(b(gg, "Public Safety", "Police"), "police")
        self.assertEqual(b(gg, "Public Safety", "Emergency Medical Services"), "fire")
        self.assertEqual(b(gg, "Public Safety", "Street Lighting"), "streets")
        self.assertEqual(b(gg, "Public Safety", "Animal Regulation"), "safety_other")
        self.assertEqual(b(gg, "General Government", "Legislative"), "admin")
        self.assertEqual(b("Health and Culture and Leisure", "Health", "Sewers"), "sanitation")
        self.assertEqual(b("Health and Culture and Leisure", "Health", "Social Services"), "health")
        self.assertEqual(b("Health and Culture and Leisure", "Culture and Leisure", "Libraries"), "libraries")
        self.assertEqual(b("Debt Service and Capital Outlay", "Capital Outlay", "Transportation"), "capital")
        self.assertEqual(b("Debt Service and Capital Outlay", "Debt Service", "Interest"), "debt")
        self.assertIsNone(b("Water Enterprise Fund", "Operating Expenses", "Pumping"))

    def test_county_buckets(self):
        b = lambda cat, s1: lp.bucket_for("counties", cat, s1, "")  # noqa: E731
        self.assertEqual(b("Public Protection", "Police Protection"), "sheriff")
        self.assertEqual(b("Public Protection", "Protection – Other"), "safety_other")
        self.assertEqual(b("Public Assistance", "Welfare"), "assistance")
        self.assertEqual(b("Public Ways and Facilities, Health, and Sanitation", "Public Ways and Facilities"), "roads")
        self.assertEqual(b("Education and Recreation and Cultural Services", "Education"), "recreation")
        self.assertIsNone(b("Hospital Enterprise Fund Fund", "Operating Expenses"))

    def test_shape_year(self):
        rows = [
            {"entity_name": "Pasadena", "county": "Los Angeles", "estimated_population": "140631",
             "category": "General Government and Public Safety", "subcategory_1": "Public Safety",
             "subcategory_2": "Police_Current Expenditures", "v": "112027030"},
            {"entity_name": "Pasadena", "county": "Los Angeles", "estimated_population": "140631",
             "category": "Health and Culture and Leisure", "subcategory_1": "Culture and Leisure",
             "subcategory_2": "Libraries_Current Expenditures", "v": "16205454"},
            {"entity_name": "Pasadena", "county": "Los Angeles", "estimated_population": "140631",
             "category": "Debt Service and Capital Outlay", "subcategory_1": "Capital Outlay",
             "subcategory_2": "Transportation", "v": "1000"},
            {"entity_name": "Pasadena", "county": "Los Angeles", "estimated_population": "140631",
             "category": "Water Enterprise Fund", "subcategory_1": "Operating Expenses",
             "subcategory_2": "Pumping", "v": "5"},
        ]
        doc = lp.shape_year("cities", 2025, rows)
        self.assertEqual(doc["fiscalYear"], "2024-25")
        name, county, pop, values, capital, debt, lines = doc["entities"][0]
        self.assertEqual((name, county, pop), ("Pasadena", "Los Angeles", 140631))
        self.assertEqual(values[doc["groups"].index("police")], 112027030)
        self.assertEqual(values[doc["groups"].index("libraries")], 16205454)
        self.assertEqual(sum(values), 112027030 + 16205454)
        self.assertEqual((capital, debt), (1000, 0))
        self.assertEqual(len(lines), 2)
        self.assertEqual(doc["lines"][lines[0][0]], ["police", "Police"])

    def test_population_swap_is_undone(self):
        def doc(fy, mv, ms, para):
            normal = [[f"City {i}", "X", 10000 + i, [15_000_000], 0, 0, []] for i in range(20)]
            return {"fiscalYear": fy, "entities": normal + [
                ["Mountain View", "Santa Clara", mv, [200_000_000], 0, 0, []],
                ["Mt. Shasta", "Siskiyou", ms, [6_000_000], 0, 0, []],
                ["Paradise", "Butte", para, [30_000_000], 0, 0, []],
                ["Vernon", "Los Angeles", 207, [70_000_000], 0, 0, []]]}
        # the swap appears in most years, so a majority vote would get it backwards
        docs = {"2017-18": doc("2017-18", 3385, 81527, 26572), "2018-19": doc("2018-19", 81992, 3283, 4590),
                "2019-20": doc("2019-20", 82272, 3375, 4631), "2020-21": doc("2020-21", 3247, 83128, 6000),
                "2021-22": doc("2021-22", 3204, 83864, 6100), "2024-25": doc("2024-25", 86513, 3179, 7000)}
        fixes = lp.fix_population_swaps(docs)
        self.assertEqual(sorted({c["fiscalYear"] for c in fixes}), ["2017-18", "2020-21", "2021-22"])
        mv = {fy: next(e for e in d["entities"] if e[0] == "Mountain View")[2] for fy, d in docs.items()}
        self.assertEqual(mv["2020-21"], 83128)
        self.assertEqual(mv["2018-19"], 81992)  # correct years untouched
        ms = next(e for e in docs["2017-18"]["entities"] if e[0] == "Mt. Shasta")
        self.assertEqual(ms[2], 3385)
        # Paradise's real drop after the 2018 Camp Fire and Vernon's tiny population are left alone
        self.assertEqual(next(e for e in docs["2017-18"]["entities"] if e[0] == "Paradise")[2], 26572)
        self.assertEqual(next(e for e in docs["2017-18"]["entities"] if e[0] == "Vernon")[2], 207)
        self.assertEqual(len(docs["2020-21"]["corrections"]), 2)

def make_xlsx(rows):
    """A minimal one-sheet workbook with inline strings, for the CPI parser."""
    import zipfile
    def cell(ref, v):
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    body = "".join(f'<row r="{i + 1}">' + "".join(cell(f"{chr(65 + j)}{i + 1}", v) for j, v in enumerate(r) if v != "") + "</row>"
                   for i, r in enumerate(rows))
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
             f"{body}</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


class CpiTests(unittest.TestCase):
    def test_reads_california_column_and_skips_forecasts(self):
        rows = [["CONSUMER PRICE INDICES"], ["Fiscal Year", "Los Angeles MSA", "Los Angeles % Change", "CALIFORNIA", "CALIFORNIA % Change"]]
        rows += [[f"{y}-{(y + 1) % 100:02d}", 200 + y - 2000, 1.0, 250.5 + (y - 2009), 2.0] for y in range(2009, 2025)]
        rows += [["2025-26 f/", 999, 1, 999, 1], ["f/ May Revision Forecast, May 2026."], ["Updated: May 2026."]]
        doc = cpi.parse(cpi.read_sheet(make_xlsx(rows)))
        self.assertNotIn("2009-10", doc["california"])            # before FIRST_YEAR
        self.assertEqual(doc["california"]["2024-25"], 265.5)     # the CALIFORNIA column, not % change
        self.assertNotIn("2025-26", doc["california"])            # forecasts are never used
        self.assertEqual(doc["forecastYears"], ["2025-26"])
        self.assertEqual(doc["workbookUpdated"], "May 2026")

    def test_column_names(self):
        self.assertEqual([cpi.col_index(c) for c in ("A", "Z", "AA", "AB")], [0, 25, 26, 27])
        self.assertEqual([cpi.col_name(i) for i in (0, 25, 26)], ["A", "Z", "AA"])


class LabTests(unittest.TestCase):
    def test_published_vendor_assignments_and_totals(self):
        # A company index change must also reindex the accounts, flows and raw payees.
        directory = Path(__file__).resolve().parents[1] / "data/lab"
        index = json.loads((directory / "index.json").read_text(encoding="utf-8"))
        matcher = lc.Matcher()
        for entry in index["years"]:
            doc = json.loads((directory / entry["file"]).read_text(encoding="utf-8"))
            names = [name for name, _ in doc["companies"]]
            with self.subTest(year=entry["fiscalYear"]):
                self.assertEqual(len(names), entry["companies"])
                self.assertEqual(len(doc["departments"]), entry["departments"])
                self.assertEqual(doc["totals"]["cents"], entry["cents"])
                self.assertEqual(sum(flow[3] for flow in doc["flows"]), entry["cents"])
                for company, payee, _ in doc["vendors"]:
                    self.assertEqual(matcher(payee), names[company], payee)
                for company, name in enumerate(names):
                    flows = [f[3] for f in doc["flows"] if f[1] == company]
                    for table in ("accounts", "vendors"):
                        amounts = [row[-1] for row in doc[table] if row[0] == company]
                        # Each independently aggregated amount can round by half a cent.
                        self.assertLessEqual(2 * abs(sum(flows) - sum(amounts)),
                                             len(flows) + len(amounts), (name, table))

    def test_vendor_names_match_the_right_company(self):
        m = lc.Matcher()
        cases = {
            "THERMO ELECTRON N AMER LLC": "Thermo Fisher Scientific",
            "THERMO SCIENTIFIC PORTABLE": "Thermo Fisher Scientific",
            "FISHER SCIENTIFIC COMPANY LLC": "Fisher Scientific (Thermo Fisher)",
            "AB SCIEX LLC": "SCIEX",
            "PERKINELMER US LLC": "PerkinElmer",
            "PERKIN ELMER INFORMATICS INC": "PerkinElmer",
            "METTLER TOLEDO RAININ LLC": "Mettler-Toledo",
            "FRUIT GROWERS LABORATORY INC": "FGL Environmental",
            "WATERS TECHNOLOGIES CORP": "Waters",
            "AGILENT TECHNOLOGIES INC": "Agilent Technologies",
            "SHIMADZU SCIENTIFIC INSTRUMENT": "Shimadzu",
            "Shimadzu Scientific Instruments, Inc.": "Shimadzu",
            "TELEDYNE ADVANCED POLLUTION": "Teledyne",
            "VWR INTERNATIONAL LLC": "VWR (Avantor)",
            "THERMO ENV INSTRUMENTS LLC": "Thermo Fisher Scientific",
            "AMBILABS LLC": "Ambilabs and American Ecotech",
            "AMERICAN ECOTECH LC": "Ambilabs and American Ecotech",
            "MEASUREMENT TECH LABORATORIES": "Measurement Technology Laboratories",
            "MIRION TECH CANBERRA INC": "Mirion (Canberra)",
            "FULL SPECTRUM GROUP LLC": "Full Spectrum",
            "CLINICAL LAB OF SAN BERNARDINO": "Clinical Laboratory of San Bernardino",
            "FORENSIC ANALYTICAL CRIME LAB": "Forensic Analytical laboratories",
            "TESTAMERICA LABORATORIES INC": "TestAmerica",
            "LABORATORY EQUIPMENT CO": "Laboratory Equipment Company",
            "CA PACIFIC LAB INC": "CP Lab Safety",
        }
        for name, company in cases.items():
            self.assertEqual(m(name), company, name)

    def test_unrelated_payees_are_not_matched(self):
        m = lc.Matcher()
        for name in ["WATERSHED CONSERVATION AUTH", "THE ALICE WATERS INSTITUTE", "SIX SIGMA US", "SIGMA HEALTHSENSE INC",
                     "ELEMENTAL CONSTRUCTION INC", "WESTERN WATERS INC", "COLUMBIA TELECOM CORP", "HEADWATERS ENVIRONMENTAL INC",
                     "COUNTY OF FRESNO", "SPEXTRUM PLUMBING", "THERMAL ENGINEERING CO",
                     # clinical and life science, left out on purpose
                     "REVVITY HEALTH SCIENCES INC", "PERKINELMER HEALTH SCIENCES", "EUROFINS VIRACOR INC", "LIFE TECHNOLOGIES CORP",
                     "SHIMADZU PRCSN INSTRUMENTS INC", "Shimadzu Precision Instruments, Inc.",
                     "SHIMADZU MEDICAL SYSTEM USA", "ABBOTT RAPID DX N AMER LLC", "BIO-RAD LABORATORIES INC",
                     # look alike, but aren't
                     "METTLER COUNTY WATER DISTRICT", "SGS CONSTRUCTION INC", "ILLUMINATION INSTITUTE", "ECOTECH PEST MANAGEMENT INC",
                     "LACHATTE RYANS", "AMERICAN ECOTECHNOLOGY", "IN-SITU CONCRETE", "BUCHIGNANI FARMS", "CA PACIFIC LABOR GROUP", "JASCO PLUMBING", "UCTION SERVICES",
                     "FULL SPECTRUM OPERATIONS", "BASIC LABORATORIES OF ART", "CA LABOR FEDERATION", "MIRION TECHNOLOGIES GDS INC",
                     "TELEDYNE FLIR COMMERCIAL SYS", "TWINING INC", "FORENSIC ANALYTICAL CONSULTING"]:
            self.assertIsNone(m(name), name)

    def test_payees_left_out_on_purpose_have_a_reason_and_are_never_counted(self):
        m = lc.Matcher()
        labels = [label for label, _, _ in lc.EXCLUDED]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertTrue(all(why and patterns and all(p.startswith("^") for p in patterns) for _, why, patterns in lc.EXCLUDED))
        for payee, label in {"REVVITY OMICS INC": "Revvity", "HAMILTON CO": "Hamilton and Tecan", "SENSORS INC": "AVL and Sensors Inc",
                             "FORENSIC ANALYTICAL CONSULTING": "Forensic Analytical Consulting"}.items():
            self.assertEqual((m.excluded(payee), m(payee)), (label, None), payee)
        for payee in ("HAMILTON COUNTY", "AGILENT TECHNOLOGIES INC", "ABBOTT CONSTRUCTION"):
            self.assertIsNone(m.excluded(payee), payee)

    def test_every_company_has_a_known_segment_and_valid_patterns(self):
        import re
        for name, info in lc.COMPANIES.items():
            self.assertIn(info["segment"], lc.SEGMENTS, name)
            for pat in info["patterns"]:
                self.assertTrue(pat.startswith("^"), f"{name}: unanchored pattern {pat}")
                re.compile(pat)

    def test_vendor_build_keeps_previous_data_when_a_month_disappears(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.json").write_text('{"sourceFiles":{"P01":[],"P02":[]}}')
            with patch.object(lab, "DATA_DIR", root), patch.object(lab, "discover_files", return_value=[{"file": "P02"}]), \
                    patch.object(lab, "stream") as stream:
                for full in (True, False):
                    with self.assertRaisesRegex(ValueError, "missing monthly files: P01"):
                        lab.cmd_build(SimpleNamespace(full=full))
                stream.assert_not_called()

    def test_purchase_types(self):
        pt = lab.purchase_type
        self.assertEqual(pt("5362285", "Capital Asset Purchases", "Miscellaneous Machinery"), "equipment")
        self.assertEqual(pt("5368095", "Non-Capital Asset Purchases", "Miscellaneous Equipment"), "minor_equipment")
        self.assertEqual(pt("5390100", "Other Items of Expense", "Chemica/Drugs/Medic & Lab Supp"), "supplies")
        self.assertEqual(pt("5346320", "Information Technology", "IT Services - Hardware Maint"), "service")
        self.assertEqual(pt("5340580", "Consulting & Professional Svcs", "Consult & Prof Svcs Extern Oth"), "contract")
        self.assertEqual(pt("5440000", "Other Special Items of Expense", "Local Administration"), "program")
        self.assertEqual(pt("5390400", "Other Items of Expense", "Late Pymt Penalties - GC 927"), "other")
        for account in ("5362510", "5368930", "5346340"):
            self.assertEqual(pt(account, "", "Software Maintenance"), "software")
        # accounts whose family or name would mislead
        for account, category, name, expected in [
                ("5360550", "Capital Asset Purchases", "Equipment", "equipment"),
                ("5368990", "Non-Capital Asset Purchases", "Other Intangible Assets", "other"),
                ("5390880", "Other Items of Expense", "Other Items of Expense - Goods", "supplies"),
                ("5324150", "Facilities Operation", "Facilities Ops -Other (Goods)", "supplies"),
                ("5346700", "Information Technology", "IT Supplies (Paper, Toner, etc", "supplies"),
                ("5301800", "General Expense", "Services & Rentals - Other", "contract"),
                ("5390890", "Other Items of Expense", "Other Items of Expense - Svcs", "contract"),
                ("5450000", "Other Special Items of Expense", "Sales Discounts", "other"),
                ("5390950", "Other Items of Expense", "SCO Inbound Interface Dept Exp", "other")]:
            self.assertEqual(pt(account, category, name), expected, name)
        self.assertTrue(set(lab.ACCOUNT_TYPES.values()) <= set(lab.TYPE_KEYS))
        self.assertEqual(len(lab.PURCHASE_TYPES), 8)

    def test_short_download_retries_before_processing_any_payments(self):
        header = ",".join(lab.NEEDED) + "\n"
        record = ",".join(["1"] * len(lab.NEEDED)) + "\n"
        prefix = (header + record).encode()
        complete = prefix + record.encode()
        file = {"url": "test", "file": "sample", "size": len(complete)}
        seen = []

        def consume(rows):
            seen.extend(rows)
            return len(seen)

        with patch.object(lab, "request", side_effect=[io.BytesIO(prefix), io.BytesIO(complete)]), \
                patch.object(lab.time, "sleep"):
            self.assertEqual(lab.stream(file, consume), 2)
        self.assertEqual(len(seen), 2)

    def test_cents_round_half_away_from_zero(self):
        self.assertEqual([lab.cents(v) for v in (5, 4, -5, -4, 100000505, -10005)], [1, 0, -1, 0, 10000051, -1001])

    def test_aggregate_and_build(self):
        header = ("business_unit,agency_name,department_name,document_id,related_document,accounting_date,fiscal_year_begin,"
                  "accounting_period,VENDOR_NAME,account,account_type,account_category,account_sub_category,account_description,"
                  "fund_code,monetary_amount\n")
        def row(bu, fy, per, vendor, acct, cat, desc, amt):
            return f'"{bu}","Environmental Protection","Dept {bu}","x","","2025-01-01","{fy}","{per}","{vendor}","{acct}","t","{cat}","s","{desc}","0001","{amt}"\n'
        text = header + "".join([
            row("3960", 2024, 5, "AGILENT TECHNOLOGIES INC", "5362285", "Capital Asset Purchases", "Miscellaneous Machinery", "1000.005"),
            row("3960", 2024, 12, "AGILENT TECHNOLOGIES INC", "5390100", "Other Items of Expense", "Chemica/Drugs/Medic & Lab Supp", "-10.00"),
            row("3900", 2024, 12, "WATERSHED COUNCIL", "5390100", "Other Items of Expense", "x", "999"),
            row("3900", 2023, 7, "RESTEK CORP", "5390100", "Other Items of Expense", "Chemica/Drugs/Medic & Lab Supp", "50"),
        ])
        years, counts = {}, {"rows": 0, "matched": 0, "skipped": 0}
        lab.aggregate(lab.rows_of(io.StringIO(text)), years, lc.Matcher(), counts)
        self.assertEqual(counts, {"rows": 4, "matched": 3, "skipped": 0})
        self.assertEqual(sorted(years), [2023, 2024])            # each row in its own fiscal year
        partial = lab.build_year(2024, years[2024], {5, 12})
        self.assertFalse(partial["complete"])
        doc = lab.build_year(2024, years[2024], set(range(1, 13)))
        self.assertTrue(doc["complete"])
        self.assertEqual(doc["companies"], [["Agilent Technologies", "instruments"]])
        self.assertEqual(doc["totals"]["cents"], 100001 - 1000)
        self.assertEqual(sorted(f[2] for f in doc["flows"]), [lab.TYPE_KEYS.index("equipment"), lab.TYPE_KEYS.index("supplies")])
        self.assertEqual(doc["vendors"], [[0, "AGILENT TECHNOLOGIES INC", 99001]])

    def test_left_out_payees_and_repeated_rows_are_reported(self):
        def row(vendor, amount, fy="2024"):
            return ",".join(["3960", "Agency", "Dept", fy, "5", vendor, "5390100", "t", "c", "s", "Lab Supp", amount]) + "\n"
        text = ",".join(lab.NEEDED) + "\n" + "".join([
            row("AGILENT TECHNOLOGIES INC", "10.004"), row("AGILENT TECHNOLOGIES INC", "10.004"), row("AGILENT TECHNOLOGIES INC", "11"),
            row("REVVITY OMICS INC", "7"), row("REVVITY OMICS INC", "7"), row("REVVITY HEALTH SCIENCES INC", "-1", "2023"), row("SOMEONE ELSE", "5")])
        years, left, seen = {}, defaultdict(int), {}
        counts = {"rows": 0, "matched": 0, "skipped": 0, "repeatedRows": 0, "repeatedAcrossFiles": 0, "repeatedMilli": 0}
        lab.aggregate(lab.rows_of(io.StringIO(text)), years, lc.Matcher(), counts, left, seen, "P01")
        self.assertEqual(counts, {"rows": 7, "matched": 3, "skipped": 0, "repeatedRows": 1, "repeatedAcrossFiles": 0, "repeatedMilli": 10004})
        self.assertEqual(sum(years[2024]["flows"].values()), 31008)   # repeated lines stay in the total
        self.assertEqual(lab.build_year(2024, years[2024], {5})["repeated"], [[0, 1, 1000]])
        again = ",".join(lab.NEEDED) + "\n" + row("AGILENT TECHNOLOGIES INC", "11")
        lab.aggregate(lab.rows_of(io.StringIO(again)), {}, lc.Matcher(), counts, None, seen, "P02")
        self.assertEqual((counts["repeatedRows"], counts["repeatedAcrossFiles"]), (2, 1))
        [group] = lab.left_out_list(left, {2023, 2024})
        self.assertEqual((group["label"], group["cents"]), ("Revvity", {"2023-24": -100, "2024-25": 1400}))
        self.assertEqual(group["payees"], ["REVVITY HEALTH SCIENCES INC", "REVVITY OMICS INC"])

    def test_rebuilt_data_is_compared_with_the_published_data(self):
        def data(version="1", files="a", vendors=(("AGILENT", 100),), kind=0):
            doc = {"companies": [["Agilent", "instruments"], ["New", "labs"]], "departments": [["1", "D", "A"]],
                   "vendors": [[0 if name == "AGILENT" else 1, name, v] for name, v in vendors],
                   "flows": [[0, 0, kind, sum(v for _, v in vendors)]], "accounts": [], "totals": {"cents": sum(v for _, v in vendors), "rows": 1}}
            return {"companiesVersion": version, "sourceFiles": files, "stats": {}, "years": [],
                    "purchaseTypes": [["equipment"], ["supplies"]]}, {"2024-25": doc}
        self.assertEqual(compare.compare(data(), data())[1], [])
        self.assertTrue(compare.compare(data(), data(kind=1))[1])                                   # same rules: nothing may change
        self.assertEqual(compare.compare(data(), data("2", kind=1))[1], [])                         # new rules may recategorize
        self.assertEqual(compare.compare(data(), data("2", vendors=(("AGILENT", 100), ("X", 9000))))[1], [])
        self.assertTrue(compare.compare(data(), data("2", vendors=(("AGILENT", 101),)))[1])         # but not change a counted payee
        self.assertTrue(compare.compare(data(), data("2", vendors=(("X", 9000),)))[1])              # or lose one
        self.assertEqual(compare.compare(data(), data("2", files="b", vendors=(("X", 1),)))[1], [])  # other source files

    def test_plan_rereads_when_files_or_company_list_change(self):
        files = [{"file": "Vendor_FY24P01.csv", "lastModified": "a", "size": 1}]
        index = {"schema": lab.SCHEMA, "companiesVersion": lc.VERSION, "sourceFiles": {"Vendor_FY24P01.csv": ["a", 1]}}
        self.assertFalse(lab.plan_changed(files, index))
        self.assertTrue(lab.plan_changed(files, {**index, "companiesVersion": "old"}))
        self.assertTrue(lab.plan_changed([{**files[0], "size": 2}], index))


class PopulationCheckTests(unittest.TestCase):
    def e4(self):
        rows = [["Table 2: E-4 Population Estimates"], ["State/County/City", "4/1/2020", "1/1/2023", "1/1/2024"],
                ["California"], ["Incorporated State Total", 1, 2, 3], ["Imperial County"],
                ["Imperial", 18000, 21800, 22000], ["Imperial Beach", 26000, 26200, 26100], ["Balance Of County", 5, 5, 5],
                ["San Diego County"], ["El Paso De Robles (Paso Robles)", 31000, 31500, 31600], ["Mount Shasta", 3200, 3210, 3220],
                ["Released on May 1, 2026"]]
        counties = [["Table 1: E-4"], ["State/County", "4/1/2020", "1/1/2023", "1/1/2024"], ["California", 1, 2, 3],
                    ["Imperial            ", 180000, 179000, 180500]]
        import zipfile
        one, two = make_xlsx(counties), make_xlsx(rows)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:   # two sheets with names, like DOF's workbook
            z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                       '<sheet name="Table 1 County State" sheetId="1" r:id="rId1"/><sheet name="Table 2 City County" sheetId="2" r:id="rId2"/>'
                       '</sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
            z.writestr("xl/worksheets/sheet1.xml", zipfile.ZipFile(io.BytesIO(one)).read("xl/worksheets/sheet1.xml"))
            z.writestr("xl/worksheets/sheet2.xml", zipfile.ZipFile(io.BytesIO(two)).read("xl/worksheets/sheet1.xml"))
        return buf.getvalue()

    def test_parse_names_and_years(self):
        dof = popc.parse_e4(self.e4())
        self.assertEqual(dof["city"]["imperial"], {2023: 21800, 2024: 22000})   # only January 1 columns
        self.assertIn("paso robles", dof["city"])                                # both names of a renamed city
        self.assertIn("el paso de robles", dof["city"])
        self.assertNotIn("balance of county", dof["city"])
        self.assertEqual(dof["county"]["imperial"][2024], 180500)
        self.assertEqual(popc.norm("Mt. Shasta"), "mount shasta")

    def test_swap_found_and_undone_once(self):
        dof = {"city": {k: {str(y): v for y, v in d.items()} for k, d in popc.parse_e4(self.e4())["city"].items()}}
        docs = {"2023-24": {"entities": [["Imperial", "Imperial", 26050, [1], 0, 0, []],
                                         ["Imperial Beach", "San Diego", 21950, [1], 0, 0, []],
                                         ["El Paso De Robles", "San Luis Obispo", 31700, [1], 0, 0, []]]}}
        fixes = popc.fix_swaps(docs, dof, "cities")
        self.assertEqual([(c["entity"], c["usedPopulation"]) for c in fixes], [("Imperial", 21950), ("Imperial Beach", 26050)])
        self.assertEqual(docs["2023-24"]["entities"][0][2], 21950)
        self.assertEqual(popc.fix_swaps(docs, dof, "cities"), [])               # nothing left to fix
        check = popc.check(docs, dof, "cities")
        self.assertEqual(check["years"]["2023-24"]["within3"], 3)
        self.assertEqual(check["outliers"], [])

    def test_large_differences_listed_only_for_the_current_series(self):
        dof = {"city": {"paradise": {"2020": 4000, "2025": 9686}}}
        docs = {"2019-20": {"entities": [["Paradise", "Butte", 5000, [1], 0, 0, []]]},
                "2024-25": {"entities": [["Paradise", "Butte", 11088, [1], 0, 0, []]]}}
        check = popc.check(docs, dof, "cities")
        self.assertEqual([o["fiscalYear"] for o in check["outliers"]], ["2024-25"])


class WriteJsonTests(unittest.TestCase):
    def test_same_data_with_new_timestamp_is_not_rewritten(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.json"
            self.assertTrue(lp.write_json(path, {"generatedAt": "a", "v": [1, (2, 3)]}))
            before = path.read_text()
            self.assertFalse(lp.write_json(path, {"generatedAt": "b", "v": [1, (2, 3)]}))
            self.assertEqual(path.read_text(), before)
            self.assertTrue(lp.write_json(path, {"generatedAt": "c", "v": [1, (2, 4)]}))
            self.assertIn('"c"', path.read_text())


class DepartmentNameTests(unittest.TestCase):
    def test_reading_order(self):
        self.assertEqual(dn.reading_order("Aging, California Department of"), "California Department of Aging")
        self.assertEqual(dn.reading_order("Health Care Services, State Department of"), "State Department of Health Care Services")
        self.assertEqual(dn.reading_order("California Highway Patrol, Department of the"), "Department of the California Highway Patrol")
        self.assertEqual(dn.reading_order("Governors of the California Community Colleges, Board of"),
                         "Board of Governors of the California Community Colleges")
        self.assertEqual(dn.reading_order("Pilot Commissioners for the Bays of San Francisco, San Pablo, and Suisun, Board of"),
                         "Board of Pilot Commissioners for the Bays of San Francisco, San Pablo, and Suisun")
        self.assertEqual(dn.reading_order("State-Local Realignment, 1991"), "State-Local Realignment, 1991")
        self.assertEqual(dn.reading_order("Judicial Branch"), "Judicial Branch")

    def test_build_keeps_four_digit_codes(self):
        doc = dn.build([{"orgCd": "4260", "webIndexName": "Health Care Services, State Department of"},
                        {"orgCd": "", "webIndexName": "x"}], "2026-27")
        self.assertEqual(doc["names"], {"4260": "State Department of Health Care Services"})
        self.assertIn("0650", doc["renamed"])
        self.assertIn("4250", doc["keep"])
        self.assertFalse(set(doc["renamed"]) & set(doc["keep"]))

    def test_unchanged_ignores_retrieval_date(self):
        import tempfile
        doc = dn.build([{"orgCd": "4260", "webIndexName": "Health Care Services, State Department of"}], "2026-27")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "names.json"
            self.assertFalse(dn.unchanged(doc, path))
            path.write_text(json.dumps({**doc, "retrieved": "2000-01-01"}))
            self.assertTrue(dn.unchanged(doc, path))
            path.write_text(json.dumps({**doc, "names": {}}))
            self.assertFalse(dn.unchanged(doc, path))


if __name__ == "__main__":
    unittest.main()
