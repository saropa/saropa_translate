"""``--project`` of the old check scripts, against a throwaway project.

Every project here is built in a temporary folder; no real project, cache or
tool data folder is read or written, and no model is contacted.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Process-wide cache isolation; must precede every pipeline import
# (see _isolation.py).
import _isolation  # noqa: E402,F401

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import bad_translations as bt  # noqa: E402
import check_locale_garbage as garbage  # noqa: E402
import coverage_report as cr  # noqa: E402
import mt_fallback  # noqa: E402
import project_mode  # noqa: E402
import semantic_check as sc  # noqa: E402
import verify_locales as vl  # noqa: E402

ENGLISH = {
    "save": "Save", "hello": "Hello {name}", "open": "Open the file",
    "count": "{count, plural, one{{count} file} other{{count} files}}", "bye": "Goodbye now",
}
GERMAN = {
    "save": "Speichern", "hello": "Hallo", "open": "Open the file",
    "count": "{count, plural, one{{count} Datei} other{{count} Dateien}}", "old": "Alt",
}


def run(module, *argv: str) -> tuple[int, str, str]:
    """A script's main() with captured output; argparse and gate exits become codes."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = module.main(list(argv))
        except SystemExit as exc:
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


class _Project(unittest.TestCase):
    """A temporary ARB project (German and French) and an empty tool data folder."""

    def setUp(self) -> None:
        """Write the project; French has no file at all."""
        tmp = tempfile.TemporaryDirectory(prefix="saropa_project_mode_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "my_app"
        self.hub = Path(tmp.name) / "hub"
        self.hub.mkdir()
        self.write("lib/l10n/app_en.arb", json.dumps(ENGLISH))
        self.write("lib/l10n/app_de.arb", json.dumps(GERMAN))
        # The schema id comes from the loader, so a version bump does not break this fixture.
        from hub import project_config  # noqa: PLC0415 - on sys.path once project_mode loaded

        self.config = {"schema": project_config.SCHEMA, "locales": ["de", "fr"], "resources": [
            {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
             "pattern": "lib/l10n/app_{file_tag}.arb"}]}
        self.write(".saropa/translate/config.yaml", json.dumps(self.config))

    def write(self, rel: str, text: str) -> Path:
        """One project file."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def register(self, *, approved: bool, config_in_hub: bool = False) -> None:
        """Add the project to the temporary registry."""
        entry = {"path": str(self.root), "active": True, "migration_approved": approved}
        (self.hub / "registry.json").write_text(
            json.dumps({"schema": "registry.v1", "projects": {"my_app": entry}}), encoding="utf-8")
        if config_in_hub:
            kept = self.hub / "project_configs" / "my_app.json"
            kept.parent.mkdir()
            (self.root / ".saropa/translate" / "config.yaml").replace(kept)
            (self.root / ".saropa/translate").rmdir()

    def check(self, module, *argv: str) -> tuple[int, str, str]:
        """Run *module* on this project and this tool data folder."""
        return run(module, *argv, "--project", str(self.root), "--settings-dir", str(self.hub))

    def files(self) -> dict[str, bytes]:
        """Every project file, to prove a command wrote nothing."""
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}


class ResolveTests(_Project):
    """Finding the project behind a path or a name."""

    def test_folder_of_a_registered_project_uses_the_config_kept_in_the_tool_folder(self) -> None:
        self.register(approved=False, config_in_hub=True)
        project = project_mode.open_project(str(self.root), str(self.hub))
        self.assertEqual(project.entry.name, "my_app")
        self.assertEqual(project.config.locales, ("de", "fr"))
        # By name too.
        self.assertEqual(project_mode.open_project("my_app", str(self.hub)).root, self.root)

    def test_unknown_folder_exits_2_with_nothing_on_stdout(self) -> None:
        for module in (vl, garbage, cr, bt):
            code, out, err = run(module, "--project", str(self.hub), "--settings-dir", str(self.hub), "--json")
            self.assertEqual((code, out), (2, ""), module.__name__)
            self.assertTrue(err)

    def test_unreadable_language_file_stops_the_check(self) -> None:
        self.write("lib/l10n/app_de.arb", "{ not json")
        # The three file checks still stop on a file that is not JSON: nothing is printed, exit 2.
        for module in (vl, garbage, bt):
            code, out, _ = self.check(module, "--json")
            self.assertEqual((code, out), (2, ""), module.__name__)
        # Fix: coverage_report counts through the hub audit, which since "no more stop on invalid JSON" leaves a
        # damaged language file out of every count (project-check.v1 broken_files) instead of stopping. The test
        # still expected exit 2 and failed; the right answer now is a table without the damaged language.
        code, out, _ = self.check(cr, "--json")
        self.assertEqual(code, 0, cr.__name__)
        self.assertNotIn("de", [row["locale"] for row in json.loads(out)["locales"]])


class VerifyTests(_Project):
    """verify_locales --project."""

    def test_json_document_counts_each_class_and_writes_nothing(self) -> None:
        before = self.files()
        code, out, _ = self.check(vl, "--json")
        doc = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(doc["schema"], "verify-locales.v1")
        de = next(r["counts"] for r in doc["locales"] if r["locale"] == "de")
        # "bye" missing, "old" extra, "Hello {name}" lost its placeholder, one identical.
        # The ICU plural is left to the hub validators, so it adds no placeholder finding.
        self.assertEqual((de["missing"], de["extra"], de["placeholder"], de["identical"]), (1, 1, 1, 1))
        # A language with no file is all missing, not skipped.
        fr = next(r["counts"] for r in doc["locales"] if r["locale"] == "fr")
        self.assertEqual(fr["missing"], len(ENGLISH))
        self.assertIn({"lib/l10n/app_de.arb"}, [{p["resource"]} for p in doc["problems"]])
        self.assertEqual(self.files(), before)

    def test_project_and_ext_together_are_refused(self) -> None:
        code, _, _ = self.check(vl, "--ext", str(self.root))
        self.assertEqual(code, 2)

    def test_bare_json_without_project_is_refused(self) -> None:
        self.assertEqual(run(vl, "--json")[0], 2)


class GarbageTests(_Project):
    """check_locale_garbage --project."""

    def test_finds_a_leaked_prompt_by_language_not_region(self) -> None:
        self.write("lib/l10n/app_de.arb", json.dumps({**GERMAN, "save": "Return only the translation"}))
        code, out, _ = self.check(garbage, "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["found"]), (1, 1))
        self.assertEqual(doc["findings"][0]["key"], "save")

    def test_clean_project_exits_0(self) -> None:
        code, out, _ = self.check(garbage, "--json")
        self.assertEqual((code, json.loads(out)["found"]), (0, 0))

    def test_cyrillic_language_is_not_a_script_mismatch(self) -> None:
        self.assertEqual(garbage.check_value("bg", "Запази", "Save"), [])

    def test_files_scope_skips_a_bad_catalog_the_commit_did_not_stage(self) -> None:
        # The commit hook passes only staged catalogs: an old finding in an unstaged file must not block it.
        self.write("lib/l10n/app_de.arb", json.dumps({**GERMAN, "save": "Return only the translation"}))
        code, out, _ = self.check(garbage, "--json", "--files", "lib/l10n/app_fr.arb")
        self.assertEqual((code, json.loads(out)["found"]), (0, 0))

    def test_files_scope_still_finds_the_bad_staged_catalog(self) -> None:
        # Scoping must narrow the scan, never disable it: the staged bad file is still reported.
        self.write("lib/l10n/app_de.arb", json.dumps({**GERMAN, "save": "Return only the translation"}))
        code, out, _ = self.check(garbage, "--json", "--files", "lib\\l10n\\app_de.arb")
        self.assertEqual((code, json.loads(out)["found"]), (1, 1))


class CoverageTests(_Project):
    """coverage_report --project, with and without the README."""

    def readme(self, *argv: str) -> tuple[int, dict]:
        """The coverage-readme.v1 document and exit code; backups go to a temporary folder."""
        code, out, _ = self.check(cr, "--readme", "--json", "--backup-root", str(self.backups()), *argv)
        return code, json.loads(out)

    def backups(self) -> Path:
        """The temporary backup folder beside the project (never the real one under LOCALAPPDATA)."""
        return self.root.parent / "backups"

    def test_write_names_the_backup_run_that_undo_restores(self) -> None:
        """Plan 9.8: a README write keeps a whole-file backup; restore --run puts the old README back."""
        from hub.write import file_undo  # noqa: PLC0415 - on sys.path once project_mode loaded

        readme = self.write("README.md", "# App\n")
        self.register(approved=True)
        code, doc = self.readme()
        self.assertEqual((code, doc["written"]), (0, True))
        self.assertTrue(doc["backup_run"].startswith("readme-"))
        self.assertNotEqual(readme.read_bytes(), b"# App\n")
        done = file_undo.undo(self.backups(), "my_app", self.root, doc["backup_run"], apply=True)
        self.assertIsNone(done.refused)
        self.assertEqual(readme.read_bytes(), b"# App\n")

    def test_no_backup_means_no_write(self) -> None:
        """A backup folder that cannot be made refuses the write and leaves the README as it is."""
        self.write("README.md", "# App\n")
        self.register(approved=True)
        # A file where the backup folder should be: no backup can be kept there.
        blocked = self.root.parent / "blocked"
        blocked.write_text("x", encoding="utf-8")
        before = self.files()
        code, out, _ = self.check(cr, "--readme", "--json", "--backup-root", str(blocked))
        doc = json.loads(out)
        self.assertEqual((code, doc["written"], doc["refused"][0]["reason_key"]), (1, False, "coverage.refused.no_backup"))
        self.assertEqual(self.files(), before)

    def test_show_lists_lowest_first(self) -> None:
        code, out, _ = self.check(cr, "--json")
        doc = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual([r["name"] for r in doc["locales"]], ["French", "German"])
        self.assertEqual((doc["locales"][0]["pct"], doc["locales"][1]["pct"]), ("0.0", "80.0"))
        self.assertEqual(doc["overall_pct"], "40.0")

    def test_counts_use_the_given_data_folder(self) -> None:
        """Review: the audit behind the table was called without the data folder, so a read-only project's
        acceptances were read from the default folder. --settings-dir now reaches it, for the table and the README."""
        from hub import audit  # noqa: PLC0415 - on sys.path once project_mode loaded

        seen: list = []
        real = audit.audit_project

        def spy(root, config, **kw):
            """Record the data folder the table is counted with, then count as before."""
            seen.append(kw.get("hub"))
            return real(root, config, **kw)

        self.write("README.md", "# App\n")
        with mock.patch.object(audit, "audit_project", spy):
            self.assertEqual(self.check(cr, "--json")[0], 0)
            self.assertEqual(self.readme("--preview")[0], 0)
        self.assertEqual(seen, [self.hub, self.hub])

    def test_no_readme_is_refused(self) -> None:
        code, doc = self.readme("--preview")
        self.assertEqual(code, 1)
        self.assertEqual((doc["file"], doc["after"], doc["changed"]), (None, None, False))
        self.assertEqual(doc["refused"][0]["reason_key"], "coverage.refused.no_readme")
        self.assertEqual(doc["refused"][0]["reason"], "This project has no README.")

    def test_preview_writes_nothing(self) -> None:
        self.write("README.md", "# App\n")
        self.register(approved=True)
        before = self.files()
        code, doc = self.readme("--preview")
        self.assertEqual((code, doc["changed"], doc["written"], doc["before"]), (0, True, False, None))
        self.assertIn("| German | 80.0% |", doc["after"])
        self.assertEqual(self.files(), before)

    def test_write_needs_approval(self) -> None:
        self.write("README.md", "# App\n")
        before = self.files()
        # Unregistered, then registered but not approved.
        for step in ("unregistered", "not approved"):
            code, doc = self.readme()
            self.assertEqual(code, 1, step)
            self.assertEqual(doc["refused"][0]["reason_key"], "coverage.refused.not_approved", step)
            self.assertEqual(self.files(), before, step)
            self.register(approved=False)

    def test_approved_write_appends_once_keeping_line_endings(self) -> None:
        readme = self.write("README.md", "# App\r\n\r\nText.\r\n")
        self.register(approved=True)
        code, doc = self.readme()
        self.assertEqual((code, doc["written"], doc["file"]), (0, True, "README.md"))
        first = readme.read_bytes()
        self.assertTrue(first.startswith(b"# App\r\n\r\nText.\r\n\r\n" + cr.START.encode()))
        self.assertNotIn(b"\n", first.replace(b"\r\n", b""))
        # Again: nothing changed, nothing written, and the block is reported as it stands.
        code, doc = self.readme()
        self.assertEqual((code, doc["changed"], doc["written"]), (0, False, False))
        self.assertEqual(doc["before"], doc["after"])
        self.assertEqual(readme.read_bytes(), first)

    def test_only_the_marked_block_is_replaced(self) -> None:
        readme = self.write("README.md", f"top\n{cr.START}\nOLD\n{cr.END}\nbottom\n")
        self.register(approved=True)
        _, doc = self.readme()
        text = readme.read_text(encoding="utf-8")
        self.assertEqual(doc["before"], "OLD")
        self.assertTrue(text.startswith("top\n") and text.endswith(f"{cr.END}\nbottom\n"))
        self.assertNotIn("OLD", text)

    def test_protected_project_is_never_written(self) -> None:
        self.write("README.md", "# App\n")
        self.register(approved=True)
        before = self.files()
        with mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_PROTECTED": str(self.root)}):
            code, doc = self.readme()
        self.assertEqual((code, doc["refused"][0]["reason_key"]), (1, "coverage.refused.protected"))
        self.assertEqual(self.files(), before)

    def test_single_marker_is_not_guessed_at(self) -> None:
        self.write("README.md", f"{cr.START}\nreal text\n")
        self.register(approved=True)
        before = self.files()
        code, out, _ = self.check(cr, "--readme", "--json")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(self.files(), before)

    def test_preview_without_project_is_refused(self) -> None:
        self.assertEqual(run(cr, "--readme", "--preview")[0], 2)


class BadSavedTests(_Project):
    """bad_translations --project works on the (temporary) saved translations only."""

    def setUp(self) -> None:
        """Seed a cache: one good, one bad, one bad but set by hand, one foreign."""
        super().setUp()
        # Never touch anything but the isolation folder.
        self.assertTrue(mt_fallback._CACHE_PATH.is_relative_to(_isolation.CACHE_DIR))
        for path in (mt_fallback._CACHE_PATH, mt_fallback._PROVENANCE_PATH):
            self.addCleanup(path.unlink, missing_ok=True)
        key = mt_fallback._cache_key
        self.good = key("de", "Save", "qwen")
        self.bad = key("de", "Hello {name}", "qwen")
        self.manual = key("de", "Open the file", "qwen")
        self.foreign = key("de", "Not in this project {x}", "qwen")
        mt_fallback.save_mt_cache({self.good: "Speichern", self.bad: "Hallo", self.manual: "", self.foreign: "x"})
        mt_fallback._provenance.clear()
        mt_fallback._provenance.update({self.manual: "manual"})
        mt_fallback._PROVENANCE_PATH.write_text(json.dumps({self.manual: "manual"}), encoding="utf-8")

    def test_check_reports_and_changes_nothing(self) -> None:
        before = mt_fallback._CACHE_PATH.read_bytes()
        code, out, _ = self.check(bt, "--check", "--json")
        doc = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual((doc["checked"], doc["found"], doc["purged"]), (3, 1, 0))
        self.assertEqual(doc["bad"][0]["reason"], "lost or changed placeholder, code or link")
        self.assertEqual(mt_fallback._CACHE_PATH.read_bytes(), before)

    def test_purge_removes_only_the_bad_one(self) -> None:
        project_before = self.files()
        code, out, _ = self.check(bt, "--purge", "--json")
        self.assertEqual((code, json.loads(out)["purged"]), (0, 1))
        self.assertEqual(set(mt_fallback.load_mt_cache()), {self.good, self.manual, self.foreign})
        # The project's own files are not the saved translations.
        self.assertEqual(self.files(), project_before)

    def test_check_and_purge_together_are_refused(self) -> None:
        self.assertEqual(self.check(bt, "--check", "--purge")[0], 2)
        # An Undo is its own action.
        self.assertEqual(self.check(bt, "--undo", "abcdefabcdef", "--purge")[0], 2)

    def test_undo_puts_the_purged_value_back_once(self) -> None:
        """Plan 9.8: the purge names its journal; Undo restores exactly the removed value, and only once."""
        journal = mt_fallback._CACHE_DIR / bt.UNDO_FOLDER
        self.addCleanup(lambda: [p.unlink() for p in journal.glob("*")] and None)
        code, out, _ = self.check(bt, "--purge", "--json")
        undo_id = json.loads(out)["undo_id"]
        self.assertNotIn(self.bad, mt_fallback.load_mt_cache())
        code, out, _ = self.check(bt, "--undo", undo_id, "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"], doc["restored"], doc["kept"]), (0, True, 1, 0))
        self.assertEqual(mt_fallback.load_mt_cache()[self.bad], "Hallo")
        code, out, _ = self.check(bt, "--undo", undo_id, "--json")
        self.assertEqual((code, json.loads(out)["refused_reason"]), (1, "already"))

    def test_undo_never_overwrites_a_newer_value(self) -> None:
        """A key saved again after the purge keeps its newer value; Undo counts it as kept."""
        journal = mt_fallback._CACHE_DIR / bt.UNDO_FOLDER
        self.addCleanup(lambda: [p.unlink() for p in journal.glob("*")] and None)
        code, out, _ = self.check(bt, "--purge", "--json")
        undo_id = json.loads(out)["undo_id"]
        cache = mt_fallback.load_mt_cache()
        cache[self.bad] = "Hallo {name}"
        mt_fallback.save_mt_cache(cache)
        code, out, _ = self.check(bt, "--undo", undo_id, "--json")
        doc = json.loads(out)
        self.assertEqual((doc["restored"], doc["kept"]), (0, 1))
        self.assertEqual(mt_fallback.load_mt_cache()[self.bad], "Hallo {name}")
        self.assertEqual(json.loads(self.check(bt, "--undo", "nope", "--json")[1])["refused_reason"], "unknown")

    def test_undo_of_a_damaged_journal_writes_nothing(self) -> None:
        """A journal entry without its value refuses the whole Undo with a message, not a traceback."""
        journal = mt_fallback._CACHE_DIR / bt.UNDO_FOLDER
        self.addCleanup(lambda: [p.unlink() for p in journal.glob("*")] and None)
        code, out, _ = self.check(bt, "--purge", "--json")
        undo_id = json.loads(out)["undo_id"]
        path = journal / f"{undo_id}.json"
        path.write_text(json.dumps({"entries": {self.bad: {"provenance": None}}, "undone": False}), encoding="utf-8")
        code, _, _ = self.check(bt, "--undo", undo_id, "--json")
        self.assertNotEqual(code, 0)
        self.assertNotIn(self.bad, mt_fallback.load_mt_cache())

    def test_every_detector_reason_has_words(self) -> None:
        for reason in ("empty", "leak:ZZ", "placeholder:x", "wrong-script", "sindhi:U+1", "arabic-letter:U+1",
                       "product-name:x", "blowup:1", "overlong:1", "prompt-leak", "loop:x", "invented:x",
                       "blocklist:x"):
            self.assertNotIn("bad_translations.", bt._plain_reason(reason), reason)


class SemanticTests(_Project):
    """semantic_check --project; the model call is always a fake."""

    def test_refused_without_the_go_ahead_and_nothing_is_embedded(self) -> None:
        with mock.patch.object(sc, "embed", side_effect=AssertionError("model contacted")):
            code, out, err = self.check(sc, "--json")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("REFUSED", err)

    def test_ranks_the_project_with_a_fake_model(self) -> None:
        before = self.files()
        # The gate function is replaced, never the variable: nothing here can start a real model.
        with mock.patch.object(sc.target_paths, "require_owner_go"), \
                mock.patch.object(sc, "embed", side_effect=lambda texts, model: [[1.0, 0.0]] * len(texts)):
            code, out, _ = self.check(sc, "--json")
        doc = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(doc["schema"], "semantic-check.v1")
        # Identical and missing values are not compared.
        self.assertEqual({r["key"] for r in doc["rows"]}, {"save", "hello", "count"})
        self.assertEqual(doc["checked"], 3)
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
