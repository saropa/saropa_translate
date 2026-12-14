"""``legacy_import``: the registry of kinds, the three actions, exit codes, idempotence and a read-only source."""
from __future__ import annotations

import contextlib
import io
import json
import re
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
import write_project as wp  # noqa: E402

from hub import cli, imports  # noqa: E402
from hub.imports import service  # noqa: E402
from hub.l10n import get_localizer  # noqa: E402
from hub.memory.known_bad import KnownBadStore  # noqa: E402
from hub.write import import_overrides as planner  # noqa: E402

# The kinds a screen lists, in order, with the source file each reads.
EXPECTED = {
    "brands": [ls.FILES["brands"]],
    "glossary": [ls.FILES["glossary"]],
    "english_variants": [ls.FILES["keep_us"], ls.FILES["phrases"]],
    "identical_values": [ls.FILES["identical"]],
    "cognate_patterns": [ls.FILES["cognate"]],
    "manual_overrides": [ls.FILES["overrides"]],
    "known_bad": [ls.FILES["ledger"], "scripts/l10n/l10n_reviewed_ok_translations.jsonl"],
}


class RegistryTests(unittest.TestCase):
    """What a screen lists for each kind."""

    def test_every_kind_has_plain_texts_and_its_source_paths(self):
        """Title, what it brings in, where it goes and the source files, all non-empty and in English."""
        from hub.l10n import configure, t

        configure(locale="en")
        self.assertEqual(list(imports.ids()), list(EXPECTED))
        for kind in imports.KINDS:
            self.assertEqual([f.rel for f in kind.files], EXPECTED[kind.id])
            for key in (kind.title_key, kind.brings_key, kind.destination_key, kind.unit_key):
                self.assertNotEqual(t(key), key, key)
            self.assertEqual(imports.get(kind.id), kind)
        with self.assertRaises(KeyError):
            imports.get("nope")

    def test_every_reason_code_the_importers_can_give_has_its_three_sentences(self):
        """what / why / what to do exist in the English catalog for each code used in the package."""
        folder = Path(imports.__file__).parent
        codes: set[str] = set()
        for path in folder.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            codes |= set(re.findall(r'code="(\w+)"', text))
            codes |= set(re.findall(r'blocked\("(\w+)"', text))
            codes |= set(re.findall(r'(?:FILE_UNREADABLE|found\.code[^=]*=)[^"\n]*"(\w+)"', text))
            codes |= set(re.findall(r'"(write_\w+|file_\w+)"', text))
        # The override planner's statuses become codes ``override_<status>``.
        codes |= {f"override_{status}" for status in planner.ATTENTION}
        codes.discard("unreadable")  # the file / kind state word, not a reason code
        self.assertIn("ledger_line_unreadable", codes)
        self.assertIn("override_drift", codes)
        localizer = get_localizer()
        for code in sorted(codes):
            for part in ("what", "why", "do"):
                self.assertTrue(localizer.has(f"legacy_import.reason.{code}.{part}"), (code, part))


