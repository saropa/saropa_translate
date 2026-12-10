"""The log layout (``log_layout``): dated folders, live writes, headers, footers and lists.

Every folder is temporary; the i18n test isolation is loaded first so the
hub folder, the cache and the log folder all point at throwaway folders.
Nothing runs a model or a translation.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401 - first: temp cache, settings and log folders
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(SHARED / "i18n"))
import log_layout  # noqa: E402


class LayoutTest(unittest.TestCase):
    """Names and folders follow reports/YYYYMMDD/YYYYMMDD_HHMMSS_<what>.log."""

    def setUp(self) -> None:
        """A fresh temporary reports folder per test."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        """Remove the temporary folder."""
        self._tmp.cleanup()

    def test_dated_name(self) -> None:
        """The day folder and the stamp come from the time; the what is a safe file-name part."""
        when = datetime(2026, 12, 10, 14, 5, 9)
        path = log_layout.log_path(self.root, "Translate run!", when)
        self.assertEqual(path, self.root / "20261210" / "20261210_140509_translate_run.log")
        self.assertTrue(path.is_file())

    def test_second_log_same_second_gets_number(self) -> None:
        """Two logs in one second never share a file."""
        when = datetime(2026, 12, 10, 14, 5, 9)
        first = log_layout.log_path(self.root, "x", when)
        second = log_layout.log_path(self.root, "x", when)
        self.assertNotEqual(first, second)
        self.assertTrue(second.name.endswith("_x_2.log"))

    def test_hub_reports_honors_override(self) -> None:
        """The isolation's log folder is the hub reports folder in tests."""
        self.assertEqual(log_layout.hub_reports(), Path(os.environ[log_layout.LOG_DIR_ENV]))

    def test_no_project_goes_to_hub(self) -> None:
        """Hub-level work has no project folder."""
        self.assertEqual(log_layout.project_reports(None), log_layout.hub_reports())

    def test_live_log_written_before_close(self) -> None:
        """The header and output are on disk while the work still runs; the footer says how it ended."""
        log = log_layout.open_log(self.root, "translate_run", command=["translate.py", "run"], project="C:/p")
        log.write("line one\n")
        text = log.path.read_text(encoding="utf-8")
        self.assertIn("what: translate_run", text)
        self.assertIn("command: translate.py run", text)
        self.assertIn("line one", text)
        self.assertEqual(log_layout.describe(log.path)["outcome"], "running")
        log.close(3, "Ollama is not running")
        info = log_layout.describe(log.path)
        self.assertEqual((info["outcome"], info["code"], info["cause"], info["project"]),
                         ("failed", 3, "Ollama is not running", "C:/p"))

    def test_keys_are_removed(self) -> None:
        """A key shape never reaches the file."""
        # Made-up values assembled at run time, so the repository's key guard sees no key shape.
        named = "abcdefgh" + "12345678"
        shaped = "s" + "k-" + "ABCDEFGHIJ" * 2
        log = log_layout.open_log(self.root, "k")
        log.write(f"api_key={named} {shaped}\n")
        log.close(0)
        text = log.path.read_text(encoding="utf-8")
        self.assertNotIn(named, text)
        self.assertNotIn(shaped, text)

    def test_context_manager_logs_traceback(self) -> None:
        """An exception inside the block is logged with its traceback and re-raised."""
        with self.assertRaises(RuntimeError):
            with log_layout.open_log(self.root, "crash") as log:
                raise RuntimeError("model ran out of memory")
        text = log.path.read_text(encoding="utf-8")
        self.assertIn("Traceback", text)
        self.assertIn("cause: RuntimeError: model ran out of memory", text)

    def test_dead_process_without_footer_reads_ended(self) -> None:
        """A log whose process is gone and that has no footer ended without a result."""
        path = log_layout.log_path(self.root, "stuck")
        path.write_text(f"{log_layout.HEADER_MARK}\nwhat: stuck\npid: 999999\n--- output ---\n", encoding="utf-8")
        self.assertEqual(log_layout.describe(path)["outcome"], "ended")

    def test_find_lists_dated_and_old_flat_logs(self) -> None:
        """Old flat logs stay findable beside the dated ones; other files are not listed."""
        old = self.root / "20261101_101010_saropa_translate.log"
        old.write_text("Translating\ntranslate.py run\nstarted x\nended exit 0\n", encoding="utf-8")
        (self.root / "report.html").write_text("<html>", encoding="utf-8")
        new = log_layout.open_log(self.root, "new")
        new.close(0)
        found = log_layout.find_logs([self.root])
        self.assertEqual(set(found), {old, new.path})
        self.assertEqual(log_layout.describe(old)["outcome"], "done")

    def test_read_from_tails(self) -> None:
        """A tail read returns the new part and the next offset."""
        log = log_layout.open_log(self.root, "tail")
        text, offset = log_layout.read_from(log.path, 0)
        log.write("more\n")
        more, _ = log_layout.read_from(log.path, offset)
        self.assertIn("what: tail", text)
        self.assertEqual(more, "more\n")
        log.close(0)


if __name__ == "__main__":
    unittest.main()
