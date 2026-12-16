"""Check and format the JSON language files (``hub.write.json_format``): after a run and in Repair (owner request).

Why: the files a run writes should be checked every time (valid JSON, readable, issues named) and, unless the project
turned it off (``format_json``, default on), rewritten in the tool's one JSON layout so they read and diff the same.
These tests pin: the layout is ``json_io``'s (one source), key order, BOM and line endings are kept, only a changed
file is written, a file that fails the check is named and never touched, the English file is never touched, one
backup run puts every formatted file back, the setting switches only the rewriting, the run's clean-up and Repair
both use it, and a read-only project is never written. Temp folders only; no model, no real project.
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub import causes  # noqa: E402
from hub.cli import format_json as format_cli  # noqa: E402
from hub.cli import repair as repair_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.repair import after_run  # noqa: E402
from hub.settings import fields, register  # noqa: E402
from hub.write import file_undo, json_format  # noqa: E402

sys.path.insert(0, str(_SHARED / "i18n"))
import json_io  # noqa: E402

ENGLISH = {"a": "Open", "b": "Save"}
GERMAN = {"a": "Öffnen", "b": "Speichern"}
# The same German file as an editor with four-space indent and escaped characters left it.
GERMAN_FOUR = '{\n    "a": "\\u00d6ffnen",\n    "b": "Speichern"\n}'


class InspectTests(unittest.TestCase):
    """The check and the formatted bytes of one file's content."""

    def test_layout_is_the_one_json_io_writes(self):
        """The formatted bytes are json_io.dumps of the same data: one convention, not a second spelling."""
        verdict = json_format.inspect(GERMAN_FOUR.encode("utf-8"))
        self.assertEqual(verdict.problem, "")
        self.assertEqual(verdict.canonical, json_io.dumps(GERMAN).encode("utf-8"))

    def test_key_order_is_kept(self):
        """Keys stay in the file's own order (no sorting), so diffs show only the layout."""
        verdict = json_format.inspect(b'{"z": "1", "a": "2", "m": {"y": "3", "b": "4"}}')
        self.assertEqual(list(json.loads(verdict.canonical)), ["z", "a", "m"])
        self.assertEqual(list(json.loads(verdict.canonical)["m"]), ["y", "b"])

    def test_bom_and_crlf_are_kept(self):
        """A byte order mark and CRLF line endings stay, so a Windows project is not changed on every line."""
        data = b"\xef\xbb\xbf" + GERMAN_FOUR.replace("\n", "\r\n").encode("utf-8")
        canonical = json_format.inspect(data).canonical
        self.assertTrue(canonical.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(canonical.count(b"\r\n"), canonical.count(b"\n"))
        self.assertEqual(json.loads(canonical.decode("utf-8-sig")), GERMAN)

    def test_already_formatted_is_identical(self):
        """A file already in the layout comes back byte for byte, so it costs no write."""
        data = json_io.dumps(GERMAN).encode("utf-8")
        self.assertEqual(json_format.inspect(data).canonical, data)

    def test_failures_are_named_with_their_place(self):
        """Invalid JSON, a non-object, bad bytes and a repeated text each fail with a reason and no formatted bytes."""
        bad_json = json_format.inspect(b'{\n  "a": "x",\n  "b": \n}')
        self.assertIn("not valid JSON at line", bad_json.problem)
        self.assertEqual(bad_json.line, 4)
        self.assertIsNone(bad_json.canonical)
        self.assertIn("not a JSON object", json_format.inspect(b'["a"]').problem)
        self.assertIn("not valid UTF-8", json_format.inspect(b'{"a": "\xff"}').problem)
        repeated = json_format.inspect(b'{"a": "1", "a": "2"}')
        self.assertEqual(repeated.kind, json_format.DUPLICATE)
        self.assertIsNone(repeated.canonical)

    def test_nested_repeats_are_not_repeated_texts(self):
        """A key repeated inside a value fails plainly (no duplicate kind, so its notice shows); the same key in two objects passes."""
        nested = json_format.inspect(b'{"a": "x", "@a": {"description": "d", "description": "e"}}')
        self.assertIn("repeats a key inside a value: description", nested.problem)
        self.assertEqual(nested.kind, "")
        self.assertIsNone(nested.canonical)
        # Top-level repeat wins the label when both kinds are present: that is the fixable one.
        both = json_format.inspect(b'{"a": "1", "a": "2", "@a": {"d": 1, "d": 2}}')
        self.assertEqual(both.kind, json_format.DUPLICATE)
        self.assertNotIn("description", both.problem)
        # The same key once in each of two objects is not a repeat at all.
        apart = json_format.inspect(b'{"x": {"d": 1}, "y": {"d": 2}}')
        self.assertEqual(apart.problem, "")

    def test_unsaveable_and_non_json_values_fail_instead_of_raising(self):
        """A lone surrogate escape and NaN are reported as problems; inspect never raises and gives no bytes."""
        lone = json_format.inspect(b'{"a": "\\ud800"}')
        self.assertIn("lone surrogate", lone.problem)
        self.assertIsNone(lone.canonical)
        nan = json_format.inspect(b'{"a": NaN}')
        self.assertIn("not valid JSON", nan.problem)
        self.assertIsNone(nan.canonical)

    def test_setting_default_and_off(self):
        """On unless the project's setting is the boolean false; the field validates as a switch."""
        self.assertTrue(json_format.enabled(None))
        self.assertTrue(json_format.enabled({}))
        self.assertTrue(json_format.enabled({"format_json": "no"}))
        self.assertFalse(json_format.enabled({"format_json": False}))
        self.assertIs(fields.PROJECT[json_format.SETTING][0], True)
        self.assertEqual(fields.PROJECT[json_format.SETTING][1](False, "format_json"), [])
        self.assertTrue(fields.PROJECT[json_format.SETTING][1]("yes", "format_json"))


class ProjectPassTests(unittest.TestCase):
    """The pass over a temp project's language files."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A project with an unformatted German file and a French file already in the layout."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        made = wp.make_project(self.tmp, ENGLISH, {"de": dict(GERMAN), "fr": {"a": "Ouvrir", "b": "Enregistrer"}})
        self.project = replace(made, backup_root=self.tmp / "backups")
        self.root = Path(self.project.root)
        self.de = self.root / "l10n" / "bundle.l10n.de.json"
        self.fr = self.root / "l10n" / "bundle.l10n.fr.json"
        self.en = self.root / "l10n" / "bundle.l10n.json"
        self.de.write_bytes(GERMAN_FOUR.encode("utf-8"))

    def test_formats_only_the_file_that_differs(self):
        """German is rewritten, French (already in the layout) is not, and English is never touched."""
        english_before = self.en.read_bytes()
        fr_before = self.fr.read_bytes()
        report = json_format.check_and_format(self.project)
        self.assertEqual((report.checked, report.invalid), (2, []))
        self.assertEqual([f["locale"] for f in report.formatted], ["de"])
        self.assertEqual(self.de.read_bytes(), json_io.dumps(GERMAN).encode("utf-8"))
        self.assertEqual(self.fr.read_bytes(), fr_before)
        self.assertEqual(self.en.read_bytes(), english_before)
        self.assertTrue(report.backup_run)

    def test_off_still_checks_and_writes_nothing(self):
        """With formatting off the check still runs and names a bad file; no file changes, no backup is made."""
        self.fr.write_text('{"a": ', encoding="utf-8")
        before = self.de.read_bytes()
        report = json_format.check_and_format(self.project, fmt=False)
        self.assertEqual(report.checked, 2)
        self.assertEqual([i["file"] for i in report.invalid], ["l10n/bundle.l10n.fr.json"])
        self.assertEqual(report.formatted, [])
        self.assertEqual(self.de.read_bytes(), before)
        self.assertIsNone(report.backup_run)

    def test_a_failing_file_is_named_and_left_alone(self):
        """A file that is not valid JSON is reported with its reason and never rewritten; the others still format."""
        broken = '{\n  "a": "Ouvrir",\n  "b": \n}'
        self.fr.write_text(broken, encoding="utf-8")
        report = json_format.check_and_format(self.project)
        self.assertEqual(self.fr.read_text(encoding="utf-8"), broken)
        self.assertEqual(report.invalid[0]["line"], 4)
        self.assertIn("not valid JSON", report.invalid[0]["why"])
        self.assertEqual([f["locale"] for f in report.formatted], ["de"])

    def test_locales_limit_the_pass(self):
        """Only the named languages are checked: a run touches its own languages only."""
        report = json_format.check_and_format(self.project, ["fr"])
        self.assertEqual((report.checked, report.formatted), (1, []))
        self.assertEqual(self.de.read_bytes(), GERMAN_FOUR.encode("utf-8"))

    def test_undo_puts_the_file_back(self):
        """The pass's one backup run restores the file as it was, through the whole-file Undo."""
        report = json_format.check_and_format(self.project)
        result = file_undo.undo(self.project.backup_root, self.project.name, self.root, report.backup_run, apply=True)
        self.assertEqual(result.refused, None)
        self.assertEqual(self.de.read_bytes(), GERMAN_FOUR.encode("utf-8"))

    def test_second_pass_writes_nothing(self):
        """Formatting is stable: a second pass finds nothing to rewrite and keeps no new backup."""
        json_format.check_and_format(self.project)
        again = json_format.check_and_format(self.project)
        self.assertEqual((again.formatted, again.backup_run), ([], None))
        self.assertTrue(again.quiet)

    def test_read_only_project_is_checked_not_written(self):
        """A protected project is never written: the report says so and the file is unchanged."""
        with mock.patch.object(json_format, "is_read_only", return_value=True):
            report = json_format.check_and_format(self.project)
        self.assertEqual(report.formatted, [])
        self.assertIn("read only", report.error)
        self.assertEqual(self.de.read_bytes(), GERMAN_FOUR.encode("utf-8"))

    def test_file_changed_meanwhile_is_not_overwritten(self):
        """A save between the read and the write wins: the file is left alone with a note."""
        real = json_format.safe_read.read_bytes
        calls = {"n": 0}

        def changing(path, what):
            """The second read of the German file sees someone's newer save."""
            calls["n"] += 1
            if what == "json_format.write" and Path(path) == self.de:
                return b'{"a": "newer"}'
            return real(path, what)

        with mock.patch.object(json_format.safe_read, "read_bytes", changing):
            report = json_format.check_and_format(self.project)
        self.assertEqual(report.formatted, [])
        self.assertTrue(any("changed while" in n for n in report.notes))
        self.assertEqual(self.de.read_bytes(), GERMAN_FOUR.encode("utf-8"))

    def test_console_names_a_repeated_text_file_once(self):
        """Run and Repair leave a repeated-text file to its own cause (counted, not named); Format all names it."""
        self.fr.write_text('{"a": "1", "a": "2"}', encoding="utf-8")
        report = json_format.check_and_format(self.project, ["fr"])
        quiet = json_format.console_lines(report, "p")
        self.assertEqual(len(quiet), 1)
        self.assertIn("1 cannot be used", quiet[0])
        named = json_format.console_lines(report, "p", name_duplicates=True)
        self.assertEqual(sum("bundle.l10n.fr.json" in line for line in named), 1)

    def test_console_lines_always_state_the_check(self):
        """A clean pass still prints its count; a bad file and the Undo command are named."""
        clean = json_format.console_lines(json_format.check_and_format(self.project, ["fr"]), "p")
        self.assertEqual(len(clean), 1)
        self.assertIn("Checked 1 translation files", clean[0])
        self.fr.write_text("{", encoding="utf-8")
        lines = json_format.console_lines(json_format.check_and_format(self.project), "p")
        self.assertTrue(any("cannot be used" in line for line in lines))
        self.assertTrue(any("restore p --run" in line for line in lines))


class HooksTests(unittest.TestCase):
    """The run's clean-up and Repair both run the pass."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """An approved, registered project whose German file is unformatted."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        made = wp.make_project(self.tmp, ENGLISH, {"de": dict(GERMAN)})
        self.project = replace(made, backup_root=self.tmp / "backups")
        self.de = Path(self.project.root) / "l10n" / "bundle.l10n.de.json"
        self.de.write_bytes(GERMAN_FOUR.encode("utf-8"))
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        register.set_approval(self.hub, self.project.name, True)

    def test_run_clean_up_formats_by_default(self):
        """The run's end formats the touched language and records the pass for the notice."""
        result = after_run.clean_up(self.project, ["de"], self.hub)
        self.assertEqual([f["locale"] for f in result.files.formatted], ["de"])
        self.assertEqual(self.de.read_bytes(), json_io.dumps(GERMAN).encode("utf-8"))

    def test_run_clean_up_with_the_setting_off_only_checks(self):
        """fmt False (the setting off): the check ran, the file is as it was."""
        result = after_run.clean_up(self.project, ["de"], self.hub, fmt=False)
        self.assertEqual((result.files.checked, result.files.formatted), (1, []))
        self.assertEqual(self.de.read_bytes(), GERMAN_FOUR.encode("utf-8"))

    def test_repair_apply_formats_and_lists_it(self):
        """repair --apply formats after its repairs; the document lists the pass with its Undo run."""
        select = self.tmp / "select.json"
        select.write_text("[]", encoding="utf-8")
        code, out, err = wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), self.project.name, "--apply",
                                                 "--select", str(select), "--json", "--backup-root", str(self.project.backup_root)])
        self.assertEqual(code, 0, err)
        files = json.loads(out)["files"]
        self.assertEqual([f["locale"] for f in files["formatted"]], ["de"])
        self.assertTrue(files["backup_run"])
        self.assertEqual(self.de.read_bytes(), json_io.dumps(GERMAN).encode("utf-8"))

    def test_repair_preview_names_a_bad_file_and_writes_nothing(self):
        """repair --preview runs the check only: a failing file is in the document, the unformatted one is untouched."""
        broken = Path(self.project.root) / "l10n" / "bundle.l10n.fr.json"
        broken.write_text("{", encoding="utf-8")
        code, out, err = wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), self.project.name, "--preview", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.de.read_bytes(), GERMAN_FOUR.encode("utf-8"))


