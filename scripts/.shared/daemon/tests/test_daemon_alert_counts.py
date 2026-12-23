"""Ended-job alerts never say "0 of 0" (daemon/alerts.py Alerter.ended)."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

# The shared folder holds the flat-imported daemon and hub packages.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from daemon.alerts import Alerter  # noqa: E402

# A job record as far as the alerter reads it.
JOB = {"job_id": "j1", "scope": {"project": "app_one", "locales": ["de"]}}
NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


class EndedCountsTest(unittest.TestCase):
    """A job with no texts gets a sentence without counts."""

    def test_no_texts(self):
        done = Alerter().ended(JOB, "done", None, 0, 0, NOW)
        self.assertEqual(done["text"], "Translation finished: app_one, nothing to translate")
        # The code is unchanged, so severity, switches and readers of the code behave as before.
        self.assertEqual(done["code"], "job_finished")
        stopped = Alerter().ended(JOB, "stopped", "canceled", 0, 0, NOW)
        self.assertEqual(stopped["text"], "Translation stopped: app_one (canceled)")

    def test_counts_kept(self):
        done = Alerter().ended(JOB, "done", None, 2, 3, NOW)
        self.assertEqual(done["text"], "Translation finished: app_one, 2 of 3 strings")


if __name__ == "__main__":
    unittest.main()
