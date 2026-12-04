"""Atomic write and per-run backup (WS09 task 1, invariant 4, incident C11).

Temp folders only; the backup root is always explicit (``%LOCALAPPDATA%``
does not exist in the cloud). Windows file-locking behavior is LOCAL-VERIFY:
here the held file is simulated with a replace that raises PermissionError.
"""
from __future__ import annotations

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

from hub.write import atomic, backup  # noqa: E402
from hub.write.atomic import AtomicWriteError, atomic_write_bytes  # noqa: E402
from hub.write.backup import BackupError, RunBackup  # noqa: E402

INCIDENT_C11 = _hub_env.REPO / "tests" / "incidents" / "C11_crash_mid_write.json"


def _temps(folder: Path) -> list[str]:
    """Leftover temporary files in *folder*."""
    return [p.name for p in folder.iterdir() if p.name.startswith(atomic.TEMP_PREFIX)]


class AtomicWriteTests(unittest.TestCase):
    """Write temp, flush, fsync, replace; any failure leaves the old bytes."""

    def setUp(self):
        """A temp folder with one file."""
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "de.json"
        self.path.write_bytes(b'{\n  "Save": "Speichern"\n}\n')

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_replaces_bytes(self):
        """The new bytes land and no temp file remains."""
        atomic_write_bytes(self.path, b"new")
        self.assertEqual(self.path.read_bytes(), b"new")
        self.assertEqual(_temps(self.dir), [])

    def test_crash_between_write_and_rename(self):
        """Incident C11: a failure before the rename keeps the original and removes the temp file."""
        fixture = json.loads(INCIDENT_C11.read_text(encoding="utf-8"))
        before = fixture["setup"]["previous_file_text"].encode("utf-8")
        self.path.write_bytes(before)

        def crash(src, dst):
            """The simulated crash of the fixture (MemoryError)."""
            raise MemoryError("simulated")

        with self.assertRaises(MemoryError):
            atomic_write_bytes(self.path, b'{"Save": "Speichern", "Open": "\xc3\x96ffnen"}', replace=crash)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(_temps(self.dir), [])

    def test_crash_while_writing_temp(self):
        """A failure inside the temp write (fail_after_bytes) also leaves the original."""
        before = self.path.read_bytes()
        real_fsync = os.fsync

        def boom(fd):
            """Fail at the flush of the temp file."""
            raise OSError("disk full")

        with mock.patch.object(atomic.os, "fsync", boom), self.assertRaises(OSError):
            atomic_write_bytes(self.path, b"x" * 100)
        self.assertIs(os.fsync, real_fsync)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(_temps(self.dir), [])

    def test_held_file_retries_then_succeeds(self):
        """A target held open for two tries is replaced on the third (Windows sharing, LOCAL-VERIFY)."""
        calls = []

        def flaky(src, dst):
            """PermissionError twice, then the real replace."""
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("in use")
            os.replace(src, dst)

        waits = []
        atomic_write_bytes(self.path, b"after", replace=flaky, sleep=waits.append)
        self.assertEqual(self.path.read_bytes(), b"after")
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(waits), 2)

    def test_held_file_gives_up_with_message(self):
        """Still held after every try: AtomicWriteError naming the file; original kept."""
        before = self.path.read_bytes()

        def held(src, dst):
            """Always held."""
            raise PermissionError("in use")

        with self.assertRaises(AtomicWriteError) as cm:
            atomic_write_bytes(self.path, b"after", replace=held, sleep=lambda s: None, tries=3)
        self.assertIn("held open", str(cm.exception))
        self.assertIn("de.json", str(cm.exception))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(_temps(self.dir), [])

    def test_missing_folder_refused(self):
        """No folder is created by a value write."""
        with self.assertRaises(AtomicWriteError):
            atomic_write_bytes(self.dir / "nope" / "de.json", b"x")
        self.assertFalse((self.dir / "nope").exists())


class BackupTests(unittest.TestCase):
    """Backup before the first write of a run, to an explicit root."""

    def setUp(self):
        """A project folder and a backup root in a temp folder."""
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.project = tmp / "proj"
        (self.project / "l10n").mkdir(parents=True)
        self.file = self.project / "l10n" / "de.json"
        self.file.write_bytes(b"v1")
        self.root = tmp / "backups"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_first_write_only(self):
        """The copy is the pre-run state: a later ensure does not copy again."""
        run = RunBackup(self.root, "proj", "run-1")
        saved = run.ensure(self.project, "l10n/de.json")
        self.assertEqual(saved, self.root / "proj" / "run-1" / "l10n" / "de.json")
        self.assertEqual(saved.read_bytes(), b"v1")
        self.file.write_bytes(b"v2")
        run.ensure(self.project, "l10n/de.json")
        self.assertEqual(run.original_bytes("l10n/de.json"), b"v1")
        manifest = json.loads((run.folder / backup.MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(manifest["saved"], ["l10n/de.json"])

    def test_absent_file_recorded(self):
        """A file the run creates restores to absent."""
        run = RunBackup(self.root, "proj", "run-1")
        self.assertIsNone(run.ensure(self.project, "l10n/fr.json"))
        self.assertIsNone(run.original_bytes("l10n/fr.json"))

    def test_never_backed_up_refused(self):
        """Restoring a file the run never saved would invent state."""
        run = RunBackup(self.root, "proj", "run-1")
        with self.assertRaises(BackupError):
            run.original_bytes("l10n/de.json")

    def test_unsafe_names_refused(self):
        """Project names, run ids and paths cannot leave the backup root."""
        # A trailing line break: "$" in the name pattern also matched before a final one.
        for bad in ("../x", "a/b", "", "..", "C:", "run-1\n"):
            with self.subTest(name=bad), self.assertRaises(BackupError):
                RunBackup(self.root, bad, "run-1")
            with self.subTest(run=bad), self.assertRaises(BackupError):
                RunBackup(self.root, "proj", bad)
        run = RunBackup(self.root, "proj", "run-1")
        # The drive forms matter: on Windows a "C:" part replaces the base folder when joined.
        for bad in ("../outside.json", "/abs.json", "C:/outside.json", "C:\\outside.json", "C:outside.json",
                    "l10n/D:x.json"):
            with self.subTest(path=bad), self.assertRaises(BackupError):
                run.ensure(self.project, bad)
            with self.subTest(copy=bad), self.assertRaises(BackupError):
                run.path_for(bad)

    def test_default_root_needs_localappdata(self):
        """No guessed folder when LOCALAPPDATA is unset (the cloud and Linux)."""
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LOCALAPPDATA", None)
            with self.assertRaises(BackupError):
                backup.default_root()
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.root)}):
            self.assertEqual(backup.default_root(), self.root / "saropa-translate" / "backups")


if __name__ == "__main__":
    unittest.main()
