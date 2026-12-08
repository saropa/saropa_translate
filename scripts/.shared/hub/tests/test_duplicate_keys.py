"""Duplicate keys in a language file: the fix (``duplicate_keys``) and per-language isolation (owner bug report, contacts).

Why: one Arabic ARB file that listed a key twice stopped the run, its count and
Repair for every language. These tests pin that (1) the fix keeps one copy of
a key whose copies agree and removes every copy (with its "@" metadata) of a
key whose copies differ, changing no other byte; (2) the run's plan and Repair
leave out only the unreadable language and name it; (3) the cause carries the
file and the duplicated key. Temp folders only; no model, no real project.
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

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub import causes  # noqa: E402
from hub.adapters._jsontext import JsonDoc  # noqa: E402
from hub.adapters.base import AdapterReadError, DuplicateKeysError  # noqa: E402
from hub.audit import levels as audit_levels  # noqa: E402
from hub.audit.run import AuditError  # noqa: E402
from hub.cli import duplicate_keys as cli  # noqa: E402
from hub.cli import levels as levels_cli  # noqa: E402
from hub.cli import repair as repair_cli  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.repair import engine as repair_engine  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.write import duplicate_keys as engine  # noqa: E402

MODEL = "fake-model:9b"
ENGLISH = {"a": "Open", "b": "Save", "c": "Close"}
# The German file as an editor left it: "a" twice with the same text, "b" twice with different texts.
GERMAN_DUPES = ('{\n  "a": "Öffnen",\n  "b": "Speichern",\n  "@b": {"description": "save"},\n'
                '  "a": "Öffnen",\n  "c": "Schließen",\n  "b": "Sichern"\n}\n')


def project_with_german_dupes(tmp: Path):
    """A project with German (duplicate keys) and French (readable, one missing text)."""
    project = wp.make_project(tmp, ENGLISH, {"de": {}, "fr": {"a": "Ouvrir"}})
    (Path(project.root) / "l10n" / "bundle.l10n.de.json").write_text(GERMAN_DUPES, encoding="utf-8", newline="")
    return project


class PlanBytesTests(unittest.TestCase):
    """What the fix does to one file's text."""

    def test_identical_copies_are_kept_once(self):
        """Every copy agrees: the later copies go, everything else is byte for byte as it was."""
        data = b'{\n  "a": "x",\n  "b": "y",\n  "a": "x"\n}\n'
        plan = engine.plan_bytes(data, "f.json")
        self.assertEqual((plan.collapsed, plan.removed), (("a",), ()))
        self.assertEqual(plan.updated, b'{\n  "a": "x",\n  "b": "y"\n}\n')

    def test_identical_by_meaning_counts_as_identical(self):
        """An escape that decodes to the same text is the same value."""
        plan = engine.plan_bytes(b'{"a": "x", "a": "\\u0078"}', "f.json")
        self.assertEqual(plan.collapsed, ("a",))
        self.assertEqual(json.loads(plan.updated), {"a": "x"})

    def test_differing_copies_are_all_removed_with_their_metadata(self):
        """Copies differ: every copy and the "@key" entry go, so the next run translates the text again."""
        plan = engine.plan_bytes(GERMAN_DUPES.encode("utf-8"), "de.json")
        self.assertEqual((plan.collapsed, plan.removed, plan.meta_removed), (("a",), ("b",), ("@b",)))
        self.assertEqual(plan.updated.decode("utf-8"), '{\n  "a": "Öffnen",\n  "c": "Schließen"\n}\n')

    def test_crlf_and_bom_are_kept(self):
        """Line endings and a BOM outside the removed members stay as the editor wrote them."""
        data = b'\xef\xbb\xbf{\r\n  "a": "x",\r\n  "a": "x",\r\n  "b": "y"\r\n}\r\n'
        plan = engine.plan_bytes(data, "f.json")
        self.assertEqual(plan.updated, b'\xef\xbb\xbf{\r\n  "a": "x",\r\n  "b": "y"\r\n}\r\n')

    def test_no_duplicate_changes_nothing(self):
        """A clean file has nothing to write."""
        self.assertIsNone(engine.plan_bytes(b'{"a": "x"}', "f.json").updated)

    def test_grammar_errors_and_nested_duplicates_are_refused(self):
        """A missing comma is not a duplicate; a duplicate inside a value cannot be fixed by this rule."""
        with self.assertRaises(engine.DuplicateFixError):
            engine.plan_bytes(b'{"a": "x" "b": "y"}', "f.json")
        with self.assertRaises(engine.DuplicateFixError):
            engine.plan_bytes(b'{"a": "x", "a": "x", "@a": {"d": 1, "d": 2}}', "f.json")


