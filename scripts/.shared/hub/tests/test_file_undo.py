"""``hub.write.file_undo``: whole-file Undo restores exactly, deletes created files, refuses later changes."""
from __future__ import annotations

import json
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

from hub.write import file_undo  # noqa: E402
from hub.write.backup import BackupError  # noqa: E402


class FileUndoTests(unittest.TestCase):
    """A temp project with two files; the run rewrites one and creates the other."""

    def setUp(self):
        """Project folder, backup root and the pre-run state."""
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.root = base / "proj"
        self.root.mkdir()
        self.backups = base / "backups"
        self.old = self.root / "a.json"
        self.old.write_bytes(b"old\r\n")
        self.new = self.root / "sub" / "b.json"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def write_run(self) -> str:
        """One whole-file run: back up, rewrite a.json, create sub/b.json, record; returns its run id."""
        run = file_undo.start(self.backups, "proj", self.root, ["a.json", "sub/b.json"], "test")
        self.old.write_bytes(b"new")
        self.new.parent.mkdir()
        self.new.write_bytes(b"created")
        file_undo.finish(run)
        return run.run_id

    def undo(self, run_id, apply=True):
        """Undo (or check) *run_id*."""
        return file_undo.undo(self.backups, "proj", self.root, run_id, apply=apply)

    def test_undo_restores_bytes_and_removes_created_files(self):
        """The rewritten file gets its exact old bytes back (CRLF kept); the created one is deleted."""
        run = self.write_run()
        result = self.undo(run)
        self.assertIsNone(result.refused)
        self.assertEqual(self.old.read_bytes(), b"old\r\n")
        self.assertFalse(self.new.exists())
        self.assertEqual((result.restored, result.removed), (("a.json",), ("sub/b.json",)))
        # A second Undo refuses: it would write the old state over whatever came next.
        self.assertEqual(self.undo(run).refused, file_undo.ALREADY)

    def test_check_only_writes_nothing(self):
        """Without apply nothing changes, and a real Undo still works afterwards."""
        run = self.write_run()
        self.assertIsNone(self.undo(run, apply=False).refused)
        self.assertEqual(self.old.read_bytes(), b"new")
        self.assertIsNone(self.undo(run).refused)

    def test_later_change_is_never_overwritten(self):
        """A file edited after the run belongs to that edit: Undo refuses and touches no file."""
        run = self.write_run()
        self.new.write_bytes(b"edited later")
        result = self.undo(run)
        self.assertEqual((result.refused, result.changed), (file_undo.CHANGED, ("sub/b.json",)))
        self.assertEqual(self.old.read_bytes(), b"new")
        self.assertEqual(self.new.read_bytes(), b"edited later")

    def test_retry_after_a_part_way_failure_completes(self):
        """Fix: an Undo that failed after restoring one file refused every retry as "changed"."""
        run = self.write_run()
        # The first restore lands, then the folder record cannot be written (a disk error part-way).
        with mock.patch.object(file_undo, "_write_json", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.undo(run)
        self.assertEqual(self.old.read_bytes(), b"old\r\n")
        result = self.undo(run)
        self.assertIsNone(result.refused)
        self.assertEqual(self.old.read_bytes(), b"old\r\n")
        self.assertFalse(self.new.exists())

    def test_record_path_outside_the_project_is_refused(self):
        """Fix: a damaged written.json naming a path outside the project is never read, written or deleted."""
        run = self.write_run()
        record = self.backups / "proj" / run / file_undo.WRITTEN
        data = json.loads(record.read_text(encoding="utf-8"))
        # A drive part (Windows) or a parent step must both be refused.
        for bad in ("C:/Windows/win.ini", "../outside.txt"):
            data["files"] = {bad: None}
            record.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(BackupError):
                self.undo(run)
        self.assertEqual(self.old.read_bytes(), b"new")

    def test_start_refuses_a_path_outside_the_project(self):
        """No backup is made and no run starts for a path that leaves the project folder."""
        with self.assertRaises(BackupError):
            file_undo.start(self.backups, "proj", self.root, ["../x.json"], "test")
        self.assertFalse((self.backups / "proj").exists())

    def test_unreadable_backup_refuses_before_writing(self):
        """A missing backup copy refuses (bad_backup) and leaves the project as it is."""
        run = self.write_run()
        (self.backups / "proj" / run / "a.json").unlink()
        self.assertEqual(self.undo(run).refused, file_undo.BAD_BACKUP)
        self.assertEqual(self.old.read_bytes(), b"new")
        self.assertTrue(self.new.exists())


if __name__ == "__main__":
    unittest.main()
