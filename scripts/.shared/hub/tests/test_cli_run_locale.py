"""``run --locale`` refuses a tag the project config does not list (a typo was silently skipped)."""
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

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import run as run_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402


class UnknownLocaleTests(unittest.TestCase):
    """A temp project with de and fr; every call is a dry run, so nothing is contacted."""

    def setUp(self):
        """The project and a hub folder in a temp dir."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.project = wp.make_project(tmp, {"a": "Save"}, {"de": {}, "fr": {}})
        self.hub = tmp / "hub"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def cli(self, *args):
        """``run --dry-run`` on the project; returns (exit code, stdout, stderr)."""
        return wp.run_cli(run_cli, ["--settings-dir", str(self.hub), str(self.project.root), "--dry-run", *args])

    def test_unknown_tag_is_refused(self):
        """Exit 2, the bad tags and the configured ones are named, nothing is planned."""
        code, out, err = self.cli("--locale", "de", "--locale", "xx", "--locale", "de-de")
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("xx, de-de", err)
        self.assertIn("de, fr", err)
        self.assertEqual(out, "")

    def test_configured_tag_still_runs(self):
        """A configured tag plans as before."""
        code, out, err = self.cli("--locale", "fr", "--model", "fake-model:9b")
        self.assertEqual(code, run_cli.EXIT_OK, err)
        self.assertIn("fr", out)


if __name__ == "__main__":
    unittest.main()
