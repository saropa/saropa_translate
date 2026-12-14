"""``scan`` over registered projects (WS07 task 5, hub plan 8.1) and ``doctor`` (task 6).

Why these tests: scan joins every active project into one C5 file, so it
must skip inactive projects unless named, honor the locale filter, say
plainly that the cache and database scopes were not scanned, and fail the
whole scan when one project cannot be read (a partial file would read as
complete). Doctor must call the WS06 rules and exit 1 on findings so a
publish script can stop.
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
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from typing import ClassVar  # noqa: E402
from unittest import mock  # noqa: E402

from hub import audit, causes, cli  # noqa: E402

AUDIT = _hub_env.fixture_dir("audit")
CONFIGCHECK = _hub_env.fixture_dir("configcheck")


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in English with captured output."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(["--ui-locale", "en", *argv])
        except SystemExit as exc:
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


class _HubFolder(unittest.TestCase):
    """A temp hub folder with a registry of fixture projects."""

    projects: ClassVar[dict] = {}

    def setUp(self):
        """Write the registry for this test class."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_scan_test_")
        self.root = Path(self._tmp.name)
        (self.root / "registry.json").write_text(
            json.dumps({"schema": "registry.v1", "projects": self.projects}), encoding="utf-8")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """The CLI against this hub folder."""
        return run_cli("--settings-dir", str(self.root), *argv)


class ScanTests(_HubFolder):
    """Active seeded project plus an inactive unreadable one."""

    projects: ClassVar[dict] = {"seeded_app": {"path": str(AUDIT / "seeded"), "active": True},
                "unreadable_app": {"path": str(AUDIT / "unreadable"), "active": False}}

    def test_scans_active_projects_into_one_c5_file(self):
        """The inactive (and unreadable) project is skipped; the file passes C5."""
        code, out, _ = self.cli("scan")
        self.assertEqual(code, 0, out)
        (written,) = (self.root / "audits").glob("audit-*.json")
        doc = audit.c5.read(written)
        self.assertEqual([p["name"] for p in doc["projects"]], ["seeded_app"])

    def test_locale_filter(self):
        """--locale limits rows and findings."""
        code, out, _ = self.cli("scan", "--locale", "de", "--stdout")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual([r["locale"] for r in doc["projects"][0]["locales"]], ["de"])

    def test_named_inactive_unreadable_project_is_scanned_with_a_finding(self):
        """Naming the inactive project scans it; its unreadable German file is one high finding, not a stop."""
        code, _, err = self.cli("scan", "--project", "seeded_app", "--project", "unreadable_app")
        self.assertEqual(code, 0, err)
        (written,) = (self.root / "audits").glob("audit-*.json")
        doc = audit.c5.read(written)
        blocks = {p["name"]: p for p in doc["projects"]}
        self.assertEqual(set(blocks), {"seeded_app", "unreadable_app"})
        rules = [f["rule_id"] for f in blocks["unreadable_app"]["config_findings"]]
        self.assertIn("audit.locale_file_unreadable", rules)

    def test_unavailable_scopes_are_named(self):
        """cache and database print a note; catalogs are still scanned."""
        code, out, _ = self.cli("scan", "--scope", "catalogs,cache,database", "--stdout")
        self.assertEqual(code, 0)
        self.assertIn("Scope cache is not available yet and was not scanned.", out)
        self.assertIn("Scope database is not available yet", out)

    def test_bad_scope_and_unknown_project_exit_2(self):
        """Misuse is exit 2."""
        self.assertEqual(self.cli("scan", "--scope", "disks")[0], 2)
        self.assertEqual(self.cli("scan", "--scope", "cache")[0], 2)
        self.assertEqual(self.cli("scan", "--project", "nope")[0], 2)


class ScanNothingIncludedTests(_HubFolder):
    """Every registered project excluded, which is how a project starts."""

    projects: ClassVar[dict] = {"seeded_app": {"path": str(AUDIT / "seeded"), "active": False}}

    def test_every_project_excluded_names_the_fix(self):
        """Not "no projects": the message names the projects and how to include or name one; no file."""
        code, out, _ = self.cli("scan")
        self.assertEqual(code, 0)
        for words in ("every project is excluded", "seeded_app", "projects set-active NAME on", "--project NAME"):
            self.assertIn(words, out)
        self.assertNotIn("No projects registered", out)
        self.assertFalse((self.root / "audits").exists())

    def test_every_project_excluded_sends_the_cause(self):
        """A screen cannot tell from exit 0 that nothing was checked, so the cause line says it."""
        with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}):
            code, _, err = self.cli("scan")
        self.assertEqual(code, 0)
        self.assertIn('"code":"none_included"', err)


