"""Hook and CI rules (WS06 task 4): core.hooksPath unset, l10n checks with no automatic caller.

Why these tests: contacts tracks .githooks/pre-commit l10n guards but the
clone never set core.hooksPath, so they never ran; several projects have
locale checks that no workflow, hook or publish script calls.

Git refuses to track a folder named ".git", so the fixtures store it as
"dot_git" and each test copies the tree to a temporary folder and renames
it. Real clones, worktrees and global settings are LOCAL-VERIFY.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.configcheck import rules_hooks, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck") / "hooks"


class HookFixture(unittest.TestCase):
    """Copies a hooks fixture to a temporary folder with a real ".git" folder."""

    def materialize(self, case):
        """Temporary copy of fixture *case* with dot_git renamed to .git."""
        tmp = tempfile.TemporaryDirectory(prefix="ws06_hooks_")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / case
        shutil.copytree(FIXTURES / case, root)
        # The tracked stand-in becomes the folder the rule reads.
        (root / "dot_git").rename(root / ".git")
        return root


class HooksPathTests(HookFixture):
    """core.hooksPath against tracked hook folders."""

    def test_unset_reported(self):
        """.githooks/ tracked, no hooksPath in .git/config: reported at .git/config."""
        findings = run(self.materialize("fail"), "contacts", rules=[rules_hooks.HOOKSPATH])
        self.assertEqual([f.evidence for f in findings], [".git/config"])
        self.assertIn("unset", findings[0].detail)
        self.assertEqual(findings[0].audit_ref, "contacts #2")

    def test_set_passes(self):
        """hooksPath = .githooks: not reported."""
        self.assertEqual(run(self.materialize("pass"), "fixture", rules=[rules_hooks.HOOKSPATH]), [])

    def test_wrong_value_reported(self):
        """hooksPath pointing elsewhere is reported with the value."""
        root = self.materialize("pass")
        (root / ".git" / "config").write_text("[core]\n\thooksPath = scripts/hooks\n", encoding="utf-8")
        findings = run(root, "fixture", rules=[rules_hooks.HOOKSPATH])
        self.assertIn("set to 'scripts/hooks'", findings[0].detail)

    def test_husky_install_folder_passes(self):
        """Husky 9 sets hooksPath to .husky/_ ; that counts as active for .husky/."""
        root = self.materialize("fail")
        shutil.rmtree(root / ".githooks")
        (root / ".husky").mkdir()
        (root / ".husky" / "pre-commit").write_text("npm test\n", encoding="utf-8")
        (root / ".git" / "config").write_text('[core]\n\thooksPath = ".husky/_"\n', encoding="utf-8")
        self.assertEqual(run(root, "fixture", rules=[rules_hooks.HOOKSPATH]), [])

    def test_git_file_not_guessed(self):
        """A worktree's .git file is not followed: no finding rather than a guess."""
        root = self.materialize("fail")
        shutil.rmtree(root / ".git")
        (root / ".git").write_text("gitdir: ../elsewhere\n", encoding="utf-8")
        self.assertEqual(run(root, "fixture", rules=[rules_hooks.HOOKSPATH]), [])


class UnwiredCheckTests(HookFixture):
    """Localization checks with no automatic caller."""

    def test_unwired_reported(self):
        """check_l10n_keys.py named by no hook, workflow, publish script or package.json."""
        findings = run(self.materialize("fail"), "fixture", rules=[rules_hooks.UNWIRED])
        self.assertEqual([f.evidence for f in findings], ["scripts/check_l10n_keys.py"])

    def test_wired_passes(self):
        """The pre-commit hook calls it; its test file is not itself a check."""
        self.assertEqual(run(self.materialize("pass"), "fixture", rules=[rules_hooks.UNWIRED]), [])


if __name__ == "__main__":
    unittest.main()
