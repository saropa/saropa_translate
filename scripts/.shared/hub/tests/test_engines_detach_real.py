"""Real processes on Windows: Stop's tree kill spares a started server, and the sign-in launcher opens no window.

The only programs started are small Python scripts written into a temp folder
(never Ollama), plus ``detach.py``, the launcher's copy and ``taskkill`` on the
scripts this test started. No registry value, startup entry, task or service is
read or written. Every process left running is ended by the test.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import _socket  # noqa: E402 - a free port number; the hub environment blocks the socket module's class

from hub.engines import detach, signin, signin_launch  # noqa: E402

# How long a real process gets to appear or to go.
PATIENCE_S = 30.0

# Writes its own process id, then idles: the stand-in for a started server.
SLEEPER = """
import os, sys, time
from pathlib import Path
target = Path(sys.argv[1])
target.with_suffix(".tmp").write_text(str(os.getpid()))
os.replace(target.with_suffix(".tmp"), target)
time.sleep(120)
"""

# The stand-in for the run Stop ends: starts the sleeper through detach (or plainly), then idles.
RUN = """
import subprocess, sys, time
sys.path.insert(0, sys.argv[1])
from hub.engines import detach
command = [sys.executable, "-I", sys.argv[3], sys.argv[4]]
open(sys.argv[5], "w").close()
if sys.argv[2] == "detach":
    detach.start(command, None)
else:
    subprocess.Popen(command, creationflags=detach.PROGRAM_FLAGS)
time.sleep(120)
"""

# A stand-in server for the launcher: answers the version request and notes whether it, or a console program
# it starts without any flag, has a visible console window.
SERVER = """
import ctypes, json, os, subprocess, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PROBE = ("import ctypes; w = ctypes.windll.kernel32.GetConsoleWindow(); "
         "print(int(bool(w and ctypes.windll.user32.IsWindowVisible(w))))")
window = ctypes.windll.kernel32.GetConsoleWindow()
own = int(bool(window and ctypes.windll.user32.IsWindowVisible(window)))
child = int(subprocess.run([sys.executable, "-I", "-c", PROBE], stdout=subprocess.PIPE, text=True).stdout)


class Answer(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"version": "test"}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


server = HTTPServer(("127.0.0.1", int(sys.argv[1])), Answer)
Path(sys.argv[2]).write_text(json.dumps({"pid": os.getpid(), "own": own, "child": child}))
server.timeout = 1
for _ in range(120):
    server.handle_request()
"""


def alive(pid: int) -> bool:
    """True while process *pid* runs."""
    return not detach.wait_gone(pid, 0)


def appears(path: Path, seconds: float = PATIENCE_S) -> bool:
    """True once *path* exists and has content or is a flag file, within *seconds*."""
    end = time.monotonic() + seconds
    while not path.exists():
        if time.monotonic() > end:
            return False
        time.sleep(0.02)
    return True


@unittest.skipUnless(sys.platform == "win32", "Windows process trees and consoles")
class RealProcessTests(unittest.TestCase):
    """Process behavior no fake can show."""

    def setUp(self):
        # The hub environment forbids processes; this file is about real ones.
        patched = mock.patch.object(subprocess, "Popen", _hub_env.REAL_POPEN)
        patched.start()
        self.addCleanup(patched.stop)
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.left: list[int] = []
        # Registered last, so processes end before the folder is removed.
        self.addCleanup(self.end_left)
        (self.tmp / "sleeper.py").write_text(SLEEPER, encoding="utf-8")
        (self.tmp / "run.py").write_text(RUN, encoding="utf-8")

    def end_left(self):
        """End every dummy still running."""
        for pid in self.left:
            if alive(pid):
                subprocess.run(["taskkill", "/pid", str(pid), "/F"], capture_output=True, check=False)
                detach.wait_gone(pid, 10)

    def start_run(self, how: str, tag: str):
        """A dummy run that starts a dummy server; returns the run, the server's pid file and the "calling" flag."""
        pid_file, calling = self.tmp / f"{tag}.pid", self.tmp / f"{tag}.calling"
        run = subprocess.Popen([sys.executable, "-I", str(self.tmp / "run.py"), str(_hub_env.SHARED), how,
                                str(self.tmp / "sleeper.py"), str(pid_file), str(calling)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.left.append(run.pid)
        return run, pid_file, calling

    def stop(self, run):
        """What the run bar's Stop does on Windows."""
        subprocess.run(["taskkill", "/pid", str(run.pid), "/T", "/F"], capture_output=True, check=False)
        run.wait(PATIENCE_S)

    def server_pid(self, pid_file: Path) -> int:
        """The dummy server's id, remembered for cleanup."""
        pid = int(pid_file.read_text())
        self.left.append(pid)
        return pid

    def test_stop_ends_a_plain_child_but_not_a_detached_one(self):
        """The control shows the tree kill reaches a child with detached flags; the go-betweens take it out of reach."""
        for how, survives in (("plain", False), ("detach", True)):
            run, pid_file, _calling = self.start_run(how, how)
            self.assertTrue(appears(pid_file), how)
            pid = self.server_pid(pid_file)
            self.stop(run)
            self.assertEqual(not detach.wait_gone(pid, 2), survives, how)

    def test_a_quick_stop_never_ends_a_program_that_started(self):
        """Stop at many moments around the start: nothing starts, or what started keeps running."""
        started = 0
        for step in range(12):
            run, pid_file, calling = self.start_run("detach", f"quick{step}")
            self.assertTrue(appears(calling))
            time.sleep(step * 0.04)
            self.stop(run)
            # A program already past the go-betweens still needs a moment to write its id.
            if appears(pid_file, 3):
                started += 1
                pid = self.server_pid(pid_file)
                time.sleep(0.3)
                self.assertTrue(alive(pid), f"stopped after {step * 40} ms")
        # The latest stops come after the start, so the check above did run.
        self.assertGreater(started, 0)

    def test_a_program_that_cannot_start_is_an_error(self):
        """The second go-between's reason reaches the caller."""
        with self.assertRaises(OSError):
            detach.start([str(self.tmp / "no_such_program.exe")], None)

    def test_the_sign_in_command_starts_hidden_and_records_the_answer(self):
        """The very command line the entry holds, run as Windows runs it, against a dummy server."""
        pythonw = signin.windowless(sys.executable)
        if not pythonw:
            self.skipTest("this Python has no pythonw.exe")
        probe = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        (self.tmp / "server.py").write_text(SERVER, encoding="utf-8")
        seen = self.tmp / "seen.json"
        python = str(Path(pythonw).with_name("python.exe"))
        launch = signin.Launch(self.tmp / "signin", [python, "-I", str(self.tmp / "server.py"), str(port), str(seen)],
                               port, pythonw)
        launch.install()
        run = subprocess.Popen(launch.line())
        self.left.append(run.pid)
        code = run.wait(signin_launch.WAIT_S)
        self.assertTrue(appears(seen))
        time.sleep(0.2)
        facts = json.loads(seen.read_text())
        self.left.append(facts["pid"])
        self.assertEqual((code, signin.last_start(launch.folder)["result"]), (0, "answered"))
        # Neither the server nor a console program it starts shows a window, and the server outlives the launcher.
        self.assertEqual((facts["own"], facts["child"]), (0, 0))
        self.assertTrue(alive(facts["pid"]))


if __name__ == "__main__":
    unittest.main()
