"""Engine-setting rules (WS06 task 2): Ollama URL, OLLAMA_HOST scheme, num_ctx, ungated serve or pull.

Why these tests: the audit found every pipeline sets up Ollama differently
(literal URLs, a scheme-less OLLAMA_HOST, num_ctx from unset to 1024) and
three start the daemon or pull a model with no confirmation. Each rule gets
one fixture that triggers it and one that passes.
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

from hub.configcheck import rules_engine, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck") / "engine"


def evidence(rule, case):
    """Evidence strings of *rule* on fixture *case* ("fail" or "pass")."""
    return [f.evidence for f in run(FIXTURES / case, "fixture", rules=[rule])]


class EngineRuleTests(unittest.TestCase):
    """One triggering and one passing fixture per engine rule."""

    def test_hardcoded_url(self):
        """A literal localhost:11434 counts only in a file that never reads OLLAMA_HOST."""
        self.assertEqual(evidence(rules_engine.HARDCODED_URL, "fail"), ["scripts/qwen_engine.py:5"])
        self.assertEqual(evidence(rules_engine.HARDCODED_URL, "pass"), [])

    def test_host_without_scheme(self):
        """OLLAMA_HOST read with no scheme check; the passing file adds http:// when missing."""
        self.assertEqual(evidence(rules_engine.HOST_NO_SCHEME, "fail"), ["scripts/host_engine.py:4"])
        self.assertEqual(evidence(rules_engine.HOST_NO_SCHEME, "pass"), [])

    def test_num_ctx_missing(self):
        """A model request in a file with no num_ctx; host_engine.py sets it and is not reported."""
        self.assertEqual(evidence(rules_engine.NUM_CTX, "fail"), ["scripts/qwen_engine.py:5"])
        self.assertEqual(evidence(rules_engine.NUM_CTX, "pass"), [])

    def test_serve_or_pull_without_gate(self):
        """ollama serve with no prompt is reported; the same call behind input() is not."""
        findings = run(FIXTURES / "fail", "fixture", rules=[rules_engine.SERVE_PULL])
        self.assertEqual([f.evidence for f in findings], ["scripts/qwen_engine.py:9"])
        self.assertIn("ollama serve", findings[0].detail)
        self.assertEqual(evidence(rules_engine.SERVE_PULL, "pass"), [])

    def test_audit_reference_by_project(self):
        """A project named in the audit gets the matching reference; others get None."""
        rule = rules_engine.SERVE_PULL
        named = run(FIXTURES / "fail", "saropa.com", rules=[rule])
        self.assertEqual(named[0].audit_ref, "saropa.com #6")
        self.assertIsNone(run(FIXTURES / "fail", "elsewhere", rules=[rule])[0].audit_ref)


if __name__ == "__main__":
    unittest.main()
