"""``restore``: undo a run from its backup through ``commit_value`` (WS09 item 13, plan 8.5).

Synthetic projects in temp folders; the backup root and the hub folder are
inside the temp folder, so no real backup or registry is read.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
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

from hub.cli import restore as restore_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.repair import engine as repair_engine  # noqa: E402
from hub.adapters.base import ResourceRef  # noqa: E402
from hub.write import commit, conflict_markers, duplicate_keys, file_undo, plural_forms, restore  # noqa: E402
from hub.write.commit import commit_value, end_run  # noqa: E402


class _Base(unittest.TestCase):
    """A project with one German value, and a machine run "r1" that changes it and adds another."""

    def setUp(self):
        """Temp project plus the run to undo."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, {"a": "Open {0}", "b": "Save"}, {"de": {"b": "Speichern"}})

    def tearDown(self):
        """Close open runs and remove the temp folder."""
        for run_id in commit.open_runs():
            end_run(run_id)
        self._tmp.cleanup()

    def write(self, key, value, provenance=None, run_id="r1"):
        """One value through the write path."""
        commit_value(self.project, wp.ref("de"), key, "de", value, provenance or wp.engine(), run_id=run_id)

    def machine_run(self):
        """r1: "b" replaced, "a" added."""
        self.write("b", "Sichern")
        self.write("a", "{0} öffnen")
        end_run("r1")

    def plan(self, **filters):
        """The restore plan of r1."""
        backup = restore.load_run(self.project.backup_root, self.project.name, "r1")
        return restore.plan(self.project, backup, **filters)

    def apply(self, items, **kw):
        """Restore *items* as run "undo1"."""
        return restore.apply(self.project, items, source_run="r1", run_id="undo1", reason="undo", **kw)

    def values(self):
        """The German file now."""
        return wp.locale_values(self.project, "de")

    def sid(self, key):
        """String id of *key* in German."""
        return StringId(wp.ref("de").path, key, "de")


