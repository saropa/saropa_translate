"""Regression test: ``build.py check`` runs on a cp1252 console.

Why: on the owner's Windows console without ``PYTHONUTF8=1``, the check command
crashed with ``UnicodeEncodeError`` while printing the U+25B6 heading of
the spelling report (reported by the storage stream). The check command now
reconfigures stdout and stderr to UTF-8 at start; this test runs it in a
child process with a cp1252 output encoding and UTF-8 mode off, which is
the crash setup, and expects exit 0.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though the check command touches no cache.
_SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import os  # noqa: E402
import subprocess  # noqa: E402
import unittest  # noqa: E402

REPO = _SHARED.parents[1]
# The check command runs through the build entry point, the way the owner
# types it, so build.py's step exit code handling is covered too.
ENTRY = REPO / "scripts" / "build.py"


class CheckConsoleTests(unittest.TestCase):
    """The check command on a console that cannot encode U+25B6."""

    def test_cp1252_console_exits_zero(self):
        """With PYTHONIOENCODING=cp1252 and PYTHONUTF8=0, the check command passes and prints its report."""
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "cp1252"
        env["PYTHONUTF8"] = "0"
        # -B: a check run must not leave __pycache__ folders in the repo. stdin is closed: with
        # output captured, a failed check on an inherited console would ask a hidden question.
        result = subprocess.run([sys.executable, "-B", str(ENTRY), "check"], env=env, cwd=str(REPO),
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=300, check=False)
        stderr = result.stderr.decode("utf-8", errors="replace")
        self.assertNotIn("UnicodeEncodeError", stderr)
        self.assertEqual(result.returncode, 0, stderr)
        # The heading still reaches the console, encoded as UTF-8.
        self.assertIn("▶ US English Spelling Check".encode("utf-8"), result.stdout)


if __name__ == "__main__":
    unittest.main()
