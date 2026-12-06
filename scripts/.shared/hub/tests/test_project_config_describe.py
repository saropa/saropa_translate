"""The suggested product description read from a project's own files (``hub.project_config.describe``).

Why these tests: the suggestion stands in an editable box on the Translate
choices, so it must come from the project's own words (pubspec, package.json,
README, in that order), read plainly with no model, fit the setting's limit
and always be one line, or saving it unchanged would be refused.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.project_config import describe  # noqa: E402
from hub.project_config.schema import MAX_DESCRIPTION  # noqa: E402


class SuggestTests(unittest.TestCase):
    """One temporary project folder per test."""

    def setUp(self):
        """An empty folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_describe_test_")
        self.folder = Path(self._tmp.name)

    def tearDown(self):
        """Remove it."""
        self._tmp.cleanup()

    def write(self, name: str, text: str) -> None:
        """One file of the project."""
        (self.folder / name).write_text(text, encoding="utf-8")

    def test_nothing_to_read_gives_none(self):
        """No metadata file: no suggestion (the screen then says how to write one)."""
        self.assertIsNone(describe.suggest(self.folder))

    def test_pubspec_first_with_quotes_and_folded_blocks(self):
        """pubspec.yaml wins over the others; quotes are YAML syntax and a folded block is one line."""
        self.write("package.json", json.dumps({"description": "From package"}))
        self.write("pubspec.yaml", 'name: app\ndescription: "A contacts app."\nversion: 1.0.0\n')
        self.assertEqual(describe.suggest(self.folder), {"text": "A contacts app.", "source": "pubspec.yaml"})
        self.write("pubspec.yaml", "name: app\ndescription: >\n  A contacts\n  app for teams.\nversion: 1.0.0\n")
        self.assertEqual(describe.suggest(self.folder)["text"], "A contacts app for teams.")

    def test_package_json_skips_a_localized_placeholder(self):
        """A %key% description is a manifest string id, not the text; the README is read instead."""
        self.write("package.json", json.dumps({"description": "%ext.description%"}))
        self.write("README.md", "# Tool\n\n[![badge](x.svg)](y)\n\nChecks *spelling* in [notes](n.md).\nSecond line.\n\nMore.\n")
        self.assertEqual(describe.suggest(self.folder),
                         {"text": "Checks spelling in notes. Second line.", "source": "README.md"})

    def test_readme_skips_code_and_keeps_underscored_names(self):
        """A fenced block never becomes the description; saropa_translate keeps its underscore."""
        self.write("README.md", "```\nnpm install\n```\n\nThe saropa_translate hub.\n")
        self.assertEqual(describe.suggest(self.folder)["text"], "The saropa_translate hub.")

    def test_long_text_is_cut_to_the_limit_at_a_sentence(self):
        """Over the limit: cut after the last whole sentence that fits, so saving it as is validates."""
        sentence = "This app keeps notes in sync. "
        self.write("package.json", json.dumps({"description": sentence * 40}))
        text = describe.suggest(self.folder)["text"]
        self.assertLessEqual(len(text), MAX_DESCRIPTION)
        self.assertTrue(text.endswith("sync."), text)
        self.assertNotIn("\n", text)


if __name__ == "__main__":
    unittest.main()
