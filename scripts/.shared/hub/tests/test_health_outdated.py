"""Outdated translations in the project check (error type A10, ``health.outdated``).

Why these tests: a translation left behind by an English change is the error
type no hub check found for projects whose own pipeline wrote the texts. The
check keeps a record of each translation and the English it was made for, so
the second check can tell. They prove: the first check reports none and says
so; changing the English gives one warning row per language; changing the
translation too clears it; "It's fine" on that exact text hides it; and an
``--incremental`` check whose files did not change keeps the row.

Also error type A18: a text the settings keep in English that has a value in a
language file anyway gets one settings note per file (``--doctor``).
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import unittest  # noqa: E402

from hub.health import kinds, outdated  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.project_folder import project_folder  # noqa: E402
from test_health import ENGLISH, FRENCH, GERMAN, _Base, write_json  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402


def outdated_rows(doc: dict) -> list[tuple[str, str]]:
    """(locale, key) of every outdated row, sorted."""
    return sorted((r["locale"], r["key"]) for r in doc["problems"] if r["kind"] == kinds.OUTDATED)


class OutdatedTests(_Base):
    """Check, change the English (and the translation), check again."""

    def change_english(self, key: str, text: str) -> None:
        """Rewrite one English text in the template."""
        write_json(self.project / "lib" / "l10n" / "app_en.arb", {**ENGLISH, key: text})

    def test_first_check_has_no_history(self):
        """No record yet: no outdated rows, and the document says tracking just started."""
        self.flutter()
        doc = self.check()
        self.assertEqual(outdated_rows(doc), [])
        self.assertEqual(doc["outdated_tracking"], outdated.FIRST_CHECK)

    def test_english_change_marks_each_language(self):
        """Same translations, new English: one warning row per language, at the key's line."""
        self.flutter()
        self.check()
        self.change_english("bye", "Goodbye for now")
        doc = self.check()
        self.assertEqual(doc["outdated_tracking"], outdated.TRACKING)
        self.assertEqual(outdated_rows(doc), [("de", "bye"), ("fr", "bye")])
        row = next(r for r in doc["problems"] if r["kind"] == kinds.OUTDATED and r["locale"] == "de")
        self.assertEqual((row["severity"], row["checks"], row["found_by"]),
                         (kinds.WARNING, [kinds.OUTDATED_CHECK], [outdated.FOUND_BY]))
        self.assertIsNotNone(row["line"])
        # A warning never blocks a release on its own.
        self.assertNotIn(kinds.OUTDATED, [b["kind"] for b in doc["release"]["blockers"]])

    def test_row_stays_until_the_translation_changes(self):
        """The anchor is kept: a third check with nothing changed still warns; a new translation clears it."""
        self.flutter()
        self.check()
        self.change_english("bye", "Goodbye for now")
        self.check()
        self.assertEqual(outdated_rows(self.check()), [("de", "bye"), ("fr", "bye")])
        write_json(self.project / "lib" / "l10n" / "app_de.arb", {**GERMAN, "bye": "Bis bald"})
        self.assertEqual(outdated_rows(self.check()), [("fr", "bye")])

    def test_translation_changed_with_english_is_not_outdated(self):
        """English and translation changed in the same step: up to date."""
        self.flutter()
        self.check()
        self.change_english("bye", "Goodbye for now")
        write_json(self.project / "lib" / "l10n" / "app_de.arb", {**GERMAN, "bye": "Bis bald"})
        write_json(self.project / "lib" / "l10n" / "app_fr.arb", {**FRENCH, "bye": "A bientôt"})
        self.assertEqual(outdated_rows(self.check()), [])

    def test_incremental_keeps_the_row(self):
        """An incremental check of unchanged files reuses the stored result, warning included."""
        self.flutter()
        self.check("--incremental")
        self.change_english("bye", "Goodbye for now")
        self.check("--incremental")
        self.assertEqual(outdated_rows(self.check("--incremental")), [("de", "bye"), ("fr", "bye")])

    def test_its_fine_hides_the_row(self):
        """An accepted text.outdated finding for that exact translation leaves the row out."""
        self.flutter()
        self.check()
        self.change_english("bye", "Goodbye for now")
        accepted = ProtectedStore(project_folder(self.project) / "protected.jsonl")
        accepted.accept_finding(StringId("lib/l10n/app_de.arb", "bye", "de"), "Auf Wiedersehen",
                                kinds.OUTDATED_CHECK, reason="still right", actor="test")
        self.assertEqual(outdated_rows(self.check()), [("fr", "bye")])


class EnglishOnlyNoteTests(_Base):
    """A18 (b): stray values for texts kept in English are said once per language file."""

    def make(self, german: dict) -> None:
        """A one-resource project whose settings keep "b" in English."""
        root = wp.make_project(self.project.parent, {"a": "Save", "b": "Open"}, {"de": german}, name="my_app").root
        path = root / ".saropa/translate" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["english_only"] = [{"key": "b"}]
        path.write_text(json.dumps(config), encoding="utf-8")

    def notes(self) -> list[dict]:
        """The settings notes of this rule from a --doctor check."""
        return [n for n in self.check("--doctor")["settings_notes"] if n["rule_id"] == "settings.english_only_translated"]

    def test_stray_value_gives_one_note(self):
        """German holds a value for "b": one note at the German file, naming the key, with title and fix."""
        self.make({"a": "Sichern", "b": "Offen"})
        notes = self.notes()
        self.assertEqual([n["evidence"] for n in notes], ["l10n/bundle.l10n.de.json"])
        self.assertIn("b", notes[0]["detail"])
        self.assertEqual(notes[0]["title"], "Texts kept in English have translations")
        self.assertIn("keep-in-English list", notes[0]["fix"])

    def test_absent_value_is_silent(self):
        """German leaves "b" out, as the setting asks: no note."""
        self.make({"a": "Sichern"})
        self.assertEqual(self.notes(), [])


if __name__ == "__main__":
    unittest.main()