class ScanNoProjectsTests(_HubFolder):
    """An empty registry."""

    projects: ClassVar[dict] = {}

    def test_empty_registry_names_the_add_command(self):
        """With nothing registered the message says how to add a project."""
        code, out, _ = self.cli("scan")
        self.assertEqual(code, 0)
        self.assertIn("translate.py projects add", out)

    def test_empty_registry_sends_the_cause(self):
        """The same for a screen when no project is registered."""
        with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}):
            code, _, err = self.cli("scan")
        self.assertEqual(code, 0)
        self.assertIn('"code":"none_registered"', err)


class DoctorTests(_HubFolder):
    """doctor --config over WS06 fixture trees."""

    projects: ClassVar[dict] = {"locales_fail": {"path": str(CONFIGCHECK / "locales" / "fail")},
                "gone": {"path": str(AUDIT / "does-not-exist")}}

    def test_findings_exit_1(self):
        """The WS06 failing fixture reports locale findings and exits 1."""
        code, out, _ = self.cli("doctor", "--config", "locales_fail")
        self.assertEqual(code, 1)
        self.assertIn("locales.", out)
        self.assertIn("configuration finding(s)", out)

    def test_json_output_is_c5_config_findings(self):
        """--json gives the C5 config_findings shape, relative evidence only."""
        code, out, _ = self.cli("doctor", "--config", "locales_fail", "--json")
        self.assertEqual(code, 1)
        items = json.loads(out)
        self.assertTrue(items)
        for item in items:
            self.assertEqual(set(item), {"rule_id", "severity", "evidence", "detail", "audit_ref"})
            self.assertFalse(audit.c5.is_absolute(item["evidence"]))

    def test_clean_project_exits_0(self):
        """A tree no rule applies to is clean."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".saropa/translate").mkdir(parents=True)
            code, out, _ = self.cli("doctor", "--config", tmp)
        self.assertEqual(code, 0)
        self.assertIn("no configuration findings", out)

    def _variant_project(self, tmp: str, **extra) -> None:
        """A minimal project config with two English variants and French."""
        folder = Path(tmp) / ".saropa/translate"
        folder.mkdir(parents=True)
        (Path(tmp) / "en.json").write_text('{"a": "Color"}', encoding="utf-8")
        config = {"schema": "project-config.v1", "name": "variants", "locales": ["en-GB", "fr", "en-AU"],
                  "resources": [{"name": "app", "adapter": "vscode_en_json", "source": "en.json",
                                 "pattern": "{file_tag}.json"}], **extra}
        (folder / "config.yaml").write_text(json.dumps(config), encoding="utf-8")

    def test_names_rule_made_locales(self):
        """The text output names the rule-made locales, never the others."""
        with tempfile.TemporaryDirectory() as tmp:
            self._variant_project(tmp)
            _, out, _ = self.cli("doctor", "--config", tmp)
        line = next(x for x in out.splitlines() if "rule-made" in x)
        self.assertTrue(line.endswith("en-GB, en-AU"), line)

    def test_rule_made_line_absent_when_disabled_or_json(self):
        """Disabled variants go to the engines; --json stays the C5 list."""
        with tempfile.TemporaryDirectory() as tmp:
            self._variant_project(tmp, english_variants={"enabled": False})
            _, out, _ = self.cli("doctor", "--config", tmp)
        self.assertNotIn("rule-made", out)
        with tempfile.TemporaryDirectory() as tmp:
            self._variant_project(tmp)
            _, out, _ = self.cli("doctor", "--config", tmp, "--json")
        self.assertIsInstance(json.loads(out), list)

    def test_missing_root_exits_1(self):
        """A registered folder that is gone is an error, never "clean"."""
        code, _, err = self.cli("doctor", "--config", "gone")
        self.assertEqual(code, 1)
        self.assertIn("does not exist", err)


if __name__ == "__main__":
    unittest.main()
