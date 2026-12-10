"""The engine event log follows the dated log layout and is listed by the Logs views.

The log folder is the temporary one ``_isolation`` sets in
``SAROPA_TRANSLATE_LOG_DIR``; nothing touches the real data folder.
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import log_layout  # noqa: E402
from hub.engines import eventlog  # noqa: E402


class EventLogLayoutTests(unittest.TestCase):
    """One file per day: <reports>/<day>/<day>_000000_engine_events.log, with the layout's header."""

    def test_day_file_in_the_dated_folder(self) -> None:
        """Two events of one day share one file in that day's folder; read() returns only the events."""
        when = datetime(2026, 12, 10, 9, 30).astimezone()
        first = eventlog.write("engines.status", {"ollama": "running"}, now=when)
        second = eventlog.write("engines.trial", {"model": "m"}, now=when)
        self.assertEqual(first, second)
        self.assertEqual(first.name, "20261210_000000_engine_events.log")
        self.assertEqual(first.parent.name, "20261210")
        self.assertEqual(first.parent.parent, log_layout.hub_reports())
        events = [event for _time, event, _fields in eventlog.read(first)]
        self.assertEqual(events, ["engines.status", "engines.trial"])

    def test_listed_by_the_logs_views(self) -> None:
        """find_logs lists the file and describe names it "Engine events"."""
        when = datetime(2026, 12, 9, 9, 30).astimezone()
        path = eventlog.write("engines.status", {}, now=when)
        self.assertIn(path, log_layout.find_logs([log_layout.hub_reports()], limit=500))
        self.assertEqual(log_layout.describe(path)["what"], "Engine events")


if __name__ == "__main__":
    unittest.main()
