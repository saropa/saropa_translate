"""``import``: manual override files become ``manual`` provenance; dry run writes nothing; orphans are reported."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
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

from hub.cli import import_overrides as cli  # noqa: E402
from hub.cli import restore as restore_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory import provenance as prov  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.write import commit  # noqa: E402
from hub.write import import_overrides as overrides  # noqa: E402


def entry(locale, key, old, new):
    """One override row in the contacts file format."""
    return {"locale": locale, "key": key, "from_value": old, "new_value": new, "reason": "checked by hand"}


def tree(root: Path) -> dict:
    """Every file under *root* with its bytes."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class ImportTests(unittest.TestCase):
    """A temp project with one de file."""

    def setUp(self):
        """English a..e; de holds old values."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        english = {"a": "Open {0}", "b": "Save", "c": "Close", "d": "Delete {0}", "e": "Print"}
        german = {"a": "Offnen {0}", "b": "Speichern", "c": "Zu", "d": "Weg {0}"}
        self.project = wp.make_project(self.tmp, english, {"de": german})
        # A real import needs a registered, approved project named by its name (hub.write.approval).
        self.name = wp.approve(self.tmp / "hub", self.project)
        self.file = self.tmp / "overrides.json"
        self.write([
            entry("de", "a", "Offnen {0}", "{0} öffnen"),    # applied
            entry("de", "b", "Sichern", "Speichern"),        # already holds the value
            entry("de", "gone", "x", "y"),                   # orphan key
            entry("de", "c", "Schliessen", "Zumachen"),      # drift
            entry("de", "d", "Weg {0}", "Löschen"),          # damaged: placeholder dropped
            entry("xx", "a", "x", "y"),                      # locale not configured
        ])

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def write(self, rows):
        """Write the override file."""
        self.file.write_text(json.dumps({"version": 1, "overrides": rows}), encoding="utf-8")

    def cli(self, *args, project: str | None = None):
        """Run ``import`` (on the project's name unless *project* says otherwise); returns (exit code, output)."""
        code, out, err = wp.run_cli(cli, ["--settings-dir", str(self.tmp / "hub"), project or self.name,
                                          str(self.file), "--backup-root", str(self.tmp / "backups"), *args])
        return code, out + err

    def test_unapproved_or_folder_never_written(self):
        """Fix: an import wrote into any registered project; unapproved or named by folder, nothing is written."""
        from hub.settings import register  # noqa: PLC0415

        before = (self.project.root / wp.ref("de").path).read_bytes()
        # The preview only reads, so the folder (what the screen sends for it) still works.
        self.assertNotEqual(self.cli("--dry-run", project=str(self.project.root))[0], cli.EXIT_USAGE)
        code, out = self.cli(project=str(self.project.root))
        self.assertEqual(code, cli.EXIT_USAGE, out)
        self.assertIn("named by its folder", out)
        register.set_approval(self.tmp / "hub", self.name, False)
        code, out = self.cli()
        self.assertEqual(code, cli.EXIT_USAGE, out)
        self.assertIn("not approved yet", out)
        self.assertEqual((self.project.root / wp.ref("de").path).read_bytes(), before)
        self.assertFalse((self.project.root / ".saropa/translate" / "protected.jsonl").exists())

    def sid(self, key):
        """The StringId of a de string."""
        return StringId(wp.ref("de").path, key, "de")

    def report(self, *args):
        """The exit code and the --json report."""
        code, out = self.cli("--json", *args)
        return code, json.loads(out)

    def test_dry_run_writes_nothing_and_reports(self):
        """No file appears or changes; every category is reported."""
        before = tree(self.tmp)
        code, data = self.report("--dry-run")
        self.assertEqual(tree(self.tmp), before)
        self.assertEqual(code, cli.EXIT_ATTENTION)
        self.assertEqual(data["counts"], {"apply": 1, "record": 1, "orphan": 1, "drift": 1, "refused": 1,
                                          "unknown_locale": 1})
        self.assertEqual([r["key"] for r in data["problems"] if r["status"] == "orphan"], ["gone"])

    def test_real_run_records_manual_provenance(self):
        """Applied and already-matching values are manual and protected; the rest are untouched."""
        code, out = self.cli()
        self.assertEqual(code, cli.EXIT_ATTENTION, out)
        self.assertEqual(wp.locale_values(self.project, "de"),
                         {"a": "{0} öffnen", "b": "Speichern", "c": "Zu", "d": "Weg {0}"})
        store = ProtectedStore.for_project(self.project.root)
        for key in ("a", "b"):
            self.assertEqual(store.protection(self.sid(key)).tier, "manual")
            self.assertEqual(prov.history(self.project.root, self.sid(key))[-1]["tier"], "manual")
        for key in ("c", "d", "gone"):
            self.assertIsNone(store.protection(self.sid(key)))
        self.assertIn("gone", out)

    def test_undo_restores_the_run_the_report_names(self):
        """Plan 9.8: the run_id of a real import is what Review's Undo restores; the old texts come back."""
        code, data = self.report()
        self.assertEqual(code, cli.EXIT_ATTENTION)
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "{0} öffnen")
        # The imported texts are a person's and protected; Undo takes back exactly those, so it includes them.
        code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.tmp / "hub"), self.name, "--run",
                                                  data["run_id"], "--apply", "--include-protected", "--json",
                                                  "--backup-root", str(self.tmp / "backups")])
        self.assertEqual(code, 0, out + err)
        self.assertEqual(json.loads(out)["restored"], 1)
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "Offnen {0}")

    def test_repeat_is_a_no_op(self):
        """A second run changes no byte."""
        self.write([entry("de", "a", "Offnen {0}", "{0} öffnen")])
        self.assertEqual(self.cli()[0], cli.EXIT_OK)
        before = tree(self.project.root)
        code, data = self.report()
        self.assertEqual((code, data["counts"]), (cli.EXIT_OK, {"done": 1}))
        self.assertEqual(tree(self.project.root), before)

    def test_repeated_key_uses_the_last_value(self):
        """Two decisions for one string chain: any earlier value is accepted as the starting point."""
        self.write([entry("de", "c", "Alt", "Zu"), entry("de", "c", "Zu", "Schließen")])
        self.assertEqual(self.cli()[0], cli.EXIT_OK)
        self.assertEqual(wp.locale_values(self.project, "de")["c"], "Schließen")

    def test_protected_value_is_a_conflict(self):
        """A value already protected with other text is never overwritten (plan 7.5)."""
        ProtectedStore.for_project(self.project.root).protect(self.sid("c"), "Zu", "reviewed", "owner")
        self.write([entry("de", "c", "Zu", "Schließen")])
        code, data = self.report()
        self.assertEqual((code, data["counts"]), (cli.EXIT_ATTENTION, {"conflict": 1}))
        self.assertEqual(wp.locale_values(self.project, "de")["c"], "Zu")

    def test_drift_from_a_reviewed_value_keeps_its_tier(self):
        """A row naming the reviewed value does not rewrite a drifted file as merely manual."""
        ProtectedStore.for_project(self.project.root).protect(self.sid("c"), "Schließen", "reviewed", "owner")
        self.write([entry("de", "c", "Zu", "Schließen")])
        code, data = self.report()
        self.assertEqual((code, data["counts"]), (cli.EXIT_ATTENTION, {"conflict": 1}))
        self.assertEqual(ProtectedStore.for_project(self.project.root).protection(self.sid("c")).tier, "reviewed")

    def test_an_error_part_way_still_ends_the_run(self):
        """An I/O error on a later row leaves no run open, so earlier writes are re-verified."""
        self.write([entry("de", "a", "Offnen {0}", "{0} öffnen"), entry("de", "c", "Zu", "Schließen")])
        real = commit.commit_value

        def failing(project, ref, key, *args, **kwargs):
            """The second string cannot be written."""
            if key == "c":
                raise OSError("disk full")
            return real(project, ref, key, *args, **kwargs)

        with mock.patch.object(commit, "commit_value", failing):
            self.assertEqual(self.cli()[0], cli.EXIT_USAGE)
        self.assertEqual(commit.open_runs(), ())

    def test_an_error_part_way_reports_what_was_done_and_restored(self):
        """The completed items and the run-end restore lines survive the failure."""
        self.write([entry("de", "a", "Offnen {0}", "{0} öffnen"), entry("de", "c", "Zu", "Schließen")])
        real, ended = commit.commit_value, commit.end_run

        def failing(project, ref, key, *args, **kwargs):
            """The second string cannot be written."""
            if key == "c":
                raise OSError("disk full")
            return real(project, ref, key, *args, **kwargs)

        def restoring(run_id):
            """The run-end check reports one restored value."""
            report = ended(run_id)
            return commit.RunReport(run_id, report.verified, ("restored de a",))

        with mock.patch.object(commit, "commit_value", failing), mock.patch.object(commit, "end_run", restoring):
            code, out, err = wp.run_cli(cli, ["--settings-dir", str(self.tmp / "hub"), self.name,
                                              str(self.file), "--backup-root", str(self.tmp / "backups"),
                                              "--json"])
        data = json.loads(out)
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertEqual(data["counts"], {"apply": 1})
        self.assertEqual(data["restored"], ["restored de a"])
        self.assertEqual(data["not_attempted"], 1)
        self.assertIn("disk full", data["error"])
        self.assertIn("disk full", err)

    def test_two_sources_sharing_a_locale_file_plan_one_item(self):
        """One target file gets one decision, however many English files name the key."""
        found, english = overrides._files(self.project)
        decision = overrides.Decision("de", "a", "{0} öffnen", frozenset({"Offnen {0}"}), "r")
        with mock.patch.object(overrides, "_files", lambda project: (found * 2, english)):
            items = overrides.plan(self.project, [decision])
        self.assertEqual([i.status for i in items], ["apply"])

    def test_locale_tags_match_in_any_case_and_separator(self):
        """"DE" is the de file; two spellings of one locale fold into one decision."""
        self.write([entry("DE", "c", "Alt", "Zu"), entry("de", "c", "Zu", "Schließen")])
        code, data = self.report()
        self.assertEqual((code, data["counts"]), (cli.EXIT_OK, {"apply": 1}))
        self.assertEqual(wp.locale_values(self.project, "de")["c"], "Schließen")

    def test_the_file_tag_names_the_locale_too(self):
        """A row may use the tag of the file name; it is planned under the hub's locale."""
        found, english = overrides._files(self.project)
        # The same file, tagged differently on disk, as a project's file_tags mapping would.
        tagged = [(res, replace(ref, file_tag="ger_X"), keys, entries) for res, ref, keys, entries in found]
        self.write([entry("de", "c", "Alt", "Zu"), entry("ger-x", "c", "Zu", "Schließen")])
        with mock.patch.object(overrides, "_files", lambda project: (tagged, english)):
            items = overrides.plan(self.project, overrides.load(self.file))
        self.assertEqual([(i.status, i.decision.locale, i.decision.value) for i in items],
                         [("apply", "de", "Schließen")])

    def test_null_from_value_adds_a_missing_translation(self):
        """from_value null means the locale had no value; the row adds it."""
        self.write([entry("de", "e", None, "Drucken")])
        self.assertEqual(self.cli()[0], cli.EXIT_OK)
        self.assertEqual(wp.locale_values(self.project, "de")["e"], "Drucken")

    def test_text_changed_between_plan_and_write_is_drift(self):
        """Fix: a text edited after the plan was overwritten; the write now pins the text the plan saw."""
        self.write([entry("de", "a", "Offnen {0}", "{0} öffnen")])
        items = overrides.plan(self.project, overrides.load(self.file))
        self.assertEqual([i.status for i in items], ["apply"])
        # Someone edits the text before the write (the screen's preview was shown meanwhile).
        path = self.project.root / wp.ref("de").path
        path.write_text(path.read_text(encoding="utf-8").replace("Offnen {0}", "Auf {0}"), encoding="utf-8")
        done, _restored = overrides.apply(self.project, items, "import-test-drift")
        self.assertEqual([i.status for i in done], ["drift"])
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "Auf {0}")

    def test_nothing_written_offers_no_undo(self):
        """Fix: a run that changed no file named a run id whose Undo could only fail (no backup)."""
        self.write([entry("de", "b", "Speichern", "Speichern")])
        code, data = self.report()
        self.assertEqual((code, data["counts"]), (cli.EXIT_OK, {"record": 1}))
        self.assertNotIn("run_id", data)

    def test_oversized_or_deeply_nested_file_is_a_file_error(self):
        """Fix: an outside file past the size cap, or nested too deep for the parser, is refused cleanly."""
        with mock.patch.object(overrides, "MAX_FILE_BYTES", 10):
            with self.assertRaises(overrides.OverrideFileError):
                overrides.load(self.file)
        self.file.write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
        with self.assertRaises(overrides.OverrideFileError):
            overrides.load(self.file)
        self.assertEqual(self.cli()[0], cli.EXIT_USAGE)

    def test_bom_file_is_read(self):
        """A file saved with a UTF-8 BOM (Notepad, Excel) imports like one without."""
        self.file.write_bytes(b"\xef\xbb\xbf" + json.dumps({"overrides": [entry("de", "e", None, "Drucken")]}).encode())
        self.assertEqual(self.cli()[0], cli.EXIT_OK)
        self.assertEqual(wp.locale_values(self.project, "de")["e"], "Drucken")

    def test_malformed_file_is_a_usage_error(self):
        """A missing field stops before anything is written."""
        self.write([{"locale": "de", "key": "a"}])
        before = tree(self.project.root)
        self.assertEqual(self.cli()[0], cli.EXIT_USAGE)
        self.assertEqual(tree(self.project.root), before)


