"""Tests for ``node_deps``: when node_modules needs an install, and what the install does.

Every subprocess is a fake: npm is never run, nothing is installed, no network. Temporary folders only.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

# Cache isolation first (repo rule), though nothing here touches the cache.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import node_deps  # noqa: E402

TOOL = "node_modules/typescript/bin/tsc"


def _touch(path: Path, when: float | None = None) -> None:
    """Create *path* (and parents) and optionally set its modified time."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    if when is not None:
        os.utime(path, (when, when))


class NeedTests(unittest.TestCase):
    """``need``: the reason an install is due, or empty."""

    def setUp(self):
        """A temporary package folder per test."""
        folder = tempfile.TemporaryDirectory(prefix="node_deps_")
        self.addCleanup(folder.cleanup)
        self.pkg = Path(folder.name)

    def test_missing_folder_needs_install(self):
        """No node_modules at all."""
        self.assertIn("missing or empty", node_deps.need(self.pkg))

    def test_empty_folder_needs_install(self):
        """An empty node_modules (aborted install, stub junction) counts as missing."""
        (self.pkg / "node_modules").mkdir()
        self.assertIn("missing or empty", node_deps.need(self.pkg))

    def test_required_tool_absent_needs_install(self):
        """A populated folder without the required tool was only partly installed."""
        _touch(self.pkg / "node_modules" / "other" / "index.js")
        self.assertIn("missing from node_modules", node_deps.need(self.pkg, (TOOL,)))

    def test_lock_newer_than_install_needs_install(self):
        """package-lock.json edited after the last install."""
        _touch(self.pkg / TOOL, 1000)
        _touch(self.pkg / "node_modules" / ".package-lock.json", 1000)
        _touch(self.pkg / "package-lock.json", 2000)
        self.assertIn("package-lock.json is newer", node_deps.need(self.pkg, (TOOL,)))

    def test_package_json_newer_needs_install(self):
        """package.json edited after the last install."""
        _touch(self.pkg / TOOL, 1000)
        _touch(self.pkg / "node_modules" / ".package-lock.json", 1000)
        _touch(self.pkg / "package.json", 2000)
        self.assertIn("package.json is newer", node_deps.need(self.pkg, (TOOL,)))

    def test_current_folder_needs_nothing(self):
        """Tool present and manifests older than the install: skip."""
        _touch(self.pkg / "package.json", 1000)
        _touch(self.pkg / "package-lock.json", 1000)
        _touch(self.pkg / TOOL, 3000)
        _touch(self.pkg / "node_modules" / ".package-lock.json", 3000)
        self.assertEqual(node_deps.need(self.pkg, (TOOL,)), "")

    def test_command_picks_ci_with_lock_else_install(self):
        """npm ci when a lock file exists, npm install otherwise."""
        self.assertEqual(node_deps.command_for(self.pkg, "npm"), ["npm", "install"])
        _touch(self.pkg / "package-lock.json")
        self.assertEqual(node_deps.command_for(self.pkg, "npm"), ["npm", "ci"])


class EnsureTests(unittest.TestCase):
    """``ensure`` with a fake subprocess runner."""

    def setUp(self):
        """A temporary package folder, log folder and recorders for the fakes."""
        folder = tempfile.TemporaryDirectory(prefix="node_deps_")
        self.addCleanup(folder.cleanup)
        self.pkg = Path(folder.name) / "ext"
        self.pkg.mkdir()
        self.logs = Path(folder.name) / "logs"
        self.said: list[tuple[str, str]] = []
        self.calls: list[list[str]] = []
        self.code = 0

    def _run(self, command, **kwargs):
        """Fake npm: record the command, write some log text, optionally create the tool."""
        self.calls.append(command)
        kwargs["stdout"].write("npm output line\n")
        kwargs["stdout"].flush()
        if self.code == 0:
            _touch(self.pkg / TOOL)
        return subprocess.CompletedProcess(command, self.code)

    def _ensure(self, which=lambda _name: "npm", run=None):
        """Call ``ensure`` with every collaborator faked."""
        return node_deps.ensure(
            self.pkg, (TOOL,), self.logs, say=lambda kind, text: self.said.append((kind, text)),
            run=run or self._run, which=which, now=lambda: datetime(2026, 1, 2, 3, 4, 5))

    def test_current_dependencies_skip_npm(self):
        """Nothing to do: npm is not called."""
        _touch(self.pkg / TOOL, 3000)
        _touch(self.pkg / "package.json", 1000)
        _touch(self.pkg / "node_modules" / ".package-lock.json", 3000)
        self.assertEqual(self._ensure(), [])
        self.assertEqual(self.calls, [])

    def test_missing_folder_runs_install_without_lock(self):
        """No lock file: npm install runs, the log file is written, success is reported."""
        self.assertEqual(self._ensure(), [])
        self.assertEqual(self.calls, [["npm", "install"]])
        self.assertTrue((self.logs / "20260102_030405_npm_install.log").is_file())
        self.assertEqual(self.said[-1][0], "ok")

    def test_lock_file_runs_ci(self):
        """A lock file selects npm ci."""
        _touch(self.pkg / "package-lock.json")
        self.assertEqual(self._ensure(), [])
        self.assertEqual(self.calls, [["npm", "ci"]])

    def test_failure_names_cause_fix_and_log(self):
        """A non-zero exit returns one problem with the exit code, a fix, the log path and its tail."""
        self.code = 1
        problems = self._ensure()
        self.assertEqual(len(problems), 1)
        text = problems[0]
        self.assertIn("exited with code 1", text)
        self.assertIn("To fix:", text)
        self.assertIn("_npm_install.log", text)
        self.assertIn("npm output line", text)

    def test_missing_npm_is_reported_without_running(self):
        """No npm on PATH: a problem saying what to install, no subprocess."""
        problems = self._ensure(which=lambda _name: None)
        self.assertIn("npm is not on PATH", problems[0])
        self.assertEqual(self.calls, [])

    def test_timeout_is_reported(self):
        """A hung install is reported as such."""
        def hang(command, **_kwargs):
            raise subprocess.TimeoutExpired(command, 1)
        self.assertIn("without finishing", self._ensure(run=hang)[0])

    def test_install_that_lacks_the_tool_is_a_failure(self):
        """Exit 0 but the required tool still absent: named, not silently accepted."""
        def no_tool(command, **kwargs):
            kwargs["stdout"].write("ok\n")
            _touch(self.pkg / "node_modules" / "other" / "x.js")
            return subprocess.CompletedProcess(command, 0)
        self.assertIn("missing from node_modules", self._ensure(run=no_tool)[0])


if __name__ == "__main__":
    unittest.main()
