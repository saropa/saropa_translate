"""Backup retention: keep the newest N backups per project, remove the older ones (owner ruling).

Every backup folder lives in a temporary directory; the real backup folder is never read or changed.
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

from hub.write import backup_retention as retention  # noqa: E402
from hub.write.backup import MANIFEST, RunBackup  # noqa: E402


def _make(root: Path, project: str, name: str, age: int, files: int = 2) -> Path:
    """One backup folder with a manifest and *files* copies; *age* orders them (higher is newer)."""
    folder = root / project / name
    (folder / "sub").mkdir(parents=True)
    for i in range(files):
        (folder / "sub" / f"f{i}.txt").write_text("x" * 100, encoding="utf-8")
    (folder / MANIFEST).write_text(json.dumps({"saved": [], "absent": []}), encoding="utf-8")
    # The pass orders by manifest time, so the test sets it exactly.
    os.utime(folder / MANIFEST, (1_000_000 + age, 1_000_000 + age))
    return folder


def _name(n: int) -> str:
    """A run id in the tool's own naming pattern."""
    return f"projconf-save-20260101T0000{n:02d}Z-{n:08x}"


class PruneTests(unittest.TestCase):
    """The pass itself."""

    def setUp(self) -> None:
        """A temporary backup root."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "backups"

    def test_keeps_newest_and_removes_older_with_sizes(self) -> None:
        """Seven backups, keep 5: the two oldest go and their bytes are counted."""
        for n in range(7):
            _make(self.root, "proj", _name(n), n)
        result = retention.prune_project(self.root, "proj", 5)
        self.assertEqual(result.removed, [_name(1), _name(0)])
        self.assertEqual(result.kept, [_name(n) for n in (6, 5, 4, 3, 2)])
        self.assertEqual(sorted(p.name for p in (self.root / "proj").iterdir()), sorted(_name(n) for n in range(2, 7)))
        # Two folders of two 100-byte files and one manifest each.
        self.assertEqual(result.freed_bytes, 2 * (200 + len(json.dumps({"saved": [], "absent": []}))))

    def test_preview_removes_nothing(self) -> None:
        """Without apply the pass only reports."""
        for n in range(4):
            _make(self.root, "proj", _name(n), n)
        result = retention.prune_project(self.root, "proj", 2, apply=False)
        self.assertEqual(len(result.removed), 2)
        self.assertEqual(len(list((self.root / "proj").iterdir())), 4)
        self.assertEqual(result.freed_bytes, 0)

    def test_minimum_is_one_and_newest_always_stays(self) -> None:
        """A keep of 0 or less is read as 1: the newest backup is never removed."""
        for n in range(3):
            _make(self.root, "proj", _name(n), n)
        result = retention.prune_project(self.root, "proj", 0)
        self.assertEqual(result.kept, [_name(2)])
        self.assertTrue((self.root / "proj" / _name(2)).is_dir())

    def test_protected_run_stays_whatever_its_age(self) -> None:
        """A backup an Undo points to is kept beyond the newest N."""
        for n in range(5):
            _make(self.root, "proj", _name(n), n)
        result = retention.prune_project(self.root, "proj", 1, frozenset({_name(0)}))
        self.assertIn(_name(0), result.kept)
        self.assertEqual(sorted(result.removed), sorted([_name(1), _name(2), _name(3)]))

    def test_only_the_tools_own_folders_are_removed(self) -> None:
        """Foreign folders, files, a folder without a manifest and a bad name are left exactly as they are."""
        for n in range(3):
            _make(self.root, "proj", _name(n), n)
        project = self.root / "proj"
        (project / "my-notes").mkdir()
        (project / "my-notes" / "keep.txt").write_text("mine", encoding="utf-8")
        (project / "stray.txt").write_text("mine", encoding="utf-8")
        # Right name, but no manifest: not a finished backup, so not ours to remove.
        (project / "run-20260101T000001Z-aaaaaaaa").mkdir()
        retention.prune_project(self.root, "proj", 1)
        self.assertTrue((project / "my-notes" / "keep.txt").is_file())
        self.assertTrue((project / "stray.txt").is_file())
        self.assertTrue((project / "run-20260101T000001Z-aaaaaaaa").is_dir())

    def test_each_backup_type_keeps_its_own_newest(self) -> None:
        """Owner ruling: the limit is per project AND per type; levels and always-remove runs are covered."""
        # Seven settings saves, four levels runs (named from an action id, no time) and four always-remove runs.
        for n in range(7):
            _make(self.root, "proj", _name(n), n)
        for n in range(4):
            _make(self.root, "proj", f"levels-clear-{n:012x}", n)
            _make(self.root, "proj", f"always-remove-{n:012x}", n)
        # A newer run of another type must not push the only recent settings save out.
        result = retention.prune_project(self.root, "proj", 2)
        self.assertEqual(result.types["projconf-save"], {"kept": 2, "removed": 5})
        self.assertEqual(result.types["levels"], {"kept": 2, "removed": 2})
        self.assertEqual(result.types["always-remove"], {"kept": 2, "removed": 2})
        left = sorted(p.name for p in (self.root / "proj").iterdir())
        self.assertEqual(left, sorted([_name(6), _name(5), "levels-clear-000000000003", "levels-clear-000000000002",
                                       "always-remove-000000000003", "always-remove-000000000002"]))

    def test_backup_type_reads_only_the_tools_names(self) -> None:
        """Names the tool makes give a type; anything else gives None and is never removed."""
        self.assertEqual(retention.backup_type(_name(1)), "projconf-save")
        self.assertEqual(retention.backup_type("issue-fix-20260101T000000Z-0000000a"), "issue-fix")
        self.assertEqual(retention.backup_type("levels-reject-0123456789ab"), "levels")
        self.assertEqual(retention.backup_type("always-remove-0123456789ab"), "always-remove")
        for other in ("levels-clear-xyz", "my-notes", "levels-0123456789ab", "always-remove-0123"):
            self.assertIsNone(retention.backup_type(other))

    def test_locked_file_is_skipped_and_named(self) -> None:
        """A file that cannot be removed stays; the backup is reported with the path and its manifest remains."""
        for n in range(3):
            _make(self.root, "proj", _name(n), n)
        stuck = self.root / "proj" / _name(0) / "sub" / "f0.txt"
        real_unlink = Path.unlink

        def unlink(path: Path, *a, **k):
            """Pretend one file is open in another program."""
            if path == stuck:
                raise PermissionError(13, "The process cannot access the file")
            return real_unlink(path, *a, **k)

        with mock.patch.object(Path, "unlink", unlink):
            result = retention.prune_project(self.root, "proj", 1)
        self.assertEqual(result.removed, [_name(1)])
        self.assertEqual([s["path"] for s in result.skipped], [str(stuck)])
        self.assertTrue((self.root / "proj" / _name(0) / MANIFEST).is_file())
        self.assertIn(_name(0), result.kept)

    def test_prune_all_walks_every_project(self) -> None:
        """Each project keeps its own newest N."""
        for project in ("a", "b"):
            for n in range(3):
                _make(self.root, project, _name(n), n)
        results = retention.prune_all(self.root, 2)
        self.assertEqual([(r.project, len(r.removed)) for r in results], [("a", 1), ("b", 1)])

    def test_clamp_keep(self) -> None:
        """Bad values never mean "remove everything"."""
        self.assertEqual(retention.clamp_keep(0), 1)
        self.assertEqual(retention.clamp_keep(-4), 1)
        self.assertEqual(retention.clamp_keep(True), retention.DEFAULT_KEEP)
        self.assertEqual(retention.clamp_keep("3"), retention.DEFAULT_KEEP)
        self.assertEqual(retention.clamp_keep(7), 7)

    def test_configured_keep_reads_the_saved_setting(self) -> None:
        """The saved number is read; a missing or damaged file gives the default."""
        from hub.settings import paths
        hub = Path(self._tmp.name)
        self.assertEqual(retention.configured_keep(hub), retention.DEFAULT_KEEP)
        file = paths.shared_file(hub)
        file.parent.mkdir(parents=True)
        file.write_text(json.dumps({"shared": {"backups": {"keep": 8}}}), encoding="utf-8")
        self.assertEqual(retention.configured_keep(hub), 8)
        file.write_text("{ not json", encoding="utf-8")
        self.assertEqual(retention.configured_keep(hub), retention.DEFAULT_KEEP)


class AfterBackupTests(unittest.TestCase):
    """The hook that runs when a backup is made."""

    def setUp(self) -> None:
        """A temporary data root standing in for the tool's own backup folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "backups"
        for n in range(8):
            _make(self.root, "proj", _name(n), n)

    def test_prunes_only_the_tools_own_backup_folder(self) -> None:
        """A backup under any other root is never pruned behind the caller's back."""
        other = Path(self._tmp.name) / "elsewhere"
        with mock.patch.object(retention, "default_root", return_value=self.root):
            self.assertIsNone(retention.after_backup(other, "proj", _name(7)))
            self.assertEqual(len(list((self.root / "proj").iterdir())), 8)
            result = retention.after_backup(self.root, "proj", _name(7))
        self.assertEqual(len(result.removed), 3)
        self.assertEqual(len(list((self.root / "proj").iterdir())), retention.DEFAULT_KEEP)

    def test_a_failed_pass_never_raises(self) -> None:
        """The write the backup protects must go on whatever the clean-up does."""
        with mock.patch.object(retention, "default_root", side_effect=RuntimeError("boom")):
            self.assertIsNone(retention.after_backup(self.root, "proj", _name(7)))

    def test_making_a_backup_triggers_the_pass(self) -> None:
        """RunBackup.ensure calls the hook once, when the first manifest is written."""
        project = Path(self._tmp.name) / "p"
        project.mkdir()
        (project / "a.txt").write_text("a", encoding="utf-8")
        run = RunBackup(self.root, "proj", "run-20260101T000099Z-0000ffff")
        with mock.patch.object(retention, "after_backup") as hook:
            run.ensure(project, "a.txt")
            run.ensure(project, "a.txt")
        hook.assert_called_once()


if __name__ == "__main__":
    unittest.main()