class ParseErrorTests(unittest.TestCase):
    """The reader's error and its cause."""

    def test_duplicate_is_its_own_error_with_the_same_words(self):
        """Still an AdapterReadError (every caller still stops), worded as before, with the key and file."""
        with self.assertRaises(DuplicateKeysError) as caught:
            JsonDoc.parse(b'{"k": "1", "k": "2"}', "arb: lib/l10n/app_ar.arb")
        self.assertIsInstance(caught.exception, AdapterReadError)
        self.assertIn("invalid JSON: duplicate key 'k'", str(caught.exception))
        found = causes.classify(caught.exception)
        self.assertEqual((found.code, found.facts["file"], found.facts["key"]), ("duplicate_keys", "lib/l10n/app_ar.arb", "k"))

    def test_skipped_languages_notice(self):
        """One languages_skipped line names every skipped language and the first one's file and fix."""
        rows = [{"locale": "ar", "file": "a.arb", "code": "duplicate_keys", "detail": "d", "key": "k"},
                {"locale": "fr", "file": "f.arb", "code": "file_unreadable", "detail": "e"}]
        err = io.StringIO()
        with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}), contextlib.redirect_stderr(err):
            causes.report_skipped(rows)
            causes.report_skipped([])
        lines = [json.loads(x[len(causes.CAUSE_PREFIX):]) for x in err.getvalue().splitlines()]
        self.assertEqual(len(lines), 1)
        self.assertEqual((lines[0]["code"], lines[0]["locales"], lines[0]["reason"], lines[0]["file"], lines[0]["count"]),
                         ("languages_skipped", "ar, fr", "duplicate_keys", "a.arb", 2))


class IsolationTests(unittest.TestCase):
    """One unreadable language does not stop the others."""

    def setUp(self):
        """A temp project: German has duplicate keys, French is readable."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.project = project_with_german_dupes(Path(self._tmp.name))

    def test_collect_still_raises_without_a_list(self):
        """Callers that did not ask to go on keep stopping, as before."""
        with self.assertRaises(AuditError):
            audit_levels.collect(self.project.root, self.project.config)

    def test_run_plan_skips_only_the_bad_language(self):
        """The plan holds French work and names German as unreadable with the duplicate's cause."""
        plan = runner.plan_run(self.project, locales=["de", "fr"], settings=es.resolve({}), model_for=lambda _l: MODEL)
        self.assertEqual({item.locale for item in plan.items}, {"fr"})
        rows = causes.skipped_rows(plan.unreadable)
        self.assertEqual([(r["locale"], r["code"], r["key"]) for r in rows], [("de", "duplicate_keys", "a")])

    def test_run_plan_for_other_languages_names_nothing(self):
        """A run for French only has no German news to give."""
        plan = runner.plan_run(self.project, locales=["fr"], settings=es.resolve({}), model_for=lambda _l: MODEL)
        self.assertEqual(plan.unreadable, [])

    def test_repair_scan_skips_only_the_bad_language(self):
        """Repair reads French and lists German as unreadable instead of failing."""
        skipped: list = []
        repair_engine.scan(self.project, None, Path(self._tmp.name) / "hub", unreadable=skipped)
        self.assertEqual([(u.locale, u.path) for u in skipped], [("de", "l10n/bundle.l10n.de.json")])
        with self.assertRaises(repair_engine.ScanError):
            repair_engine.scan(self.project, None, Path(self._tmp.name) / "hub")

    def test_repair_preview_answers_with_the_skipped_language(self):
        """repair --preview exits 0 with repair.v1 and its additive unreadable rows."""
        hub = Path(self._tmp.name) / "hub"
        code, out, err = wp.run_cli(repair_cli, ["--settings-dir", str(hub), str(self.project.root), "--preview", "--json"])
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(doc["schema"], "repair.v1")
        # A folder given by path is never written (no approval), so Repair could not fix it: Allow Changes is the fix.
        self.assertEqual([(r["locale"], r["code"]) for r in doc["unreadable"]], [("de", "duplicate_keys_not_allowed")])

    def test_level_list_skips_only_the_bad_language(self):
        """levels list (Review) lists French and names German on stderr instead of failing."""
        hub = Path(self._tmp.name) / "hub"
        name = wp.approve(hub, self.project)
        code, out, err = wp.run_cli(levels_cli, ["--settings-dir", str(hub), "list", name, "--format", "json"])
        self.assertEqual(code, 0, err)
        self.assertIn("de", err)
        self.assertNotIn('"de"', out)


