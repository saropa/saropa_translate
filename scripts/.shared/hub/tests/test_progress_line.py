"""Progress lines (contract C-A) and the stub commands of the screen rebuild.

Why these tests: 21 packages build against the line format and the command
lines before the commands exist. The line must appear only when a screen
asks for it, stay one ASCII line on stderr (never stdout, which carries the
result), and never fail the work; each stub must accept the contract's flags
and exit 2, so nothing mistakes it for a result.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402
from hub.cli import _common  # noqa: E402

PREFIX = "saropa-progress: "


def emit(mode: str | None, *args, **kwargs) -> tuple[str, str]:
    """Call ``progress`` with the variable set to *mode* (None: unset); returns ``(stdout, stderr)``."""
    out, err = io.StringIO(), io.StringIO()
    # patch.dict restores the environment afterwards, removed keys included.
    with mock.patch.dict(os.environ), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        os.environ.pop(_common.PROGRESS_ENV, None)
        if mode is not None:
            os.environ[_common.PROGRESS_ENV] = mode
        _common.progress(*args, **kwargs)
    return out.getvalue(), err.getvalue()


class ProgressLineTests(unittest.TestCase):
    """The line a screen reads."""

    def test_silent_without_the_variable(self):
        """No variable, or another value: nothing at all, so console output is unchanged."""
        for mode in (None, "", "1", "text"):
            with self.subTest(mode=mode):
                self.assertEqual(emit(mode, "Reading German", 3, 8), ("", ""))

    def test_full_line(self):
        """The contract's example, byte for byte, on stderr only."""
        out, err = emit("json", "Reading German", 3, 8, "de", "read_locale")
        self.assertEqual(out, "")
        self.assertEqual(err, PREFIX + '{"v":1,"step":"read_locale","label":"Reading German",'
                                       '"done":3,"total":8,"item":"de"}\n')

    def test_unknown_counts_are_left_out(self):
        """No total means an indeterminate bar: the field is absent, never null or 0."""
        _out, err = emit("json", "Looking for unused text", step="unused")
        self.assertEqual(json.loads(err[len(PREFIX):]), {"v": 1, "step": "unused", "label": "Looking for unused text"})

    def test_zero_is_a_known_count(self):
        """done=0 is sent: nothing finished yet is not the same as unknown."""
        record = json.loads(emit("json", "x", 0, 5)[1][len(PREFIX):])
        self.assertEqual((record["done"], record["total"], record["step"]), (0, 5, ""))

    def test_one_ascii_line_whatever_the_text(self):
        """Line breaks and non-ASCII text are escaped, so a code page or a newline cannot break the line."""
        label, item = "Reading Japanese (日本語) ", "a\nb"
        _out, err = emit("json", label, item=item)
        self.assertTrue(err.isascii())
        self.assertEqual(len(err.splitlines()), 1)
        record = json.loads(err[len(PREFIX):])
        self.assertEqual((record["label"], record["item"]), (label, item))

    def test_a_closed_stderr_never_fails_the_work(self):
        """The reader going away is ignored."""
        closed = io.StringIO()
        closed.close()
        with mock.patch.dict(os.environ, {_common.PROGRESS_ENV: "json"}), contextlib.redirect_stderr(closed):
            _common.progress("x")


class StubCommandTests(unittest.TestCase):
    """The six new commands parse the contract's command lines and say they are not built."""

    # One accepted command line per form in docs/contracts/. health is built
    # (hub/tests/test_health.py covers its command line), so it is not here.
    LINES = (
        ("repair", "P", "--preview", "--json", "--select", "F", "--locale", "de"),
        ("repair", "P", "--apply", "--select", "F", "--json"),
        ("render", "--serve"),
        ("render", "--json", "--request", "F"),
        ("lookup", "--serve", "--project", "FOLDER"),
        ("projconf", "FOLDER", "show", "--json"),
        ("projconf", "FOLDER", "change", "--op", "add-locale", "--value", "de", "--json"),
        ("projconf", "FOLDER", "save", "--preview", "--json"),
        ("projconf", "FOLDER", "save", "--apply", "--json"),
        ("guard", "FOLDER", "status", "--json"),
        ("guard", "FOLDER", "install", "--preview", "--json"),
        ("guard", "FOLDER", "remove", "--json"),
    )

    def setUp(self):
        """An empty hub folder, so no real settings are read."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_stub_test_")

    def tearDown(self):
        """Remove it."""
        self._tmp.cleanup()

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of one command line, in English."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", self._tmp.name, *argv])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def test_each_form_exits_2_and_prints_no_result(self):
        """Exit 2, nothing on stdout, and the stub message (not an argparse error)."""
        for argv in self.LINES:
            with self.subTest(argv=argv):
                code, out, err = self.run_cli(*argv)
                self.assertEqual((code, out), (2, ""))
                self.assertEqual(err.strip(), "This command is not built yet.")

    def test_a_write_needs_its_mode(self):
        """Leaving out --preview and --apply is a usage error, so no write is ever a default."""
        for argv in (("repair", "P"), ("projconf", "FOLDER", "save")):
            with self.subTest(argv=argv):
                code, _out, err = self.run_cli(*argv)
                self.assertEqual(code, 2)
                self.assertIn("--preview", err)


if __name__ == "__main__":
    unittest.main()
