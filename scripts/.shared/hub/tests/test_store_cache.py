"""The per-project stores load their file once, and never answer from data a write has replaced."""
from __future__ import annotations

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

from hub.memory import KnownBadStore, LevelStore, ProtectedStore  # noqa: E402
from hub.memory import _jsonl  # noqa: E402
from hub.memory._common import StringId  # noqa: E402

SID = StringId("l10n/de.json", "k", "de")
OTHER = StringId("l10n/de.json", "other", "de")


class StoreCacheTests(unittest.TestCase):
    """Two instances on one file stand for two writers (another process is the same to the reader)."""

    def setUp(self):
        """A temp project folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        """Remove it."""
        self._tmp.cleanup()

    def counting(self):
        """Patch the file reader with a call counter."""
        # _read_bytes is the one place a store file is read.
        return mock.patch.object(_jsonl, "_read_bytes", wraps=_jsonl._read_bytes)

    def test_many_queries_read_once(self):
        """The gate asks per string; the file is read once per store, not once per question."""
        ProtectedStore.for_project(self.root).protect(SID, "v", "manual", "owner")
        KnownBadStore.for_project(self.root).reject(SID, "bad", "r", "owner")
        LevelStore.for_project(self.root).transition(SID, "write", "engine", "m")
        stores = (ProtectedStore.for_project(self.root), KnownBadStore.for_project(self.root),
                  LevelStore.for_project(self.root))
        protected, known_bad, levels = stores
        with self.counting() as reads:
            for _ in range(50):
                self.assertEqual(protected.protection(SID).value, "v")
                self.assertEqual(protected.accepted_findings(SID, "v"), frozenset())
                self.assertIsNone(protected.protection(OTHER))
                self.assertEqual(known_bad.values_for(SID), {"bad"})
                self.assertEqual(levels.level(SID), "translated")
        self.assertEqual(reads.call_count, 3)

    def test_missing_file_then_created_by_another_writer(self):
        """An empty answer is not remembered once the file exists."""
        mine = ProtectedStore.for_project(self.root)
        self.assertIsNone(mine.protection(SID))
        ProtectedStore.for_project(self.root).protect(SID, "v", "manual", "owner")
        self.assertEqual(mine.protection(SID).value, "v")

    def test_writes_are_seen_by_own_and_other_instances(self):
        """Own appends and another writer's appends both show on the next query."""
        mine, theirs = ProtectedStore.for_project(self.root), ProtectedStore.for_project(self.root)
        mine.protect(SID, "one", "manual", "owner")
        self.assertEqual(mine.protection(SID).value, "one")
        theirs.protect(SID, "two", "manual", "owner")
        self.assertEqual(mine.protection(SID).value, "two")
        mine.release(SID, "owner", "r")
        self.assertIsNone(mine.protection(SID))

        bad = KnownBadStore.for_project(self.root)
        self.assertEqual(bad.values_for(SID), frozenset())
        KnownBadStore.for_project(self.root).reject(SID, "x", "r", "owner")
        self.assertEqual(bad.values_for(SID), {"x"})
        bad.withdraw(SID, "x", "r", "owner")
        self.assertEqual(bad.values_for(SID), frozenset())

        levels = LevelStore.for_project(self.root)
        self.assertEqual(levels.level(SID), "missing")
        LevelStore.for_project(self.root).transition(SID, "write", "engine", "m")
        self.assertEqual(levels.level(SID), "translated")
        levels.transition(SID, "block", "owner", "o", reason="r")
        self.assertEqual(levels.level(SID), "blocked")

    def test_replaced_file_with_same_size_and_time_is_reread(self):
        """An atomic replace (git checkout, editor save) that keeps size and mtime is still noticed."""
        store = ProtectedStore.for_project(self.root)
        store.protect(SID, "aaa", "manual", "owner")
        self.assertEqual(store.protection(SID).value, "aaa")
        before = store.path.stat()
        swap = store.path.with_suffix(".new")
        swap.write_bytes(store.path.read_bytes().replace(b'"value":"aaa"', b'"value":"bbb"'))
        os.utime(swap, ns=(before.st_atime_ns, before.st_mtime_ns))
        os.replace(swap, store.path)
        self.assertEqual(store.protection(SID).value, "bbb")

    def test_damage_after_load_is_loud(self):
        """A file damaged after the first read stops the next query instead of using old data."""
        store = ProtectedStore.for_project(self.root)
        store.protect(SID, "v", "manual", "owner")
        store.protection(SID)
        with store.path.open("ab") as handle:
            handle.write(b"{broken\n")
        for _ in range(2):
            with self.assertRaises(_jsonl.StoreReadError):
                store.protection(SID)

    def test_returned_records_cannot_change_the_cache(self):
        """A caller editing a returned record must not alter later answers."""
        store = ProtectedStore.for_project(self.root)
        store.protect(SID, "v", "manual", "owner")
        store.records()[0]["value"] = "edited"
        self.assertEqual(store.protection(SID).value, "v")


if __name__ == "__main__":
    unittest.main()
