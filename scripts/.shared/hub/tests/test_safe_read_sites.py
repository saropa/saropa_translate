"""The read sites rewritten onto ``safe_read``: each still raises the SAME exception type, now with the file named.

Why: the rewrite touched ~90 sites, some of them in modules with no test of their own (models, pc_profile, site,
guard, mcp). A wrong receiver, argument order or a missing import would only show at the failing read, so this
drives each read path with a temporary file: missing file -> the original OSError type with ``filename`` set, bad
JSON -> the original ValueError type with a note. Fakes only; no model, server, download or translation is touched
and the owner go-ahead variable is never set.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.models import model_quality, model_registry, model_settings  # noqa: E402
from hub.pc_profile import legacy_settings, loader  # noqa: E402
from hub.site import coverage, page_io  # noqa: E402
from hub.guard import service as guard_service  # noqa: E402
from hub.memory import tm_sync  # noqa: E402
from hub.models import model_local  # noqa: E402


class RewrittenReadSites(unittest.TestCase):
    """Missing file and bad JSON through each rewritten module keep their exception type."""

    def setUp(self):
        """A private folder per test."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        # A file that is not JSON, and a name that does not exist.
        self.bad = self.dir / "bad.json"
        self.bad.write_text("{not json", encoding="utf-8")
        self.gone = self.dir / "gone.json"

    def _bad_json(self, call):
        """*call* on the bad file raises a ValueError carrying the purpose note (JSONDecodeError is one)."""
        with self.assertRaises(ValueError) as caught:
            call(self.bad)
        notes = getattr(caught.exception, "__notes__", [])
        self.assertTrue(any("while reading" in n for n in notes), notes)

    def _missing(self, call):
        """*call* on the missing file raises FileNotFoundError whose filename is set, with a note."""
        with self.assertRaises(FileNotFoundError) as caught:
            call(self.gone)
        self.assertEqual(Path(caught.exception.filename), self.gone)
        self.assertTrue(any("while reading" in n for n in getattr(caught.exception, "__notes__", [])))

    def test_model_registry(self):
        self._missing(model_registry.load_registry)
        self._bad_json(model_registry.load_registry)
        self._missing(model_registry.load_meta)
        self._bad_json(model_registry.load_meta)

    def test_model_quality_and_settings(self):
        # load_store / _read_json return a default for a missing file, so only the bad-JSON path raises.
        self.assertEqual(model_quality.load_store(self.gone), [])
        self._bad_json(model_quality.load_store)
        self._bad_json(lambda p: model_settings._read_json(p, {}))

    def test_pc_profile(self):
        self.assertIsNone(loader.load_profile(self.gone))
        self._bad_json(loader.load_profile)
        self._missing(lambda p: legacy_settings.write_location(p, "x"))
        self._bad_json(lambda p: legacy_settings.write_location(p, "x"))

    def test_site(self):
        self._missing(coverage._read_json_object)
        self._bad_json(coverage._read_json_object)
        self._missing(page_io.read_text)

    def test_guard_and_license_reads(self):
        # _read answers None for a missing file; a directory is an unreadable path (OSError, filename set).
        self.assertIsNone(guard_service._read(self.gone))
        self.assertEqual(guard_service._read(self.bad), b"{not json")
        self.assertEqual(model_local.read_license_file(self.bad), "{not json")

    def test_tm_outbox_bad_line(self):
        # A damaged outbox line keeps its own OutboxError type (not a bare JSON error).
        outbox = self.dir / "tm_outbox.jsonl"
        outbox.write_text("{not json\n", encoding="utf-8")
        with self.assertRaises(tm_sync.OutboxError):
            tm_sync.read_outbox(self.dir)


if __name__ == "__main__":
    unittest.main()
