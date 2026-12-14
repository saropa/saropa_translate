"""Audit orchestration (WS07 task 4) on a fixture project with seeded damage.

Why these tests: the audit is the hub's count of damaged and missing
strings (plan 3.1). The fixture seeds one of each case so the counts are
exact: a dropped placeholder (hard ``parity.count``), a ``⁇`` residue, a
missing key, a missing locale file, an allowed identical value and an
approved parity exception. Unreadable files must stop the audit, never
count as clean or as missing (hub plan 11.1, invariant 3), and the CLI must
write a C5 file that passes the contract check and holds no absolute path.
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
import dataclasses  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import audit, cli, configcheck, project_config  # noqa: E402

FIXTURES = _hub_env.fixture_dir("audit")
SEEDED = FIXTURES / "seeded"
UNREADABLE = FIXTURES / "unreadable"


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in English with captured output."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(["--ui-locale", "en", *argv])
        except SystemExit as exc:
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


class SeededAuditTests(unittest.TestCase):
    """Exact counts on the seeded fixture."""

    @classmethod
    def setUpClass(cls):
        """Audit the fixture once; the tests read the block."""
        cls.config = project_config.load(SEEDED)
        cls.block = audit.audit_project(SEEDED, cls.config)

    def row(self, locale: str) -> dict:
        """The locales row of *locale*."""
        return next(r for r in self.block["locales"] if r["locale"] == locale)

    def test_counts_per_locale(self):
        """de: 1 missing key, 1 parity finding; fr: 1 residue; ja: file missing, all 6 missing."""
        self.assertEqual(self.block["name"], "seeded_app")
        self.assertEqual(self.row("de"), {"locale": "de", "total": 6, "present": 5, "missing": 1,
                                          "identical_allowed": 1, "findings_by_check": {"parity.count": 1}})
        self.assertEqual(self.row("fr"), {"locale": "fr", "total": 6, "present": 6, "missing": 0,
                                          "identical_allowed": 1, "findings_by_check": {"residue.qmark": 1}})
        self.assertEqual(self.row("ja"), {"locale": "ja", "total": 6, "present": 0, "missing": 6,
                                          "identical_allowed": 0, "findings_by_check": {}})

    def test_findings_carry_the_strings(self):
        """Each finding names resource (relative), key, check, severity, English and value."""
        self.assertEqual(
            [(f["resource"], f["key"], f["locale"], f["check_id"], f["severity"], f["english"], f["value"])
             for f in self.block["findings"]],
            [("lib/l10n/app_de.arb", "greeting", "de", "parity.count", "hard", "Hello {name}", "Hallo"),
             ("lib/l10n/app_fr.arb", "title", "fr", "residue.qmark", "hard", "Settings", "Paramètres ⁇")])

    def test_missing_locale_file_is_a_config_finding(self):
        """The configured ja file does not exist: one finding, evidence relative."""
        self.assertEqual(self.block["config_findings"], [
            {"rule_id": audit.run.MISSING_FILE_RULE, "severity": "high", "evidence": "lib/l10n/app_ja.arb",
             "detail": "resource app: configured locale ja has no file"}])

    def test_parity_exception_is_honored_and_needed(self):
        """legal_notice drops {product} in de: no finding with the approved exception, one without."""
        keys = {f["key"] for f in self.block["findings"]}
        self.assertNotIn("legal_notice", keys)
        stripped = dataclasses.replace(self.config, parity_exceptions=())
        block = audit.audit_project(SEEDED, stripped)
        self.assertIn(("legal_notice", "parity.count"), {(f["key"], f["check_id"]) for f in block["findings"]})

    def test_locale_filter(self):
        """``locales`` narrows the rows and findings (scan --locale)."""
        block = audit.audit_project(SEEDED, self.config, locales=["fr"])
        self.assertEqual([r["locale"] for r in block["locales"]], ["fr"])
        self.assertEqual({f["locale"] for f in block["findings"]}, {"fr"})
        self.assertEqual(block["config_findings"], [])

    def test_block_passes_c5(self):
        """A document built from the block passes the contract check."""
        doc = audit.build([self.block], generated_at="2026-12-01T10:00:00Z")
        self.assertEqual(audit.c5.check(doc), [])


class FailureTests(unittest.TestCase):
    """An unreadable language file is a finding; a missing English file stops the audit."""

    def test_unreadable_locale_file_is_one_high_finding(self):
        """Truncated JSON in app_de.arb is one high finding naming the file; the audit goes on (owner bug report, contacts)."""
        config = project_config.load(UNREADABLE)
        block = audit.audit_project(UNREADABLE, config)
        found = [f for f in block["config_findings"] if f["rule_id"] == "audit.locale_file_unreadable"]
        self.assertEqual(len(found), 1)
        self.assertIn("lib/l10n/app_de.arb", found[0]["evidence"])
        self.assertEqual(found[0]["severity"], "high")
        # An unreadable file counts as neither clean nor missing: it has no locale row at all.
        self.assertNotIn("de", [r["locale"] for r in block["locales"]])

    def test_missing_english_file_raises(self):
        """No English source: nothing to compare, so the audit stops instead of reporting 0 keys."""
        config = project_config.load(SEEDED)
        resource = dataclasses.replace(config.resources[0],
                                       cfg={**config.resources[0].cfg, "source": "lib/l10n/none_en.arb"})
        with self.assertRaises(audit.AuditError):
            audit.audit_project(SEEDED, dataclasses.replace(config, resources=(resource,)))

    def test_cli_reports_the_file_and_still_writes_the_audit(self):
        """``audit`` on the unreadable fixture exits 0 and writes the audit with the high finding."""
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _err = run_cli("--settings-dir", tmp, "audit", str(UNREADABLE))
            self.assertEqual(code, 0)
            written = list(Path(tmp).rglob("audit-*.json"))
            self.assertEqual(len(written), 1)
            self.assertIn("audit.locale_file_unreadable", written[0].read_text(encoding="utf-8"))


class CliAuditTests(unittest.TestCase):
    """``audit <project>`` writes C5 and nothing in the project."""

    def setUp(self):
        """Temp hub folder with a registry naming the fixture."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_audit_test_")
        self.root = Path(self._tmp.name)
        (self.root / "registry.json").write_text(json.dumps(
            {"schema": "registry.v1", "projects": {"seeded_app": {"path": str(SEEDED)}}}), encoding="utf-8")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_audit_by_registered_name_writes_c5(self):
        """Default output goes to <root>/audits; the file passes C5 and has no absolute path."""
        before = sorted(p.relative_to(SEEDED).as_posix() for p in SEEDED.rglob("*"))
        code, out, _ = run_cli("--settings-dir", str(self.root), "audit", "seeded_app")
        self.assertEqual(code, 0)
        files = list((self.root / "audits").glob("audit-*.json"))
        self.assertEqual(len(files), 1)
        doc = audit.c5.read(files[0])
        self.assertEqual(doc["projects"][0]["name"], "seeded_app")
        text = files[0].read_text(encoding="utf-8")
        self.assertNotIn(str(SEEDED), text)
        self.assertNotIn(str(self.root), text)
        self.assertIn("seeded_app: 2 hard and 0 soft finding(s), 1 configuration finding(s)", out)
        self.assertIn("de: 5 of 6 present, 1 missing, 1 finding(s)", out)
        # Read only: the project tree is unchanged.
        self.assertEqual(sorted(p.relative_to(SEEDED).as_posix() for p in SEEDED.rglob("*")), before)

    def test_stdout_writes_nothing(self):
        """--stdout prints valid C5 JSON and creates no file."""
        code, out, _ = run_cli("--settings-dir", str(self.root), "audit", "seeded_app", "--stdout")
        self.assertEqual(code, 0)
        self.assertEqual(audit.c5.check(json.loads(out)), [])
        self.assertFalse((self.root / "audits").exists())

    def test_out_file_and_doctor(self):
        """--out names the file; --doctor adds configuration findings in the C5 shape."""
        target = self.root / "x" / "a.json"
        code, _, _ = run_cli("--settings-dir", str(self.root), "audit", "seeded_app", "--out", str(target),
                             "--doctor")
        self.assertEqual(code, 0)
        doc = audit.c5.read(target)
        self.assertGreaterEqual(len(doc["projects"][0]["config_findings"]), 1)
        # The rules that ran are listed, so the QA engine can tell "ran clean" from "never ran".
        checks = doc["projects"][0]["config_checks"]
        self.assertIn("ci.l10n_check_unwired", checks)
        self.assertTrue(set(checks) <= {r.rule_id for r in configcheck.all_rules()})

    def test_no_doctor_lists_no_rules(self):
        """Without --doctor no WS06 rule ran, so no config_checks list is written."""
        code, out, _ = run_cli("--settings-dir", str(self.root), "audit", "seeded_app", "--stdout")
        self.assertEqual(code, 0)
        self.assertNotIn("config_checks", json.loads(out)["projects"][0])

    def test_c5_rejects_bad_rule_list(self):
        """config_checks is evidence the QA engine closes on: a malformed one fails the contract."""
        doc = audit.build([{"name": "p", "locales": [], "findings": [], "config_findings": [],
                            "config_checks": ["a.b"]}])
        doc["projects"][0]["config_checks"] = "a.b"
        self.assertIn("projects[0].config_checks: must be a list of rule ids", audit.c5.check(doc))

    def test_audit_carries_the_key_scan(self):
        """C17 joins C5 under key_scan (WS23), so the key scan page and its removal action have data."""
        arb = _hub_env.fixture_dir("keyscan") / "arb"
        (self.root / "registry.json").write_text(json.dumps(
            {"schema": "registry.v1", "projects": {"demo_arb": {"path": str(arb)}}}), encoding="utf-8")
        code, out, _ = run_cli("--settings-dir", str(self.root), "audit", "demo_arb", "--stdout")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual(audit.c5.check(doc), [])
        scan = doc["projects"][0]["key_scan"]
        self.assertIn("unusedKey", [item["key"] for item in scan["unused_in_source"]])
        self.assertNotIn(str(arb), out)

    def test_unknown_project_exits_2(self):
        """Neither registered nor a project folder: usage error."""
        code, _, err = run_cli("--settings-dir", str(self.root), "audit", "nope")
        self.assertEqual(code, 2)
        self.assertIn("No registered project", err)

    def test_fail_on_new_uses_the_ws09_baseline(self):
        """--fail-on new: both hard findings are new without a baseline; covered ones are not."""
        from hub.memory._common import value_hash
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "seeded"
            shutil.copytree(SEEDED, project)
            code, _, err = run_cli("--settings-dir", str(self.root), "audit", str(project), "--stdout",
                                   "--fail-on", "new")
            self.assertEqual(code, 1)
            self.assertIn("2 new hard finding(s)", err)
            entry = {"resource": "lib/l10n/app_de.arb", "key": "greeting", "locale": "de",
                     "check_id": "parity.count", "value_hash": value_hash("Hallo")}
            baseline = project / ".saropa/translate" / "baseline.json"
            baseline.write_text(json.dumps({"schema": "baseline.v1", "entries": [entry]}), encoding="utf-8")
            code, _, err = run_cli("--settings-dir", str(self.root), "audit", str(project), "--stdout",
                                   "--fail-on", "new")
            self.assertEqual(code, 1)
            self.assertIn("1 new hard finding(s)", err)
            self.assertIn("title [fr] residue.qmark", err)
            entry2 = {**entry, "resource": "lib/l10n/app_fr.arb", "key": "title", "locale": "fr",
                      "check_id": "residue.qmark", "value_hash": value_hash("Paramètres ⁇")}
            baseline.write_text(json.dumps({"schema": "baseline.v1", "entries": [entry, entry2]}), encoding="utf-8")
            code, _, err = run_cli("--settings-dir", str(self.root), "audit", str(project), "--stdout",
                                   "--fail-on", "new")
            self.assertEqual(code, 0)
            self.assertIn("0 new hard finding(s)", err)
            baseline.write_text("{", encoding="utf-8")
            code, _, err = run_cli("--settings-dir", str(self.root), "audit", str(project), "--stdout",
                                   "--fail-on", "new")
            self.assertEqual(code, 1)
            self.assertIn("unreadable", err)

    def test_invalid_config_exits_1(self):
        """A project whose config breaks the schema is reported with its problems."""
        bad = self.root / "bad"
        (bad / ".saropa/translate").mkdir(parents=True)
        (bad / ".saropa/translate" / "config.json").write_text('{"schema": "x"}', encoding="utf-8")
        code, _, err = run_cli("--settings-dir", str(self.root), "audit", str(bad))
        self.assertEqual(code, 1)
        self.assertIn("schema: must be", err)


if __name__ == "__main__":
    unittest.main()
