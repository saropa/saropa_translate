"""``legacy_import --kind english_variants``: the old keep-US keys and protected phrases become variant settings."""
from __future__ import annotations

import json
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

from hub.imports import english_variants  # noqa: E402


class EnglishVariantsImportTests(ls.LegacyCase):
    """The fixture: 5 keys (one with a control character) and 6 phrases (one repeated)."""

    def edit_project_settings(self, **extra) -> None:
        """Add keys to the target's own settings file."""
        path = Path(self.project.root) / ".saropa" / "translate" / "config.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(extra)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_source_paths_are_the_contacts_paths(self):
        """The importer reads both files where contacts keeps them."""
        self.assertEqual((english_variants.KEYS_FILE, english_variants.PHRASES_FILE),
                         (ls.FILES["keep_us"], ls.FILES["phrases"]))

    def test_preview_counts_and_writes_nothing(self):
        """Nine new, one repeat, one entry the settings would refuse; no copy."""
        project_before = self.project_state()
        _code, _doc, row = self.only("preview", "english_variants")
        self.assertEqual(row["entries"], 11)
        self.assertEqual(row["counts"], {"add": 9, "already": 1, "skipped": 1, "unreadable": 0})
        bad = next(i for i in row["items"] if i["status"] == "skipped")
        self.assertEqual(bad["reason"], "entry_invalid")
        self.assertTrue(bad["what"] and bad["why"] and bad["do"])
        self.assertIsNone(self.settings_copy())
        self.assertEqual(self.project_state(), project_before)

    def test_apply_fills_the_english_variants_lists(self):
        """Keys and phrases land in the lists ``projconf`` fills with its many-operations."""
        code, _doc, row = self.only("apply", "english_variants")
        self.assertEqual(code, 0)
        self.assertEqual(row["written"], 9)
        variants = self.settings_copy()["english_variants"]
        self.assertEqual(variants["keep_us_keys"][0], "capitalCityLandmarkAZ2")
        self.assertEqual(len(variants["keep_us_keys"]), 4)
        self.assertEqual(variants["protected_phrases"],
                         ["Democratic–Farmer–Labor Party", "Disaster Recovery Center", "Israel Defense Forces",
                          "Ship's Counselor", "Ship’s Counselor"])

    def test_existing_entries_are_kept_and_not_repeated(self):
        """The project's own entries stay first; an entry it has already counts as already."""
        self.edit_project_settings(english_variants={"keep_us_keys": ["capitalCityLandmarkAZ2", "mine_*"]})
        _code, _doc, row = self.only("apply", "english_variants")
        self.assertEqual(row["counts"]["add"], 8)
        self.assertEqual(row["counts"]["already"], 2)
        self.assertEqual(self.settings_copy()["english_variants"]["keep_us_keys"][:2],
                         ["capitalCityLandmarkAZ2", "mine_*"])

    def test_projects_that_keep_their_variants_under_varieties_en_get_them_there(self):
        """The settings refuse both spellings together, so the entries go into ``varieties.en``."""
        self.edit_project_settings(varieties={"en": {"keep_base_keys": ["mine_*"]}})
        code, _doc, row = self.only("apply", "english_variants")
        self.assertEqual(code, 0, row["blocked"])
        copy = self.settings_copy()
        self.assertNotIn("english_variants", copy)
        block = copy["varieties"]["en"]
        self.assertEqual(block["keep_base_keys"][0], "mine_*")
        self.assertEqual(len(block["keep_base_keys"]), 5)
        self.assertEqual(len(block["protected_phrases"]), 5)

    def test_second_apply_adds_nothing(self):
        """Idempotent: no write, no run."""
        self.only("apply", "english_variants")
        copy = self.hub / "project_configs" / f"{self.name}.json"
        first = copy.read_bytes()
        _code, _doc, row = self.only("apply", "english_variants")
        self.assertEqual((row["counts"]["add"], row["counts"]["already"]), (0, 10))
        self.assertIsNone(row["run_id"])
        self.assertEqual(copy.read_bytes(), first)

    def test_one_missing_file_is_partial_and_the_other_still_imports(self):
        """No phrases file: the kind is partial, says which file is missing, and the keys still go in."""
        (Path(self.old) / ls.FILES["phrases"]).unlink()
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("apply", "english_variants")
        self.assertEqual(code, 0)
        self.assertEqual(row["state"], "partial")
        missing = [f for f in row["files"] if f["state"] == "missing"]
        self.assertEqual([f["file"] for f in missing], [ls.FILES["phrases"]])
        self.assertTrue(missing[0]["what"] and missing[0]["why"] and missing[0]["do"])
        self.assertEqual(row["counts"]["add"], 4)
        self.assertNotIn("protected_phrases", self.settings_copy()["english_variants"])


if __name__ == "__main__":
    unittest.main()
