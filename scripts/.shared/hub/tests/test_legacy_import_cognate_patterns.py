"""``legacy_import --kind cognate_patterns``: the old key classes become ``echo_key_patterns``; the rest is reported."""
from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
sys.path.insert(0, str(_hub_env.fixture_dir("legacy_import")))
import unittest  # noqa: E402

import legacy_source as ls  # noqa: E402

from hub import cli, project_config  # noqa: E402
from hub.imports import cognate_patterns  # noqa: E402
from hub.validate.passthrough import ECHO_KEY_PATTERNS  # noqa: E402


class CognatePatternsImportTests(ls.LegacyCase):
    """The fixture: two patterns the hub has built in, one new, one invalid, and four parts with no destination."""

    def test_source_path_is_the_contacts_path(self):
        """The importer reads the file where contacts keeps it."""
        self.assertEqual(cognate_patterns.SOURCE, ls.FILES["cognate"])

    def test_anchors_are_removed_so_the_hub_builtin_patterns_count_as_already(self):
        """The two contacts classes equal the hub's built-in ones once ``^`` and ``$`` are gone."""
        self.assertEqual(cognate_patterns._normalize("^capitalCityLandmark[A-Z]{2}\\d+$"), ECHO_KEY_PATTERNS[1])
        self.assertEqual(cognate_patterns._normalize("^a\\$"), "a\\$")
        _code, _doc, row = self.only("preview", "cognate_patterns")
        self.assertEqual(row["counts"], {"add": 1, "already": 2, "skipped": 4, "unreadable": 1})
        self.assertEqual(row["entries"], 22)
        self.assertIsNone(self.settings_copy())

    def test_parts_without_a_destination_say_so_with_the_reason(self):
        """Suffix rules, language list, false friends and word length are reported, never silently dropped."""
        _code, _doc, row = self.only("preview", "cognate_patterns")
        skipped = {i["label"]: i for i in row["items"] if i["status"] == "skipped"}
        self.assertEqual(set(skipped), {"suffix_patterns", "latin_script_locales", "false_friends", "min_word_length"})
        for item in skipped.values():
            self.assertEqual(item["reason"], "cognate_no_destination")
            self.assertTrue(item["what"] and item["why"] and item["do"])
        invalid = next(i for i in row["items"] if i["status"] == "unreadable")
        self.assertEqual(invalid["reason"], "pattern_invalid")

    def test_apply_keeps_the_builtin_classes_next_to_the_new_one(self):
        """A project's own list replaces the built-in one, so the written list holds both."""
        code, _doc, row = self.only("apply", "cognate_patterns")
        # The invalid pattern is left for a person.
        self.assertEqual(code, 1)
        self.assertEqual(row["written"], 1)
        self.assertEqual(self.settings_copy()["echo_key_patterns"], [*ECHO_KEY_PATTERNS, "airportCode[A-Z]{3}"])

    def test_second_apply_adds_nothing(self):
        """Idempotent: the copy keeps its bytes, no run is made."""
        self.only("apply", "cognate_patterns")
        copy = self.hub / "project_configs" / f"{self.name}.json"
        first = copy.read_bytes()
        _code, _doc, row = self.only("apply", "cognate_patterns")
        self.assertEqual(row["counts"]["add"], 0)
        self.assertEqual(row["counts"]["already"], 3)
        self.assertIsNone(row["run_id"])
        self.assertEqual(copy.read_bytes(), first)

    def test_save_to_project_carries_the_patterns_and_an_echo_is_then_accepted(self):
        """After Save to Project the project's list is in force: the new class echoes in a Latin-script language."""
        self.only("apply", "cognate_patterns")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--settings-dir", str(self.hub), "--ui-locale", "en", "projconf", str(self.project.root),
                             "save", "--apply", "--json", "--backup-root", str(self.backups)])
        self.assertEqual(code, 0, out.getvalue())
        config = project_config.load(self.project.root, self.name)
        self.assertTrue(config.identical_ok("bundle", "airportCodeFRA", "de", "Frankfurt Airport"))
        self.assertTrue(config.identical_ok("bundle", "capitalCityFR", "de", "Paris"))
        self.assertFalse(config.identical_ok("bundle", "airportCodeFRA", "ja", "Frankfurt Airport"))

    def test_missing_file_is_reported(self):
        """No cognate file: plain words, exit 0."""
        (Path(self.old) / ls.FILES["cognate"]).unlink()
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("apply", "cognate_patterns")
        self.assertEqual((code, row["state"]), (0, "missing"))
        self.assertTrue(row["files"][0]["do"])


if __name__ == "__main__":
    unittest.main()
