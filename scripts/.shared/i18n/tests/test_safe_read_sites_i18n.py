"""The ``safe_read`` call sites in the i18n package: json_io, audit_coverage, manual_translations_followups,
migrate_manifest_nls.

Why: these reads moved from bare ``read_text``/``json.loads`` to ``safe_read``. Pinned for each: a good file reads as
before; a missing file keeps ``FileNotFoundError`` and names the file; bad JSON keeps ``ValueError`` and carries the
file name and the purpose. Temporary files only; no model, server, download or translation is touched and the owner
go-ahead variable is never set.
"""
from __future__ import annotations

# Process-wide cache isolation; must precede every pipeline import (see _isolation.py).
import _isolation  # noqa: F401

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import audit_coverage  # noqa: E402
import json_io  # noqa: E402
import manual_translations_followups  # noqa: E402
import migrate_manifest_nls  # noqa: E402


def _notes(exc: BaseException) -> str:
    """The notes safe_read attached, joined, so a test can look for the purpose."""
    return " ".join(getattr(exc, "__notes__", []))


class SafeReadSiteTests(unittest.TestCase):
    """Each site: good read, missing file, bad JSON."""

    def setUp(self):
        """A scratch folder per test, removed afterwards."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _bad(self, name: str = "bad.json") -> Path:
        """A file whose content is not JSON."""
        path = self.dir / name
        path.write_text("{not json", encoding="utf-8")
        return path

    def _check_loader(self, load, purpose: str):
        """Shared contract for a one-argument JSON loader that goes through safe_read."""
        good = self.dir / "good.json"
        good.write_text('{"k": "v"}', encoding="utf-8")
        self.assertEqual(load(good), {"k": "v"})
        missing = self.dir / "missing.json"
        # FileNotFoundError must survive (callers test for it) and must name the file.
        with self.assertRaises(FileNotFoundError) as gone:
            load(missing)
        self.assertEqual(Path(gone.exception.filename).name, "missing.json")
        # Bad JSON stays a ValueError, now with the file name and the purpose attached.
        with self.assertRaises(ValueError) as bad:
            load(self._bad())
        self.assertEqual(Path(bad.exception.filename).name, "bad.json")
        self.assertIn(purpose, _notes(bad.exception))

    def test_json_io_read_json(self):
        """json_io.read_json keeps its error types and names its purpose."""
        self._check_loader(json_io.read_json, "json_io.read_json")

    def test_migrate_manifest_nls_load_json(self):
        """migrate_manifest_nls.load_json keeps its error types and names its purpose."""
        self._check_loader(migrate_manifest_nls.load_json, "migrate_manifest_nls.load_json")

    def test_manual_translations_followups_load(self):
        """The repairs file: a missing or malformed file raises (never an empty dict that would drop the repairs)."""
        path = self.dir / "followup_repairs.json"
        with mock.patch.object(manual_translations_followups, "REPAIRS_PATH", path):
            with self.assertRaises(FileNotFoundError) as gone:
                manual_translations_followups.load()
            self.assertEqual(Path(gone.exception.filename).name, "followup_repairs.json")
            path.write_text("{oops", encoding="utf-8")
            with self.assertRaises(ValueError) as bad:
                manual_translations_followups.load()
            self.assertIn("manual_translations_followups.load", _notes(bad.exception))
            path.write_text('{"de": {"Code Health": "Code-Gesundheit"}}', encoding="utf-8")
            self.assertEqual(manual_translations_followups.load(), {"de": {"Code Health": "Code-Gesundheit"}})

    def test_audit_coverage_main_reads_package_json(self):
        """main() reads package.json first: a missing file keeps FileNotFoundError, bad JSON keeps ValueError."""
        # unadapted() refuses the whole audit for a non-lints target; the read under test comes after it.
        with mock.patch.object(audit_coverage.target_paths, "unadapted"):
            with mock.patch.object(audit_coverage, "PACKAGE_JSON", self.dir / "package.json"):
                with self.assertRaises(FileNotFoundError) as gone:
                    audit_coverage.main()
                self.assertEqual(Path(gone.exception.filename).name, "package.json")
            with mock.patch.object(audit_coverage, "PACKAGE_JSON", self._bad("package.json")):
                with self.assertRaises(ValueError) as bad:
                    audit_coverage.main()
                self.assertIn("audit_coverage.main", _notes(bad.exception))

    def test_audit_coverage_collect_view_strings_reads_files(self):
        """A scanned file that cannot be decoded keeps its ValueError and names the file; a good one is scanned."""
        views = self.dir / "views"
        views.mkdir()
        (views / "a.ts").write_text('const x = "Hello there";\n', encoding="utf-8")
        with mock.patch.object(audit_coverage, "SCANNED_DIRS", [views]), mock.patch.object(audit_coverage, "ROOT", self.dir):
            self.assertEqual(audit_coverage.collect_view_strings(), [(str(Path("views") / "a.ts"), 1, "Hello there")])
            # Invalid UTF-8 is a UnicodeDecodeError (a ValueError): same type out, file named.
            (views / "b.ts").write_bytes(b"\xff\xfe\x00bad")
            with self.assertRaises(ValueError) as bad:
                audit_coverage.collect_view_strings()
            self.assertEqual(Path(bad.exception.filename).name, "b.ts")
            self.assertIn("audit_coverage.collect_view_strings", _notes(bad.exception))


if __name__ == "__main__":
    unittest.main()
