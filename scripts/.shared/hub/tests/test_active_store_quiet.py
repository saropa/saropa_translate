"""``active_store.resolve`` does not flood errors.log with the expected "app database missing or locked" case.

Fakes only: the app database reader is replaced, no Ollama file is read, nothing is started.
"""
from __future__ import annotations

import os
import sqlite3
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

import log_layout  # noqa: E402
from hub import crash  # noqa: E402
from hub.pc_profile import active_store  # noqa: E402


class AppDatabaseQuietTests(unittest.TestCase):
    """Missing and locked are normal and silent; a damaged database is still recorded."""

    def setUp(self):
        """A private log folder, a clean repeat table, and a resolve() that reads no real file."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {log_layout.LOG_DIR_ENV: self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        crash._SEEN.clear()
        self.log = Path(self.tmp.name) / crash.ERRORS_LOG

    def resolve_with(self, error: BaseException) -> None:
        """Run resolve() with the app database read raising *error* and the server log empty."""
        with mock.patch.object(active_store, "read_server_log", return_value={}), \
                mock.patch.object(active_store, "read_app_settings", side_effect=error):
            active_store.resolve(env={}, home=Path(self.tmp.name), files=(Path("a.db"), Path("b.log")), scopes={})

    def test_missing_database_is_not_logged(self):
        """A missing database file (OSError) leaves no errors.log entry."""
        self.resolve_with(FileNotFoundError("no db"))
        self.assertFalse(self.log.exists())

    def test_locked_database_is_not_logged(self):
        """A locked database (sqlite3.OperationalError) leaves no entry."""
        self.resolve_with(sqlite3.OperationalError("database is locked"))
        self.assertFalse(self.log.exists())

    def test_damaged_database_is_still_logged(self):
        """A file that is not a database is a real problem and is recorded."""
        self.resolve_with(sqlite3.DatabaseError("file is not a database"))
        self.assertIn("file is not a database", self.log.read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