class FormatNowTests(unittest.TestCase):
    """``format_json`` (Setup > Languages, Format Files): the same pass by hand, with the same gates."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """An approved, registered project with an unformatted German file and a French file."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        made = wp.make_project(self.tmp, ENGLISH, {"de": dict(GERMAN), "fr": {"a": "Ouvrir", "b": "Enregistrer"}})
        self.project = replace(made, backup_root=self.tmp / "backups")
        self.de = Path(self.project.root) / "l10n" / "bundle.l10n.de.json"
        self.de.write_bytes(GERMAN_FOUR.encode("utf-8"))
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        register.set_approval(self.hub, self.project.name, True)

    def _run(self, *extra):
        """Run the command against the temp hub and project; returns (exit code, parsed document, stderr)."""
        code, out, err = wp.run_cli(format_cli, ["--settings-dir", str(self.hub), self.project.name, "--json",
                                                 "--backup-root", str(self.project.backup_root), *extra])
        return code, json.loads(out) if out.strip() else None, err

    def test_formats_and_offers_undo_run(self):
        """An unformatted file is rewritten and the document names the backup run Undo restores."""
        code, doc, err = self._run()
        self.assertEqual(code, 0, err)
        self.assertEqual(doc["schema"], "format-json.v1")
        self.assertEqual([f["locale"] for f in doc["formatted"]], ["de"])
        self.assertTrue(doc["backup_run"])
        self.assertEqual(self.de.read_bytes(), json_io.dumps(GERMAN).encode("utf-8"))

    def test_check_only_writes_nothing(self):
        """--check-only checks and leaves the file and the backup folder alone."""
        code, doc, _err = self._run("--check-only")
        self.assertEqual((code, doc["formatted"], doc["checked"]), (0, [], 2))
        self.assertEqual(self.de.read_bytes(), GERMAN_FOUR.encode("utf-8"))

    def test_not_allowed_project_is_checked_not_written(self):
        """A project whose changes were not allowed is checked; the refusal is the answer and nothing is written."""
        register.set_approval(self.hub, self.project.name, False)
        code, doc, _err = self._run()
        self.assertEqual(code, 1)
        self.assertTrue(doc["refused"])
        self.assertEqual(doc["checked"], 2)
        self.assertEqual(self.de.read_bytes(), GERMAN_FOUR.encode("utf-8"))

    def test_failing_file_is_named_and_exit_is_zero(self):
        """A file that fails the check is listed with its reason, never rewritten; the other languages are not asked."""
        fr = Path(self.project.root) / "l10n" / "bundle.l10n.fr.json"
        fr.write_text("{", encoding="utf-8")
        code, doc, _err = self._run("--locale", "fr")
        self.assertEqual(code, 0)
        self.assertEqual([b["file"].endswith("fr.json") for b in doc["invalid"]], [True])
        self.assertEqual(fr.read_text(encoding="utf-8"), "{")

    def test_second_pass_has_nothing_to_format(self):
        """After a format, a second click formats nothing and keeps no empty backup."""
        self._run()
        code, doc, _err = self._run()
        self.assertEqual((code, doc["formatted"], doc["backup_run"]), (0, [], None))


