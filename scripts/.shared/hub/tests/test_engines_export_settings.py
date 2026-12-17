"""Engine settings export (``hub.engines.settings_export`` and ``engines export-settings``).

Runs on a temp hub root: it reads and writes only settings files there; no model, no network, no real settings folder
(the cache isolation import comes first, per the repo rule).
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.engines import settings_export  # noqa: E402

STAMP = "2026-12-16T20:15:30Z"


class RedactTests(unittest.TestCase):
    """Secret-looking fields are blanked at any depth; everything else is kept."""

    def test_blanks_secret_names_at_any_depth(self):
        doc = {"port": 11434, "api_key": "sk-1", "nested": {"Token": "x", "ok": [{"password": "p", "n": 1}]}}
        out = settings_export.redact(doc)
        self.assertEqual(out["port"], 11434)
        self.assertEqual(out["api_key"], settings_export.REDACTED)
        self.assertEqual(out["nested"]["Token"], settings_export.REDACTED)
        self.assertEqual(out["nested"]["ok"][0], {"password": settings_export.REDACTED, "n": 1})
        # Names the first pattern missed (review fix) are blanked; a harmless look-alike is kept.
        more = settings_export.redact({"private_key": "a", "access-key": "b", "Bearer": "c", "key": "d", "key_id": "e", "keep_alive": "5m"})
        self.assertEqual({k for k, v in more.items() if v == settings_export.REDACTED}, {"private_key", "access-key", "Bearer", "key", "key_id"})
        self.assertEqual(more["keep_alive"], "5m")
        # The input is not changed.
        self.assertEqual(doc["api_key"], "sk-1")


class ExportTests(unittest.TestCase):
    """The document and the file."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_document_has_defaults_and_no_secret_fields(self):
        doc = settings_export.build(self.root, generated_at=STAMP)
        self.assertEqual(doc["schema"], settings_export.SCHEMA)
        # Defaults are filled in, so a fresh install still exports every setting.
        self.assertEqual(doc["engine"]["port"], 11434)
        self.assertEqual(doc["engine_saved"], {})
        self.assertIn("per_language_models", doc)
        # Key entries carry presence only.
        for row in doc["keys"]:
            self.assertEqual(set(row), {"engine_id", "status"})
        self.assertIn("No service access codes", doc["secrets"])

    def test_write_makes_a_new_file_each_time_in_exports(self):
        doc = settings_export.build(self.root, generated_at=STAMP)
        first = settings_export.write(self.root, doc, STAMP)
        second = settings_export.write(self.root, doc, STAMP)
        # Two exports in one second keep both files.
        self.assertNotEqual(first, second)
        self.assertEqual(first.parent, self.root / settings_export.EXPORTS_FOLDER)
        self.assertTrue(first.name.startswith(settings_export.FILE_PREFIX))
        self.assertEqual(json.loads(first.read_text(encoding="utf-8"))["schema"], settings_export.SCHEMA)


if __name__ == "__main__":
    unittest.main()
