"""English-source, required-key and untracked-text notes of the project check (``health.sourcelint``).

Why these tests: five checks of the old Contacts scripts had no hub equivalent (English whitespace
lint, English brand scan, length hints, the required-keys class, the untracked-translation sample).
Each is a settings note of ``--doctor`` with its own title and fix sentence. They prove: each rule
fires on the damage it is named for and stays silent on clean text; each note carries the file and
line to open, a title and a fix (owner rule: no warning without its fix); a required text that fell
back to English, or is missing, is its own note apart from the missing count; a name in the guard file
that no English text has is a note; a regional English file is never held to the required keys; and
the untracked sample lists only suspect languages and writes its list into the tool's data folder,
never into the project.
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

from hub.configcheck import notefix  # noqa: E402
from hub.health import sourcelint  # noqa: E402
from hub.l10n import t  # noqa: E402
from test_health import _Base, tree, write_json  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402


class BrandFormTests(unittest.TestCase):
    """The damaged spellings a camel-case brand gets, and the text they must not match."""

    def test_forms_of_a_camel_case_brand(self):
        """DiceBear: the split, capitalized and run-together lower-case spellings; never the right one."""
        forms = sourcelint.damaged_forms("DiceBear")
        self.assertEqual(forms, ["Dice Bear", "Dicebear", "dice bear", "dicebear"])
        self.assertNotIn("DiceBear", forms)

    def test_plain_word_brand_has_no_forms(self):
        """Flutter and Drift are also ordinary words in lower case: no damaged form, so no false hits."""
        self.assertEqual(sourcelint.damaged_forms("Drift"), [])
        self.assertEqual(sourcelint.damaged_forms("VS Code"), [])

    def test_correct_spelling_and_links_are_trusted(self):
        """A text with the right spelling, or a link, is not flagged."""
        table = {"DiceBear": sourcelint.damaged_forms("DiceBear")}
        self.assertEqual(sourcelint.broken_brands("Use DiceBear or dice bear", table), {})
        self.assertEqual(sourcelint.broken_brands("https://api.dicebear.com/x", table), {})
        self.assertEqual(sourcelint.broken_brands("Avatar style dice bear", table), {"DiceBear": ["dice bear"]})

    def test_hint_length_buckets(self):
        """30% headroom, rounded up to 5, never under 15 (Contacts' rule)."""
        self.assertEqual(sourcelint._max_length("OK"), 15)
        self.assertEqual(sourcelint._max_length("Save changes"), 20)

    def test_untracked_classes(self):
        """A copied key name, the text made from the key, and a damaged brand are told apart from a clean text."""
        table = {"DiceBear": sourcelint.damaged_forms("DiceBear")}
        self.assertEqual(sourcelint.classify_untracked("avatarStyle", "Stil avatarStyle", table), sourcelint.KEY_LITERAL)
        self.assertEqual(sourcelint.classify_untracked("avatarStyle", "Avatar style", table), sourcelint.KEY_TITLE_CASE)
        self.assertEqual(sourcelint.classify_untracked("x1", "Stil dice bear", table), sourcelint.BROKEN_BRAND)
        # A short key inside an ordinary word is not a copied key.
        self.assertEqual(sourcelint.classify_untracked("ok", "Okay", table), sourcelint.LIKELY_TRANSLATED)


class _ArbBase(_Base):
    """A Flutter project built from the dicts a test gives."""

    def project_of(self, english: dict, **locales: dict) -> None:
        """English ARB plus one ARB per language (keyword name = tag)."""
        (self.project / "pubspec.yaml").write_text("name: my_app\n", encoding="utf-8")
        write_json(self.project / "lib" / "l10n" / "app_en.arb", {"@@locale": "en", **english})
        for tag, values in locales.items():
            write_json(self.project / "lib" / "l10n" / f"app_{tag}.arb", {"@@locale": tag, **values})

    def notes(self, rule_id: str) -> list[dict]:
        """The notes of one rule from a ``--doctor`` check."""
        return [n for n in self.check("--doctor")["settings_notes"] if n["rule_id"] == rule_id]


class SourceNoteTests(_ArbBase):
    """Whitespace runs, brands and length hints in the English file."""

    def test_whitespace_run_is_a_note_with_line_title_and_fix(self):
        """Two spaces in a text: one note at the English file and the line, naming the key, with title and fix."""
        self.project_of({"a": "Save", "b": "Best  score: {n}", "@b": {"placeholders": {"n": {"type": "int"}}}},
                        de={"a": "Sichern", "b": "Bestwert: {n}"})
        notes = self.notes(sourcelint.RULE_WHITESPACE)
        self.assertEqual(len(notes), 1)
        self.assertRegex(notes[0]["evidence"], r"^lib/l10n/app_en\.arb:\d+$")
        self.assertEqual((notes[0]["file"], notes[0]["line"] is not None), ("lib/l10n/app_en.arb", True))
        self.assertIn("b", notes[0]["detail"])
        self.assertEqual(notes[0]["title"], "English texts hold runs of spaces")
        self.assertIn("replace each run of spaces", notes[0]["fix"])

    def test_clean_english_is_silent(self):
        """Single spaces: no note of any source rule."""
        self.project_of({"a": "Save now"}, de={"a": "Jetzt sichern"})
        doc = self.check("--doctor")
        self.assertEqual([n for n in doc["settings_notes"] if n["rule_id"].startswith("source.")], [])

    def test_length_hint_missing_names_the_suggested_length(self):
        """A UI-tight label with no hint is listed with its hint; one that has the hint, or a placeholder, is not."""
        self.project_of({"actionSave": "Save", "actionDone": "Done", "@actionDone": {"description": "Button (max 15 chars)"},
                         "actionCount": "{n} items", "plain": "Plain"},
                        de={"actionSave": "Sichern"})
        notes = self.notes(sourcelint.RULE_LENGTH)
        self.assertEqual(len(notes), 1)
        self.assertIn("actionSave (max 15 chars)", notes[0]["detail"])
        self.assertNotIn("actionDone", notes[0]["detail"])
        self.assertNotIn("actionCount", notes[0]["detail"])
        self.assertIn("length hint", notes[0]["fix"])

    def test_brand_scan_uses_the_project_terms(self):
        """The project's do-not-translate term DiceBear, written "dice bear" in English, is a note naming both."""
        root = wp.make_project(self.project.parent, {"a": "Avatar style dice bear", "b": "DiceBear avatars"},
                               {"de": {"a": "Avatarstil", "b": "DiceBear-Avatare"}}, name="my_app",
                               dnt_terms=("DiceBear",)).root
        self.project = root
        notes = self.notes(sourcelint.RULE_BRAND)
        self.assertEqual(len(notes), 1)
        self.assertIn("'dice bear' for DiceBear", notes[0]["detail"])
        self.assertNotIn("b (", notes[0]["detail"])
        self.assertIn("correct spelling", notes[0]["fix"])


class RequiredKeyTests(_ArbBase):
    """The required-keys class: apart from the ordinary missing count."""

    def guard(self, names: list[str]) -> None:
        """The project's guard file."""
        (self.project / "l10n_required_keys.json").write_text(json.dumps({"required_keys": names}), encoding="utf-8")

    def test_missing_and_english_copy_are_one_note_per_language(self):
        """German kept the English text, French lacks the key: a high note each, saying which of the two."""
        self.project_of({"consent": "Accept the terms of service", "other": "Other thing"},
                        de={"consent": "Accept the terms of service", "other": "Andere Sache"},
                        fr={"other": "Autre chose"})
        self.guard(["consent"])
        notes = {n["file"]: n for n in self.notes(sourcelint.RULE_REQUIRED)}
        self.assertEqual(sorted(notes), ["lib/l10n/app_de.arb", "lib/l10n/app_fr.arb"])
        self.assertIn("still in English (consent)", notes["lib/l10n/app_de.arb"]["detail"])
        self.assertIn("missing (consent)", notes["lib/l10n/app_fr.arb"]["detail"])
        self.assertEqual(notes["lib/l10n/app_de.arb"]["severity"], "high")
        self.assertIn("required-keys file", notes["lib/l10n/app_de.arb"]["fix"])

    def test_translated_required_key_is_silent(self):
        """A really translated required text gives no note."""
        self.project_of({"consent": "Accept the terms of service"}, de={"consent": "Nutzungsbedingungen akzeptieren"})
        self.guard(["consent"])
        self.assertEqual(self.notes(sourcelint.RULE_REQUIRED), [])

    def test_regional_english_is_not_held_to_it(self):
        """English (UK) holds English by design: not a fallback."""
        self.project_of({"consent": "Accept the terms of service"}, **{"en_GB": {"consent": "Accept the terms of service"}})
        self.guard(["consent"])
        self.assertEqual(self.notes(sourcelint.RULE_REQUIRED), [])

    def test_name_no_english_text_has_is_a_note(self):
        """A typo in the guard file would pass forever: said once, at the guard file."""
        self.project_of({"consent": "Accept the terms of service"}, de={"consent": "Nutzungsbedingungen akzeptieren"})
        self.guard(["consent", "ghostKey"])
        notes = self.notes(sourcelint.RULE_REQUIRED_UNKNOWN)
        self.assertEqual([n["evidence"] for n in notes], ["l10n_required_keys.json"])
        self.assertIn("ghostKey", notes[0]["detail"])
        self.assertTrue(notes[0]["fix"])

    def test_empty_guard_file_gives_no_note_here(self):
        """An empty list is gate.required_keys_empty's finding, not said again."""
        self.project_of({"consent": "Accept the terms of service"}, de={"consent": "x y"})
        self.guard([])
        self.assertEqual(self.notes(sourcelint.RULE_REQUIRED) + self.notes(sourcelint.RULE_REQUIRED_UNKNOWN), [])


class UntrackedSampleTests(_ArbBase):
    """Translated texts with no record: sampled, listed in the tool's data folder, never in the project."""

    def test_suspect_sample_gives_a_note_and_a_list_outside_the_project(self):
        """German "Old banner" is the text made from the key oldBanner: a note at the list file, which is not in the project."""
        self.project_of({"oldBanner": "Banner (old)", "bye": "Goodbye"}, de={"oldBanner": "Old banner", "bye": "Auf Wiedersehen"})
        before = tree(self.project)
        notes = self.notes(sourcelint.RULE_UNTRACKED)
        self.assertEqual(len(notes), 1)
        self.assertIn("KEY_TITLE_CASE 1", notes[0]["detail"])
        listed = Path(notes[0]["evidence"])
        self.assertTrue(listed.is_file())
        self.assertEqual(listed.name, sourcelint.SAMPLE_FILE)
        self.assertNotIn(str(self.project), str(listed))
        self.assertIn("oldBanner", listed.read_text(encoding="utf-8-sig"))
        # The check's own writes (cache) go to the tool's folder: the project is as it was.
        self.assertEqual(tree(self.project), before)

    def test_clean_sample_gives_no_note(self):
        """Nothing in the sample shows damage: no warning without something to fix."""
        self.project_of({"bye": "Goodbye"}, de={"bye": "Auf Wiedersehen"})
        self.assertEqual(self.notes(sourcelint.RULE_UNTRACKED), [])


class EveryRuleHasItsFixTests(unittest.TestCase):
    """Owner rule: no note without its fix and title."""

    def test_each_rule_has_a_fix_and_a_title(self):
        """A rule added later without its sentences would fall back to the generic text."""
        for rule_id in sourcelint.RULE_IDS:
            self.assertNotEqual(notefix.fix_for(rule_id), t("health.fix._generic"), rule_id)
            self.assertNotEqual(notefix.title_for(rule_id, {}), rule_id, rule_id)


if __name__ == "__main__":
    unittest.main()