class AiAnswerTests(unittest.TestCase):
    """UI plan 4.7a R-P9 and R-P10: the filled Problems export, AI origin, file-specific answers."""

    # The same temp project and helpers as ImportTests, borrowed rather than inherited so
    # ImportTests' own tests do not run a second time under this class.
    setUp, tearDown, write, cli, sid, report = (ImportTests.setUp, ImportTests.tearDown, ImportTests.write,
                                                ImportTests.cli, ImportTests.sid, ImportTests.report)

    def export_file(self, rows):
        """Write a file shaped like the Problems export: extra top-level fields and extra row fields."""
        data = {"generated_at": "2026-12-04T10:00:00Z", "tool_version": "0.0.0", "project": "synthetic",
                "instructions": ["Answer only in overrides."], "problems": [{"id": "p1", "key": "a"}],
                "glossary": [], "register": "informal", "overrides": rows}
        self.file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_export_file_imports_as_it_is(self):
        """Extra top-level fields and an extra row id are ignored; the answer applies (R-P9)."""
        self.export_file([dict(entry("de", "a", "Offnen {0}", "{0} öffnen"), id="p1")])
        code, data = self.report("--origin", "ai")
        self.assertEqual((code, data["counts"]), (cli.EXIT_OK, {"apply": 1}))
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "{0} öffnen")

    def test_answer_for_an_older_english_text_is_left_out(self):
        """A missing text has no translation to drift, so the row's own English shows the answer is out of date."""
        self.export_file([dict(entry("de", "e", None, "Drucken"), english="Print page")])
        code, data = self.report("--origin", "ai")
        self.assertEqual((code, data["counts"]), (cli.EXIT_ATTENTION, {"drift": 1}))
        self.assertIn("US English changed", json.dumps(data))
        self.assertNotIn("e", wp.locale_values(self.project, "de"))
        # The same English, spaced otherwise, is the same text.
        self.export_file([dict(entry("de", "e", None, "Drucken"), english=" Print ")])
        self.assertEqual(self.report("--origin", "ai")[1]["counts"], {"apply": 1})

    def test_ai_answers_are_machine_values(self):
        """AI answers are recorded as an agent's llm_api value, never manual or owner, and never protected."""
        self.export_file([entry("de", "a", "Offnen {0}", "{0} öffnen")])
        code, data = self.report("--origin", "ai")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(data["origin"], "ai")
        record = prov.history(self.project.root, self.sid("a"))[-1]
        self.assertEqual((record["tier"], record["actor"], record["engine"]), ("llm_api", "agent", "ai_answers"))
        self.assertIsNone(ProtectedStore.for_project(self.project.root).protection(self.sid("a")))

    def test_person_answers_stay_manual_by_default(self):
        """Without --origin the import keeps its old meaning: the owner's own text."""
        self.export_file([entry("de", "a", "Offnen {0}", "{0} öffnen")])
        code, data = self.report()
        self.assertEqual((code, data["origin"]), (cli.EXIT_OK, "person"))
        self.assertEqual(prov.history(self.project.root, self.sid("a"))[-1]["actor"], "owner")

    def test_ai_never_replaces_a_protected_value(self):
        """A manual value an AI row names as its starting point is still the person's: conflict, untouched."""
        ProtectedStore.for_project(self.project.root).protect(self.sid("c"), "Zu", "manual", "owner")
        self.export_file([entry("de", "c", "Zu", "Schließen")])
        code, data = self.report("--origin", "ai")
        self.assertEqual((code, data["counts"]), (cli.EXIT_ATTENTION, {"conflict": 1}))
        self.assertEqual(wp.locale_values(self.project, "de")["c"], "Zu")

    def test_ai_answer_equal_to_the_file_records_nothing(self):
        """An AI answer the file already holds is done; no AI origin is stamped on that text."""
        self.export_file([entry("de", "b", "Speichern", "Speichern")])
        code, data = self.report("--origin", "ai")
        self.assertEqual((code, data["counts"]), (cli.EXIT_OK, {"done": 1}))
        self.assertEqual(prov.history(self.project.root, self.sid("b")), [])

    def test_refused_rows_are_listed_by_id_with_a_reason(self):
        """Every row that needs a person carries its text ID, row number, plain reason and exact cause."""
        code, data = self.report("--dry-run")
        self.assertEqual(code, cli.EXIT_ATTENTION)
        rows = {r["key"]: r for r in data["problems"]}
        self.assertEqual(set(rows), {"gone", "c", "d", "a"})
        refused = rows["d"]
        self.assertEqual((refused["status"], refused["row"]), ("refused", 4))
        self.assertTrue(refused["reason"])
        self.assertTrue(refused["detail"])
        self.assertIn("file holds", rows["c"]["detail"])

    def test_preview_lists_what_will_change(self):
        """The dry run names each write with the text now and the answer; a real run adds its run id."""
        self.export_file([entry("de", "a", "Offnen {0}", "{0} öffnen")])
        _code, data = self.report("--dry-run", "--origin", "ai")
        self.assertEqual([(c["key"], c["from"], c["to"]) for c in data["changes"]],
                         [("a", "Offnen {0}", "{0} öffnen")])
        self.assertNotIn("run_id", data)
        _code, data = self.report("--origin", "ai")
        self.assertTrue(data["run_id"].startswith("import-"))
        self.assertEqual(data["changes"][0]["from"], "Offnen {0}")

    def test_resource_limits_the_answer_to_one_file(self):
        """A row naming its file (backslashes allowed) applies there; a file without the key is reported."""
        path = wp.ref("de").path.replace("/", "\\")
        self.export_file([dict(entry("de", "a", "Offnen {0}", "{0} öffnen"), resource=path),
                          dict(entry("de", "c", "Zu", "Schließen"), resource="l10n/other.json")])
        code, data = self.report("--origin", "ai")
        self.assertEqual((code, data["counts"]), (cli.EXIT_ATTENTION, {"apply": 1, "unknown_resource": 1}))
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "{0} öffnen")
        self.assertEqual(wp.locale_values(self.project, "de")["c"], "Zu")
        bad = data["problems"][0]
        self.assertEqual((bad["key"], bad["resource"]), ("c", "l10n/other.json"))

    def test_file_specific_answer_wins_over_a_general_one(self):
        """A general and a file-specific answer for one string plan one write, the specific one."""
        self.export_file([entry("de", "c", "Zu", "Schluss"),
                          dict(entry("de", "c", "Zu", "Schließen"), resource=wp.ref("de").path)])
        items = overrides.plan(self.project, overrides.load(self.file), overrides.ORIGIN_AI)
        self.assertEqual([(i.status, i.decision.value) for i in items], [("apply", "Schließen")])

    def test_resource_in_another_case_names_the_file_on_windows(self):
        """Fix: on Windows a path spelled in another case is the same file and is matched."""
        self.export_file([dict(entry("de", "a", "Offnen {0}", "{0} öffnen"), resource=wp.ref("de").path.upper())])
        items = overrides.plan(self.project, overrides.load(self.file), overrides.ORIGIN_AI)
        expected = "apply" if os.name == "nt" else "unknown_resource"
        self.assertEqual([i.status for i in items], [expected])

    def test_bad_resource_or_origin_is_refused(self):
        """A non-text resource stops the file; an unknown origin is never taken as the owner."""
        self.export_file([dict(entry("de", "a", "Offnen {0}", "{0} öffnen"), resource=5)])
        with self.assertRaises(overrides.OverrideFileError):
            overrides.load(self.file)
        with self.assertRaises(ValueError):
            overrides.provenance_for("robot")


