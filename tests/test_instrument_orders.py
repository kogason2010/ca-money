import csv
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from instrument_orders import MIXED, TECHNIQUES, UNKNOWN, VENDORS, build, classify, price_cents


class InstrumentOrderTests(unittest.TestCase):
    def test_vendor_models_and_separate_techniques(self):
        for vendor, description, family in [
            ("Shimadzu", "LCMS-8060 service", "LC-MS"),
            ("Shimadzu", "Nexera autosampler maintenance", "LC"),
            ("Shimadzu", "Nexera UC service", "SFC"),
            ("Shimadzu", "Nexera IC system", "IC"),
            ("Shimadzu", "GCMS-QP2010 service", "GC-MS"),
            ("Shimadzu", "TOC-L analyzer", "TOC"),
            ("Thermo Fisher Scientific", "Dionex ICS-2100", "IC"),
            ("Thermo Fisher Scientific", "FIRST DEFENDER RM S1-T", "Raman"),
            ("Thermo Fisher Scientific", "TRUDEFENDER METER", "FTIR"),
            ("Thermo Fisher Scientific", "Nicolet 6700 RT-IR Advanced Gold", "FTIR"),
            ("Thermo Fisher Scientific", "First responder service RM", "Unclassified"),
            ("Agilent Technologies", "Nicolet 6700 RT-IR", "Unclassified"),
            ("Shimadzu", "First Defender RM", "Unclassified"),
            ("Shimadzu", "LC-2030C 3D overhaul", "LC"),
            ("Shimadzu", "LC-2060C", "LC"),
            ("Shimadzu", "LCMS-2050", "LC-MS"),
            ("Waters", "ACQUITY UPLC-MS/MS service", "LC-MS"),
            ("Bruker", "MALDI-TOF System (Mass Spectrometer)", "MALDI-TOF"),
            ("Bruker", "MALDI TOF/TOF mass spectrometry", "MALDI-TOF"),
            ("Bruker", "MALDI-TOF and Raman spectrometer", "Multiple families"),
            ("Shimadzu", "HPLC and LC-MS service", "Multiple families"),
            ("Agilent Technologies", "7890A GC with 5975 MSD", "GC-MS"),
            ("Agilent Technologies", "GC-MS and GC systems", "Multiple families"),
            ("Agilent Technologies", "GC 7890A", "GC"),
            ("Waters", "ACQUITY column", "LC"),
            ("PerkinElmer", "NexION service", "ICP-MS"),
            ("Bruker", "TENSOR 27 service", "FTIR"),
            ("Shimadzu", "Service on proprietary equipment", "Unclassified"),
            ("Shimadzu", "repairs on HPLC and FTIR systems", "Multiple families"),
            ("Shimadzu", "Gas Chromatograph-Mass Spectrometer", "GC-MS"),
        ]:
            with self.subTest(description=description):
                self.assertEqual(classify(vendor, description), family)

    def test_coupled_techniques_and_separate_instruments(self):
        for description, family in [
            ("IC-MS/MS with TSQ Quantis Plus", "IC-MS"),
            ("Dionex ICS-5000 IC–MS support", "IC-MS"),
            ("Ion Chromatograph Tandem Mass Spectrometer", "IC-MS"),
            ("ion chromatography / mass spectrometry", "IC-MS"),
            ("liquid chromatograph–tandem mass spectrometer", "LC-MS"),
            ("UHPLC‑MS/MS", "LC-MS"),
            ("gas chromatography/tandem mass spectrometry", "GC-MS"),
            ("ICP-MS", "ICP-MS"),
            ("ICP–MS", "ICP-MS"),
            ("ion chromatograph and mass spectrometer", MIXED),
            ("ion chromatography and IC-MS", MIXED),
            ("IC-MS and ICP-MS service", MIXED),
            ("IC board replacement", UNKNOWN),
        ]:
            with self.subTest(description=description):
                self.assertEqual(classify("Thermo Fisher Scientific", description), family)

    def test_net_amounts_and_missing_prices(self):
        self.assertEqual(price_cents("($1,234.50)"), -123450)
        self.assertIsNone(price_cents(""))
        self.assertIsNone(price_cents("not available"))
        self.assertEqual(price_cents("$0.00"), 0)

    def test_order_evidence_and_excluded_distributor(self):
        rows = csv.DictReader(io.StringIO(
            "Supplier Name,Item Name,Item Description,Total Price,Department Name,Purchase Order Number,Fiscal Year\n"
            "Shimadzu Scientific Instruments,TOC-L,service,12.50,Lab,P1,2013-2014\n"
            "Shimadzu Scientific Instruments,TOC-L,parts,,Lab,P2,2013-2014\n"
            "Fisher Scientific,TOC-L,parts,20,Lab,P3,2013-2014\n"))
        result = build(rows)
        self.assertEqual(result["scanned"], 3)
        cell, = result["cells"]
        self.assertEqual(cell[:4], ["Shimadzu", "TOC", "2013-2014", "Lab"])
        self.assertEqual((cell[-1]["lines"], cell[-1]["cents"], cell[-1]["unpriced"]), (2, 1250, 1))

    def test_model_and_explicit_lines_merge_without_losing_evidence(self):
        rows = csv.DictReader(io.StringIO(
            "Supplier Name,Item Name,Item Description,Total Price,Department Name,Purchase Order Number,Fiscal Year\n"
            "Thermo Fisher Scientific,Nicolet 6700,RT-IR,10.24,Lab,A,2013-2014\n"
            "Thermo Fisher Scientific,FT-IR,service,($1.25),Lab,B,2013-2014\n"))
        cell, = build(rows)["cells"]
        self.assertEqual(cell[1], "FTIR")
        self.assertEqual(cell[-1], {"lines": 2, "cents": 899, "unpriced": 0, "example": ["B", "FT-IR service"]})

    def test_historical_snapshot_coverage_and_price_conservation(self):
        path = Path(__file__).resolve().parents[1] / "data/lab/instrument-orders.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["vendors"], list(VENDORS))
        self.assertEqual(data["families"], [*TECHNIQUES, MIXED, UNKNOWN])
        self.assertEqual(data["scanned"], 344504)
        cells = data["cells"]
        self.assertEqual(len({tuple(row[:4]) for row in cells}), len(cells))
        for vendor, family, _, _, record in cells:
            self.assertIn(vendor, data["vendors"])
            self.assertIn(family, data["families"])
            self.assertLessEqual(record["unpriced"], record["lines"])
            if record["example"]:
                po, description = record["example"]
                self.assertEqual(classify(vendor, description), family, po)

        def totals(families):
            return tuple(sum(row[-1][key] for row in cells if row[1] in families)
                         for key in ("lines", "cents", "unpriced"))

        self.assertEqual(totals(data["families"]), (142, 5139895090, 0))
        self.assertEqual(totals(TECHNIQUES), (25, 137200299, 0))
        self.assertEqual(totals({MIXED}), (1, 19580088, 0))
        self.assertEqual(totals({UNKNOWN}), (116, 4983114703, 0))
