"""The default data root and its one-time move (never the real folders: every path is a temp folder or a table row).

Why: the owner rule is that nothing the tool writes may live on the system drive. ``paths.default_root`` picks the drive
and ``root_migration`` brings the old per-user folder across. The case table in ``extension/test/fixtures/data_root_cases.json``
is the cross-check with the TypeScript twin (``paths.ts defaultRoot``), whose test reads the same file.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub.settings import paths, root_migration  # noqa: E402

CASES = _hub_env.REPO / "extension" / "test" / "fixtures" / "data_root_cases.json"


class DefaultRootTable(unittest.TestCase):
    """Every row of the shared case table."""

    def test_table(self):
        rows = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
        self.assertGreaterEqual(len(rows), 10)
        for row in rows:
            with self.subTest(row["name"]):
                mounted = set(row["mounted"])
                got = paths.default_root(
                    dict(row["env"]), checkout=row["checkout"] or "",
                    saved_models=lambda row=row: row.get("saved"),
                    drive_exists=lambda d, m=mounted: d in m, windows=True)
                self.assertEqual(str(got), row["expect"])

    def test_off_windows_keeps_old_default(self):
        """No drive letters elsewhere: LOCALAPPDATA, else the home folder, as before."""
        got = paths.default_root({"LOCALAPPDATA": "/l"}, windows=False)
        self.assertEqual(got, Path("/l") / "saropa-translate")
        self.assertEqual(paths.default_root({}, windows=False), Path.home() / ".saropa-translate")

    def test_explicit_and_override_win(self):
        """A chosen folder or the override variable beats the derived default."""
        self.assertEqual(paths.hub_root("X:/mine", {}), Path("X:/mine"))
        self.assertEqual(paths.hub_root(None, {paths.SETTINGS_ENV: "Y:/env"}), Path("Y:/env"))

    def test_temp_folder_is_under_root(self):
        self.assertEqual(paths.temp_folder(Path("Z:/r")), Path("Z:/r") / "tmp")


class Migration(unittest.TestCase):
    """The move, on temp folders only."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.old, self.new = base / "old", base / "new"
        (self.old / "health" / "a").mkdir(parents=True)
        (self.old / "backups" / "p" / "s").mkdir(parents=True)
        (self.old / "keys.dpapi").write_bytes(b"secret-blob")
        (self.old / "health" / "a" / "files.json").write_bytes(b"x" * 5000)
        (self.old / "backups" / "p" / "s" / "levels.jsonl").write_bytes(b"y" * 10)

    def test_scan_changes_nothing(self):
        before = sorted(p for p in self.old.rglob("*"))
        self.assertEqual(root_migration.scan(self.old, self.new), {"files": 3, "bytes": 5000 + 10 + 11})
        self.assertEqual(sorted(self.old.rglob("*")), before)
        self.assertFalse(self.new.exists())

    def test_move_same_drive_and_idempotent(self):
        done = root_migration.migrate(self.old, self.new)
        self.assertEqual((done["moved"], done["left"]), (3, []))
        self.assertEqual((self.new / "keys.dpapi").read_bytes(), b"secret-blob")
        self.assertFalse(self.old.exists())
        # A second run finds nothing.
        again = root_migration.migrate(self.old, self.new)
        self.assertEqual((again["moved"], again["left"]), (0, []))

    def test_cross_drive_copy_then_delete(self):
        """Another drive: copy, verify size, then delete the source (rename is refused to force the copy path)."""
        with mock.patch.object(root_migration, "_same_drive", return_value=False):
            done = root_migration.migrate(self.old, self.new)
        self.assertEqual(done["moved"], 3)
        self.assertEqual(len(list(self.new.rglob("*.moving"))), 0)
        self.assertFalse(self.old.exists())

    def test_locked_file_stays_and_retries(self):
        real = os.replace
        locked = str(self.old / "keys.dpapi")

        def refuse(src, dst):
            if str(src) == locked:
                raise PermissionError("in use")
            return real(src, dst)

        with mock.patch("os.replace", side_effect=refuse):
            done = root_migration.migrate(self.old, self.new)
        self.assertEqual(done["moved"], 2)
        self.assertEqual([x["reason"] for x in done["left"]], [root_migration.LOCKED])
        # Nothing unmoved was deleted, and the folder with it stays.
        self.assertEqual((self.old / "keys.dpapi").read_bytes(), b"secret-blob")
        # The retry moves it.
        again = root_migration.migrate(self.old, self.new)
        self.assertEqual((again["moved"], again["left"]), (1, []))
        self.assertFalse(self.old.exists())

    def test_failed_copy_keeps_source_and_leaves_no_partial(self):
        with mock.patch.object(root_migration, "_same_drive", return_value=False), \
                mock.patch("shutil.copyfileobj", side_effect=OSError("disk full")):
            done = root_migration.migrate(self.old, self.new)
        self.assertEqual(done["moved"], 0)
        self.assertEqual(len(done["left"]), 3)
        self.assertEqual(len(list(self.new.rglob("*.moving"))), 0)
        self.assertEqual((self.old / "keys.dpapi").read_bytes(), b"secret-blob")

    def test_copy_that_fails_half_way_removes_only_its_own_partial(self):
        """A copy that wrote some bytes then failed removes its own *.moving, keeps the source and any unrelated file."""
        (self.new / "health" / "a").mkdir(parents=True)
        unrelated = self.new / "health" / "a" / "notes.txt"
        unrelated.write_bytes(b"mine")

        def half_then_fail(read, write, _block=None):
            # Some bytes reach the partial file before the failure, as with a drive removed mid-copy.
            write.write(b"half")
            raise OSError("drive removed")

        with mock.patch.object(root_migration, "_same_drive", return_value=False), \
                mock.patch("shutil.copyfileobj", side_effect=half_then_fail):
            done = root_migration.migrate(self.old, self.new)
        self.assertEqual(done["moved"], 0)
        self.assertEqual(list(self.new.rglob("*.moving")), [])
        self.assertEqual(unrelated.read_bytes(), b"mine")
        self.assertEqual((self.old / "health" / "a" / "files.json").read_bytes(), b"x" * 5000)
        # A retry once the fault is gone moves everything.
        with mock.patch.object(root_migration, "_same_drive", return_value=False):
            again = root_migration.migrate(self.old, self.new)
        self.assertEqual((again["moved"], again["left"]), (3, []))

    def test_short_copy_is_discarded_and_source_kept(self):
        """A copy that ends shorter than the original (no exception) is removed, never renamed into place."""
        def short(read, write, _block=None):
            write.write(b"s")

        with mock.patch.object(root_migration, "_same_drive", return_value=False), \
                mock.patch("shutil.copyfileobj", side_effect=short):
            done = root_migration.migrate(self.old, self.new)
        self.assertEqual(done["moved"], 0)
        self.assertEqual(list(self.new.rglob("*.moving")), [])
        self.assertFalse((self.new / "keys.dpapi").exists())
        self.assertEqual((self.old / "keys.dpapi").read_bytes(), b"secret-blob")

    def test_never_overwrites_a_different_file(self):
        (self.new).mkdir()
        (self.new / "keys.dpapi").write_bytes(b"newer")
        done = root_migration.migrate(self.old, self.new)
        self.assertEqual([x["reason"] for x in done["left"]], [root_migration.CONFLICT])
        self.assertEqual((self.new / "keys.dpapi").read_bytes(), b"newer")
        self.assertEqual((self.old / "keys.dpapi").read_bytes(), b"secret-blob")

    def test_same_or_nested_target_does_nothing(self):
        self.assertEqual(root_migration.migrate(self.old, self.old)["moved"], 0)
        self.assertEqual(root_migration.migrate(self.old, self.old / "inner")["moved"], 0)
        self.assertTrue((self.old / "keys.dpapi").exists())


if __name__ == "__main__":
    unittest.main()