class AiReplyArbTests(unittest.TestCase):
    """Regression: an AI reply to Export for AI on a Flutter ARB project, shaped like a real Gemini reply.

    The import wrote 44 answers and left 8 out by its checks, then exited 1
    ("some rows need a person") with no sentence of its own, and the screen
    said "The run did not finish, and gave no reason." The report now carries
    a summary, and each left-out row names its exact failed check and form.
    """

    # English: a plural with an =1 form, a plural whose =1 form drops the number, a select, a plain word and a placeholder.
    ENGLISH = {
        "@@locale": "en",
        "steps": "{total, plural, =1{{done} of {total} step} other{{done} of {total} steps}}",
        "@steps": {"placeholders": {"total": {"type": "int"}, "done": {"type": "int"}}},
        "winCount": "{count, plural, =1{{win}} other{{win} x{count}}}",
        "@winCount": {"placeholders": {"count": {"type": "int"}, "win": {"type": "String"}}},
        "snore": "{v, select, a{Zzz} other{Hmm}}",
        "@snore": {"placeholders": {"v": {"type": "String"}}},
        "confirmNo": "No",
        "help": "Play with {buddy}",
        "@help": {"placeholders": {"buddy": {"type": "String"}}},
    }
    # Each language's file before the reply: es and it lack the texts the reply fills (from_value null).
    LOCALES = {
        "de": {"steps": "{total, plural, one{{done} von {total} Schritt} other{{done} von {total} Schritten}}"},
        "fr": {"winCount": "{count, plural, =1{{win}} other{{win} x{count}}}"},
        "es": {"confirmNo": "No"},
        "it": {"help": "Gioca con {buddy}"},
        "zh": {"help": "和{buddy}玩{buddy}"},
    }

    def setUp(self):
        """A temp ARB project (five languages), registered and approved in a temp hub, and the reply file."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        root = self.tmp / "tablet"
        (root / "lib" / "l10n").mkdir(parents=True)
        (root / ".saropa/translate").mkdir(parents=True)
        self.arb(root, "en", self.ENGLISH)
        for tag, values in self.LOCALES.items():
            self.arb(root, tag, {"@@locale": tag, **values})
        cfg = {"schema": "project-config.v1", "name": "tablet", "locales": list(self.LOCALES),
               "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                              "pattern": "lib/l10n/app_{file_tag}.arb"}]}
        (root / ".saropa/translate" / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        self.project = commit.ProjectRef.load(root, "tablet", backup_root=self.tmp / "backups")
        self.name = wp.approve(self.tmp / "hub", self.project)
        self.file = self.tmp / "gemini-reply.json"
        # No version field, as Gemini wrote it; rows for several languages in one file.
        rows = [
            # ICU plural: an =1 form restored; accepted.
            entry("de", "steps", self.LOCALES["de"]["steps"],
                  "{total, plural, =1{{done} von {total} Schritt} other{{done} von {total} Schritten}}"),
            # ICU plural: French "one" also covers 0, so a "one" form without {count} hides the number; refused.
            entry("fr", "winCount", self.LOCALES["fr"]["winCount"], "{count, plural, one{{win}} other{{win} x{count}}}"),
            # Missing text (from_value null) answered with an ICU select; accepted.
            entry("es", "snore", None, "{v, select, a{Rrr} other{Mmm}}"),
            # Missing text answered with the English word itself; refused as an English copy.
            entry("it", "confirmNo", None, "No"),
            # A placeholder used twice fixed to once, as in English; accepted.
            entry("zh", "help", self.LOCALES["zh"]["help"], "和{buddy}玩"),
        ]
        self.file.write_text(json.dumps({"overrides": rows}, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    @staticmethod
    def arb(root: Path, tag: str, values: dict) -> None:
        """Write one ARB file of the temp project."""
        (root / "lib" / "l10n" / f"app_{tag}.arb").write_text(json.dumps(values, ensure_ascii=False, indent=2),
                                                              encoding="utf-8")

    def values(self, tag: str) -> dict:
        """One ARB file read back."""
        return json.loads((self.project.root / "lib" / "l10n" / f"app_{tag}.arb").read_text(encoding="utf-8"))

    def run_import(self, *args):
        """Run the AI import with --json; returns (exit code, report)."""
        code, out, err = wp.run_cli(cli, ["--settings-dir", str(self.tmp / "hub"), self.name, str(self.file),
                                          "--origin", "ai", "--json", "--backup-root", str(self.tmp / "backups"), *args])
        self.assertFalse(err.strip(), err)
        return code, json.loads(out)

    def test_valid_rows_apply_and_each_refusal_names_its_cause(self):
        """Accepted rows are written in every language; the two refused rows are listed with exact reasons."""
        code, data = self.run_import()
        # Exit 1 means some rows need a person, not a failed run: the report says so in its own summary.
        self.assertEqual(code, cli.EXIT_ATTENTION)
        self.assertEqual(data["counts"], {"apply": 3, "refused": 2})
        # The row that only matches the English has a second fix, named in the same summary.
        self.assertEqual(data["summary"], "Answers written: 3. Left out: 2, each listed with its reason. "
                                          "Change those rows in the file, then import it again. "
                                          "Of those, 1 only match the English: accept them as translated to keep them.")
        self.assertTrue(data["run_id"].startswith("import-"))
        self.assertEqual(self.values("de")["steps"],
                         "{total, plural, =1{{done} von {total} Schritt} other{{done} von {total} Schritten}}")
        self.assertEqual(self.values("es")["snore"], "{v, select, a{Rrr} other{Mmm}}")
        self.assertEqual(self.values("zh")["help"], "和{buddy}玩")
        # The refused rows are untouched: fr keeps its text, it still has no confirmNo.
        self.assertEqual(self.values("fr")["winCount"], self.LOCALES["fr"]["winCount"])
        self.assertNotIn("confirmNo", self.values("it"))
        reasons = {(p["locale"], p["key"]): p["reason"] for p in data["problems"]}
        self.assertEqual(set(reasons), {("fr", "winCount"), ("it", "confirmNo")})
        # Fix: both said only "The answer failed a check, such as a missing placeholder."
        self.assertIn("placeholder", reasons[("fr", "winCount")])
        self.assertTrue(reasons[("fr", "winCount")].endswith("Form: one."), reasons[("fr", "winCount")])
        self.assertEqual(reasons[("it", "confirmNo")], "The answer is the same as the English text.")

    def test_preview_has_its_own_summary(self):
        """The read-only check says what can be written, so its run is never reported without a reason."""
        code, data = self.run_import("--dry-run")
        self.assertEqual(code, cli.EXIT_ATTENTION)
        self.assertTrue(data["summary"].startswith("Answers that can be written: 3. Left out: 2"), data["summary"])

    def test_interrupted_run_summary_names_the_error(self):
        """An error part-way still reports what was written, and the summary names the error."""
        real = overrides._apply_one
        calls = []

        def fail_second(*args, **kwargs):
            """Write the first item, then fail as a disk error would."""
            calls.append(1)
            if len(calls) == 2:
                raise OSError("disk full")
            return real(*args, **kwargs)

        with mock.patch.object(overrides, "_apply_one", fail_second):
            code, out, _err = wp.run_cli(cli, ["--settings-dir", str(self.tmp / "hub"), self.name, str(self.file),
                                               "--origin", "ai", "--json", "--backup-root", str(self.tmp / "backups")])
        data = json.loads(out)
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertEqual(data["error"], "disk full")
        self.assertIn("The import stopped part-way: disk full.", data["summary"])


class AcceptAsTranslatedTests(unittest.TestCase):
    """Owner ruling: an answer refused only for matching the English can be accepted as translated, on request.

    The same temp ARB project and reply as ``AiReplyArbTests``: Italian
    "confirmNo" is answered "No", the English itself, and French "winCount"
    fails a placeholder check. Nothing is written without --accept-english.
    """

    ENGLISH, LOCALES = AiReplyArbTests.ENGLISH, AiReplyArbTests.LOCALES
    setUp, tearDown, values, run_import = (AiReplyArbTests.setUp, AiReplyArbTests.tearDown,
                                           AiReplyArbTests.values, AiReplyArbTests.run_import)
    arb = staticmethod(AiReplyArbTests.arb)

    def sid(self):
        """The StringId of Italian confirmNo."""
        return StringId("lib/l10n/app_it.arb", "confirmNo", "it")

    def test_same_as_english_row_carries_the_answer_to_accept(self):
        """Only the English-copy row is marked, with the exact override to import again; nothing is written."""
        code, data = self.run_import()
        self.assertEqual(code, cli.EXIT_ATTENTION)
        rows = {(p["locale"], p["key"]): p for p in data["problems"]}
        same = rows[("it", "confirmNo")]
        self.assertTrue(same["same_as_english"])
        self.assertEqual(same["override"], {"locale": "it", "key": "confirmNo", "resource": "lib/l10n/app_it.arb",
                                            "from_value": None, "new_value": "No", "reason": "checked by hand"})
        # A placeholder failure is never offered: it has no override to accept.
        self.assertFalse(rows[("fr", "winCount")]["same_as_english"])
        self.assertNotIn("override", rows[("fr", "winCount")])
        self.assertNotIn("confirmNo", self.values("it"))
        self.assertEqual(data["accepted"], 0)

    def test_accept_all_writes_it_as_the_owner_and_later_checks_keep_quiet(self):
        """--accept-english all keeps "No"; the English-copy finding is accepted for that value; Undo takes it back."""
        code, data = self.run_import("--accept-english", "all")
        self.assertEqual(code, cli.EXIT_ATTENTION)
        self.assertEqual(data["counts"], {"apply": 4, "refused": 1})
        self.assertEqual(self.values("it")["confirmNo"], "No")
        self.assertEqual(data["accepted"], 1)
        self.assertIn("Kept as translated although the same as the English: 1.", data["summary"])
        change = next(c for c in data["changes"] if c["key"] == "confirmNo")
        self.assertTrue(change["accepted"])
        # The French placeholder failure is still refused: accepting never passes another check.
        self.assertEqual([(p["locale"], p["key"]) for p in data["problems"]], [("fr", "winCount")])
        # Only the owner may accept a finding, so the accepted answer is the owner's decision, protected.
        record = prov.history(self.project.root, self.sid())[-1]
        self.assertEqual((record["tier"], record["actor"]), ("manual", "owner"))
        store = ProtectedStore.for_project(self.project.root)
        # The record the audit and level checks read ("It's Fine"), so later checks do not flag it again.
        self.assertIn(commit.ENGLISH_COPY, store.accepted_findings(self.sid(), "No"))

    def test_screen_flow_accepts_the_override_alone_and_undo_takes_it_back(self):
        """The screen's flow: import, then a file of the offered override with --accept-english all, then Undo."""
        _code, data = self.run_import()
        offered = [p["override"] for p in data["problems"] if p["same_as_english"]]
        self.file.write_text(json.dumps({"overrides": offered}), encoding="utf-8")
        code, data = self.run_import("--accept-english", "all")
        # Only the accepted row is in this run, so its Undo takes back only that text.
        self.assertEqual((code, data["counts"], data["accepted"]), (cli.EXIT_OK, {"apply": 1}, 1))
        self.assertEqual(self.values("it")["confirmNo"], "No")
        # Undo (restore of the run, protected texts included) takes the accepted text back out.
        code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.tmp / "hub"), self.name, "--run",
                                                  data["run_id"], "--apply", "--include-protected", "--json",
                                                  "--backup-root", str(self.tmp / "backups")])
        self.assertEqual(code, 0, out + err)
        self.assertEqual(json.loads(out)["restored"], 1)
        self.assertNotIn("confirmNo", self.values("it"))

    def test_accept_by_row_number_names_only_that_row(self):
        """A row number accepts that row only; another number leaves the English copy refused."""
        # Row 3 is the Italian "No"; row 0 is German, which is no English copy.
        _code, data = self.run_import("--dry-run", "--accept-english", "0")
        self.assertIn(("it", "confirmNo"), {(p["locale"], p["key"]) for p in data["problems"]})
        _code, data = self.run_import("--dry-run", "--accept-english", "1,3")
        self.assertNotIn(("it", "confirmNo"), {(p["locale"], p["key"]) for p in data["problems"]})
        self.assertEqual(data["accepted"], 1)
        # A preview writes nothing, accepted or not.
        self.assertNotIn("confirmNo", self.values("it"))

    def test_accept_still_runs_the_other_gates(self):
        """A protected text stays a conflict: Accept as Translated never writes past another gate."""
        ProtectedStore.for_project(self.project.root).protect(StringId("lib/l10n/app_es.arb", "confirmNo", "es"),
                                                               "No", "manual", "owner")
        self.file.write_text(json.dumps({"overrides": [entry("es", "confirmNo", "No", "Nein")]}), encoding="utf-8")
        code, data = self.run_import("--accept-english", "all")
        self.assertEqual((code, data["counts"]), (cli.EXIT_ATTENTION, {"conflict": 1}))
        self.assertEqual(self.values("es")["confirmNo"], "No")

    def test_only_a_lone_english_copy_qualifies(self):
        """An English copy that also fails another check is not acceptable."""
        decision = overrides.Decision("it", "k", "No", frozenset({None}), "r")
        lone = overrides.Item(decision, overrides.REFUSED, checks=((commit.ENGLISH_COPY, ""),))
        mixed = overrides.Item(decision, overrides.REFUSED, checks=(("placeholders", ""), (commit.ENGLISH_COPY, "")))
        self.assertTrue(overrides.same_as_english(lone))
        self.assertFalse(overrides.same_as_english(mixed))
        self.assertFalse(overrides.same_as_english(replace(lone, status=overrides.DRIFT)))

    def test_summary_of_only_english_copies_names_only_accept(self):
        """Review fix: with every left-out row only matching the English, the summary no longer says to edit the file."""
        self.file.write_text(json.dumps({"overrides": [entry("it", "confirmNo", None, "No")]}), encoding="utf-8")
        code, data = self.run_import("--dry-run")
        self.assertEqual(code, cli.EXIT_ATTENTION)
        # Before: "Left out: 1, each listed with its reason. Change those rows in the file, then import it again. Of those, ..."
        self.assertEqual(data["summary"], "Answers that can be written: 0. "
                                          "Left out: 1, the same as the English. Accept them as translated to keep them.")

    def test_check_sentence_probe_records_no_missing_key(self):
        """Review fix: a check id with no sentence is skipped without a false missing-in-English report entry."""
        localizer = configure(locale="en")
        self.assertIsNone(cli._check_sentence("no_such_check_id"))
        self.assertFalse([m for m in localizer.report.missing if m.key == "mcp.check.no_such_check_id.what"])
        # A check with a sentence still gets it.
        self.assertEqual(cli._check_sentence(commit.ENGLISH_COPY), "The answer is the same as the English text.")
        # Review fix: a sentence naming a placeholder as an example is shown as written, with no false
        # "missing parameter" entry (t() with no parameters recorded one for {name}).
        self.assertIn("{name}", cli._check_sentence("parity.count"))
        self.assertFalse([m for m in localizer.report.missing if m.key == "mcp.check.parity.count.what"])

    def test_contract_rows_carry_the_identity_the_screen_matches(self):
        """Contract pin: the Problems tab matches kept and refused rows by language, file and text ID.

        It reads `changes` (locale, path, key) to tell which accepted rows were written, and `problems`
        (locale, path, key) to list the rows still refused; the offered `override` names the same file as
        `resource`. A renamed or dropped field would silently drop rows from the screen's list.
        """
        _code, data = self.run_import()
        offered = next(p for p in data["problems"] if p["same_as_english"])
        self.assertEqual(offered["override"]["resource"], offered["path"])
        for row in data["problems"]:
            self.assertTrue({"locale", "path", "key", "reason", "same_as_english"} <= set(row), row)
        self.file.write_text(json.dumps({"overrides": [offered["override"]]}), encoding="utf-8")
        _code, data = self.run_import("--accept-english", "all")
        self.assertEqual([(c["locale"], c["path"], c["key"], c["accepted"]) for c in data["changes"]],
                         [(offered["locale"], offered["path"], offered["key"], True)])

    def test_run_named_before_the_write_finds_what_a_stopped_run_wrote(self):
        """Review fix: a Stop ends the process with no report; the caller's run id still finds and undoes the writes.

        The run is cut off after its first text (as a Stop would), and its report is ignored: the restore
        preview of the id the caller chose lists the written text, and restore --apply takes it back.
        """
        self.file.write_text(json.dumps({"overrides": [entry("es", "snore", None, "{v, select, a{Rrr} other{Mmm}}"),
                                                       entry("zh", "help", self.LOCALES["zh"]["help"], "和{buddy}玩")]},
                                        ensure_ascii=False), encoding="utf-8")
        real = commit.commit_value

        def stopping(project, ref, key, *args, **kwargs):
            """The second text is never reached."""
            if key == "help":
                raise OSError("stopped")
            return real(project, ref, key, *args, **kwargs)

        with mock.patch.object(commit, "commit_value", stopping):
            code, out, _err = wp.run_cli(cli, ["--settings-dir", str(self.tmp / "hub"), self.name, str(self.file),
                                               "--origin", "ai", "--json", "--backup-root", str(self.tmp / "backups"),
                                               "--run-id", "import-20261205T120000Z-0a1b2c3d"])
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertEqual(json.loads(out)["run_id"], "import-20261205T120000Z-0a1b2c3d")
        restore_args = ["--settings-dir", str(self.tmp / "hub"), self.name, "--run=import-20261205T120000Z-0a1b2c3d",
                        "--json", "--backup-root", str(self.tmp / "backups")]
        code, out, err = wp.run_cli(restore_cli, restore_args)
        self.assertEqual(code, 0, out + err)
        items = json.loads(out)["items"]
        self.assertEqual([(i["locale"], i["resource"], i["key"], i["status"]) for i in items],
                         [("es", "lib/l10n/app_es.arb", "snore", "ready")])
        code, out, err = wp.run_cli(restore_cli, [*restore_args, "--apply"])
        self.assertEqual((code, json.loads(out)["restored"]), (0, 1), out + err)
        self.assertNotIn("snore", self.values("es"))

    def test_run_id_already_used_or_unsafe_is_refused_before_any_write(self):
        """Two runs never share a backup (an Undo of one would put back the other); a path-like id is refused."""
        offered = [p["override"] for p in self.run_import()[1]["problems"] if p["same_as_english"]]
        self.file.write_text(json.dumps({"overrides": offered}), encoding="utf-8")
        code, data = self.run_import("--accept-english", "all", "--run-id", "import-x1")
        self.assertEqual((code, data["run_id"]), (cli.EXIT_OK, "import-x1"))
        before = self.values("it")
        for bad in ("import-x1", "..", "a/b", "run\n"):
            code, out, err = wp.run_cli(cli, ["--settings-dir", str(self.tmp / "hub"), self.name, str(self.file),
                                              "--accept-english", "all", "--json", "--backup-root",
                                              str(self.tmp / "backups"), "--run-id", bad])
            self.assertEqual(code, cli.EXIT_USAGE, bad)
            self.assertFalse(out.strip(), bad)
            self.assertIn("Cannot import", err)
        self.assertIn("already has a backup", wp.run_cli(cli, ["--settings-dir", str(self.tmp / "hub"), self.name,
                                                               str(self.file), "--backup-root", str(self.tmp / "backups"),
                                                               "--run-id", "import-x1"])[2])
        self.assertEqual(self.values("it"), before)

    def test_bad_row_list_is_a_usage_error(self):
        """A mistyped row is refused, never read as "accept nothing"."""
        code, out, err = wp.run_cli(cli, ["--settings-dir", str(self.tmp / "hub"), self.name, str(self.file),
                                          "--accept-english", "x", "--backup-root", str(self.tmp / "backups")])
        self.assertEqual(code, cli.EXIT_USAGE, out + err)
        self.assertNotIn("confirmNo", self.values("it"))


if __name__ == "__main__":
    unittest.main()
