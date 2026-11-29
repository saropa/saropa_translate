"""Tests for ``_hub_env``: the guarantees every hub test relies on.

Why these tests: every hub workstream imports ``_hub_env`` to prove its
tests open no socket and start no process. If the guard silently stopped
patching, a test that reached Ollama or spawned a process would pass
instead of failing, so each refusal is pinned here, plus the import-order
guard and the fixture path helper.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import importlib.util  # noqa: E402
import socket  # noqa: E402
import subprocess  # noqa: E402
import unittest  # noqa: E402


class SocketGuardTests(unittest.TestCase):
    """No hub test may reach the network."""

    def test_socket_construction_raises(self):
        """socket.socket() refuses."""
        with self.assertRaisesRegex(RuntimeError, "must not open sockets"):
            socket.socket()

    def test_create_connection_raises(self):
        """socket.create_connection refuses before any lookup or connect."""
        with self.assertRaisesRegex(RuntimeError, "must not open sockets"):
            socket.create_connection(("127.0.0.1", 11434), timeout=0.1)


class ProcessGuardTests(unittest.TestCase):
    """No hub test may start a process."""

    def test_popen_raises(self):
        """subprocess.Popen refuses."""
        with self.assertRaisesRegex(RuntimeError, "must not start processes"):
            subprocess.Popen([sys.executable, "-c", "pass"])

    def test_run_raises(self):
        """subprocess.run goes through Popen, so it refuses too."""
        with self.assertRaisesRegex(RuntimeError, "must not start processes"):
            subprocess.run([sys.executable, "-c", "pass"], check=False)


class ImportOrderTests(unittest.TestCase):
    """_hub_env refuses to load before _isolation."""

    def test_import_without_isolation_raises(self):
        """A fresh copy of the module raises while _isolation is absent from sys.modules."""
        path = Path(_hub_env.__file__)
        spec = importlib.util.spec_from_file_location("_hub_env_fresh", path)
        module = importlib.util.module_from_spec(spec)
        saved = sys.modules.pop("_isolation")
        # Restore in finally: the rest of the process still needs _isolation
        # registered, or later imports of hub test helpers would fail.
        try:
            with self.assertRaisesRegex(RuntimeError, "import _isolation before _hub_env"):
                spec.loader.exec_module(module)
        finally:
            sys.modules["_isolation"] = saved


class PathTests(unittest.TestCase):
    """REPO, SHARED, sys.path and fixture_dir."""

    def test_paths(self):
        """SHARED is scripts/.shared, REPO is its grandparent, and SHARED is importable."""
        self.assertEqual(_hub_env.SHARED, _hub_env.REPO / "scripts" / ".shared")
        self.assertTrue((_hub_env.SHARED / "hub" / "__init__.py").is_file())
        self.assertIn(str(_hub_env.SHARED), sys.path)

    def test_fixture_dir(self):
        """A stream name maps to its own folder under hub/tests/fixtures."""
        expected = _hub_env.SHARED / "hub" / "tests" / "fixtures" / "spans"
        self.assertEqual(_hub_env.fixture_dir("spans"), expected)

    def test_fixture_dir_refuses_escapes(self):
        """Empty, dot and separator names would leave the fixtures folder, so they raise."""
        for bad in ("", ".", "..", "../bench", "spans/x", "spans\\x", "C:"):
            with self.subTest(stream=bad), self.assertRaises(ValueError):
                _hub_env.fixture_dir(bad)


if __name__ == "__main__":
    unittest.main()
