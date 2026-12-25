"""Offline tests for the source checker (no network)."""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import check_sources as cs  # noqa: E402


class SourceCheckTests(unittest.TestCase):
    def pages(self, *texts, problem=None):
        return lambda url: (list(texts), problem)

    def test_model_names_match_however_they_are_written(self):
        for text in ("Shimadzu LC-2030", "Shimadzu LC 2030C", "SHIMADZU LC2030"):
            self.assertTrue(cs.flexible("LC-2030").search(text), text)
        for text in ("LC-20301", "GLC-2030", "LC-2040"):
            self.assertIsNone(cs.flexible("LC-2030").search(text), text)
        for term, text in {"FlashSmart": "Thermo Flash Smart analyzer", "GC-2010": "Shimadzu 2010 GC", "GCMS-QP2010S": "Shimadzu QP 2010S GCMS",
                           "IRSpirit": "Shimadzu IR Spirit (4)", "timsTOF": "Bruker TIMS-TOF HT", "ÄKTA": "GE AKTA Pure", "Orbitrap Astral": "Orbitrap™ Astral™ MS"}.items():
            self.assertTrue(cs.flexible(term).search(cs.plain(text)), term)
        self.assertIsNone(cs.flexible("GC-2010").search("Shimadzu GC-2014 (2010)"))
        self.assertTrue(cs.flexible("6500+").search("QTRAP 6500 +"))

    def test_terms_come_from_the_model_not_the_description(self):
        self.assertEqual(cs.model_terms("1260 Infinity II LC with 6230 TOF"), ["1260", "Infinity II", "6230"])
        self.assertEqual(cs.model_terms("Cary 60"), ["Cary 60"])
        self.assertEqual(cs.model_terms("Shimadzu LC (listed as AP10) with Quattro Ultima"), ["Shimadzu", "Quattro", "Ultima"])
        self.assertEqual(cs.model_terms("Gradient HPLC with autosampler"), [])

    def test_amounts_are_whole_numbers_on_the_page(self):
        self.assertTrue(cs.has_amount("a total of $129,768.", "129,768"))
        self.assertTrue(cs.has_amount("$129,768.00", "129,768"))
        self.assertFalse(cs.has_amount("$1,129,768", "129,768"))
        self.assertFalse(cs.has_amount("$129,768.50", "129,768"))
        self.assertEqual(cs.money_terms(57983713), ["579,837.13"])
        self.assertEqual(cs.figure_terms(Decimal("1032.493"), "USD"), ["1,032,493", "1,032.493"])
        self.assertIn("203.0", cs.figure_terms(Decimal(203000), "JPY"))

    def test_statuses(self):
        listing = {"kind": "listing", "key": "a", "urls": ["https://x.edu/a"], "makers": ["PerkinElmer"], "models": ["Optima", "7300"]}
        self.assertEqual(cs.check(listing, self.pages("Perkin Elmer Optima 7300 DV"))["status"], "found")
        gone = cs.check(listing, self.pages("Perkin Elmer Optima 8000"))
        self.assertEqual((gone["status"], gone["note"]), ("missing", "not found: 7300 in 24 characters"))
        self.assertEqual(cs.check(listing, self.pages(problem="HTTP 403")), {"status": "unreachable", "note": "HTTP 403"})
        award = {"kind": "purchase", "key": "b", "urls": ["https://x.gov/a.pdf#page=2"], "makers": ["Agilent"], "amounts": ["258,768"]}
        self.assertEqual(cs.check(award, self.pages("Agenda", "Agilent $258,768"))["status"], "found")
        self.assertEqual(cs.check(award, self.pages("Agilent $258,768", "Minutes")), {"status": "page", "note": "amount is on page 1"})

    def test_a_page_spelling_noted_in_the_listing_is_accepted(self):
        claim = {"kind": "listing", "key": "a", "urls": ["https://x.edu/a"], "makers": ["SCIEX"], "models": ["ExionLC", "7500+"], "listedAs": ["ExcionLC"]}
        self.assertEqual(cs.check(claim, self.pages("Sciex 7500+ with ExcionLC UHPLC"))["status"], "found")
        self.assertEqual(cs.check(claim, self.pages("Sciex with an LC"))["status"], "missing")

    def test_a_blocked_page_uses_its_dated_review_but_a_changed_page_does_not(self):
        claim, reviews = {"key": "a", "urls": ["https://x.edu/a#b"]}, {"https://x.edu/a": {"date": "2026-12-23"}}
        blocked = {"status": "unreachable", "note": "HTTP 403"}
        self.assertEqual(cs.reviewed(claim, blocked, reviews)["reviewed"], "2026-12-23")
        self.assertEqual(cs.reviewed(claim, {"status": "missing", "note": "x"}, reviews)["status"], "missing")
        self.assertEqual(cs.reviewed(claim, blocked, {"https://x.edu/a": {"date": "2026-12-23", "except": ["a"]}}), blocked)

    def test_image_captions_count_and_html_to_its_text(self):
        body = ("<html><script>var a='GC-2014'</script><body><p>TOC-L<sub>CPH</sub> &amp; more</p>" + "words " * 50 + "</body></html>").encode()
        [text] = cs.to_pages(body, "text/html; charset=utf-8", "")
        self.assertIn("TOC-LCPH & more", text)
        self.assertNotIn("GC-2014", text)
        with self.assertRaisesRegex(ValueError, "only a browser"):
            cs.to_pages(b"<html><script src='/_Incapsula_Resource?x'></script>" + b"please wait " * 50, "text/html", "")
        [text] = cs.to_pages(b"<html><script src='/_Incapsula_Resource?x'></script>" + b"GC-2014 is here " * 200, "text/html", "")
        self.assertIn("GC-2014", text)      # a normal page with the same script
        with self.assertRaisesRegex(ValueError, "readable text"):
            cs.to_pages(b"<div id=app></div>", "text/html", "")

    def test_every_published_claim_is_checked_and_keeps_its_last_found_date(self):
        items = cs.claims()
        kinds = [c["kind"] for c in items]
        self.assertEqual((kinds.count("listing"), kinds.count("purchase")), (237, 23))
        self.assertTrue(all(c["urls"] for c in items))
        old = {"results": {items[0]["key"]: {"lastFound": "2026-12-01"}}}
        results = {c["key"]: {"status": "missing", "note": "x"} for c in items}
        doc = cs.summarize(items, results, "2027-01-09", old)
        self.assertEqual(doc["results"][items[0]["key"]]["lastFound"], "2026-12-01")
        self.assertEqual(doc["counts"]["listing"], {"found": 0, "page": 0, "reviewed": 0, "missing": 237, "unreachable": 0})


if __name__ == "__main__":
    unittest.main()
