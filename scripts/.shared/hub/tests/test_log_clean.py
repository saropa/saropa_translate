"""``hub.engines.log_clean``: which logs go, which stay, and that nothing outside ``*.log`` is touched.

Everything runs on temp folders; no Ollama folder, model or translation is touched (isolation import comes first).
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.engines import log_clean  # noqa: E402


def _make(folder: Path, name: str, size: int, age: int) -> Path:
    """A file of *size* bytes whose modification time is *age* seconds in the past (bigger age = older)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(b"x" * size)
    stamp = 1_700_000_000 - age
    os.utime(path, (stamp, stamp))
    return path


class LogFolderTests(unittest.TestCase):
    def test_ollama_folder_listed_once_when_redirected_into_tool_logs(self):
        root = Path("C:/hub")
        both = log_clean.log_folders(root, Path("C:/Ollama"))
        self.assertEqual([f["id"] for f in both], ["hub_logs", "ollama_logs"])
        # After the redirect Ollama's logs are inside the tool's folder: one folder, not two.
        same = log_clean.log_folders(root, root / "logs" / "ollama")
        self.assertEqual([f["id"] for f in same], ["hub_logs"])
        self.assertEqual([f["id"] for f in log_clean.log_folders(root, None)], ["hub_logs"])


class CleanTests(unittest.TestCase):
    def test_keeps_newest_per_folder_and_only_deletes_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub, oll = Path(tmp) / "hub" / "logs", Path(tmp) / "ollama"
            newest_h = _make(hub, "today.log", 10, 0)
            old_h = _make(hub / "proj", "old.log", 100, 500)
            other = _make(hub, "notes.txt", 7, 900)
            newest_o = _make(oll, "server.log", 20, 0)
            rotated = _make(oll, "server-1.log", 200, 300)
            db = _make(oll, "db.sqlite", 50, 900)
            nested = _make(oll / "sub", "x.log", 30, 900)  # Ollama's folder is searched at its top level only
            specs = [{"id": "hub_logs", "path": hub, "recursive": True}, {"id": "ollama_logs", "path": oll, "recursive": False}]
            preview = log_clean.clean(specs, lambda _p: False, dry_run=True)
            self.assertEqual(preview["removable_count"], 2)
            self.assertEqual(preview["removable_bytes"], 300)
            self.assertTrue(old_h.exists() and rotated.exists())  # a dry run deletes nothing
            done = log_clean.clean(specs, lambda _p: False, dry_run=False)
            self.assertEqual(done["freed_bytes"], 300)
            self.assertFalse(old_h.exists() or rotated.exists())
            for kept in (newest_h, newest_o, other, db, nested, hub, oll):
                self.assertTrue(kept.exists(), kept)
            self.assertEqual(sum(f["size_after_bytes"] for f in done["folders"]), 30)

    def test_locked_file_is_skipped_and_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp) / "logs"
            _make(hub, "new.log", 1, 0)
            held = _make(hub, "held.log", 5, 100)
            free = _make(hub, "free.log", 6, 200)
            done = log_clean.clean([{"id": "hub_logs", "path": hub, "recursive": True}], lambda p: p == held, dry_run=False)
            self.assertTrue(held.exists())
            self.assertFalse(free.exists())
            self.assertEqual([r["path"] for r in done["folders"][0]["in_use"]], [str(held)])
            self.assertEqual(done["freed_bytes"], 6)

    def test_missing_folder_and_single_log_do_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = Path(tmp) / "logs"
            only = _make(one, "a.log", 3, 0)
            specs = [{"id": "hub_logs", "path": one, "recursive": True},
                     {"id": "ollama_logs", "path": Path(tmp) / "absent", "recursive": False}]
            done = log_clean.clean(specs, lambda _p: False, dry_run=False)
            self.assertEqual(done["freed_bytes"], 0)
            self.assertTrue(only.exists())

    def test_too_many_entries_deletes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp) / "logs"
            _make(hub, "a.log", 1, 0)
            _make(hub, "b.log", 1, 10)
            old, log_clean.MAX_ENTRIES = log_clean.MAX_ENTRIES, 1
            try:
                done = log_clean.clean([{"id": "hub_logs", "path": hub, "recursive": True}], lambda _p: False, dry_run=False)
            finally:
                log_clean.MAX_ENTRIES = old
            self.assertTrue(done["folders"][0]["too_many"])
            self.assertEqual(len(list(hub.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
