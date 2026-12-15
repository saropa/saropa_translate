"""``projconf change --op set-locale-lists``: a person picks the file that is THE language list.

Why: when several files each look like the project's language list the tool refuses to write into any of them.
Setup > Languages shows the competing files and stores the pick through this op as the project's explicit
``locale_lists``. Pins: a pick that settles the competition is stored (with a backup run and one Undo), the stored
lists are the picked file's, a pick that does not settle it is refused with a sentence naming the file to edit and
changes nothing, and an empty pick is refused. Synthetic projects in a temp folder: no model, no network.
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
import unittest  # noqa: E402

from test_projconf import _Case, _write  # noqa: E402

# Two files that each hold a table of the project's languages (de, pt-BR and en are all the base project has).
TABLE = '{\n    "de": "German",\n    "pt-BR": "Brazilian Portuguese",\n    "en": "English",\n}\n'


class SetLocaleListsTests(_Case):
    """Pick one of two competing language tables."""

    def setUp(self):
        """The base project plus two competing Python tables."""
        super().setUp()
        (self.project / "tools").mkdir(parents=True, exist_ok=True)
        (self.project / "tools" / "a.py").write_text("LANGS = " + TABLE, encoding="utf-8")
        (self.project / "tools" / "b.py").write_text("LOCALES = " + TABLE, encoding="utf-8")

    def test_a_pick_is_stored_as_the_explicit_lists(self):
        """The picked file's table becomes the project's locale_lists, with a backup run for Undo."""
        code, doc = self.change("set-locale-lists", "tools/a.py")
        self.assertEqual((code, doc["applied"], doc["refused"]), (0, True, []))
        self.assertTrue(doc["backup_run"].startswith("projconf-change-"))
        copy = json.loads(self.copy_file().read_text(encoding="utf-8"))
        self.assertEqual(copy["locale_lists"], [{"file": "tools/a.py", "format": "py_dict", "name": "LANGS"}])

    def test_an_unsettled_pick_is_refused_naming_the_file(self):
        """A file that is not one of the competitors leaves the ambiguity, so nothing is stored and the file is named."""
        code, doc = self.change("set-locale-lists", "tools/gone.py")
        self.assertEqual((code, doc["applied"]), (1, False))
        self.assertEqual(doc["refused"][0]["reason_key"], "projconf.refused.lists_unclear")
        self.assertIn("tools/b.py", doc["refused"][0]["reason"])
        self.assertFalse(self.copy_file().exists())

    def test_an_empty_pick_is_refused(self):
        """No file chosen is a mistake, not a change."""
        code, doc = self.change("set-locale-lists", "\n")
        self.assertEqual((code, doc["applied"]), (1, False))
        self.assertEqual(doc["refused"][0]["reason_key"], "projconf.refused.invalid_value")


if __name__ == "__main__":
    unittest.main()
