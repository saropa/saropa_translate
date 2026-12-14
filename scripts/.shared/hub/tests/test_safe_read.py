"""``safe_read`` (reads that name the file and purpose) and ``crash.note_exit`` (a child's non-zero exit is recorded).

Fakes only: temporary files and stand-in result objects; no model, server, download or translation is touched and
the owner go-ahead variable is never set. Logs go to the isolated temporary folder (``_isolation``).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import log_layout  # noqa: E402
import safe_read  # noqa: E402
from hub import causes, crash  # noqa: E402


class SafeReadTests(unittest.TestCase):
    """The same exception types escape (callers keep working), now carrying the file and purpose."""

    def setUp(self):
        """A scratch folder per test."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_good_reads_return_the_content(self):
        """Text, bytes and JSON come back exactly as the plain calls would give them."""
        path = self.dir / "a.json"
        path.write_text('{"k": 1}', encoding="utf-8")
        self.assertEqual(safe_read.read_text(path, "t", encoding="utf-8"), '{"k": 1}')
        self.assertEqual(safe_read.read_bytes(path, "t"), b'{"k": 1}')
        self.assertEqual(safe_read.read_json(path, "t", encoding="utf-8"), {"k": 1})
        self.assertEqual(safe_read.loads('[1]', "t"), [1])

    def test_missing_file_keeps_its_type_and_gains_a_note(self):
        """FileNotFoundError still escapes (existing handlers work) and says what was being read."""
        path = self.dir / "gone.json"
        with self.assertRaises(FileNotFoundError) as caught:
            safe_read.read_text(path, "the gone file")
        self.assertIn("while reading the gone file", " ".join(getattr(caught.exception, "__notes__", [])))

    def test_bad_json_names_the_file_and_classifies_as_unreadable(self):
        """A JSON error keeps its type, gets ``filename``, and the cause classifier then names the file."""
        path = self.dir / "bad.json"
        path.write_text("{nope", encoding="utf-8")
        with self.assertRaises(json.JSONDecodeError) as caught:
            safe_read.read_json(path, "a settings file", encoding="utf-8")
        self.assertEqual(caught.exception.filename, str(path))
        cause = causes.classify(caught.exception)
        self.assertEqual(cause.code, "file_unreadable")
        self.assertEqual(cause.facts.get("file"), str(path))

    def test_bad_bytes_keep_their_type(self):
        """A UnicodeDecodeError still escapes as itself, annotated."""
        path = self.dir / "bin.txt"
        path.write_bytes(b"\xff\xfe\x00bad")
        with self.assertRaises(UnicodeDecodeError) as caught:
            safe_read.read_text(path, "a text file", encoding="utf-8")
        self.assertEqual(caught.exception.filename, str(path))

    def test_annotating_never_hides_the_error(self):
        """An exception that cannot take attributes still reaches the caller unchanged."""
        class Frozen(ValueError):
            """An error whose attribute set fails."""

            def __setattr__(self, name, value):
                raise AttributeError(name)

        # _annotate swallows the failed annotation; the raise in the caller is untouched.
        safe_read._annotate(Frozen("x"), "p", "w")


class NoteExitTests(unittest.TestCase):
    """A child program's failure is left in the error log; success and non-results are not."""

    def setUp(self):
        """Each test gets its own log folder."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {log_layout.LOG_DIR_ENV: self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _log(self) -> str:
        """The error log's text, or empty when nothing was written."""
        path = crash.errors_log_path()
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def test_non_zero_exit_is_recorded_with_stderr_tail(self):
        """Exit code, context and the end of stderr land in the log."""
        done = SimpleNamespace(returncode=5, stderr=b"ERROR: Access is denied.")
        self.assertTrue(crash.note_exit("test kill pid 9", done))
        text = self._log()
        self.assertIn("program exit code 5 in test kill pid 9", text)
        self.assertIn("Access is denied", text)

    def test_success_and_ignored_codes_write_nothing(self):
        """Zero and the caller's own ok codes are not errors."""
        self.assertFalse(crash.note_exit("x", SimpleNamespace(returncode=0, stderr="")))
        self.assertFalse(crash.note_exit("x", SimpleNamespace(returncode=128, stderr=""), ok_codes=(0, 128)))
        self.assertEqual(self._log(), "")

    def test_non_results_are_ignored(self):
        """A test double without an integer code never raises and never writes."""
        self.assertFalse(crash.note_exit("x", object()))
        self.assertFalse(crash.note_exit("x", mock.MagicMock()))
        self.assertEqual(self._log(), "")


if __name__ == "__main__":
    unittest.main()
