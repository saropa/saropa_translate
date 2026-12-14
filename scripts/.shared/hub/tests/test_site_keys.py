"""The catalog key and the page walk are byte-identical to saropa.com's own (owner ruling: no key may change).

Why these tests: every translation memory entry on disk is filed under the 12-hex key of its English text. One
changed key orphans a stored translation and forces a re-translation, so the hub's ``make_key`` and the page walk
are pinned two ways:

* hard-coded vectors, computed with the site's own ``make_key`` when the port was made (whitespace runs, unicode,
  tags, ``[[a]]`` placeholders), so the check holds even where the site folder is absent;
* when ``D:\\src\\saropa.com`` exists, the site's ``i18n_extract.py`` is loaded by file path and its catalog of every
  root ``*.html`` page must equal the hub's, key for key and text for text. No process is spawned.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.site import extract, keys  # noqa: E402

SITE = Path(r"D:\src\saropa.com")
SITE_EXTRACT = SITE / "scripts" / "modules" / "i18n" / "i18n_extract.py"

# (text, key) computed with the site's make_key.
VECTORS = [
    ("Hello world", "3e25960a79db"),
    ("  Hello \t\n world  ", "3e25960a79db"),
    ("Hello   world", "3e25960a79db"),
    ("", "d41d8cd98f00"),
    ("Saropa", "f0617efbcf7e"),
    ("Caf\u00e9 \u2014 na\u00efve \u2615", "1d1f03887d3c"),
    ("\u65e5\u672c\u8a9e\u306e\u30c6\u30ad\u30b9\u30c8", "6161712f6b31"),
    ("<b>bold</b> text", "eb5e59b8202c"),
    ("[[a]]26,100+[[/a]] emergency services", "c209dac0a185"),
    ("[[a]]x[[b]]y[[/b]][[/a]]", "45a7de81e57f"),
    ("Don\u2019t stop", "dd61641e79ff"),
    ("line1\r\nline2", "b954f316c723"),
    ("\u00a0nbsp\u00a0 inside", "2885baee7547"),
    ("\u00dcn\u00efc\u00f6d\u00e9  \u03a3\u0391\u03a1\u039f\u03a0\u0391", "4dca9061ec4c"),
]


class KeyVectorTests(unittest.TestCase):
    """Keys equal the values the site produced."""

    def test_vectors(self):
        """Each text keeps its site key (whitespace runs, unicode, tags, placeholders)."""
        for text, key in VECTORS:
            with self.subTest(text=text):
                self.assertEqual(keys.make_key(text), key)

    def test_length_is_twelve_hex(self):
        """The key is 12 lowercase hex digits."""
        self.assertRegex(keys.make_key("anything"), r"^[0-9a-f]{12}$")


@unittest.skipUnless(SITE_EXTRACT.is_file(), f"the site is not on this PC ({SITE_EXTRACT} is missing)")
class RealSiteTests(unittest.TestCase):
    """The hub's walk equals the site's own on the real pages."""

    @classmethod
    def setUpClass(cls):
        """Load the site's extractor by path (no sys.path change, no subprocess)."""
        spec = importlib.util.spec_from_file_location("_site_i18n_extract", SITE_EXTRACT)
        cls.site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.site)

    def test_make_key_matches(self):
        """The site's make_key and the hub's agree on every vector."""
        for text, _key in VECTORS:
            with self.subTest(text=text):
                self.assertEqual(keys.make_key(text), self.site.make_key(text))

    def test_every_root_page_catalog_matches(self):
        """Every root page of the real site gives the same catalog, key for key and text for text."""
        pages = sorted((SITE / "wwwroot").glob("*.html"))
        self.assertTrue(pages, "the real site has no root pages to compare")
        for page in pages:
            with self.subTest(page=page.name):
                self.assertEqual(extract.extract_catalog(page), self.site.extract_catalog(page))


if __name__ == "__main__":
    unittest.main()
