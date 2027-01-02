"""``projconf change --op set-locale-lists``: a person picks the file that is THE language list.

Why: when several files each look like the project's language list the tool keeps the likeliest one.
Setup > Languages shows the competing files and stores another pick through this op as the project's explicit
``locale_lists``. Pins: a pick that settles the competition is stored (with a backup run and one Undo), the stored
lists are the picked file's, a pick that is no list is refused by name and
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

    def test_auto_leaves_out_a_list_the_tool_cannot_write(self):
        """The Fix button: the writable list is stored, the unreadable one is not, and nothing holds a language back."""
        gradle = self.project / "app" / "build.gradle.kts"
        gradle.parent.mkdir(parents=True, exist_ok=True)
        gradle.write_text("android { localeFilters.addAll(appLanguages) }\n", encoding="utf-8")
        code, doc = self.change("set-locale-lists", "auto")
        self.assertEqual((code, doc["applied"], doc["refused"]), (0, True, []))
        copy = json.loads(self.copy_file().read_text(encoding="utf-8"))
        self.assertEqual(copy["locale_lists"], [{"file": "tools/b.py", "format": "py_dict", "name": "LOCALES"}])

    def test_auto_with_no_writable_list_stores_an_explicit_none(self):
        """Only an unreadable list: the empty choice is stored, and the next look finds nothing to keep."""
        for name in ("a.py", "b.py"):
            (self.project / "tools" / name).unlink()
        (self.project / "build.gradle.kts").write_text("localeFilters.addAll(appLanguages)\n", encoding="utf-8")
        code, doc = self.change("set-locale-lists", "auto")
        self.assertEqual((code, doc["applied"]), (0, True))
        copy = json.loads(self.copy_file().read_text(encoding="utf-8"))
        self.assertEqual(copy["locale_lists"], [])
        from hub.project_config import parse  # noqa: PLC0415
        from hub.write import locale_detect  # noqa: PLC0415
        self.assertEqual(locale_detect.lists_for(self.project, parse(copy, "p")).state, locale_detect.NONE)

    def test_auto_changes_nothing_when_nothing_is_held_back(self):
        """Competing files alone are settled without a setting: no change and no refusal."""
        code, doc = self.change("set-locale-lists", "auto")
        self.assertEqual((code, doc["applied"], doc["refused"]), (0, False, []))

    def test_an_unknown_pick_is_refused_naming_the_file(self):
        """A file that holds no language list is refused by name, and nothing is stored."""
        code, doc = self.change("set-locale-lists", "tools/gone.py")
        self.assertEqual((code, doc["applied"]), (1, False))
        self.assertEqual(doc["refused"][0]["reason_key"], "projconf.refused.not_a_list")
        self.assertIn("tools/gone.py", doc["refused"][0]["reason"])
        self.assertFalse(self.copy_file().exists())

    def test_an_empty_pick_is_refused(self):
        """No file chosen is a mistake, not a change."""
        code, doc = self.change("set-locale-lists", "\n")
        self.assertEqual((code, doc["applied"]), (1, False))
        self.assertEqual(doc["refused"][0]["reason_key"], "projconf.refused.invalid_value")


if __name__ == "__main__":
    unittest.main()
