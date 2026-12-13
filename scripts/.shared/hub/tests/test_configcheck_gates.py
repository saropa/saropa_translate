"""Quality-gate rules: empty required-keys file, baseline that grew, report-only garble gate.

Why these tests: contacts ships a required-keys guard with an empty list, baselines that hide a
backlog and a garble gate that returns 0 unless a flag is set. Each rule must fire on that shape,
stay quiet on the healthy shape, and show its fix sentence and title in the Issues tab text.

Fixtures are built in temp folders; no real project and no real cache is read.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.configcheck import notefix, rules_gates, run  # noqa: E402
from hub.configcheck.runner import all_rules  # noqa: E402
from hub.l10n import t  # noqa: E402

# The shape of contacts' regen script: blocks only when the flag or variable opts in.
_REPORT_ONLY = (
    "import os\n"
    "def gate(fail_on_garble=None):\n"
    "    # garble audit\n"
    "    env_fail = os.environ.get('SAROPA_L10N_FAIL_ON_GARBLE') == '1'\n"
    "    return 1 if env_fail else 0\n")
# A gate that blocks unless the variable turns it off.
_BLOCKING = (
    "import os\n"
    "# garble audit\n"
    "def gate():\n"
    "    return 0 if os.environ.get('SAROPA_L10N_FAIL_ON_GARBLE') == '0' else 1\n"
    "ON = os.environ.get('SAROPA_L10N_FAIL_ON_GARBLE') != '0'\n")


class _Project(unittest.TestCase):
    """A temp project folder the tests write files into."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="gates_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, rel: str, text: str) -> None:
        """Write *text* at *rel* under the project."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def findings(self, rule):
        """Findings of one rule over the project."""
        return run(self.root, "contacts", rules=[rule])


class RequiredKeysTests(_Project):
    """The required-keys guard file."""

    def test_empty_list_reported(self):
        """An empty required_keys list is reported at the file."""
        self.put("scripts/audit/ci/l10n_required_keys.json", json.dumps({"required_keys": []}))
        found = self.findings(rules_gates.REQUIRED_EMPTY)
        self.assertEqual([f.evidence for f in found], ["scripts/audit/ci/l10n_required_keys.json"])
        self.assertEqual(found[0].audit_ref, "contacts #13")

    def test_filled_list_passes(self):
        """A list with a key is not reported."""
        self.put("l10n_required_keys.json", json.dumps({"required_keys": ["consentText"]}))
        self.assertEqual(self.findings(rules_gates.REQUIRED_EMPTY), [])

    def test_unparseable_file_reported(self):
        """A file that cannot be parsed is not a pass."""
        self.put("l10n_required_keys.json", "{ nope")
        self.assertEqual(len(self.findings(rules_gates.REQUIRED_EMPTY)), 1)

    def test_no_file_does_not_apply(self):
        """A project without the file is skipped."""
        self.assertFalse(rules_gates.REQUIRED_EMPTY.applies(self.root))


class BaselineGrewTests(_Project):
    """Baselines that hold more than the total they record."""

    def test_counts_above_total_reported(self):
        """Per-file counts summing past total_hardcoded are reported with the difference."""
        self.put("l10n_hardcoded_baseline.json", json.dumps(
            {"total_hardcoded": 2, "files_with_hardcoded": 2, "counts": {"a.dart": 2, "b.dart": 1}}))
        found = self.findings(rules_gates.BASELINE_GREW)
        self.assertEqual(len(found), 1)
        self.assertIn("1 added", found[0].detail)

    def test_pairs_above_total_reported(self):
        """Keys under pairs past total_keys are reported."""
        self.put("l10n_repetition_baseline.json", json.dumps(
            {"total_keys": 2, "locales": 1, "pairs": {"de": ["a", "b", "c"]}}))
        self.assertEqual(len(self.findings(rules_gates.BASELINE_GREW)), 1)

    def test_matching_or_smaller_passes(self):
        """Equal or fewer entries than the total is not growth."""
        self.put("l10n_hardcoded_baseline.json", json.dumps(
            {"total_hardcoded": 3, "files_with_hardcoded": 2, "counts": {"a.dart": 2, "b.dart": 1}}))
        self.put("l10n_repetition_baseline.json", json.dumps(
            {"total_keys": 5, "locales": 1, "pairs": {"de": ["a", "b"]}}))
        self.assertEqual(self.findings(rules_gates.BASELINE_GREW), [])

    def test_unparseable_baseline_left_to_other_rule(self):
        """Broken JSON is not this rule's finding and does not crash it."""
        self.put("x_baseline.json", "{ nope")
        self.assertEqual(self.findings(rules_gates.BASELINE_GREW), [])


class ReportOnlyGateTests(_Project):
    """The garble gate default."""

    def test_opt_in_gate_reported_with_line(self):
        """A gate blocking only on the variable is reported at the first line naming the opt-in."""
        self.put("scripts/l10n/regen.py", _REPORT_ONLY)
        found = self.findings(rules_gates.REPORT_ONLY)
        self.assertEqual([f.evidence for f in found], ["scripts/l10n/regen.py:2"])
        self.assertIn("fail_on_garble", found[0].detail)

    def test_default_blocking_gate_passes(self):
        """A variable that only disables the gate means it blocks by default."""
        self.put("scripts/l10n/regen.py", _BLOCKING)
        self.assertEqual(self.findings(rules_gates.REPORT_ONLY), [])

    def test_unrelated_script_ignored(self):
        """A script with no garble gate is not matched."""
        self.put("scripts/build.py", "print('hi')\n")
        self.assertFalse(rules_gates.REPORT_ONLY.applies(self.root))


class FixTextTests(unittest.TestCase):
    """Every new rule shows its fix sentence and title in the Issues tab."""

    def test_each_rule_registered_with_fix_and_title(self):
        """Registered once, own fix (not the generic one), own title."""
        ids = {r.rule_id for r in all_rules()}
        for rule in rules_gates.RULES:
            self.assertIn(rule.rule_id, ids)
            self.assertNotEqual(notefix.fix_for(rule.rule_id), t("health.fix._generic"))
            self.assertNotEqual(notefix.title_for(rule.rule_id, {}), rule.rule_id)


if __name__ == "__main__":
    unittest.main()
