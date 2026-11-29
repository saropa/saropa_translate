"""Packaging rules (WS06 task 3): VSIX test output, caches, pipeline scripts; pub.dev l10n/.

Why these tests: the lints VSIX shipped out-test/ and out-ux/ (1,000 of
1,064 entries), the workspace VSIX ships its whole translation pipeline and
its .cache/ is neither ignored nor excluded (the leak that blocked lints on
Open VSX), and drift's .pubignore ships l10n/ to pub.dev consumers.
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

from hub.configcheck import rules_packaging, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck") / "packaging"


def details(rule, case):
    """Details of *rule* on fixture *case*."""
    return [f.detail for f in run(FIXTURES / case, "fixture", rules=[rule])]


class VsixRuleTests(unittest.TestCase):
    """.vscodeignore rules: fail fixture excludes out/ and src/ only; pass excludes the rest."""

    def test_test_output(self):
        """outDir of tsconfig.test.json is reported; the main tsconfig.json output is not."""
        found = details(rules_packaging.TEST_OUTPUT, "fail")
        self.assertEqual(len(found), 1)
        self.assertIn("out-test/", found[0])
        self.assertEqual(details(rules_packaging.TEST_OUTPUT, "pass"), [])

    def test_cache_folders(self):
        """Tool caches next to Python code and the pipeline's own .cache/ are probed."""
        found = details(rules_packaging.VSIX_CACHE, "fail")
        self.assertEqual([d.split(" ", 1)[0] for d in found],
                         [".pytest_cache/", "__pycache__/", "scripts/i18n/.cache/"])
        self.assertEqual(details(rules_packaging.VSIX_CACHE, "pass"), [])

    def test_pipeline_scripts(self):
        """scripts/i18n/ is reported once; scripts/library/ (runtime) is not."""
        found = details(rules_packaging.VSIX_PIPELINE, "fail")
        self.assertEqual(len(found), 1)
        self.assertIn("scripts/i18n/", found[0])
        self.assertEqual(details(rules_packaging.VSIX_PIPELINE, "pass"), [])

    def test_not_vsix_project(self):
        """Without a .vscodeignore the VSIX rules do not apply."""
        self.assertFalse(rules_packaging.TEST_OUTPUT.applies(FIXTURES / "dart_fail"))


class CacheIgnoreTests(unittest.TestCase):
    """Pipeline cache neither git-ignored nor package-excluded."""

    def test_cache_not_ignored(self):
        """No .gitignore or .vscodeignore entry covers the cache in fail; .gitignore .cache/ covers it in pass."""
        findings = run(FIXTURES / "fail", "saropa_workspace", rules=[rules_packaging.CACHE_NOT_IGNORED])
        self.assertEqual([f.evidence for f in findings], ["extension/scripts/i18n/generate_locales.py"])
        self.assertEqual(findings[0].audit_ref, "saropa_workspace #3")
        self.assertEqual(details(rules_packaging.CACHE_NOT_IGNORED, "pass"), [])


class PubignoreTests(unittest.TestCase):
    """.pubignore shipping l10n/."""

    def test_pubignore_l10n(self):
        """.pubignore without /l10n/ is reported; with it, not; an unpublished app is out of scope."""
        self.assertEqual(len(details(rules_packaging.PUBIGNORE, "dart_fail")), 1)
        self.assertEqual(details(rules_packaging.PUBIGNORE, "dart_pass"), [])
        self.assertFalse(rules_packaging.PUBIGNORE.applies(FIXTURES / "dart_app"))


if __name__ == "__main__":
    unittest.main()
