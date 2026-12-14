"""``legacy_import --kind brands``: the old brand table becomes ``dnt_terms``, read as text and never run."""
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

from hub.imports import brands  # noqa: E402


class BrandsImportTests(ls.LegacyCase):
    """The fixture holds four brands and ten damaged spellings."""

    def test_source_path_is_the_contacts_path(self):
        """The importer reads the file where contacts keeps it."""
        self.assertEqual(brands.SOURCE, ls.FILES["brands"])

    def test_preview_counts_and_the_damaged_spellings_are_reported(self):
        """Four names to add; the spellings have no place in settings and say so."""
        _code, _doc, row = self.only("preview", "brands")
        self.assertEqual(row["entries"], 4)
        self.assertEqual(row["counts"], {"add": 4, "already": 0, "skipped": 1, "unreadable": 0})
        item = next(i for i in row["items"] if i["status"] == "skipped")
        self.assertEqual((item["reason"], item["detail"]), ("brand_forms_no_destination", "10"))
        self.assertTrue(item["what"] and item["why"] and item["do"])
        self.assertIsNone(self.settings_copy())

    def test_apply_adds_the_names_after_the_existing_ones(self):
        """The project's own names stay first; the copy is the only thing written."""
        path = Path(self.project.root) / ".saropa" / "translate" / "config.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["dnt_terms"] = ["Saropa", "GitHub"]
        path.write_text(json.dumps(data), encoding="utf-8")
        project_before = self.project_state()
        code, _doc, row = self.only("apply", "brands")
        self.assertEqual(code, 0)
        self.assertEqual((row["counts"]["add"], row["counts"]["already"], row["written"]), (3, 1, 3))
        self.assertEqual(self.settings_copy()["dnt_terms"], ["Saropa", "GitHub", "DiceBear", "Avataaars", "TikTok"])
        self.assertEqual(self.project_state(), project_before)

    def test_second_apply_adds_nothing(self):
        """Idempotent."""
        self.only("apply", "brands")
        copy = self.hub / "project_configs" / f"{self.name}.json"
        first = copy.read_bytes()
        _code, _doc, row = self.only("apply", "brands")
        self.assertEqual((row["counts"]["add"], row["counts"]["already"]), (0, 4))
        self.assertEqual(copy.read_bytes(), first)

    def test_the_old_module_is_never_run_or_imported(self):
        """Top-level code in the old file does not run, and no ``__pycache__`` appears beside it."""
        marker = self.tmp / "ran.txt"
        evil = f'open({str(marker)!r}, "w").write("x")\nBRANDS = {{"Safe": []}}\n'
        ls.put(self.old, ls.FILES["brands"], evil)
        self.before = ls.snapshot(self.old)
        _code, _doc, row = self.only("apply", "brands")
        self.assertFalse(marker.exists())
        self.assertEqual(row["counts"]["add"], 1)
        self.assertFalse(any(Path(self.old).rglob("__pycache__")))
        self.assertNotIn("l10n_brands", sys.modules)

    def test_unusable_tables_say_what_to_do(self):
        """Not Python, a computed table, and no table each name their reason with a fix; exit 1 on apply."""
        cases = {"def (": "brands_not_python", "BRANDS = dict(a=1)\n": "brands_not_literal", "X = 1\n": "brands_not_found"}
        for text, reason in cases.items():
            ls.put(self.old, ls.FILES["brands"], text)
            self.before = ls.snapshot(self.old)
            code, _doc, row = self.only("apply", "brands")
            self.assertEqual((code, row["files"][0]["reason"]), (1, reason), text)
            self.assertTrue(row["files"][0]["do"])
        self.assertIsNone(self.settings_copy())

    def test_missing_file_is_reported(self):
        """No brand file: plain words, exit 0."""
        (Path(self.old) / ls.FILES["brands"]).unlink()
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("apply", "brands")
        self.assertEqual((code, row["state"]), (0, "missing"))


if __name__ == "__main__":
    unittest.main()
