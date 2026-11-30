"""Cache and provenance loads must fail loudly, never start empty (WS14 task 1).

Hazard H2 (``docs/HAZARDS_AND_SAFETY.md``) and
``plans/history/2026.11/2026.11.29/infra_cache_load_error_returns_empty_then_overwrites.md``: the loads used
to swallow read and JSON errors and return an empty dict, and the next save
replaced the file on disk with it. These tests put a damaged file in an isolated
cache folder and check three things: the load raises, a later save refuses to
write, and the original bytes are unchanged. They also pin the backup that every
save now writes first (invariant 4).

Nothing here touches a real cache: ``_isolation`` points the cache folder at a
temporary directory for the whole process, and each test redirects the module's
paths to its own throwaway folder as ``test_parallel_prefetch.py`` does.
"""

from __future__ import annotations

# Process-wide cache isolation; must precede every pipeline import.
import _isolation  # noqa: F401

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import bad_translations  # noqa: E402 - path injected above
import mt_fallback as m  # noqa: E402 - path injected above

# Damaged contents a cache file can hold after a crash, a sync conflict or a
# hand edit. Each must be refused; none of them means "no entries".
_DAMAGED = {
    "truncated_json": b'{"ar\\u241fHello": "\xd9\x85\xd8\xb1',
    "invalid_utf8": b'{"k": "\xff\xfe"}',
    "json_list": b'["not", "an", "object"]',
    "empty_file": b"",
}