class CommandTests(unittest.TestCase):
    """``duplicate_keys`` as the screens run it."""

    def setUp(self):
        """An approved temp project in a temp hub, with its backups inside the temp folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.hub = tmp / "hub"
        self.project = project_with_german_dupes(tmp)
        self.name = wp.approve(self.hub, self.project)
        self.german = Path(self.project.root) / "l10n" / "bundle.l10n.de.json"

    def cli(self, *extra: str) -> tuple[int, str, str]:
        """Run the command on the German file with the temp hub and backup folder."""
        return wp.run_cli(cli, ["--settings-dir", str(self.hub), self.name, "--file", "l10n/bundle.l10n.de.json",
                                "--backup-root", str(self.project.backup_root), *extra])

    def test_preview_writes_nothing(self):
        """Without --apply the document says what would change and the file is untouched."""
        code, out, _err = self.cli("--json")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual((doc["applied"], doc["written"], doc["collapsed"], doc["removed"]), (False, False, ["a"], ["b"]))
        self.assertEqual(self.german.read_text(encoding="utf-8"), GERMAN_DUPES)

    def test_apply_writes_with_a_backup_and_the_language_reads_again(self):
        """--apply writes the fixed file, names the backup run, and the run plans German again."""
        code, out, err = self.cli("--apply", "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertTrue(doc["written"])
        self.assertTrue(doc["backup_run"])
        self.assertEqual((doc["locale"], doc["removed"], doc["meta_removed"]), ("de", ["b"], ["@b"]))
        self.assertEqual(json.loads(self.german.read_text(encoding="utf-8")), {"a": "Öffnen", "c": "Schließen"})
        plan = runner.plan_run(self.project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: MODEL)
        # "b" is missing now, so the next run translates it again; nothing is unreadable any more.
        self.assertEqual(plan.unreadable, [])
        self.assertIn("b", {item.key for item in plan.items})

    def test_english_file_is_refused(self):
        """The English file is never changed by this fix."""
        english = Path(self.project.root) / wp.SOURCE
        before = english.read_bytes()
        code, out, _err = wp.run_cli(cli, ["--settings-dir", str(self.hub), self.name, "--file", wp.SOURCE, "--apply", "--json",
                                           "--backup-root", str(self.project.backup_root)])
        self.assertEqual(code, 1)
        self.assertTrue(json.loads(out)["refused"])
        self.assertEqual(english.read_bytes(), before)

    def test_unapproved_project_is_not_written(self):
        """Changes not allowed: refused, the file unchanged."""
        other = Path(self._tmp.name) / "hub2"
        name = wp.approve(other, self.project, approved=False)
        code, _out, _err = wp.run_cli(cli, ["--settings-dir", str(other), name, "--file", "l10n/bundle.l10n.de.json", "--apply",
                                            "--backup-root", str(self.project.backup_root)])
        self.assertEqual(code, 1)
        self.assertEqual(self.german.read_text(encoding="utf-8"), GERMAN_DUPES)



class FixedInRunTests(unittest.TestCase):
    """Owner decision: a run fixes a duplicate-text file before translating, never skips it."""

    def setUp(self):
        """An approved temp project in a temp hub, with its backups inside the temp folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.hub = tmp / "hub"
        self.project = project_with_german_dupes(tmp)
        self.name = wp.approve(self.hub, self.project)
        self.german = Path(self.project.root) / "l10n" / "bundle.l10n.de.json"

    def plan(self, policy):
        """The run plan for German and French under *policy*."""
        return runner.plan_run(self.project, locales=["de", "fr"], settings=es.resolve({}), model_for=lambda _l: MODEL,
                               duplicates=policy)

    def test_a_writing_run_fixes_then_translates_the_language(self):
        """German is fixed with a backup and planned with the rest, the removed text included."""
        plan = self.plan(engine.Policy(True, True, self.project.backup_root))
        self.assertEqual(plan.unreadable, [])
        self.assertEqual([(r.locale, r.plan.removed) for r in plan.fixed], [("de", ("b",))])
        self.assertTrue(plan.fixed[0].backup_run)
        self.assertIn(("de", "b"), {(i.locale, i.key) for i in plan.items})
        self.assertEqual(json.loads(self.german.read_text(encoding="utf-8")), {"a": "Öffnen", "c": "Schließen"})

    def test_changes_not_allowed_skip_with_allow_changes(self):
        """Not allowed: nothing written, German skipped with the cause whose fix is Allow Changes."""
        plan = self.plan(engine.Policy(False, True))
        self.assertEqual(plan.fixed, [])
        self.assertEqual([r["code"] for r in causes.skipped_rows(plan.unreadable)], ["duplicate_keys_not_allowed"])
        self.assertEqual(self.german.read_text(encoding="utf-8"), GERMAN_DUPES)

    def test_a_count_writes_nothing(self):
        """A count (write False) leaves the file and names it as a duplicate the real run fixes."""
        plan = self.plan(engine.Policy(True, False))
        self.assertEqual(plan.fixed, [])
        self.assertFalse(plan.fixes_duplicates)
        self.assertEqual([r["code"] for r in causes.skipped_rows(plan.unreadable)], ["duplicate_keys"])
        self.assertEqual(self.german.read_text(encoding="utf-8"), GERMAN_DUPES)

    def test_a_run_for_other_languages_leaves_the_file(self):
        """A French run never rewrites the German file."""
        plan = runner.plan_run(self.project, locales=["fr"], settings=es.resolve({}), model_for=lambda _l: MODEL,
                               duplicates=engine.Policy(True, True, self.project.backup_root))
        self.assertEqual(plan.fixed, [])
        self.assertEqual(self.german.read_text(encoding="utf-8"), GERMAN_DUPES)

    def test_report_fixed_sends_one_notice_per_file(self):
        """The notice carries the file, language, counts and backup run the screen's Undo needs."""
        plan = self.plan(engine.Policy(True, True, self.project.backup_root))
        err = io.StringIO()
        with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}), contextlib.redirect_stderr(err):
            causes.report_fixed(engine.fixed_rows(plan.fixed))
        lines = [json.loads(x[len(causes.CAUSE_PREFIX):]) for x in err.getvalue().splitlines()]
        self.assertEqual([(c["code"], c["locale"], c["removed"], c["keys"]) for c in lines], [("duplicates_fixed", "de", 1, "b")])
        self.assertEqual(lines[0]["run"], plan.fixed[0].backup_run)

    def test_repair_apply_fixes_first_and_lists_it(self):
        """repair --apply fixes the file (backup kept) and its document lists the fix for Undo."""
        # An empty selection: no repair is written, so only the duplicate fix is in the answer.
        select = Path(self._tmp.name) / "select.json"
        select.write_text("[]", encoding="utf-8")
        code, out, err = wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), self.name, "--apply", "--select", str(select),
                                                 "--json", "--backup-root", str(self.project.backup_root)])
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertNotIn("unreadable", doc)
        self.assertEqual([(r["locale"], r["removed"]) for r in doc["duplicates_fixed"]], [("de", ["b"])])
        self.assertTrue(doc["duplicates_fixed"][0]["backup_run"])
        self.assertEqual(json.loads(self.german.read_text(encoding="utf-8")), {"a": "Öffnen", "c": "Schließen"})

    def test_repair_preview_writes_nothing(self):
        """repair --preview in an approved project names the duplicate for Repair to fix and writes nothing."""
        code, out, err = wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), self.name, "--preview", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual([r["code"] for r in json.loads(out)["unreadable"]], ["duplicate_keys"])
        self.assertEqual(self.german.read_text(encoding="utf-8"), GERMAN_DUPES)