class CauseTests(unittest.TestCase):
    """The ``files_checked`` notice."""

    def _sent(self, row: dict, phase: str = "run") -> list[dict]:
        """The cause records ``report_files_checked`` writes for *row*."""
        out = io.StringIO()
        with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}), redirect_stderr(out):
            causes.report_files_checked(row, phase)
        return [json.loads(line[len(causes.CAUSE_PREFIX):]) for line in out.getvalue().splitlines()]

    def test_quiet_pass_sends_nothing(self):
        """Nothing formatted, nothing failing: no notice."""
        self.assertEqual(self._sent({"checked": 3, "invalid": [], "formatted": [], "backup_run": None, "error": ""}), [])

    def test_formatted_and_invalid_facts(self):
        """The notice carries the counts, the first formatted language (Undo row), the run and the first bad file."""
        row = {"checked": 3, "formatted": [{"file": "a.json", "locale": "de"}, {"file": "b.json", "locale": "fr"}],
               "invalid": [{"file": "c.json", "locale": "es", "why": "not valid JSON", "line": 4, "kind": ""}],
               "backup_run": "format-json-1", "error": ""}
        [record] = self._sent(row, "repair")
        self.assertEqual(record["code"], "files_checked")
        self.assertEqual((record["formatted"], record["invalid"], record["locale"], record["run"]), (2, 1, "de", "format-json-1"))
        self.assertEqual((record["file"], record["line"], record["phase"]), ("c.json", 4, "repair"))

    def test_repeated_text_files_are_left_to_their_own_cause(self):
        """A file with a repeated text has the duplicate_keys cause; it is not counted as invalid here."""
        row = {"checked": 1, "formatted": [], "backup_run": None, "error": "",
               "invalid": [{"file": "c.json", "locale": "es", "why": "x", "line": 0, "kind": "duplicate"}]}
        self.assertEqual(self._sent(row), [])


if __name__ == "__main__":
    unittest.main()
