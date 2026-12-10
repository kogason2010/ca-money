import csv
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from instrument_orders import build, classify, price_cents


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
