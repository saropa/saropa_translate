"""The prepared saropa.com config (``docs/migrations/saropa_com/config.yaml``) stays valid.

Why: the file is the hub-prepared half of the migration; the owner copies it into the site only after approving.
If a validator changes and the file stops loading, the owner would find out after the copy. This test loads it
through the same parsers the tool uses (project schema, site block, page build, sources, generators) and pins the
facts the migration plan promises: 24 languages, the article texts skipped by default, no site code in the file.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub import project_config  # noqa: E402
from hub.site import config, generators, page_config, sources  # noqa: E402

FILE = Path(__file__).resolve().parents[4] / "docs" / "migrations" / "saropa_com" / "config.yaml"


class MigrationConfigTests(unittest.TestCase):
    """The prepared file loads and says what the plan says."""

    def setUp(self) -> None:
        """Read the file once per test."""
        self.data = json.loads(FILE.read_text(encoding="utf-8"))

    def test_project_schema_accepts_it(self) -> None:
        """The whole file passes the project config schema."""
        parsed = project_config.parse(self.data, "saropa.com")
        self.assertEqual(len(parsed.locales), 24)
        self.assertEqual(parsed.resources[0].cfg["exclude_catalogs"], ["articles-generated"])

    def test_site_block_and_sections_are_valid(self) -> None:
        """Site block, page build, sources and generators all validate with no problem."""
        cfg = config.parse(self.data["site"])
        self.assertEqual(sources.check_sections(cfg), [])
        self.assertEqual(generators.check_sections(cfg), [])
        page_config.parse(cfg)
        self.assertEqual(cfg.default_exclude, ("articles-generated",))
        self.assertEqual(cfg.min_publish_coverage, 0.9)
        self.assertEqual(sorted(cfg.rtl), ["ar", "fa", "he", "ur"])

    def test_every_site_language_has_a_switcher_label_and_endonym(self) -> None:
        """A language without its native name or labels would show the tag or English in the switcher."""
        cfg = config.parse(self.data["site"])
        for tag in self.data["locales"]:
            self.assertIn(tag, cfg.endonyms, tag)
            if tag != "en-GB":
                self.assertIn(tag, cfg.switcher_labels, tag)

    def test_no_absolute_path_in_the_file(self) -> None:
        """The file is copied between PCs: it holds paths inside the project only."""
        self.assertNotIn("D:\\", FILE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
