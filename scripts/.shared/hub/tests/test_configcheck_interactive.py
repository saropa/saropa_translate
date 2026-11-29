"""Interactive-default rule (WS06 task 5): a menu default that starts machine translation.

Why this test: the audit's only critical finding (drift advisor #1) is a
menu whose default on Enter or EOF is "3" or "5", both of which call
run_translate_action(..., confirmed=True). The fail fixture reproduces that
pattern from the audit text; the pass fixture defaults to audit or exit.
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

from hub.configcheck import rules_interactive, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck") / "interactive"
RULE = rules_interactive.DEFAULT_STARTS_MT


class InteractiveDefaultTests(unittest.TestCase):
    """Triggering and passing menus."""

    def test_default_starts_translation(self):
        """The conditional default "3" is reported once, as critical, citing the translate call."""
        findings = run(FIXTURES / "fail", "saropa_drift_advisor", rules=[RULE])
        self.assertEqual([f.evidence for f in findings], ["scripts/l10n/cli.py:12"])
        self.assertEqual(findings[0].severity, "critical")
        self.assertIn("run_translate_action", findings[0].detail)
        self.assertEqual(findings[0].audit_ref, "saropa_drift_advisor #1")

    def test_safe_defaults_pass(self):
        """Defaults "1"/"0" and a preview default "2" (read-only name) are not reported."""
        self.assertEqual(run(FIXTURES / "pass", "fixture", rules=[RULE]), [])

    def test_option_default_ignored(self):
        """An argparse default equal to a translate choice is not a menu default."""
        choices = rules_interactive._mt_choices(
            (FIXTURES / "fail" / "scripts" / "l10n" / "cli.py").read_text(encoding="utf-8").splitlines())
        self.assertEqual(set(choices), {"3", "4", "5"})
        lines = [f.evidence for f in run(FIXTURES / "fail", "fixture", rules=[RULE])]
        self.assertNotIn("scripts/l10n/cli.py:6", lines)


if __name__ == "__main__":
    unittest.main()
