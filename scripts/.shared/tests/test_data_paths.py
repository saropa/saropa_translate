"""Writable data stays out of a bundled copy (``data_paths``).

Builds throwaway copies of the tool files in a temporary folder and asks each
one, in its own child process, where it would write. Nothing is written into
this checkout or the real data folder; no model or translation code runs.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SHARED = Path(__file__).resolve().parents[1]
REPO = SHARED.parents[1]
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(SHARED / "commands"))
import cmd_package  # noqa: E402
import data_paths  # noqa: E402

# Prints every writable default; run inside a copy, so the imports resolve to the copy.
PROBE = """
import json, sys
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/i18n"]
import target_paths
from bench import paths as bench_paths
from daemon import service
from hub import storage
from hub.audit import qa_queue
from hub.engines import eventlog
from hub.memory import tm_settings
print(json.dumps({
    "cache": str(target_paths.CACHE_DIR),
    "reports": str(target_paths.TOOL_REPORTS),
    "bench": str(bench_paths.REPORTS_DIR),
    "nightly": str(service.NIGHTLY),
    "queue": str(qa_queue.DEFAULT_QUEUE),
    "log": str(eventlog.log_dir()),
    "storage": str(storage.default_report_path().parent),
    "export": str(tm_settings.resolve(target_paths.REPO_ROOT, None).export_repo),
}))
"""


class DataPathsTest(unittest.TestCase):
    """The same code answers differently in a checkout and in the packaged copy."""

    def setUp(self):
        """A temporary home for the copies and the data folder."""
        temp = tempfile.TemporaryDirectory(prefix="st_data_paths_")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.data = self.tmp / "data"
        # Overrides that would hide the defaults under test are removed.
        drop = ("SAROPA_TRANSLATE_CACHE_DIR", "SAROPA_TRANSLATE_LOG_DIR", "SAROPA_TRANSLATE_OWNER_GO",
                "SAROPA_TRANSLATE_TARGET", "SAROPA_TRANSLATE_PROTECTED")
        self.env = {k: v for k, v in os.environ.items() if k not in drop}
        self.env["SAROPA_TRANSLATE_SETTINGS_DIR"] = str(self.data)

    def _copy(self) -> Path:
        """The tool as the package bundles it (working-tree files, so new files are included)."""
        dest = self.tmp / "ext" / "tool"
        names = [p.relative_to(REPO).as_posix() for p in (REPO / "scripts").rglob("*") if p.is_file()]
        cmd_package.copy_tool(REPO, dest, names)
        return dest

    def _probe(self, tool: Path) -> dict:
        """Where the copy at *tool* would write."""
        done = subprocess.run([sys.executable, "-B", "-c", PROBE, str(tool / "scripts" / ".shared")],
                              env=self.env, cwd=str(self.tmp), capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_bundled_copy_writes_only_into_the_data_folder(self):
        found = self._probe(self._copy())
        self.assertEqual(found, {
            "cache": str(self.data / "mt_cache"),
            "reports": str(self.data / "reports"),
            "bench": str(self.data / "reports"),
            "nightly": str(self.data / "reports" / "nightly"),
            "queue": str(self.data / "bugs" / "qa_queue"),
            "log": str(self.data / "reports"),
            "storage": str(self.data / "reports"),
            "export": str(self.data / "saropa_translate_data"),
        })

    def test_copy_without_the_marker_keeps_checkout_places(self):
        tool = self._copy()
        (tool / "scripts" / ".shared" / data_paths.BUNDLE_MARKER).unlink()
        found = self._probe(tool)
        self.assertEqual(found["cache"], str(tool / "scripts" / ".shared" / "i18n" / ".cache"))
        self.assertEqual(found["reports"], str(tool / "reports"))
        self.assertEqual(found["queue"], str(tool / "bugs" / "qa_queue"))
        self.assertEqual(found["export"], str(tool.parent / "saropa_translate_data"))

    def test_checkout_has_no_marker_and_the_package_accepts_it(self):
        self.assertFalse(data_paths.is_bundled())
        # The package content check allows only files the copy rule accepts.
        self.assertTrue(cmd_package.shippable("scripts/.shared/" + data_paths.BUNDLE_MARKER))

    def test_bundled_build_refuses_and_help_still_works(self):
        build = self._copy() / "scripts" / "build.py"
        for args, code in (((), 2), (("full",), 2), (("test",), 2), (("--help",), 0)):
            done = subprocess.run([sys.executable, "-B", str(build), *args], env=self.env,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, code, (args, done.stderr))
        # Nothing was written into the copy's folder by being asked.
        self.assertFalse((build.parents[1] / "reports").exists())


if __name__ == "__main__":
    unittest.main()
