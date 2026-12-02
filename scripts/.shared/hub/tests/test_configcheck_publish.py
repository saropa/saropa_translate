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

import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.configcheck import rules_publish, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck") / "publish"


def evidence(rule, case):
    """Evidence strings of *rule* on fixture *case* ("fail" or "pass")."""
    return [f.evidence for f in run(FIXTURES / case, "fixture", rules=[rule])]


def project(test, tree):
    """Temporary project holding *tree* ({relative path: text}); removed after the test."""
    tmp = tempfile.TemporaryDirectory(prefix="ws06_publish_")
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    for rel_path, text in tree.items():
        (root / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (root / rel_path).write_text(text, encoding="utf-8")
    return root


class AddAllMatcherTests(unittest.TestCase):
    """Matcher defects of git.add_all_in_autocommit seen on real projects."""

    def rule(self, root):
        """Evidence of the git add rule on *root*."""
        return [f.evidence for f in run(root, "fixture", rules=[rules_publish.ADD_ALL])]

    def test_trailing_comment_not_reported(self):
        """contacts hook_block_big_commit.py: a comment beside unrelated code names git add -A."""
        root = project(self, {"hooks/hook.py": "def f(kind, words):\n"
                              "    if kind in STAGERS:  # nested adds (`$(git add -A)`) count too\n"
                              "        return words\n"})
        self.assertEqual(self.rule(root), [])

    def test_docstring_and_printed_hint_not_reported(self):
        """radiance and saropa.com: a docstring step list and a printed hint do not run git add."""
        root = project(self, {"publish.py": '"""Steps:\n6. STAGE - git add -A\n"""\n\n\ndef dry():\n'
                              '    print("  Would run: git add -A, commit, push.")\n'})
        self.assertEqual(self.rule(root), [])

    def test_real_calls_still_reported(self):
        """Argument lists, shell-text runs and a bare shell line still fire."""
        root = project(self, {"commit.py": 'import os, subprocess\n\n\ndef c(git):\n'
                              '    subprocess.run([git, "add", "-u"])\n'
                              '    os.system("git add -A && git commit -m x")\n',
                              "commit.sh": "git add --all\n"})
        self.assertEqual(self.rule(root), ["commit.py:5", "commit.py:6", "commit.sh:1"])


class IgnorableMatcherTests(unittest.TestCase):
    """Release scripts inside a publish/ folder and WARN-only steps (patterns too narrow before)."""

    def test_publish_folder_and_warn_reported(self):
        """saropa-log-capture keeps its release code in scripts/modules/publish/; a WARN print is warn-only."""
        root = project(self, {"scripts/modules/publish/orchestrator.py":
                              "def run_steps():\n    ok = regen_l10n_manifest()\n    if not ok:\n"
                              '        print_yellow("    WARN: manifest regeneration failed")\n'})
        found = [f.evidence for f in run(root, "fixture", rules=[rules_publish.IGNORABLE])]
        self.assertEqual(found, ["scripts/modules/publish/orchestrator.py:2"])

    def test_description_text_is_not_a_marker(self):
        """The hub's own rule file: "can be ignored or is advisory" in a summary describes, it does not skip."""
        root = project(self, {"configcheck/rules_publish.py":
                              'R = Rule(\n    rule_id="publish.l10n_step_ignorable",\n'
                              '    summary="Publish-time localization step can be ignored or is advisory")\n'})
        self.assertEqual(run(root, "fixture", rules=[rules_publish.IGNORABLE]), [])

    def test_blocking_step_in_publish_folder_passes(self):
        """The same folder with a step that stops the release is not reported."""
        root = project(self, {"scripts/modules/publish/orchestrator.py":
                              '"""Runs the l10n audit; a gap can never be ignored."""\n'
                              "def run_steps():\n    if not regen_l10n_manifest():  # type: ignore[call]\n"
                              '        raise SystemExit("manifest regeneration failed")\n'})
        self.assertEqual(run(root, "fixture", rules=[rules_publish.IGNORABLE]), [])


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
