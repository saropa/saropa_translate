"""``saropa-translate report`` (WS08 task 4, hub plan 10.2).

Why these tests: the subcommand is how scripts and the owner make reports,
so its exit codes must say whether the audit was usable, a typo in a
project name must not produce an empty report that looks clean, and an
unreadable audit must still give a readable error page. Every run uses a
temporary hub root and output folder.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import cli, report  # noqa: E402
from hub.report import html_out  # noqa: E402

FIX = _hub_env.fixture_dir("report")


class ReportCliTests(unittest.TestCase):
    """Exit codes, files written, filters and the error state."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ws08-cli-"))
        self.out = self.tmp / "out"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        """Run the CLI in English against the temp hub root, output captured."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.tmp / "hub"), *argv])
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def test_subcommand_is_discovered(self):
        self.assertIn("report", cli.discover())

    def test_each_format(self):
        for fmt in report.FORMATS:
            with self.subTest(fmt=fmt):
                code, out, _ = self.run_cli("report", "--audit", str(FIX / "audit_populated.json"),
                                            "--format", fmt, "--out", str(self.out / fmt))
                self.assertEqual(code, 0)
                for name in report.FILES[fmt]:
                    self.assertTrue((self.out / fmt / name).is_file())
                    self.assertIn(name, out)

    def test_html_carries_settings_and_models(self):
        code, _, _ = self.run_cli("report", "--audit", str(FIX / "audit_populated.json"), "--out", str(self.out),
                                  "--levels", str(FIX / "levels.json"), "--jobs", str(FIX / "jobs.json"),
                                  "--profile", str(FIX / "profile.json"), "--setup", str(FIX / "setup_items.json"))
        self.assertEqual(code, 0)
        text = (self.out / "report.html").read_text(encoding="utf-8")
        data = json.loads(text.split(f'id="{html_out.BUNDLE_ID}">', 1)[1].split("</script>", 1)[0])
        views = data["views"]
        self.assertEqual(views["config"]["error"], None)
        self.assertIn("models", views)
        self.assertTrue(views["jobs"]["available"])
        self.assertEqual(views["pc"]["state"], "ok")
        self.assertTrue(views["setup"]["available"])
        self.assertEqual(views["levels"]["actions"], [])

    def test_project_and_locale_filters(self):
        code, _, _ = self.run_cli("report", "--audit", str(FIX / "audit_populated.json"), "--format", "csv",
                                  "--projects", "app_one", "--locales", "fr,ja", "--out", str(self.out))
        self.assertEqual(code, 0)
        lines = (self.out / "report_locales.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual([line.split(",")[:2] for line in lines[1:]], [["app_one", "fr"], ["app_one", "ja"]])

    def test_unknown_project_is_a_usage_error(self):
        code, _, err = self.run_cli("report", "--audit", str(FIX / "audit_populated.json"), "--projects", "nope",
                                    "--out", str(self.out))
        self.assertEqual(code, 2)
        self.assertIn("nope", err)
        self.assertFalse(self.out.exists())

    def test_unreadable_audit_writes_error_page_and_exits_1(self):
        code, _, err = self.run_cli("report", "--audit", str(FIX / "audit_unreadable.json"), "--format", "md",
                                    "--out", str(self.out))
        self.assertEqual(code, 1)
        self.assertTrue(err)
        self.assertIn("could not be read", (self.out / "report.md").read_text(encoding="utf-8"))

    def test_unreadable_audit_gives_no_csv(self):
        code, _, _ = self.run_cli("report", "--audit", str(FIX / "audit_unreadable.json"), "--format", "csv",
                                  "--out", str(self.out))
        self.assertEqual(code, 1)
        self.assertFalse(self.out.exists())

    def test_no_audit_yet(self):
        code, _, err = self.run_cli("report", "--out", str(self.out))
        self.assertEqual(code, 2)
        self.assertIn("audit", err)

    def test_bad_side_input_is_a_usage_error(self):
        code, _, err = self.run_cli("report", "--audit", str(FIX / "audit_populated.json"), "--out", str(self.out),
                                    "--levels", str(FIX / "audit_unreadable.json"))
        self.assertEqual(code, 2)
        self.assertIn("levels", err)


if __name__ == "__main__":
    unittest.main()