class ReviewFixTests(unittest.TestCase):
    """Regression tests for the review findings on the duplicate-text fix."""

    def setUp(self):
        """An approved temp project: German lists "b" twice with different texts."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.project = project_with_german_dupes(tmp)
        wp.approve(tmp / "hub", self.project)
        self.german = Path(self.project.root) / "l10n" / "bundle.l10n.de.json"
        self.policy = engine.Policy(True, True, self.project.backup_root)

    def backups(self) -> list[str]:
        """The duplicate-fix backup runs in the temp backup folder."""
        root = Path(self.project.backup_root) / self.project.name
        return sorted(p.name for p in root.glob(engine.RUN_PREFIX + "*")) if root.is_dir() else []

    def test_1_a_refused_plan_still_hands_over_its_fixes(self):
        """Finding 1: a refusal after the fix (no model chosen) carries the fix, so the command can say it."""
        with self.assertRaises(runner.RunRefused) as ctx:
            runner.plan_run(self.project, locales=["de", "fr"], settings=es.resolve({}), model_for=lambda _l: None,
                            duplicates=self.policy)
        self.assertEqual([r.locale for r in ctx.exception.fixed], ["de"])
        self.assertEqual(ctx.exception.project, self.project.name)
        err = io.StringIO()
        out = io.StringIO()
        with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}), contextlib.redirect_stderr(err),                 contextlib.redirect_stdout(out):
            run_cli.report_fixed_results(ctx.exception.fixed, ctx.exception.project)
        codes = [json.loads(x[len(causes.CAUSE_PREFIX):])["code"] for x in err.getvalue().splitlines()
                 if x.startswith(causes.CAUSE_PREFIX)]
        self.assertEqual(codes, ["duplicates_fixed"])

    def test_2_a_narrowed_run_leaves_other_files_alone(self):
        """Finding 2: a run narrowed to another file, or one that skips German, never rewrites the German file."""
        for narrowed in ({"resources": ["l10n/other.json"]}, {"skip_locales": ["de"]}, {"skip_locales": [("bundle", "de")]}):
            plan = runner.plan_run(self.project, locales=["de", "fr"], settings=es.resolve({}), model_for=lambda _l: MODEL,
                                   duplicates=self.policy, **narrowed)
            self.assertEqual(plan.fixed, [], narrowed)
            self.assertEqual(self.german.read_text(encoding="utf-8"), GERMAN_DUPES, narrowed)

    def test_4_only_top_level_duplicates_offer_the_fix(self):
        """Finding 4: a duplicate nested in "@key" metadata is a plain unreadable file; a top-level one keeps its fix."""
        nested = b'{"a": "x", "@a": {"description": "d", "description": "e"}}'
        both = b'{"a": "x", "a": "y", "@a": {"description": "d", "description": "e"}}'
        for data in (nested, both):
            with self.assertRaises(AdapterReadError) as ctx:
                JsonDoc.parse(data, "f.json")
            self.assertNotIsInstance(ctx.exception, DuplicateKeysError)
            self.assertEqual(causes.classify(ctx.exception).code, "file_unreadable")
        with self.assertRaises(DuplicateKeysError):
            JsonDoc.parse(b'{"a": "x", "a": "y", "@a": {"description": "d"}}', "f.json")

    def test_5_a_file_changed_meanwhile_leaves_no_backup(self):
        """Finding 5: a mismatch before or after the backup leaves no orphan backup run."""
        with mock.patch.object(engine, "_read", return_value=GERMAN_DUPES.replace("Sichern", "Ablegen").encode("utf-8")):
            with self.assertRaises(engine.DuplicateFixError):
                engine.apply(self.project, "l10n/bundle.l10n.de.json", Path(self.project.backup_root))
        self.assertEqual(self.backups(), [])
        start = engine.file_undo.start

        def start_then_save(*args, **kwargs):
            # Someone saves the file just after the backup is made.
            run = start(*args, **kwargs)
            self.german.write_text(GERMAN_DUPES + " ", encoding="utf-8")
            return run

        with mock.patch.object(engine.file_undo, "start", side_effect=start_then_save):
            with self.assertRaises(engine.DuplicateFixError):
                engine.apply(self.project, "l10n/bundle.l10n.de.json", Path(self.project.backup_root))
        self.assertEqual(self.backups(), [])

    def test_7_values_agree_only_with_the_same_type(self):
        """Finding 7: true and 1, or 1 and 1.0, differ; a removed text's "@key" is not also counted as kept."""
        for data in (b'{"a": true, "a": 1}', b'{"a": 1, "a": 1.0}'):
            self.assertEqual(engine.plan_bytes(data, "f.json").removed, ("a",))
        self.assertEqual(engine.plan_bytes(b'{"a": {"x": 1, "y": 2}, "a": {"y": 2, "x": 1}}', "f.json").collapsed, ("a",))
        plan = engine.plan_bytes(b'{"b": "x", "@b": {}, "b": "y", "@b": {}}', "f.json")
        self.assertEqual((plan.collapsed, plan.removed, plan.meta_removed), ((), ("b",), ("@b",)))


if __name__ == "__main__":
    unittest.main()
