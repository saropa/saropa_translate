"""The Windows go-between runs as ``python -I detach.py``: it must import with the standard library alone.

Why: ``-I`` leaves ``scripts/.shared`` off ``sys.path``, so a module-level ``import safe_read`` (added by the
error-trap work) killed the go-between with ModuleNotFoundError and Ollama never started on the detached path.
These tests load the file under ``-I`` in a real interpreter, with the program start replaced by a fake: no
Ollama, no model, no server is ever started. The one child process is this interpreter running a short check.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.engines import detach  # noqa: E402

# Loads the go-between file by path (as ``python -I detach.py`` does), runs the second go-between with a fake
# start, and prints what it did plus which of this tool's own modules got imported.
CHECK = """
import importlib.util, io, json, sys
spec = importlib.util.spec_from_file_location("detach_isolated", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
started = []
code = module.main(["--after", "1"], stdin=io.StringIO(json.dumps({"argv": ["fake-server", "serve"], "log": None})),
                   popen=lambda argv, **kw: started.append(argv), wait=lambda pid: True)
own = sorted(n for n in sys.modules if n in ("safe_read", "log_layout", "hub", "crash"))
print(json.dumps({"code": code, "started": started, "own_modules": own}))
"""


class IsolatedImportTests(unittest.TestCase):
    """The go-between file under ``-I``."""

    def test_second_go_between_runs_under_isolated_mode(self):
        """Import succeeds and the fake start is reached; none of the tool's own modules were needed."""
        # The hub environment blocks Popen; this one check process is the only real one (and starts nothing else).
        with mock.patch.object(subprocess, "Popen", _hub_env.REAL_POPEN):
            done = subprocess.run([sys.executable, "-I", "-c", CHECK, str(Path(detach.__file__))],
                                  capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout)
        self.assertEqual(report["code"], 0)
        self.assertEqual(report["started"], [["fake-server", "serve"]])
        self.assertEqual(report["own_modules"], [])

    def test_module_has_no_import_of_the_shared_folder(self):
        """No top-level import of a ``.shared`` module (safe_read, log_layout, hub) in the go-between file."""
        text = Path(detach.__file__).read_text("utf-8")
        for line in text.splitlines():
            if line.startswith(("import ", "from ")):
                self.assertNotRegex(line, r"safe_read|log_layout|\bhub\b|crash", line)


class BadCommandTests(unittest.TestCase):
    """A damaged command on standard input fails in words, not with a raw decoder message."""

    def test_invalid_json_names_what_was_being_read(self):
        """main returns 1 and the error pipe's last line says the command was not valid JSON."""
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            code = detach.main(["--after", "1"], stdin=io.StringIO("{not json"), popen=lambda *a, **k: None,
                               wait=lambda pid: True)
        self.assertEqual(code, 1)
        self.assertIn("not valid JSON", err.getvalue())


if __name__ == "__main__":
    unittest.main()