class CliTests(ls.LegacyCase):
    """The command through the real dispatcher, over the whole fixture."""

    def test_list_shows_every_kind_with_its_files_and_counts_and_writes_nothing(self):
        """Read only: states, byte sizes and entry counts; the data folder gets nothing."""
        code, doc, _out, _err = self.run_cli("list")
        self.assertEqual(code, 0)
        self.assertEqual((doc["schema"], doc["action"], doc["project"]), ("legacy-import.v1", "list", self.name))
        self.assertEqual([k["id"] for k in doc["kinds"]], list(EXPECTED))
        by_id = {k["id"]: k for k in doc["kinds"]}
        self.assertEqual({k: [f["file"] for f in row["files"]] for k, row in by_id.items()}, EXPECTED)
        self.assertEqual({k: row["entries"] for k, row in by_id.items()}, {
            "brands": 4, "glossary": 2, "english_variants": 11, "identical_values": 12, "cognate_patterns": 22,
            "manual_overrides": 6, "known_bad": 11})
        self.assertEqual(by_id["known_bad"]["state"], "ready")
        self.assertTrue(all(Path(f["path"]).is_absolute() for row in doc["kinds"] for f in row["files"]))
        self.assertFalse((self.hub / "project_configs").exists())
        self.assertFalse((self.hub / "legacy_import").exists())

    def test_missing_files_are_named_in_plain_words_and_the_rest_still_runs(self):
        """A source folder with only some files: each missing one says what / why / what to do; exit stays 0."""
        sparse = ls.make_old_project(self.tmp / "sparse", skip=("ledger", "glossary", "phrases"))
        code, doc, _out, _err = self.run_cli("preview", source=sparse)
        self.assertEqual(code, 0)
        states = {k["id"]: k["state"] for k in doc["kinds"]}
        self.assertEqual(states["known_bad"], "missing")
        self.assertEqual(states["glossary"], "missing")
        self.assertEqual(states["english_variants"], "partial")
        self.assertEqual(states["brands"], "ready")
        for row in doc["kinds"]:
            for file in row["files"]:
                if file["state"] == "missing" and file["required"]:
                    self.assertTrue(file["what"] and file["why"] and file["do"], file["file"])
        # The optional reviewed-OK file is never a problem; the kinds that exist still counted their entries.
        self.assertGreater(doc["counts"]["add"], 0)
        # Unreadable entries in the made-up files are left for a person, so attention stays on.
        self.assertTrue(doc["attention"])

    def test_empty_source_folder_is_all_missing_not_a_failure(self):
        """A folder that is not the old project: every kind missing, exit 0 for list, preview and apply."""
        empty = self.tmp / "empty"
        empty.mkdir()
        for action in ("list", "preview", "apply"):
            code, doc, _out, _err = self.run_cli(action, source=empty)
            self.assertEqual(code, 0, action)
            self.assertEqual({k["state"] for k in doc["kinds"]}, {"missing"})
        self.assertIsNone(self.settings_copy())

    def test_usage_errors_exit_2_with_a_fix(self):
        """A source that is not a folder, and a project that is not known."""
        code, _doc, _out, err = self.run_cli("list", source=self.tmp / "no such folder")
        self.assertEqual(code, 2)
        self.assertIn("does not exist or is not a folder", err)
        code, _doc, _out, err = self.run_cli("list", project="no_such_project")
        self.assertEqual(code, 2)
        self.assertTrue(err.strip())
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            cli.main(["--settings-dir", str(self.hub), "legacy_import", self.name, str(self.old), "list",
                      "--kind", "nope"])
        self.assertEqual(raised.exception.code, 2)

    def test_preview_of_everything_writes_nothing_anywhere(self):
        """The target project, the data folder and the old project are byte for byte as before."""
        project_before = self.project_state()
        hub_before = {p: p.read_bytes() for p in self.hub.rglob("*") if p.is_file()}
        code, doc, _out, _err = self.run_cli("preview")
        self.assertEqual(code, 0)
        self.assertEqual(doc["counts"]["unreadable"], 3)
        self.assertEqual(self.project_state(), project_before)
        self.assertEqual({p: p.read_bytes() for p in self.hub.rglob("*") if p.is_file()}, hub_before)
        self.assertEqual(doc["runs"], [])
        for row in doc["kinds"]:
            self.assertFalse(row["applied"])
            self.assertEqual(row["written"], 0)

    def test_apply_everything_then_again_adds_nothing(self):
        """One run for all settings kinds, one for the known-bad list; a second apply changes no file."""
        code, doc, _out, _err = self.run_cli("apply")
        # Three entries (a ledger line, an override row, a pattern) cannot be read: left for a person.
        self.assertEqual(code, 1)
        self.assertTrue(doc["attention"])
        kinds_by_run = {r["what"]: r for r in doc["runs"]}
        self.assertEqual(set(kinds_by_run), {"settings", "project"})
        self.assertEqual(set(kinds_by_run["settings"]["kinds"]),
                         {"brands", "glossary", "english_variants", "identical_values", "cognate_patterns"})
        self.assertTrue(doc["needs_save"])
        copy = self.settings_copy()
        self.assertEqual(copy["dnt_terms"], ["DiceBear", "Avataaars", "TikTok", "GitHub"])
        self.assertEqual(len(copy["glossary"]), 1)
        self.assertEqual(len(copy["english_variants"]["keep_us_keys"]), 4)
        self.assertEqual(copy["identical_allowed_values"]["by_locale"]["ar"], ["JSON"])
        self.assertIn("airportCode[A-Z]{3}", copy["echo_key_patterns"])
        self.assertEqual(len(KnownBadStore.for_project(self.project.root).records()), 4)
        self.assertTrue((self.hub / "legacy_import" / self.name / "manual_overrides.import.json").is_file())
        # Second run: every file is byte-identical afterwards.
        files = {p: p.read_bytes() for p in list(self.hub.rglob("*")) + list(Path(self.project.root).rglob("*"))
                 if p.is_file() and "backups" not in p.parts}
        code, again, _out, _err = self.run_cli("apply")
        # The overrides stay "would be added" until Import Corrections applies the converted file; only that
        # kind may still show adds, and its converted file is reported unchanged.
        self.assertEqual({k["id"] for k in again["kinds"] if k["counts"]["add"]}, {"manual_overrides"})
        self.assertEqual(again["runs"], [])
        self.assertEqual({p: p.read_bytes() for p in files}, files)

    def test_settings_run_is_undone_by_its_run_id_and_the_known_bad_run_by_its_own(self):
        """``restore --run`` takes each write back (the copy goes, the store file goes)."""
        _code, doc, _out, _err = self.run_cli("apply")
        runs = {r["what"]: r["run_id"] for r in doc["runs"]}
        for run_id in runs.values():
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(["--settings-dir", str(self.hub), "--ui-locale", "en", "restore", self.name,
                                 "--run", run_id, "--apply", "--json", "--backup-root", str(self.backups)])
            self.assertEqual(code, 0, out.getvalue())
        self.assertIsNone(self.settings_copy())
        self.assertFalse(KnownBadStore.for_project(self.project.root).path.exists())

    def test_kind_flag_takes_repeats_and_lists(self):
        """``--kind a --kind b`` and ``--kind a b`` both limit the run, once each."""
        _code, doc, _out, _err = self.run_cli("preview", "--kind", "brands", "--kind", "glossary", "brands")
        self.assertEqual([k["id"] for k in doc["kinds"]], ["brands", "glossary"])
        _code, doc, _out, _err = self.run_cli("preview", "--kind", "glossary", "brands")
        self.assertEqual([k["id"] for k in doc["kinds"]], ["glossary", "brands"])

    def test_max_items_limits_the_examples_not_the_counts(self):
        """With two examples per outcome the counts still cover every entry."""
        _code, _doc, row = self.only("preview", "identical_values")
        full = row["counts"]
        _code, doc, _out, _err = self.run_cli("preview", "--kind", "identical_values", "--max-items", "2")
        row = self.kind(doc, "identical_values")
        self.assertEqual(row["counts"], full)
        self.assertTrue(row["items_truncated"])
        self.assertLessEqual(len([i for i in row["items"] if i["status"] == "add"]), 2)

    def test_settings_apply_without_approval_still_works_and_the_store_is_refused(self):
        """The settings copy needs no approval (as every settings change); the project's store does."""
        other = wp.make_project(self.tmp / "target2", ls.ENGLISH, {"ar": ls.ARABIC, "de": ls.GERMAN}, name="other")
        wp.approve(self.hub, other, approved=False)
        code, doc, _out, _err = self.run_cli("apply", "--kind", "brands", "known_bad", project="other")
        self.assertEqual(code, 1)
        by_id = {k["id"]: k for k in doc["kinds"]}
        self.assertTrue(by_id["brands"]["applied"])
        self.assertFalse(by_id["known_bad"]["applied"])
        self.assertEqual(by_id["known_bad"]["apply_blocked"]["reason"], "write_not_approved")
        self.assertFalse(KnownBadStore.for_project(other.root).path.exists())

    def test_text_output_reads_without_json(self):
        """Without ``--json`` the command prints each kind's title and its summary sentence."""
        code, _doc, out, _err = self.run_cli("preview", "--kind", "brands", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("Brand names:", out)
        self.assertIn("would be added", out)

    def test_documents_match_the_contract_fields(self):
        """The top-level and per-kind fields the contract names are all present."""
        _code, doc, _out, _err = self.run_cli("preview")
        self.assertEqual(set(doc), {"schema", "action", "project", "source", "attention", "kinds", "counts", "runs",
                                    "needs_save", "summary"})
        required = {"id", "title", "brings", "destination", "unit", "writes", "state", "entries", "files", "summary",
                    "counts", "groups", "items", "items_truncated", "blocked", "apply_blocked", "applied", "written",
                    "run_id", "needs_save"}
        for row in doc["kinds"]:
            self.assertTrue(required <= set(row), (row["id"], required - set(row)))
        self.assertEqual(service.SCHEMA, "legacy-import.v1")

    def test_source_folder_is_never_modified_by_any_action(self):
        """Bytes and times of every old-project file are the same after list, preview and apply (tearDown checks too)."""
        for action in ("list", "preview", "apply", "apply"):
            self.run_cli(action)
            self.assertEqual(ls.snapshot(self.old), self.before, action)


if __name__ == "__main__":
    unittest.main()
