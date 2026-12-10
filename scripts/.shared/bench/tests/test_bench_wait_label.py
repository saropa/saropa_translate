"""A compare run waiting for the GPU says why on its run bar, with numbers (owner: "not useful errors").

Only the label code runs: no GPU, no Ollama, no mutex. ``_bench_env`` blocks
sockets and subprocesses, and no test sets the owner go-ahead.
"""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(_bench_env.SHARED / "commands"))
import cmd_bench_run as bench_run  # noqa: E402
from hub.cli import _common  # noqa: E402

GIB = 1024 ** 3


def _records(text: str) -> list[dict]:
    """The progress records (contract C-A) in captured stderr."""
    return [json.loads(line[len(_common.PROGRESS_PREFIX):]) for line in text.splitlines()
            if line.startswith(_common.PROGRESS_PREFIX)]


class WaitLabelTests(unittest.TestCase):
    """Each wait reason of bench.admission becomes a label with its numbers and what ends it."""

    def test_vram_with_the_apps_holding_it(self):
        """Free and needed memory in GB, and the biggest holders by name."""
        line = "[bench] waiting for the GPU (up to 1800 s): free VRAM 2150 MiB, needs 5018 + 512 MiB"
        label = bench_run.wait_label(line, lambda: [("game.exe", 2 * GIB), ("ollama.exe", 3 * GIB)])
        self.assertIn("2.1 GB free, needs 5.4 GB", label)
        self.assertIn("held by ollama.exe, game.exe", label)
        # Without a reading of the apps the numbers still show.
        self.assertIn("2.1 GB free", bench_run.wait_label(line, lambda: None))

    def test_loaded_model_lock_and_unknown_reason(self):
        """Another client's model, another tool's lock, and an unknown reason shown as it is."""
        loaded = bench_run.wait_label("[bench] waiting for the GPU (up to 60 s): another client has "
                                      "['qwen3:8b'] loaded", None)
        self.assertIn("qwen3:8b loaded", loaded)
        lock = bench_run.wait_label("[bench] waiting for the GPU (up to 60 s): Local\\saropa-gpu-llm is held by "
                                    "another tool", None)
        self.assertIn("another Saropa tool", lock)
        other = bench_run.wait_label("[bench] waiting for the GPU (up to 60 s): something new", None)
        self.assertIn("something new", other)
        self.assertIsNone(bench_run.wait_label("[bench] 3 of 80 (3%)", None))

    def test_run_bar_line_keeps_the_count(self):
        """report_progress sends the waiting label with done of total, step "wait"; other lines say compare."""
        class Executor:
            """The executor's log and counts only."""
            done, total = 3, 80

            def __init__(self):
                self.log = lambda message: None

        executor = Executor()
        bench_run.report_progress(executor, holders=lambda: None)
        err = io.StringIO()
        with mock.patch.dict(os.environ, {_common.PROGRESS_ENV: _common.PROGRESS_MODE}), \
                contextlib.redirect_stderr(err):
            executor.log("[bench] waiting for the GPU (up to 60 s): free VRAM 1024 MiB, needs 4096 + 512 MiB")
            executor.log("[bench] 4 of 80 (5%)")
        first, second = _records(err.getvalue())
        self.assertEqual((first["step"], first["done"], first["total"]), ("wait", 3, 80))
        self.assertIn("1.0 GB free, needs 4.5 GB", first["label"])
        self.assertEqual(second["step"], "compare")

    def test_mutex_wait_goes_to_the_run_bar(self):
        """A factory that takes a log gets one that labels the wait; a test factory without it still works."""
        seen = {}

        def factory(wait_s, log=print):
            seen["log"] = log
            return contextlib.nullcontext()

        bench_run._mutex(factory, 5, holders=lambda: None)
        err, out = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {_common.PROGRESS_ENV: _common.PROGRESS_MODE}), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            seen["log"]("[bench] waiting for the GPU (up to 5 s): Local\\saropa-gpu-llm is held by another tool")
        self.assertIn("another Saropa tool", _records(err.getvalue())[0]["label"])
        self.assertIsNotNone(bench_run._mutex(lambda wait_s: contextlib.nullcontext(), 5))


if __name__ == "__main__":
    unittest.main()
