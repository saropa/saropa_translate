"""Tests for hub/keystore/optin: cloud-API engines need the per-project opt-in (WS20 task 7).

Why: a cloud engine sends a project's strings to an outside service, so
open item 5 (owner guidance R32) makes it a per-project user setting,
``allow_cloud_engines``, default off. The acceptance: an engine refuses to
send strings for a project without the opt-in. The engine here is a fake
whose transport records calls; no network is touched.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
from hub import l10n  # noqa: E402
from hub.keystore import CLOUD_SETTING, CloudEngineRefused, cloud_allowed, disclosure, require_cloud_opt_in  # noqa: E402


class FakeCloudEngine:
    """Stands in for a WS10 cloud engine: checks the opt-in, then hands strings to its transport."""

    def __init__(self):
        """No calls yet."""
        self.sent = []

    def translate(self, project_id, project_settings, strings):
        """Send *strings* only when the project opted in."""
        require_cloud_opt_in(project_id, project_settings)
        self.sent.extend(strings)
        return [s.upper() for s in strings]


class OptInTests(unittest.TestCase):
    """The gate is off by default and only a boolean True opens it."""

    def setUp(self):
        """English messages."""
        l10n.configure(locale="en")

    def test_default_off_refuses_and_sends_nothing(self):
        """Missing settings or a missing field: refused, transport never called."""
        engine = FakeCloudEngine()
        for settings in (None, {}, {"other": True}):
            with self.assertRaises(CloudEngineRefused) as ctx:
                engine.translate("demo", settings, ["Hello"])
            self.assertIn("demo", str(ctx.exception))
        self.assertEqual(engine.sent, [])

    def test_only_boolean_true_opens(self):
        """Strings and numbers that look like yes do not count."""
        for value in ("true", "yes", 1, "1", False, None):
            self.assertFalse(cloud_allowed({CLOUD_SETTING: value}), value)
        self.assertTrue(cloud_allowed({CLOUD_SETTING: True}))

    def test_opted_in_project_sends(self):
        """With the opt-in the engine sends."""
        engine = FakeCloudEngine()
        self.assertEqual(engine.translate("demo", {CLOUD_SETTING: True}, ["hi"]), ["HI"])
        self.assertEqual(engine.sent, ["hi"])

    def test_disclosure_text(self):
        """The screen text says strings go to an outside service."""
        self.assertIn("outside service", disclosure())

    def test_setting_name(self):
        """The C15 field name is fixed."""
        self.assertEqual(CLOUD_SETTING, "allow_cloud_engines")


if __name__ == "__main__":
    unittest.main()
