"""Publish and commit rules (WS06 task 2): ignorable l10n steps, git add -u/-A auto-commits.

Why these tests: five projects can publish with a failing or skipped
localization step, and saropa.com's translation auto-commit runs
"git add -u", staging every tracked change in the repository.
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

from hub.configcheck import rules_publish, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck") / "publish"


def evidence(rule, case):
    """Evidence strings of *rule* on fixture *case* ("fail" or "pass")."""
    return [f.evidence for f in run(FIXTURES / case, "fixture", rules=[rule])]


class PublishRuleTests(unittest.TestCase):
    """One triggering and one passing fixture per publish rule."""

    def test_l10n_step_ignorable(self):
        """check=False, except Exception and continue-on-error near an l10n step are reported."""
        found = evidence(rules_publish.IGNORABLE, "fail")
        self.assertIn(".github/workflows/ci.yml:4", found)
        self.assertTrue(any(item.startswith("scripts/publish.py:") for item in found))
        # check=True with no try/except, and a workflow without continue-on-error, pass.
        self.assertEqual(evidence(rules_publish.IGNORABLE, "pass"), [])

    def test_git_add_all(self):
        """Argument-list and shell forms are both reported; "git add -- files" and comments are not."""
        findings = run(FIXTURES / "fail", "fixture", rules=[rules_publish.ADD_ALL])
        self.assertEqual([f.evidence for f in findings], ["scripts/publish.py:13", "scripts/translate.sh:3"])
        self.assertIn("git add -u", findings[0].detail)
        self.assertEqual(evidence(rules_publish.ADD_ALL, "pass"), [])


if __name__ == "__main__":
    unittest.main()
