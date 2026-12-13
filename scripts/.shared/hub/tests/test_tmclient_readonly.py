"""Read-only readers of the translation memory file (WS12 task 1, plan 7.2 B-ro).

Why these tests: audits, reports and the dashboard read the database
directly while the service writes it. A reader must never create a file
(a missing database stays missing, plan 7.6), never write, and refuse a
schema version it was not built for. Fixture databases are made with the
standard ``sqlite3`` module in a temp folder; no real database is touched.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import sqlite3  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.memory import tm_client as tc  # noqa: E402


class ReadOnlyTests(unittest.TestCase):
    """open_readonly on temp fixture files."""

    def setUp(self):
        """A temp folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_tm_ro_test_")
        self.folder = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def make(self, version: int, name: str = "tm.sqlite") -> Path:
        """A small database at *version* with one row."""
        path = self.folder / name
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE source_strings (id INTEGER PRIMARY KEY, text TEXT)")
        conn.execute("INSERT INTO source_strings (text) VALUES ('Cancel')")
        conn.execute(f"PRAGMA user_version = {int(version)}")
        conn.commit()
        conn.close()
        return path

    def test_reads_supported_version(self):
        """Versions 1 and 2 open and read (2 added WS12 task 7's level columns only)."""
        for version in (1, 2):
            conn = tc.open_readonly(self.make(version, f"v{version}.sqlite"))
            try:
                self.assertEqual(conn.execute("SELECT text FROM source_strings").fetchall(), [("Cancel",)])
            finally:
                conn.close()

    def test_cannot_write(self):
        """mode=ro: an insert fails and the row count stays 1."""
        path = self.make(1)
        conn = tc.open_readonly(path)
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("INSERT INTO source_strings (text) VALUES ('x')")
        finally:
            conn.close()
        check = sqlite3.connect(path)
        self.assertEqual(check.execute("SELECT COUNT(*) FROM source_strings").fetchone()[0], 1)
        check.close()

    def test_unknown_version(self):
        """A schema newer than the reader is refused, not guessed at."""
        # One past the newest version the reader knows (2 since WS12 task 7).
        newer = max(tc.READER_SCHEMA_VERSIONS) + 1
        with self.assertRaises(tc.TmSchemaMismatch):
            tc.open_readonly(self.make(newer))
        # Version 0 is a database no migration has run on (Drift starts at 1).
        with self.assertRaises(tc.TmSchemaMismatch):
            tc.open_readonly(self.make(0, "empty.sqlite"))

    def test_missing_file_is_not_created(self):
        """Missing stays missing (plan 7.6)."""
        path = self.folder / "tm.sqlite"
        with self.assertRaises(tc.TmUnavailable):
            tc.open_readonly(path)
        self.assertFalse(path.exists())

    def test_not_sqlite(self):
        """A file of other content is refused before sqlite3 sees it."""
        path = self.folder / "tm.sqlite"
        path.write_bytes(b"this is not a database at all")
        with self.assertRaises(tc.TmUnavailable):
            tc.open_readonly(path)
        self.assertEqual(path.read_bytes(), b"this is not a database at all")

    def test_supported_list_is_a_parameter(self):
        """A reader built for version 2 can say so."""
        conn = tc.open_readonly(self.make(2), supported=(1, 2))
        conn.close()


if __name__ == "__main__":
    unittest.main()
