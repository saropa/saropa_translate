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

    def test_same_language_in_two_folders_sets_up_each_without_duplicating_it(self):
        """A second folder holding a language the first set-up already added is set up too; the tag is listed once."""
        _write(self.project / "more/pages" / "app_en_GB.arb", {"@@locale": "en_GB", "hello": "Hello"})
        code, doc = self.change("add-folder-set", EXTRA)
        self.assertEqual((code, doc["applied"]), (0, True))
        code, doc = self.change("add-folder-set", "more/pages")
        self.assertEqual((code, doc["applied"], doc["refused"]), (0, True, []))
        copy = json.loads(self.copy_file().read_text(encoding="utf-8"))
        # The language is listed once even though two sets read it.
        self.assertEqual([t for t in copy["locales"] if t.lower().replace("_", "-") == "en-gb"], ["en-GB"])
        self.assertEqual([r["pattern"] for r in copy["resources"][1:]],
                         [f"{EXTRA}/app_{{file_tag}}.arb", "more/pages/app_{file_tag}.arb"])
        self.assertEqual(copy["resources"][2]["locales"], ["en-GB"])


class FolderSetPreviewTests(_Case):
    """``change --dry-run``: the same op on an in-memory copy, shown and never written."""

    def setUp(self):
        """The base project plus regional English files in a second folder that holds no English file."""
        super().setUp()
        for tag in ("en_GB", "en_AU"):
            _write(self.project / EXTRA / f"app_{tag}.arb", {"@@locale": tag, "hello": "Hello"})

    def dry(self, value: str) -> tuple[int, dict]:
        """One dry run of add-folder-set."""
        code, doc, _err = self.cli("change", "--op", "add-folder-set", "--value", value, "--dry-run", "--json")
        return code, doc

    def test_preview_lists_the_new_set_the_pins_and_the_languages(self):
        """The preview names the set that would be added, the set it pins to its current languages, and the tags."""
        code, doc = self.dry(EXTRA)
        self.assertEqual((code, doc["refused"], doc["dry_run"], doc["applied"]), (0, [], True, False))
        preview = doc["preview"]
        [added] = preview["resources_added"]
        self.assertEqual((added["adapter"], added["pattern"], added["source"]),
                         ("arb", f"{EXTRA}/app_{{file_tag}}.arb", "lib/l10n/app_en.arb"))
        self.assertEqual(added["file_tags"], {"en-AU": "en_AU", "en-GB": "en_GB"})
        self.assertEqual(sorted(added["locales"]), ["en-AU", "en-GB"])
        # The existing set is pinned to the languages it has now, so it does not also make the regional files.
        [pinned] = preview["resources_pinned"]
        self.assertEqual(sorted(pinned["locales"]), ["de", "pt-BR"])
        self.assertEqual(sorted(preview["locales_added"]), ["en-AU", "en-GB"])
        # The text lines carry the same content, one marker per kind of line.
        lines = preview["lines"]
        self.assertTrue(any(x.startswith("+ resources:") for x in lines))
        self.assertTrue(any(x.startswith("~ resources[") for x in lines))
        self.assertTrue(any(x == '+ locales: "en-GB"' for x in lines))

    def test_dry_run_writes_nothing_and_registers_nothing(self):
        """No copy, no backup, no registry entry: every file under the temp tree is byte for byte as before."""
        before = _snapshot(self.hub.parent)
        code, doc = self.dry(EXTRA)
        self.assertEqual(code, 0)
        self.assertNotIn("backup_run", doc)
        self.assertEqual(_snapshot(self.hub.parent), before)
        self.assertFalse(self.copy_file().exists())

    def test_preview_equals_the_real_change(self):
        """What the preview lists is exactly what the real change then writes (one code path)."""
        _code, doc = self.dry(EXTRA)
        self.change("add-folder-set", EXTRA)
        copy = json.loads(self.copy_file().read_text(encoding="utf-8"))
        self.assertEqual(doc["preview"]["resources_added"], [copy["resources"][1]])
        self.assertEqual(doc["preview"]["locales_added"], [x for x in copy["locales"] if x in ("en-GB", "en-AU")])

    def test_refused_dry_run_has_no_preview_and_writes_nothing(self):
        """A folder the tool does not report as uncovered is refused exactly as the real change refuses it."""
        before = _snapshot(self.hub.parent)
        for bad in ("no/such/folder", "lib/l10n", "../outside"):
            code, doc = self.dry(bad)
            self.assertEqual((code, doc["refused"][0]["reason_key"]), (1, "projconf.refused.invalid_value"), bad)
            self.assertNotIn("preview", doc)
        self.assertEqual(_snapshot(self.hub.parent), before)

    def test_covered_folder_after_the_change_gives_no_preview(self):
        """Once set up, the dry run is refused like the real op, so a stale expander says so."""
        self.change("add-folder-set", EXTRA)
        code, doc = self.dry(EXTRA)
        self.assertEqual(code, 1)
        self.assertNotIn("preview", doc)



if __name__ == "__main__":
    unittest.main()
