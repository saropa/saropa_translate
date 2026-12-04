"""Cache save when another program holds the cache file (Windows sharing violation).

Why: bug infra_i18n_cache_save_raw_error_when_file_held. ``os.replace``
raised a raw ``PermissionError`` at once, naming only the temp file. The save
now retries like the hub write path and then fails with a message that names
the held file; the cache, its backup and the folder stay clean. The same holds
for a cache that cannot be read for its backup, and callers report the failure
without a traceback or losing translations still in memory.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Process-wide cache isolation; must precede every pipeline import.
import _isolation  # noqa: E402,F401
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import mt_fallback as m  # noqa: E402
import bad_translations  # noqa: E402
import generate_locales  # noqa: E402
import project_mode  # noqa: E402

# The folder contents after any save of an existing cache: no temp file.
_CLEAN = ["cache.json", "cache.json.bak"]


class _TempCache(unittest.TestCase):
    """A temp cache file with old content, and a recording stand-in for the wait."""

    def setUp(self) -> None:
        """Everything lives inside one temp folder."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cache = self.folder / "cache.json"
        self.cache.write_text(json.dumps({"k": "old"}), encoding="utf-8")
        self.waits: list[float] = []
        # No test waits for real; the list shows how often a retry happened.
        patcher = mock.patch.object(m, "_SLEEP", self.waits.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def names(self) -> list[str]:
        """File names in the temp folder, to show nothing was left behind."""
        return sorted(p.name for p in self.folder.iterdir())

    def content(self, name: str = "cache.json") -> dict:
        """Parsed JSON of one file in the temp folder."""
        return json.loads((self.folder / name).read_text(encoding="utf-8"))

    def save(self) -> None:
        """Save new content over the temp cache."""
        m._stream_dict_to_json(self.cache, {"k": "new"})


class HeldCacheFile(_TempCache):
    """A replace that raises PermissionError (a held target) a few times, or always."""

    def hold_replace(self, times: int, name: str = "cache.json") -> None:
        """Make a replace onto *name* fail *times* times, then really replace."""
        left = [times]
        target = str(self.folder / name)

        def replace(src: str, dst: str) -> None:
            # Only the named file is held; every other replace goes through.
            if dst == target and left[0] > 0:
                left[0] -= 1
                raise PermissionError(5, "Access is denied", src)
            os.replace(src, dst)

        patcher = mock.patch.object(m, "_REPLACE", replace)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_brief_hold_is_retried(self) -> None:
        """A watcher's brief open: the save waits and succeeds."""
        self.hold_replace(2)
        self.save()
        self.assertEqual(self.content(), {"k": "new"})
        self.assertEqual(len(self.waits), 2)
        self.assertEqual(self.names(), _CLEAN)

    def test_long_hold_names_the_file(self) -> None:
        """A file held for good: a clear error naming the cache file; nothing changes or is left."""
        self.hold_replace(1000)
        with self.assertRaises(OSError) as caught:
            self.save()
        text = str(caught.exception)
        self.assertIn(f"cannot replace {self.cache}", text)
        self.assertIn("held open by another program", text)
        self.assertEqual(self.content(), {"k": "old"})
        self.assertEqual(self.content("cache.json.bak"), {"k": "old"})
        self.assertEqual(self.names(), _CLEAN)

    def test_held_backup_stops_the_save(self) -> None:
        """The backup replace is the other call: it names the .bak, and the cache is not touched."""
        # An earlier backup exists, so the test can show it survives unchanged.
        (self.folder / "cache.json.bak").write_text(json.dumps({"k": "older"}), encoding="utf-8")
        self.hold_replace(1000, "cache.json.bak")
        with self.assertRaises(OSError) as caught:
            self.save()
        self.assertIn(str(self.folder / "cache.json.bak"), str(caught.exception))
        self.assertEqual(self.content(), {"k": "old"})
        self.assertEqual(self.content("cache.json.bak"), {"k": "older"})
        self.assertEqual(self.names(), _CLEAN)


class UnreadableCacheFile(_TempCache):
    """The cache cannot be read for its backup copy (no read sharing, or a byte-range lock)."""

    def hold_read(self, times: int) -> None:
        """Make the copy fail *times* times after writing part of it, then copy normally."""
        left = [times]
        real = m.shutil.copyfileobj

        def copy(src, out) -> None:
            if left[0] > 0:
                left[0] -= 1
                # A partial copy first: a retry must not append to it.
                out.write(b"partial")
                raise PermissionError(13, "Permission denied")
            real(src, out)

        patcher = mock.patch.object(m.shutil, "copyfileobj", copy)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_brief_read_hold_is_retried(self) -> None:
        """The save succeeds and the backup holds exactly the old content."""
        self.hold_read(2)
        self.save()
        self.assertEqual(self.content(), {"k": "new"})
        self.assertEqual(self.content("cache.json.bak"), {"k": "old"})
        self.assertEqual(len(self.waits), 2)
        self.assertEqual(self.names(), _CLEAN)

    def test_long_read_hold_names_the_file(self) -> None:
        """The error names the cache and says it could not be read; nothing is written."""
        self.hold_read(1000)
        with self.assertRaises(OSError) as caught:
            self.save()
        self.assertIn(f"cannot read {self.cache}", str(caught.exception))
        self.assertIn("held open by another program", str(caught.exception))
        self.assertEqual(self.content(), {"k": "old"})
        # No backup existed and none is left half-made.
        self.assertEqual(self.names(), ["cache.json"])


class HeldAtLoad(_TempCache):
    """The cache cannot be read when it is loaded."""

    def setUp(self) -> None:
        """Forget any failed-load mark, so tests do not leak into each other."""
        super().setUp()
        self.addCleanup(m._unreadable_paths.discard, self.cache)

    def read_failing(self, times: int, error: OSError):
        """Patch reads to raise *error* *times* times, then read normally."""
        left = [times]
        real = Path.read_text

        def read_text(path: Path, *args, **kwargs) -> str:
            if path == self.cache and left[0] > 0:
                left[0] -= 1
                raise error
            return real(path, *args, **kwargs)

        return mock.patch.object(Path, "read_text", read_text)

    def test_brief_hold_is_retried(self) -> None:
        """The load waits, then returns the stored entries and leaves saving open."""
        with self.read_failing(2, PermissionError(13, "Permission denied")):
            self.assertEqual(m._read_json_object(self.cache), {"k": "old"})
        self.assertEqual(len(self.waits), 2)
        self.assertNotIn(self.cache, m._unreadable_paths)

    def test_long_hold_gives_no_restore_advice(self) -> None:
        """Held or blocked for good: the run stops, names the file, and the save stays blocked."""
        with self.read_failing(1000, PermissionError(13, "Permission denied")):
            with self.assertRaises(m.CacheLoadError) as caught:
                m._read_json_object(self.cache)
        text = str(caught.exception)
        self.assertIn(f"cannot read {self.cache}", text)
        self.assertIn("close it and run again", text)
        # Nothing that would make the owner throw a sound cache away.
        for advice in (".bak", "Restore", "move it aside"):
            self.assertNotIn(advice, text)
        with self.assertRaises(m.CacheLoadError):
            self.save()
        self.assertEqual(self.content(), {"k": "old"})
        self.assertEqual(self.names(), ["cache.json"])

    def test_other_read_error_gives_no_restore_advice(self) -> None:
        """An I/O error is not damaged content either; it is not retried."""
        with self.read_failing(1000, OSError(5, "I/O error")):
            with self.assertRaises(m.CacheLoadError) as caught:
                m._read_json_object(self.cache)
        self.assertNotIn(".bak", str(caught.exception))
        self.assertEqual(self.waits, [])

    def test_damaged_content_still_advises_restore(self) -> None:
        """Corrupt JSON keeps the restore advice, without any retry."""
        self.cache.write_bytes(b"{broken")
        with self.assertRaises(m.CacheLoadError) as caught:
            m._read_json_object(self.cache)
        self.assertIn("Restore it from cache.json.bak or move it aside", str(caught.exception))
        self.assertEqual(self.waits, [])


class CallersOfTheSave(unittest.TestCase):
    """What each caller does when the save raises."""

    def test_failed_checkpoint_does_not_abort_the_run(self) -> None:
        """Serial and parallel: every string is still translated and kept in memory."""
        for workers in (1, 2):
            with self.subTest(workers=workers):
                cache: dict[str, str] = {}
                err = io.StringIO()
                # The engine is faked, so no model or network is used.
                with mock.patch.object(m, "_mt_env_enabled", return_value=True), \
                        mock.patch.object(m, "_primary_engine", return_value="qwen"), \
                        mock.patch.object(m, "_qwen_fetch", side_effect=lambda loc, t: f"T[{t}]"), \
                        mock.patch.object(m, "_cache_value_is_clean", return_value=True), \
                        mock.patch.object(m, "cache_lookup_any", return_value=(None, None)), \
                        mock.patch.object(m, "_prefetch_workers", return_value=workers), \
                        mock.patch.object(m, "_CHECKPOINT_EVERY", 2), \
                        mock.patch.object(m, "save_mt_cache", side_effect=OSError("cannot replace X")), \
                        contextlib.redirect_stderr(err):
                    m.prefetch_machine_translations(
                        "bn", [f"w{i}" for i in range(6)], cache=cache, dict_table={})
                self.assertEqual(len(cache), 6)
                self.assertIn("checkpoint not saved: cannot replace X", err.getvalue())

    def test_checkpoint_still_stops_on_unread_cache(self) -> None:
        """The refusal to overwrite an unread file is not swallowed."""
        def refuse() -> None:
            raise m.CacheLoadError("not loaded")

        with self.assertRaises(m.CacheLoadError):
            m._checkpoint(refuse)

    def test_generator_exits_with_a_message(self) -> None:
        """generate_locales: text on exit, not a traceback."""
        with mock.patch.object(generate_locales, "save_mt_cache", side_effect=OSError("cannot replace X")):
            with self.assertRaises(SystemExit) as caught:
                generate_locales._save_run_state({})
        self.assertIn("cannot replace X", str(caught.exception.code))
        self.assertIn("is not on disk", str(caught.exception.code))

    def test_project_purge_reports_the_held_file(self) -> None:
        """bad_translations --project --purge: one message on stderr and a failure code."""
        judged = bad_translations.Judged(1, [], ["key"], {"key": "value"})
        # Built by hand, so it carries every attribute main()'s parser gives run_project; undo=None is the
        # no --undo case (the field came with the purge Undo and this Namespace had not been updated).
        args = argparse.Namespace(project="p", settings_dir=None, purge=True, json=False, undo=None)
        err = io.StringIO()
        with mock.patch.object(project_mode, "open_project", return_value=argparse.Namespace(name="p")), \
                mock.patch.object(project_mode, "locale_files", return_value=[]), \
                mock.patch.object(bad_translations, "judge_saved", return_value=judged), \
                mock.patch.object(m, "save_mt_cache", side_effect=OSError("cannot replace X")), \
                contextlib.redirect_stderr(err):
            code = bad_translations.run_project(args)
        self.assertEqual(code, project_mode.USAGE)
        self.assertIn("bad_translations: cannot replace X", err.getvalue())

    def test_old_purge_reports_the_held_file(self) -> None:
        """bad_translations --purge (target folder): a message, not a traceback."""
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as target, \
                mock.patch.object(bad_translations, "scan_shipped", return_value={}), \
                mock.patch.object(m, "load_mt_cache", return_value={}), \
                mock.patch.object(m, "load_provenance"), \
                mock.patch.object(m, "save_mt_cache", side_effect=OSError("cannot replace X")), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = bad_translations.main(["--purge", "--ext", target, "--out", ""])
        self.assertEqual(code, 2)
        self.assertIn("purge not fully saved: cannot replace X", err.getvalue())


if __name__ == "__main__":
    unittest.main()
