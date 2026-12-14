"""html_tm ``exclude_catalogs``: the per-catalog scope seam of a normal run.

Why these tests: the site's default scope leaves out its 12,000-segment article catalog, so a normal hub run must
not discover it, while every other catalog and every TM file still is. A bad setting stops with a plain config
error, and excluding everything is never read as "no English".
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.adapters import base, html_tm  # noqa: E402

CFG = {"catalogs": "cat/*.en.json", "pattern": "tm/{file_tag}.json", "locales": ["de"]}


class ExcludeCatalogsTests(unittest.TestCase):
    """Discovery with and without the exclusion."""

    def setUp(self):
        """Three catalogs in a temp project."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "cat").mkdir()
        for stem in ("about", "articles-generated", "index"):
            (self.root / "cat" / f"{stem}.en.json").write_text("{}", encoding="utf-8")

    def _sources(self, cfg):
        """File names of the English refs discovery returns."""
        return sorted(Path(r.path).name for r in html_tm.discover(self.root, cfg) if r.is_source)

    def test_without_the_setting_everything_is_found(self):
        """No exclude_catalogs: all three catalogs."""
        self.assertEqual(self._sources(CFG), ["about.en.json", "articles-generated.en.json", "index.en.json"])

    def test_listed_catalog_is_skipped_but_tm_refs_stay(self):
        """The excluded catalog is not discovered; the other catalogs and the locale ref are."""
        cfg = {**CFG, "exclude_catalogs": ["articles-generated"]}
        self.assertEqual(self._sources(cfg), ["about.en.json", "index.en.json"])
        self.assertEqual([r.locale for r in html_tm.discover(self.root, cfg) if not r.is_source], ["de"])

    def test_empty_list_excludes_nothing(self):
        """An empty list is the same as no setting."""
        self.assertEqual(len(self._sources({**CFG, "exclude_catalogs": []})), 3)

    def test_bad_setting_is_a_config_error(self):
        """A bare string (which would exclude single letters) or non-text entries stop the read."""
        for bad in ("articles-generated", [1], ["", "x"]):
            with self.subTest(bad=bad), self.assertRaises(base.AdapterConfigError):
                html_tm.discover(self.root, {**CFG, "exclude_catalogs": bad})

    def test_excluding_everything_stops(self):
        """Nothing left is a missing-resource stop, never an empty English."""
        cfg = {**CFG, "exclude_catalogs": ["about", "articles-generated", "index"]}
        with self.assertRaises(base.MissingResourceError):
            html_tm.discover(self.root, cfg)


if __name__ == "__main__":
    unittest.main()
