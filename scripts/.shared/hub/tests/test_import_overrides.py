"""``import``: manual override files become ``manual`` provenance; dry run writes nothing; orphans are reported."""
from __future__ import annotations

import json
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
        self.assertFalse((self.project.root / ".saropa-translate" / "protected.jsonl").exists())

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

    def test_malformed_file_is_a_usage_error(self):
        """A missing field stops before anything is written."""
        self.write([{"locale": "de", "key": "a"}])
        before = tree(self.project.root)
        self.assertEqual(self.cli()[0], cli.EXIT_USAGE)
        self.assertEqual(tree(self.project.root), before)


if __name__ == "__main__":
    unittest.main()
