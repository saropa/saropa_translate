"""Contract C5 (``audit.v1``) checker (WS07 task 4 acceptance: output passes a C5 schema test).

Why these tests: WS08 renders reports from C5 and WS11 and WS16 read it, so
the checker is the contract. It must accept the plan's example shape and
the fixture, and refuse each way a producer can break it: missing or
renamed fields, an absolute path (C5 must be shareable), counts that do not
add up, a severity that contradicts its check id, and per-locale counts
that disagree with the findings list.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import copy  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.audit import c5  # noqa: E402

SAMPLE = _hub_env.fixture_dir("cli") / "audit_sample.json"
# The plan's example (WS07 plan, "Interface it provides"), made consistent.
PLAN_EXAMPLE = {
    "schema": "audit.v1", "generated_at": "2026-12-01T10:00:00Z", "hub_version": "0.0.0-dev",
    "validator_version": "1",
    "projects": [{"name": "saropa_lints", "locales": [{"locale": "de", "total": 2427, "present": 2418,
                                                       "missing": 9, "identical_allowed": 0,
                                                       "findings_by_check": {"parity.count": 1}}],
                  "findings": [{"resource": "l10n/bundle.l10n.de.json", "key": "k", "locale": "de",
                                "check_id": "parity.count", "severity": "hard", "english": "a {x}",
                                "value": "a", "detail": "d"}],
                  "config_findings": []}]}


class AcceptTests(unittest.TestCase):
    """Valid documents pass."""

    def test_plan_example(self):
        """The plan's example passes."""
        self.assertEqual(c5.check(PLAN_EXAMPLE), [])

    def test_fixture(self):
        """The CLI fixture passes (WS08 may copy it)."""
        self.assertEqual(c5.check(json.loads(SAMPLE.read_text(encoding="utf-8"))), [])

    def test_empty_projects(self):
        """An audit of no projects is valid (WS08 empty state)."""
        doc = {**PLAN_EXAMPLE, "projects": []}
        self.assertEqual(c5.check(doc), [])

    def test_old_findings_and_missing_texts(self):
        """The project check's extra lists (R-P12) pass when well formed."""
        doc = copy.deepcopy(PLAN_EXAMPLE)
        doc["projects"][0]["old_findings"] = [OLD_FINDING]
        doc["projects"][0]["missing_texts"] = [MISSING_TEXT]
        self.assertEqual(c5.check(doc), [])


# One old-check warning and one missing text, as the project check writes them.
OLD_FINDING = {"resource": "l10n/bundle.l10n.de.json", "key": "k2", "locale": "de", "kind": "garbage",
               "found_by": "verify_locales", "english": "Save", "value": "???", "detail": "d"}
MISSING_TEXT = {"resource": "l10n/bundle.l10n.de.json", "key": "k3", "locale": "de", "english": "Open"}


class ExtraListTests(unittest.TestCase):
    """``old_findings`` and ``missing_texts`` are refused when malformed (a reader would miscount)."""

    def check_with(self, name: str, value) -> list[str]:
        """Problems of the plan example with *name* set to *value*."""
        doc = copy.deepcopy(PLAN_EXAMPLE)
        doc["projects"][0][name] = value
        return c5.check(doc)

    def test_not_a_list(self):
        """Each list must be a list."""
        self.assertTrue(any("must be a list" in p for p in self.check_with("old_findings", {})))

    def test_absolute_path(self):
        """An absolute path is refused, so the audit file stays shareable."""
        row = {**MISSING_TEXT, "resource": "D:\\src\\p\\de.json"}
        self.assertTrue(any("relative path" in p for p in self.check_with("missing_texts", [row])))

    def test_wrong_types_and_fields(self):
        """found_by is text; a missing or unknown field is named."""
        bad = {**OLD_FINDING, "found_by": ["verify_locales"]}
        self.assertTrue(any("found_by" in p for p in self.check_with("old_findings", [bad])))
        extra = {**MISSING_TEXT, "value": "x"}
        self.assertTrue(any("unknown field" in p for p in self.check_with("missing_texts", [extra])))


class RefuseTests(unittest.TestCase):
    """Each break is named."""

    def broken(self, change) -> list[str]:
        """Problems of the plan example after *change* mutates a copy."""
        doc = copy.deepcopy(PLAN_EXAMPLE)
        change(doc)
        return c5.check(doc)

    def assert_problem(self, change, text: str):
        """*change* yields a problem containing *text*."""
        problems = self.broken(change)
        self.assertTrue(any(text in p for p in problems), problems)

    def test_absolute_resource_path(self):
        """POSIX, drive-letter and UNC paths are refused in resource and evidence."""
        for path in ("/home/x/l10n/de.json", "D:\\src\\p\\de.json", "\\\\share\\de.json"):
            self.assert_problem(lambda d, p=path: d["projects"][0]["findings"][0].update(resource=p),
                                "resource: must be a relative path")
        self.assert_problem(lambda d: d["projects"][0]["config_findings"].append(
            {"rule_id": "r", "severity": "high", "evidence": "C:/x", "detail": "d"}), "evidence")

    def test_project_name_must_not_be_a_path(self):
        """Projects are named, never located."""
        self.assert_problem(lambda d: d["projects"][0].update(name="D:\\src\\saropa_lints"), "name")

    def test_missing_and_unknown_fields(self):
        """A renamed field reads as one missing and one unknown."""
        def rename(d):
            d["projects"][0]["locales"][0]["absent"] = d["projects"][0]["locales"][0].pop("missing")
        problems = self.broken(rename)
        self.assertTrue(any("missing: missing" in p for p in problems))
        self.assertTrue(any("absent: unknown field" in p for p in problems))

    def test_counts_must_add_up(self):
        """present + missing = total."""
        self.assert_problem(lambda d: d["projects"][0]["locales"][0].update(present=1), "must equal total")

    def test_severity_follows_check_id(self):
        """parity.count is hard; calling it soft is refused."""
        self.assert_problem(lambda d: d["projects"][0]["findings"][0].update(severity="soft"), "is hard")

    def test_findings_by_check_matches_findings(self):
        """A per-locale count without its finding is refused."""
        self.assert_problem(lambda d: d["projects"][0]["findings"].clear(), "does not match")

    def test_bad_header(self):
        """Schema, time format and versions are checked."""
        self.assert_problem(lambda d: d.update(schema="audit.v2"), "schema")
        self.assert_problem(lambda d: d.update(generated_at="2026-12-01 10:00"), "generated_at")
        self.assert_problem(lambda d: d.update(hub_version=""), "hub_version")

    def test_not_an_object(self):
        """A list at the top is refused."""
        self.assertEqual(c5.check([]), ["top: must be an object"])


class WriteTests(unittest.TestCase):
    """write() never writes a document that breaks C5."""

    def test_refuses_and_writes_nothing(self):
        """A broken document raises C5Error and leaves no file."""
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "a.json"
            with self.assertRaises(c5.C5Error):
                c5.write(target, {**PLAN_EXAMPLE, "schema": "x"})
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_round_trip(self):
        """A valid document written and read back is equal."""
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "a.json"
            c5.write(target, PLAN_EXAMPLE)
            self.assertEqual(c5.read(target), PLAN_EXAMPLE)


if __name__ == "__main__":
    unittest.main()
