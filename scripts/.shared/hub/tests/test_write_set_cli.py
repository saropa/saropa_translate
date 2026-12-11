"""``set <project> <key> <locale> "<value>"`` with ``--accept-finding`` (WS09 task 7, hub plan 3.11).

A damaged manual value is refused with the reason; the override needs
``--reason`` and is stored in ``protected.jsonl``. Backups go to a temp
root passed with ``--backup-root``.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

import json  # noqa: E402

from hub.cli import restore as restore_cli  # noqa: E402
from hub.cli import set as set_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.write import baseline as bl  # noqa: E402

INCIDENT_T20 = _hub_env.REPO / "tests" / "incidents" / "T20_manual_edit_bypasses_write_path.json"


class SetCliTests(unittest.TestCase):
    """The CLI form of commit_value for the owner."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A temp project."""
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.project = wp.make_project(tmp, {"a": "Open {0}", "b": "Save"}, {"de": {"b": "Speichern"}})
        self.backups = tmp / "backups"
        self.hub = tmp / "hub"
        # Writes need a registered, approved project named by its name (hub.write.approval).
        self.name = wp.approve(self.hub, self.project)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def run_set(self, *args, project: str | None = None) -> tuple[int, str]:
        """Run ``set`` on the project (by name unless *project* says otherwise); returns (exit code, output)."""
        code, out, err = wp.run_cli(set_cli, ["--settings-dir", str(self.hub), project or self.name, *args,
                                              "--backup-root", str(self.backups)])
        return code, out + err

    def test_unapproved_project_never_written(self):
        """Fix: a registered project whose changes are not approved got the value; now nothing is written."""
        from hub.settings import register  # noqa: PLC0415

        register.set_approval(self.hub, self.name, False)
        before = (self.project.root / wp.ref("de").path).read_bytes()
        # A value, a removal and an "It's fine" record are all writes into the project.
        for args in (("a", "de", "{0} öffnen"), ("b", "de", "--remove", "--reason", "x"),
                     ("a", "de", "Öffnen", "--accept-finding", "parity.count", "--reason", "x")):
            code, out = self.run_set(*args)
            self.assertEqual(code, set_cli.EXIT_REFUSED, out)
            self.assertIn("not approved yet", out)
        self.assertEqual((self.project.root / wp.ref("de").path).read_bytes(), before)
        self.assertFalse((self.project.root / ".saropa/translate" / "protected.jsonl").exists())

    def test_folder_path_never_written(self):
        """An approved project named by its folder is refused: a path carries no approval (D30)."""
        before = (self.project.root / wp.ref("de").path).read_bytes()
        code, out = self.run_set("a", "de", "{0} öffnen", project=str(self.project.root))
        self.assertEqual(code, set_cli.EXIT_REFUSED, out)
        self.assertIn("named by its folder", out)
        self.assertEqual((self.project.root / wp.ref("de").path).read_bytes(), before)

    def test_clean_value_written_and_protected(self):
        """A clean value is written as manual and protected from the next machine run."""
        code, out = self.run_set("a", "de", "{0} öffnen")
        self.assertEqual(code, set_cli.EXIT_OK, out)
        self.assertIn("Wrote a [de]", out)
        self.assertEqual(wp.locale_values(self.project, "de"), {"b": "Speichern", "a": "{0} öffnen"})
        sid = StringId(wp.ref("de").path, "a", "de")
        self.assertEqual(ProtectedStore.for_project(self.project.root).protection(sid).tier, "manual")
        self.assertTrue(any(self.backups.rglob("bundle.l10n.de.json")))

    def test_json_names_the_backup_run_that_undo_restores(self):
        """--json prints set.v1 with backup_run; restore --run of that run puts the old text back (plan 9.8)."""
        code, out, err = wp.run_cli(set_cli, ["--settings-dir", str(self.hub), self.name, "b", "de", "Sichern",
                                              "--backup-root", str(self.backups), "--json"])
        self.assertEqual(code, set_cli.EXIT_OK, out + err)
        doc = json.loads(out)
        self.assertEqual((doc["schema"], doc["changed"], doc["removed"]), ("set.v1", True, False))
        self.assertTrue(doc["backup_run"].startswith("set-"))
        self.assertIn("Wrote b [de]", doc["summary"])
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Sichern")
        # The screen's Undo: the same restore the shared Undo runs, by the run the document named. The text the
        # owner typed is protected, and Undo takes back exactly that text, so it includes protected values.
        code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.hub), self.name, "--run", doc["backup_run"],
                                                  "--apply", "--include-protected", "--json",
                                                  "--backup-root", str(self.backups)])
        self.assertEqual(code, 0, out + err)
        self.assertEqual(json.loads(out)["restored"], 1)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Speichern")

    def test_undo_after_a_later_change_names_the_cause(self):
        """A text changed after the run is never overwritten: restore says so (refused_reason changed)."""
        _code, out, _err = wp.run_cli(set_cli, ["--settings-dir", str(self.hub), self.name, "b", "de", "Sichern",
                                                "--backup-root", str(self.backups), "--json"])
        run = json.loads(out)["backup_run"]
        # A later change of the same text owns it now.
        self.assertEqual(self.run_set("b", "de", "Ablegen")[0], set_cli.EXIT_OK)
        code, out, _err = wp.run_cli(restore_cli, ["--settings-dir", str(self.hub), self.name, "--run", run,
                                                   "--apply", "--include-protected", "--json",
                                                   "--backup-root", str(self.backups)])
        doc = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual((doc["restored"], doc["refused_reason"]), (0, "changed"))
        self.assertIn("never overwrites a later change", doc["summary"])
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Ablegen")

    def test_json_names_no_backup_run_when_nothing_changed(self):
        """A write of the same text changes no bytes, so there is nothing for Undo to put back."""
        code, out, _err = wp.run_cli(set_cli, ["--settings-dir", str(self.hub), self.name, "b", "de", "Speichern",
                                               "--backup-root", str(self.backups), "--json"])
        self.assertEqual(code, set_cli.EXIT_OK, out)
        self.assertIsNone(json.loads(out)["backup_run"])

    def test_damaged_value_refused_with_reason(self):
        """A dropped {0} is refused, the finding is printed, the file is unchanged."""
        before = (self.project.root / wp.ref("de").path).read_bytes()
        code, out = self.run_set("a", "de", "Öffnen")
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("parity.count", out)
        self.assertEqual((self.project.root / wp.ref("de").path).read_bytes(), before)

    def test_accept_finding_needs_reason(self):
        """--accept-finding without --reason is a usage error; with it the value is written and recorded."""
        self.assertEqual(self.run_set("a", "de", "Öffnen", "--accept-finding", "parity.count")[0],
                         set_cli.EXIT_USAGE)
        code, out = self.run_set("a", "de", "Öffnen", "--accept-finding", "parity.count",
                                 "--reason", "the count is shown elsewhere")
        self.assertEqual(code, set_cli.EXIT_OK, out)
        self.assertIn("accepted finding parity.count", out)
        # The next audit does not re-flag it.
        self.assertEqual(bl.scan(self.project), [])

    def test_accept_of_absent_finding_refused(self):
        """An override for a finding the value does not have accepts nothing."""
        code, out = self.run_set("a", "de", "{0} öffnen", "--accept-finding", "residue.mask", "--reason", "x")
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("not a finding of this value", out)

    def test_remove(self):
        """--remove with --reason removes the key; a value and --remove together is a usage error."""
        self.assertEqual(self.run_set("b", "de", "x", "--remove")[0], set_cli.EXIT_USAGE)
        self.assertEqual(self.run_set("b", "de", "--remove")[0], set_cli.EXIT_REFUSED)
        code, out = self.run_set("b", "de", "--remove", "--reason", "term changed")
        self.assertEqual(code, set_cli.EXIT_OK, out)
        self.assertEqual(wp.locale_values(self.project, "de"), {})

    def test_unknown_key_or_locale(self):
        """A key or locale the config does not have is a usage error."""
        self.assertEqual(self.run_set("zzz", "de", "x")[0], set_cli.EXIT_USAGE)
        self.assertEqual(self.run_set("a", "fr", "x")[0], set_cli.EXIT_USAGE)

    def test_incident_t20_value_goes_through_commit_value(self):
        """Incident T20: the value the throwaway script wrote goes through set, so it is validated."""
        code, _ = self.run_set("b", "de", "")
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertTrue(INCIDENT_T20.is_file())


    def test_keep_as_is_makes_an_outdated_text_current(self):
        """Keep As Is (task 12): an outdated text returns to translated, no bytes change, the text is protected."""
        from hub.memory.levels import LevelStore  # noqa: PLC0415

        sid = StringId(wp.ref("de").path, "b", "de")
        store = LevelStore.for_project(self.project.root)
        # The English changed after "Speichern" was written: the scan marked it outdated.
        store.append(store.transition(sid, "outdate", "scan", "levels", value_before="Speichern",
                                      value_after="Speichern", initial="translated",
                                      source_hash_before="old", source_hash_after="new", dry_run=True))
        self.assertEqual(store.level(sid, "translated"), "outdated")
        before = (self.project.root / wp.ref("de").path).read_bytes()
        code, out = self.run_set("b", "de", "Speichern", "--keep-as-is")
        self.assertEqual(code, set_cli.EXIT_OK, out)
        self.assertIn("Kept b [de]", out)
        self.assertEqual(LevelStore.for_project(self.project.root).level(sid, "translated"), "translated")
        self.assertEqual((self.project.root / wp.ref("de").path).read_bytes(), before)
        self.assertIsNotNone(ProtectedStore.for_project(self.project.root).protection(sid))

    def test_keep_as_is_refuses_a_changed_text_and_bad_options(self):
        """Keep As Is names the text the screen showed: another text is refused; no value or --remove is usage."""
        code, out = self.run_set("b", "de", "Sichern", "--keep-as-is")
        self.assertEqual(code, set_cli.EXIT_REFUSED, out)
        self.assertIn("changed since it was shown", out)
        self.assertEqual(self.run_set("b", "de", "--keep-as-is")[0], set_cli.EXIT_USAGE)
        self.assertEqual(self.run_set("b", "de", "--remove", "--keep-as-is", "--reason", "x")[0], set_cli.EXIT_USAGE)


class DispatchTests(unittest.TestCase):
    """``set`` and ``catalog_check`` are hub subcommands."""

    def test_discovered(self):
        """The WS07 dispatcher finds both modules."""
        from hub import cli  # noqa: PLC0415
        self.assertTrue({"set", "catalog_check"} <= set(cli.discover()))


if __name__ == "__main__":
    unittest.main()
