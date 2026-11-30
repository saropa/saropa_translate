"""Cache save when another program holds the cache file open (Windows sharing violation).

Why: bug infra_i18n_cache_save_raw_error_when_file_held. ``os.replace``
raised a raw ``PermissionError`` at once, naming only the temp file. The save
now retries like the hub write path and then fails with a message that names
the held file; the cache, its backup and the folder stay clean.
"""
from __future__ import annotations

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


class HeldCacheFile(unittest.TestCase):
    """A replace that raises PermissionError (a held target) a few times, or always."""

    def setUp(self) -> None:
        """A temp cache file with old content, inside a temp folder only."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cache = self.folder / "cache.json"
        self.cache.write_text(json.dumps({"k": "old"}), encoding="utf-8")
        self.waits: list[float] = []

    def held(self, times: int):
        """A replace that fails *times* times with PermissionError, then really replaces."""
        left = [times]

        def replace(src: str, dst: str) -> None:
            # Only the cache file itself is held; the backup replace goes through.
            if dst == str(self.cache) and left[0] > 0:
                left[0] -= 1
                raise PermissionError(5, "Access is denied", src)
            os.replace(src, dst)
        return replace

    def save(self, replace) -> None:
        """Save new content with the given replace seam and a recording sleep."""
        with mock.patch.object(m, "_REPLACE", replace), \
                mock.patch.object(m, "_SLEEP", self.waits.append):
            m._stream_dict_to_json(self.cache, {"k": "new"})

    def test_brief_hold_is_retried(self) -> None:
        """A watcher's brief open: the save waits and succeeds."""
        self.save(self.held(2))
        self.assertEqual(json.loads(self.cache.read_text(encoding="utf-8")), {"k": "new"})
        self.assertEqual(len(self.waits), 2)

    def test_long_hold_names_the_file(self) -> None:
        """A file held for good: a clear error naming the cache file; nothing changes or is left."""
        with self.assertRaises(OSError) as caught:
            self.save(self.held(1000))
        text = str(caught.exception)
        self.assertIn(str(self.cache), text)
        self.assertIn("held open by another program", text)
        self.assertEqual(json.loads(self.cache.read_text(encoding="utf-8")), {"k": "old"})
        backup = self.cache.with_name("cache.json.bak")
        self.assertEqual(json.loads(backup.read_text(encoding="utf-8")), {"k": "old"})
        # No temp file is left behind.
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["cache.json", "cache.json.bak"])


if __name__ == "__main__":
    unittest.main()
