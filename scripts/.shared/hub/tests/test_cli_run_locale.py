"""``run --locale`` refuses a tag the project config does not list (a typo was silently skipped)."""
from __future__ import annotations

import json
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

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import run as run_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory import levels as lv  # noqa: E402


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


class MissingCountTests(unittest.TestCase):
    """The Translate button's number is what ``run --level missing`` plans (dry run: nothing is contacted)."""

    def setUp(self):
        """German lacks three texts: one plain, one kept in English by setting, one recorded as failed."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        english = {"a": "Save", "b": "Open", "c": "Close", "d": "Edit"}
        self.project = wp.make_project(tmp, english, {"de": {"d": "Bearbeiten"}})
        path = self.project.root / ".saropa/translate" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["english_only"] = [{"key": "b"}]
        path.write_text(json.dumps(config), encoding="utf-8")
        record = {"resource": "l10n/bundle.l10n.de.json", "key": "c", "locale": "de", "level_from": "translated",
                  "level_to": "failed"}
        records = mock.patch.object(lv.LevelStore, "records", return_value=[record])
        records.start()
        self.addCleanup(records.stop)
        self.hub = tmp / "hub"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_count_matches_the_dry_run(self):
        """Both texts with no value are counted, also the one recorded as failed, and the dry run plans exactly those."""
        counts = run_cli.missing_counts(str(self.project.root), self.hub)
        code, out, err = wp.run_cli(run_cli, ["--settings-dir", str(self.hub), str(self.project.root), "--dry-run",
                                              "--json", "--level", "missing", "--locale", "de"])
        self.assertEqual(code, run_cli.EXIT_OK, err)
        planned = json.loads(out)
        self.assertEqual([r["key"] for r in planned["requests"]], ["a", "c"])
        self.assertEqual(counts, {"de": len(planned["requests"])})
        self.assertEqual(planned["estimate"]["skipped"]["english_only"], 1)


class EnglishOnlyWithValueTests(unittest.TestCase):
    """Error type A18: a text the settings keep in English is never queued, also when a value is there."""

    def setUp(self):
        """German has a stray value for "b" (kept in English) and both texts are recorded as failed."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.project = wp.make_project(tmp, {"a": "Save", "b": "Open"}, {"de": {"a": "Sichern", "b": "Offen"}})
        path = self.project.root / ".saropa/translate" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["english_only"] = [{"key": "b"}]
        path.write_text(json.dumps(config), encoding="utf-8")
        records = [{"resource": "l10n/bundle.l10n.de.json", "key": key, "locale": "de", "level_from": "translated",
                    "level_to": "failed"} for key in ("a", "b")]
        patch = mock.patch.object(lv.LevelStore, "records", return_value=records)
        patch.start()
        self.addCleanup(patch.stop)
        self.hub = tmp / "hub"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_failed_english_only_text_is_not_planned(self):
        """Only "a" is planned for the failed level; "b" is skipped as english_only."""
        code, out, err = wp.run_cli(run_cli, ["--settings-dir", str(self.hub), str(self.project.root), "--dry-run",
                                              "--json", "--level", "failed", "--locale", "de"])
        self.assertEqual(code, run_cli.EXIT_OK, err)
        planned = json.loads(out)
        self.assertEqual([r["key"] for r in planned["requests"]], ["a"])
        self.assertEqual(planned["estimate"]["skipped"]["english_only"], 1)


class NothingToSendTests(unittest.TestCase):
    """A real run with every text translated contacts nothing and tells a screen it wrote nothing."""

    def test_an_empty_translate_step_is_reported(self):
        """A screen skips the steps after translation on this line (extension wroteNothing.ts)."""
        configure(locale="en")
        with tempfile.TemporaryDirectory() as tmp:
            project = wp.make_project(Path(tmp), {"a": "Save"}, {"de": {"a": "Speichern"}})
            # A real run is refused up front unless the project is named, registered and approved.
            name = wp.approve(Path(tmp) / "hub", project)
            with mock.patch.dict("os.environ", {"SAROPA_PROGRESS": "json"}):
                code, _out, err = wp.run_cli(run_cli, ["--settings-dir", str(Path(tmp) / "hub"), name,
                                                       "--level", "missing", "--locale", "de", "--model", "fake-model:9b"])
            self.assertEqual(code, run_cli.EXIT_OK, err)
            line = next(x for x in err.splitlines() if '"step":"translate"' in x)
            self.assertIn('"total":0', line)


if __name__ == "__main__":
    unittest.main()