class _IsolatedPaths(unittest.TestCase):
    """Redirect the cache, provenance and unreadable-path state per test."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        # Registered first so it runs last, after the patches are undone.
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.cache_path = self.dir / "mt_strings.json"
        self.prov_path = self.dir / "mt_provenance.json"
        for name, value in (
            ("_CACHE_DIR", self.dir),
            ("_CACHE_PATH", self.cache_path),
            ("_PROVENANCE_PATH", self.prov_path),
            # Fresh module state so one test's failed load cannot leak into another.
            ("_provenance", {}),
            ("_unreadable_paths", set()),
        ):
            patcher = mock.patch.object(m, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)


class TestCacheLoadRefusesDamage(_IsolatedPaths):
    def test_absent_file_loads_empty(self) -> None:
        # The only case where empty is correct: a first run with no cache yet.
        self.assertEqual(m.load_mt_cache(), {})
        m.load_provenance()
        self.assertEqual(m._provenance, {})

    def test_damaged_cache_raises_and_is_not_overwritten(self) -> None:
        for label, data in _DAMAGED.items():
            with self.subTest(label=label):
                self.cache_path.write_bytes(data)
                with self.assertRaises(m.CacheLoadError):
                    m.load_mt_cache()
                # A caller that swallowed the error and saved anyway is blocked.
                with self.assertRaises(m.CacheLoadError):
                    m.save_mt_cache({"x": "y"})
                self.assertEqual(self.cache_path.read_bytes(), data)
                # No backup is written either: the save stopped before it.
                self.assertFalse((self.dir / "mt_strings.json.bak").exists())

    def test_damaged_provenance_raises_and_is_not_overwritten(self) -> None:
        for label, data in _DAMAGED.items():
            with self.subTest(label=label):
                self.prov_path.write_bytes(data)
                with self.assertRaises(m.CacheLoadError):
                    m.load_provenance()
                with self.assertRaises(m.CacheLoadError):
                    m.save_provenance()
                self.assertEqual(self.prov_path.read_bytes(), data)

    def test_read_error_raises(self) -> None:
        # An OSError on read (file locked by another process on Windows, a
        # permission change) is not "no cache" either.
        self.cache_path.write_text('{"a": "b"}', encoding="utf-8")
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("locked")):
            with self.assertRaises(m.CacheLoadError):
                m.load_mt_cache()
        with self.assertRaises(m.CacheLoadError):
            m.save_mt_cache({})
        self.assertEqual(self.cache_path.read_text(encoding="utf-8"), '{"a": "b"}')

    def test_successful_reload_lifts_the_save_block(self) -> None:
        # Once the owner restores the file, the next load succeeds and saving
        # works again; the block is tied to the failed load, not permanent.
        self.cache_path.write_bytes(b"{broken")
        with self.assertRaises(m.CacheLoadError):
            m.load_mt_cache()
        self.cache_path.write_text('{"a": "b"}', encoding="utf-8")
        self.assertEqual(m.load_mt_cache(), {"a": "b"})
        m.save_mt_cache({"a": "c"})
        self.assertIn('"c"', self.cache_path.read_text(encoding="utf-8"))

    def test_one_file_failing_does_not_block_the_other(self) -> None:
        # The two loads are independent; only the damaged file is guarded.
        self.prov_path.write_bytes(b"{broken")
        with self.assertRaises(m.CacheLoadError):
            m.load_provenance()
        m.save_mt_cache({"a": "b"})
        self.assertTrue(self.cache_path.is_file())


class TestSaveWritesBackupFirst(_IsolatedPaths):
    def test_save_keeps_previous_content_as_bak(self) -> None:
        m.save_mt_cache({"a": "1"})
        first = self.cache_path.read_bytes()
        # The first save has nothing to back up.
        self.assertFalse((self.dir / "mt_strings.json.bak").exists())
        m.save_mt_cache({"a": "2"})
        self.assertEqual((self.dir / "mt_strings.json.bak").read_bytes(), first)
        self.assertEqual(m.load_mt_cache(), {"a": "2"})

    def test_provenance_save_keeps_bak(self) -> None:
        m._provenance["k"] = "manual"
        m.save_provenance()
        first = self.prov_path.read_bytes()
        m._provenance["k"] = "qwen"
        m.save_provenance()
        self.assertEqual((self.dir / "mt_provenance.json.bak").read_bytes(), first)

    def test_failed_backup_aborts_the_save(self) -> None:
        # Without the backup the save would break invariant 4, so it must stop
        # and leave both the file and the old backup as they were.
        m.save_mt_cache({"a": "1"})
        before = self.cache_path.read_bytes()
        with mock.patch.object(m.shutil, "copyfileobj", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                m.save_mt_cache({"a": "2"})
        self.assertEqual(self.cache_path.read_bytes(), before)
        # No temp files are left behind in the cache folder.
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["mt_strings.json"])


class TestPurgeKeepsTheGoodBackup(_IsolatedPaths):
    """``bad_translations.py --purge`` must leave the backup to the save.

    It used to copy the cache over ``mt_strings.json.bak`` before loading it, so
    a damaged cache replaced the only good backup, the one the load error then
    told the owner to restore from.
    """

    def _purge(self, findings: dict) -> None:
        # The shipped-catalog scan is stubbed: only the cache half of --purge is
        # under test. The target is a throwaway folder and --out "" writes no
        # candidates file, so nothing outside this test's folder is touched.
        with mock.patch.object(bad_translations, "scan_shipped", return_value=findings),                 contextlib.redirect_stdout(io.StringIO()):
            bad_translations.main(["--purge", "--ext", str(self.dir), "--out", ""])

    def test_damaged_cache_leaves_the_backup_alone(self) -> None:
        backup = self.dir / "mt_strings.json.bak"
        for label, data in _DAMAGED.items():
            with self.subTest(label=label):
                self.cache_path.write_bytes(data)
                backup.write_bytes(b'{"good": "backup"}')
                with self.assertRaises(m.CacheLoadError):
                    self._purge({})
                self.assertEqual(backup.read_bytes(), b'{"good": "backup"}')
                self.assertEqual(self.cache_path.read_bytes(), data)

    def test_damaged_provenance_writes_nothing(self) -> None:
        # The cache loads but its provenance does not: the run stops before any
        # save, so there is no reason to touch either backup.
        backup = self.dir / "mt_strings.json.bak"
        self.cache_path.write_text('{"a": "b"}', encoding="utf-8")
        backup.write_bytes(b'{"older": "backup"}')
        self.prov_path.write_bytes(b"{broken")
        with self.assertRaises(m.CacheLoadError):
            self._purge({})
        self.assertEqual(backup.read_bytes(), b'{"older": "backup"}')

    def test_purge_backs_up_both_files_through_the_save(self) -> None:
        # With the extra copy gone, the saves alone must still keep the pre-purge
        # content of both files that --purge writes.
        key = m._cache_key("de", "Refresh", "qwen")
        self.cache_path.write_text(json.dumps({key: "ZZ0ZZ"}), encoding="utf-8")
        self.prov_path.write_text(json.dumps({key: "qwen"}), encoding="utf-8")
        cache_before = self.cache_path.read_bytes()
        prov_before = self.prov_path.read_bytes()
        # A leaked sentinel is a HARD flag, so this entry is purged.
        self._purge({"de": [{"severity": "hard", "en": "Refresh"}]})
        self.assertEqual(m.load_mt_cache(), {})
        self.assertEqual((self.dir / "mt_strings.json.bak").read_bytes(), cache_before)
        self.assertEqual((self.dir / "mt_provenance.json.bak").read_bytes(), prov_before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
