"""Tests for the secret gate in ``.githooks/pre-commit`` (WS01 task 6).

Why: owner ruling R26 says no API key may reach history. WS20 wrote the
scanner (``scripts/.shared/hooks/secret_guard.py``); these tests prove the hook
actually calls it on staged content: a staged fake key blocks the commit
and an ordinary staged file passes. Each test runs the real hook in a
throwaway git repository holding a copy of ``scripts/`` and ``.githooks/``,
so the owner's repository and index are never touched.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though the hook touches no cache.
_SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

REPO = _SHARED.parents[1]
# Built at run time so this file itself holds no key-shaped literal and its
# own commit passes the gate it tests. Fake: a known prefix plus filler.
FAKE_KEY = "sk-ant-" + "Fake0Key1For2Hook3Test4Only5"
SH = shutil.which("sh")
GIT = shutil.which("git")


@unittest.skipUnless(SH and GIT, "needs sh and git on PATH (Git for Windows provides both)")
class SecretGateTests(unittest.TestCase):
    """The pre-commit hook runs secret_guard.py on staged files."""

    def setUp(self):
        """Throwaway git repo with copies of scripts/ and .githooks/."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_hook_test_")
        self.root = Path(self._tmp.name)
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
        shutil.copytree(REPO / "scripts", self.root / "scripts", ignore=ignore)
        shutil.copytree(REPO / ".githooks", self.root / ".githooks")
        self._git("init", "-q")

    def tearDown(self):
        """Remove the throwaway repo."""
        self._tmp.cleanup()

    def _git(self, *args):
        """Run git in the throwaway repo; fail the test on a git error."""
        subprocess.run([GIT, *args], cwd=str(self.root), check=True, capture_output=True)

    def _stage(self, name, text):
        """Write *name* and stage it by explicit path."""
        (self.root / name).write_text(text, encoding="utf-8")
        self._git("add", "--", name)

    def _hook(self):
        """Run the pre-commit hook as git would; returns the completed process."""
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run([SH, ".githooks/pre-commit"], cwd=str(self.root), env=env,
                              capture_output=True, timeout=120, check=False)

    def test_staged_fixture_key_blocks(self):
        """A staged file holding a provider-shaped key fails the hook without printing the key."""
        self._stage("config.py", f'ENGINE = "remote"\nkey = "{FAKE_KEY}"\n')
        result = self._hook()
        stderr = result.stderr.decode("utf-8", errors="replace")
        self.assertNotEqual(result.returncode, 0, stderr)
        self.assertIn("config.py:2:", stderr)
        self.assertNotIn(FAKE_KEY, stderr + result.stdout.decode("utf-8", errors="replace"))

    def test_staged_key_is_read_from_the_index(self):
        """Removing the key from the working copy after staging still blocks: the index is scanned."""
        self._stage("config.py", f'key = "{FAKE_KEY}"\n')
        (self.root / "config.py").write_text('key = "none"\n', encoding="utf-8")
        self.assertNotEqual(self._hook().returncode, 0)

    def test_normal_file_passes(self):
        """An ordinary staged file passes every gate."""
        self._stage("notes.md", "# Notes\n\nThe hub color settings are documented here.\n")
        result = self._hook()
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))


if __name__ == "__main__":
    unittest.main()