class OneWriterTests(_Base):
    """Two writers of one language file, and Undo of a removal after later writes."""

    def test_two_writers_of_one_file_lose_nothing(self):
        """A run's write and a Review edit at the same moment: both texts are in the file afterwards."""
        real = commit.safe_read.read_bytes
        held, release = threading.Event(), threading.Event()

        def slow(path, why):
            """The first writer stops between reading the file and writing it."""
            data = real(path, why)
            if why == "commit.commit_value" and threading.current_thread().name == "first":
                held.set()
                release.wait(5)
            return data

        with mock.patch.object(commit.safe_read, "read_bytes", slow):
            first = threading.Thread(target=self.write, args=("a", "{0} öffnen"), name="first")
            second = threading.Thread(target=self.write, args=("b", "Sichern", None, "r2"), name="second")
            first.start()
            self.assertTrue(held.wait(5))
            second.start()
            # The second writer must still be waiting for its turn.
            second.join(0.3)
            self.assertTrue(second.is_alive())
            release.set()
            first.join(10)
            second.join(10)
        self.assertEqual(self.values(), {"a": "{0} öffnen", "b": "Sichern"})

    def test_a_writer_that_cannot_get_a_turn_is_refused_in_words(self):
        """Another process holds the project: nothing is written and the refusal says so."""
        holding, done = threading.Event(), threading.Event()

        def hold():
            """Another writer that does not let go."""
            with commit.one_writer(self.project.root):
                holding.set()
                done.wait(5)

        other = threading.Thread(target=hold)
        other.start()
        self.assertTrue(holding.wait(5))
        try:
            with mock.patch.object(commit, "WRITE_WAIT", 0.1), self.assertRaises(commit.RefusedWrite) as refused:
                self.write("b", "Sichern")
        finally:
            done.set()
            other.join(10)
        self.assertEqual(refused.exception.reasons, [commit.WRITE_BUSY])
        self.assertEqual(self.values(), {"b": "Speichern"})

    def test_removal_undoes_after_the_later_writes_are_undone(self):
        """Fix All's chain: the removal's whole-file Undo works once the run that wrote after it is restored."""
        path = self.project.root / wp.ref("de").path
        start = path.read_bytes()
        commit_value(self.project, wp.ref("de"), "b", "de", None, wp.owner(), run_id="rm", reason="unused")
        end_run("rm")
        removed = restore.load_run(self.project.backup_root, self.project.name, "rm")
        file_undo.finish(file_undo.FileRun(removed, Path(self.project.root), tuple(sorted(removed.saved))))
        self.write("a", "{0} öffnen")
        end_run("r1")
        refused = file_undo.undo(self.project.backup_root, self.project.name, self.project.root, "rm", apply=True)
        self.assertEqual(refused.refused, file_undo.CHANGED)
        self.apply(self.plan())
        end_run("undo1")
        outcome = file_undo.undo(self.project.backup_root, self.project.name, self.project.root, "rm", apply=True)
        self.assertIsNone(outcome.refused)
        self.assertEqual(path.read_bytes(), start)


    def test_whole_file_repairs_wait_their_turn_too(self):
        """Conflicts, duplicates and plurals rewrite whole files: each is refused while another writer holds on."""
        holding, done = threading.Event(), threading.Event()

        def hold():
            """Another writer that does not let go."""
            with commit.one_writer(self.project.root):
                holding.set()
                done.wait(5)

        other = threading.Thread(target=hold)
        other.start()
        self.assertTrue(holding.wait(5))
        rel, backups = wp.ref("de").path, self.project.backup_root
        try:
            with mock.patch.object(commit, "WRITE_WAIT", 0.1):
                with self.assertRaises(conflict_markers.ConflictFixError):
                    conflict_markers.apply(self.project, rel, backups)
                with self.assertRaises(duplicate_keys.DuplicateFixError):
                    duplicate_keys.apply(self.project, rel, backups)
                result = plural_forms.apply(self.project, backups)
        finally:
            done.set()
            other.join(10)
        self.assertEqual((result.written, len(result.failed)), ((), 1))
        self.assertEqual(self.values(), {"b": "Speichern"})

    def test_arb_removal_chain_undoes_byte_for_byte(self):
        """The same chain on ARB files, which carry "@" descriptions and CRLF line ends."""
        root = self.tmp / "arb"
        (root / "lib" / "l10n").mkdir(parents=True)
        english = {"@@locale": "en", "a": "Open {name}", "@a": {"placeholders": {"name": {}}}, "b": "Save",
                   "@b": {"description": "Button"}}
        german = {"@@locale": "de", "b": "Speichern", "@b": {"description": "Button"}}
        for tag, data in (("en", english), ("de", german)):
            (root / "lib" / "l10n" / f"app_{tag}.arb").write_bytes(wp.dump(data, crlf=True))
        state = root / ".saropa" / "translate"
        state.mkdir(parents=True)
        (state / "config.json").write_text(json.dumps({
            "schema": "project-config.v1", "name": "arb", "locales": ["de"], "resources": [{
                "name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                "pattern": "lib/l10n/app_{file_tag}.arb"}]}), encoding="utf-8")
        project = commit.ProjectRef.load(root, "arb", backup_root=self.tmp / "arb-backups")
        ref = ResourceRef("arb", "lib/l10n/app_de.arb", "de", "de", False)
        path = root / ref.path
        start = path.read_bytes()
        commit_value(project, ref, "b", "de", None, wp.owner(), run_id="rm", reason="unused")
        end_run("rm")
        removed = restore.load_run(project.backup_root, project.name, "rm")
        file_undo.finish(file_undo.FileRun(removed, root, tuple(sorted(removed.saved))))
        self.assertNotEqual(path.read_bytes(), start)
        commit_value(project, ref, "a", "de", "{name} öffnen", wp.engine(), run_id="r1")
        end_run("r1")
        run = restore.load_run(project.backup_root, project.name, "r1")
        restore.apply(project, restore.plan(project, run), source_run="r1", run_id="undo1", reason="undo")
        end_run("undo1")
        outcome = file_undo.undo(project.backup_root, project.name, root, "rm", apply=True)
        self.assertIsNone(outcome.refused)
        self.assertEqual(path.read_bytes(), start)


class RestoreTests(_Base):
    """The library: plan and apply."""

    def test_run_is_undone_and_the_undo_can_be_undone(self):
        """A replaced value comes back, an added one is removed, nothing is left protected."""
        self.machine_run()
        self.assertEqual([r.run_id for r in restore.list_runs(self.project.backup_root, self.project.name)], ["r1"])
        items = self.plan()
        self.assertEqual({i.key: (i.status, i.before) for i in items},
                         {"a": (restore.READY, None), "b": (restore.READY, "Speichern")})
        outcome = self.apply(items)
        self.assertEqual((len(outcome.restored), outcome.refused, outcome.verify), (2, (), ()))
        self.assertEqual(self.values(), {"b": "Speichern"})
        store = ProtectedStore.for_project(self.project.root)
        self.assertIsNone(store.protection(self.sid("a")))
        self.assertIsNone(store.protection(self.sid("b")))
        # The restore run has its own backup holding the state it replaced.
        again = restore.load_run(self.project.backup_root, self.project.name, "undo1")
        self.assertEqual({i.key: i.before for i in restore.plan(self.project, again)},
                         {"a": "{0} öffnen", "b": "Sichern"})

    def test_later_change_is_left_alone(self):
        """A value written after the run is not rolled back; the other key still is."""
        self.machine_run()
        self.write("b", "Abspeichern", run_id="r2")
        end_run("r2")
        items = self.plan()
        self.assertEqual({i.key: i.status for i in items}, {"a": restore.READY, "b": restore.CHANGED})
        self.apply(items)
        self.assertEqual(self.values(), {"b": "Abspeichern"})

    def test_protected_value_needs_the_flag(self):
        """Undoing the owner's own set: refused by default, done with include_protected."""
        self.write("b", "Sichern", wp.owner())
        end_run("r1")
        items = self.plan()
        self.assertEqual([i.status for i in items], [restore.PROTECTED])
        self.assertEqual(self.apply(items).restored, ())
        self.assertEqual(self.values(), {"b": "Sichern"})
        self.assertEqual(len(self.apply(items, include_protected=True).restored), 1)
        self.assertEqual(self.values(), {"b": "Speichern"})

    def test_damaged_backup_is_never_written(self):
        """A backup that no longer holds the recorded value restores nothing."""
        self.machine_run()
        backup = restore.load_run(self.project.backup_root, self.project.name, "r1")
        backup.path_for(wp.ref("de").path).write_bytes(wp.dump({"b": "tampered"}))
        items = self.plan(keys=["b"])
        self.assertEqual([i.status for i in items], [restore.BAD_BACKUP])
        self.apply(items)
        self.assertEqual(self.values()["b"], "Sichern")

    def test_already_restored_and_filters(self):
        """A second preview says "same"; filters narrow the plan."""
        self.machine_run()
        self.apply(self.plan(keys=["b"]))
        self.assertEqual([i.status for i in self.plan(keys=["b"])], [restore.SAME])
        self.assertEqual(self.plan(locales=["fr"]), [])
        self.assertEqual(self.values(), {"b": "Speichern", "a": "{0} öffnen"})


class RestoreCliTests(_Base):
    """The CLI: list, preview, apply and the approval gate."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def run_cli(self, *args):
        """Run ``restore`` on the project; returns (exit code, all output)."""
        code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.tmp / "hub"), str(self.project.root),
                                                  *args, "--backup-root", str(self.project.backup_root)])
        return code, out + err

    def test_list_preview_and_refused_apply(self):
        """A folder given by path has no approval: the preview says so and --apply writes nothing."""
        self.machine_run()
        code, out = self.run_cli()
        self.assertEqual(code, 0, out)
        self.assertIn("r1", out)
        code, out = self.run_cli("--run", "r1")
        self.assertEqual(code, 0, out)
        self.assertIn("can restore: b [de]", out)
        self.assertIn("approved migration", out)
        code, out = self.run_cli("--run", "r1", "--apply")
        self.assertEqual(code, 2, out)
        self.assertEqual(self.values()["b"], "Sichern")

    def test_apply_when_approved(self):
        """With the write gate open, --apply restores and exits 0."""
        self.machine_run()
        with mock.patch.object(repair_engine, "write_refusal", return_value=None):
            code, out = self.run_cli("--run", "r1", "--apply")
        self.assertEqual(code, 0, out)
        self.assertIn("Restored 2 values", out)
        self.assertEqual(self.values(), {"b": "Speichern"})

    def test_usage_errors(self):
        """--apply needs --run; an unknown run is reported."""
        self.assertEqual(self.run_cli("--apply")[0], 2)
        code, out = self.run_cli("--run", "nope")
        self.assertEqual(code, 2, out)
        self.assertIn("no backup of run nope", out)

    def test_json_list_preview_and_apply(self):
        """``--json`` prints one restore.v1 document at each step (what the Review screen reads)."""
        self.machine_run()
        code, out = self.run_cli("--json")
        self.assertEqual(code, 0, out)
        listed = json.loads(out)
        self.assertEqual((listed["schema"], [r["run"] for r in listed["runs"]]), ("restore.v1", ["r1"]))
        self.assertTrue(listed["runs"][0]["saved_at"].endswith("+00:00"))
        code, out = self.run_cli("--run", "r1", "--json")
        self.assertEqual(code, 0, out)
        preview = json.loads(out)
        self.assertEqual({i["key"]: i["status"] for i in preview["items"]}, {"a": "ready", "b": "ready"})
        # A folder given by path is not approved: the document says why an apply would be refused.
        self.assertIn("approved migration", preview["refused"])
        self.assertEqual(self.values()["b"], "Sichern")
        with mock.patch.object(repair_engine, "write_refusal", return_value=None):
            code, out = self.run_cli("--run", "r1", "--apply", "--json")
        self.assertEqual(code, 0, out)
        done = json.loads(out)
        self.assertEqual((done["restored"], done["skipped"]), (2, 0))
        self.assertIn("Restored 2 values", done["summary"])

    def test_discovered(self):
        """The dispatcher finds the module."""
        from hub import cli  # noqa: PLC0415

        self.assertIn("restore", cli.discover())


class CarriedStampTests(unittest.TestCase):
    """WS27 Design 5: a restored bare text keeps the variety of the record that wrote it."""

    def setUp(self):
        """A pt project with an explicit base (WS27 active) and one value no record holds."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        project = wp.make_project(self.tmp, {"b": "Save"}, {"pt": {"b": "Salvar"}, "pt-PT": {}})
        path = Path(project.root) / ".saropa/translate" / "config.json"
        cfg = json.loads(path.read_text(encoding="utf-8"))
        cfg["varieties"] = {"pt": {"base": "pt-BR"}}
        path.write_text(json.dumps(cfg), encoding="utf-8")
        self.project = commit.ProjectRef.load(project.root, project.name, project.backup_root)

    def tearDown(self):
        """Close open runs and remove the temp folder."""
        for run_id in commit.open_runs():
            end_run(run_id)
        self._tmp.cleanup()

    def test_restored_text_without_record_is_unknown(self):
        """The engine's new text is stamped pt-BR; the restored old text, never recorded, is unknown."""
        from hub.memory.provenance import history  # noqa: PLC0415
        commit_value(self.project, wp.ref("pt"), "b", "pt", "Gravar", wp.engine(), run_id="r1")
        end_run("r1")
        sid = StringId(wp.ref("pt").path, "b", "pt")
        self.assertEqual(history(self.project.root, sid)[-1]["variety"], "pt-BR")
        backup = restore.load_run(self.project.backup_root, self.project.name, "r1")
        outcome = restore.apply(self.project, restore.plan(self.project, backup), source_run="r1",
                                run_id="undo1", reason="undo")
        self.assertEqual(len(outcome.restored), 1)
        self.assertEqual(history(self.project.root, sid)[-1]["variety"], "unknown")


if __name__ == "__main__":
    unittest.main()
