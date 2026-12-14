"""``projconf change --op add-folder-set``: Set Up This Folder for regional English found on disk.

Why: the Translate card's one-click fix adds a file set for a folder no resource reads, plus the found languages.
It must take its file-name shape from the project's own files, accept only a folder the tool reports as found
and uncovered, keep a backup that one Undo restores, and write nothing when refused. Synthetic projects in a
temp folder with invented names: no model, no network, no engine.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import unittest  # noqa: E402

from hub import cli  # noqa: E402
from test_projconf import _Case, _snapshot, _write  # noqa: E402

# The folder of the regional files, invented: nothing in the code knows it.
EXTRA = "assets/words"


class FolderSetTests(_Case):
    """Add a file set for an uncovered folder, by the shape of the project's own files."""

    def setUp(self):
        """The base project plus regional English files in a second folder that holds no English file."""
        super().setUp()
        for tag in ("en_GB", "en_AU"):
            _write(self.project / EXTRA / f"app_{tag}.arb", {"@@locale": tag, "hello": "Hello"})

    def restore(self, run: str) -> tuple[int, dict]:
        """Undo one backup run through the tool's own restore command."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "restore", "my_app", "--run", run,
                             "--apply", "--json", "--backup-root", str(self.hub.parent / "backups")])
        return code, json.loads(out.getvalue())

    def test_adds_a_set_in_the_shape_of_the_projects_files_and_the_languages(self):
        """The new set reads the folder by the same file-name shape and takes only the found languages."""
        code, doc = self.change("add-folder-set", EXTRA)
        self.assertEqual((code, doc["applied"], doc["refused"]), (0, True, []))
        view = doc["view"]
        new = [r for r in view["config"]["resources"] if r["pattern"].startswith(EXTRA)]
        self.assertEqual([(r["pattern"], r["source"]) for r in new],
                         [(f"{EXTRA}/app_{{file_tag}}.arb", "lib/l10n/app_en.arb")])
        for tag in ("en-GB", "en-AU"):
            self.assertIn(tag, view["config"]["locales"])
        # No settings file of its own: the copy is in force, nothing to save.
        self.assertFalse(doc["needs_save"])
        self.assertTrue(doc["backup_run"].startswith("projconf-change-"))

    def test_other_sets_keep_the_languages_they_had(self):
        """The first set is narrowed to its own languages, so the regional ones are not made in its folder too."""
        self.change("add-folder-set", EXTRA)
        copy = json.loads(self.copy_file().read_text(encoding="utf-8"))
        first, second = copy["resources"][0], copy["resources"][1]
        self.assertEqual(sorted(first["locales"]), ["de", "pt-BR"])
        self.assertEqual(sorted(second["locales"]), ["en-AU", "en-GB"])
        # The file spelling of the files on disk is kept (en_GB), so the adapter finds them.
        self.assertEqual(second["file_tags"], {"en-AU": "en_AU", "en-GB": "en_GB"})

    def test_added_language_skips_the_folder_set_but_reaches_the_other_sets(self):
        """A language added later (Setup > Languages) must not create files in the regional folder."""
        self.change("add-folder-set", EXTRA)
        code, doc = self.change("add-locales", "fr")
        self.assertEqual((code, doc["applied"]), (0, True))
        copy = json.loads(self.copy_file().read_text(encoding="utf-8"))
        first, second = copy["resources"][0], copy["resources"][1]
        # The set that was narrowed only to keep the regional files out still gets the new language.
        self.assertIn("fr", first["locales"])
        # The folder's own set keeps exactly the languages found there, and stays marked as fixed.
        self.assertEqual(sorted(second["locales"]), ["en-AU", "en-GB"])
        self.assertTrue(second["locales_fixed"])
        self.assertIn("fr", copy["locales"])

    def test_undo_takes_the_change_back(self):
        """The change's backup run restores the project's earlier state exactly."""
        _c, before = self.cli("show", "--json")[:2]
        code, doc = self.change("add-folder-set", EXTRA)
        undone_code, undone = self.restore(doc["backup_run"])
        self.assertEqual((undone_code, undone["refused_reason"]), (0, None))
        after = self.show()
        self.assertEqual(after["config"]["locales"], before["config"]["locales"])
        self.assertEqual(len(after["config"]["resources"]), len(before["config"]["resources"]))

    def test_unknown_or_covered_folder_is_refused_and_writes_nothing(self):
        """Only a folder the tool reported as found and uncovered is accepted."""
        before = _snapshot(self.hub.parent)
        for bad in ("no/such/folder", "lib/l10n", "../outside", ""):
            code, doc = self.change("add-folder-set", bad or " ")
            self.assertEqual(code, 1, bad)
            self.assertEqual(doc["refused"][0]["reason_key"], "projconf.refused.invalid_value", bad)
            self.assertFalse(doc["applied"], bad)
        self.assertEqual(_snapshot(self.hub.parent), before)

    def test_saved_project_needs_save_and_both_runs_undo_in_order(self):
        """With a settings file the change waits for Save; undoing the save run, then the change run, restores all."""
        self.approve()
        self.change("add-dnt", "Saropa")
        self.save()
        saved_before = self.settings()
        code, doc = self.change("add-folder-set", EXTRA)
        self.assertEqual((code, doc["needs_save"]), (0, True))
        change_run = doc["backup_run"]
        _c, saved = self.save()
        self.assertTrue(saved["backup_run"].startswith("projconf-save-"))
        self.assertIn("en-GB", self.settings()["locales"])
        # Newest first, as the screen undoes its parts.
        self.assertEqual(self.restore(saved["backup_run"])[1]["refused_reason"], None)
        self.assertEqual(self.restore(change_run)[1]["refused_reason"], None)
        self.assertEqual(self.settings(), saved_before)
        self.assertFalse(self.copy_file().exists())

    def test_set_is_covered_afterwards(self):
        """After the change the folder is covered, so the same op is then refused (a stale button changes nothing)."""
        self.change("add-folder-set", EXTRA)
        code, doc = self.change("add-folder-set", EXTRA)
        self.assertEqual((code, doc["refused"][0]["reason_key"]), (1, "projconf.refused.invalid_value"))


if __name__ == "__main__":
    unittest.main()
