"""Every page shares one frame: head, header, chemistry menu, theme and footer."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHEMISTRY = ["company.html", "compare.html", "chemistry-market.html", "instrument-orders.html", "local-procurement.html"]


class Frame(unittest.TestCase):
    def test_every_page_has_the_shared_head(self):
        for name in ["index.html", *CHEMISTRY]:
            html = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(name):
                for part in ('name="description"', 'property="og:title"', 'property="og:image"', 'rel="icon"',
                             'getItem("ca-money-theme")', 'class="theme-toggle"', 'class="skip"', 'class="foot"', 'id="main"'):
                    self.assertIn(part, html)
                self.assertEqual(len(re.findall(r"<title>", html)), 1)

    def test_the_chemistry_menu_is_the_same_everywhere(self):
        menus = {}
        for name in ["index.html", *CHEMISTRY]:
            html = (ROOT / name).read_text(encoding="utf-8")
            menu = re.search(r'<nav class="subnav".*?</nav>', html, re.S).group(0)
            menus[name] = re.findall(r'href="([^"]+)"[^>]*>([^<]+)<', menu)
            here = re.findall(r'href="([^"]+)" aria-current="page"', menu)
            self.assertEqual(here, ["./#view=lab" if name == "index.html" else name])
        self.assertEqual(len({str(m) for m in menus.values()}), 1)
        for href, _ in menus["index.html"][1:]:
            self.assertTrue((ROOT / href).exists(), href)


if __name__ == "__main__":
    unittest.main()
