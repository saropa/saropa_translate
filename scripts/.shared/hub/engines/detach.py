"""Start a program that must outlive the command that started it (the Ollama server).

Why go-betweens on Windows: Stop on a screen's run bar ends the run's whole
process tree (``taskkill /T``), which follows each program's parent id. A
detached flag does not change the parent, so Stop during the wait for the server
also ended the server just started. Two short go-betweens break the chain. The
first starts the second and leaves at once. The second waits until the first is
gone and only then starts the program. From that moment on, and never before it,
the program exists, and no parent chain leads from the run to it. A Stop that
arrives earlier ends the second go-between before anything was started.
Fix: with a single go-between, a Stop that arrived between its start of the
program and its own exit still ended the program.

On macOS and Linux Stop ends only the run's own process, and a new session is
enough.

Run as a file (``python -I detach.py``) this is the first go-between: it reads
the command as JSON on stdin. With ``--after <pid>`` it is the second. Standard
library only, so ``-I`` can run it.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping

# Windows creation flags, as numbers so this module and its tests load on every system.
DETACHED_PROCESS = 0x00000008
NEW_PROCESS_GROUP = 0x00000200
NO_WINDOW = 0x08000000
# The started program: no console, no tie to this console's Ctrl+C.
PROGRAM_FLAGS = DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
# A go-between: its own group and no window; it must not be detached from the pipes it answers on.
GO_BETWEEN_FLAGS = NEW_PROCESS_GROUP | NO_WINDOW
# The go-betweens only start one program; a hung one must not hold the click.
GO_BETWEEN_TIMEOUT_S = 20
# How long the second go-between waits for the first to leave (well inside the limit above).
LEAVE_TIMEOUT_S = 10
# Marks the second go-between's command line.
AFTER = "--after"
# The second go-between's word that the program runs. Its exit code never reaches the caller, which
# only waits on the first one and on the shared error pipe.
STARTED = "saropa-detach: started"


def start(argv: list[str], env: Mapping[str, str] | None, *, os_name: str | None = None,
          run: Callable | None = None, popen: Callable | None = None) -> None:
    """Start *argv* with *env* so it keeps running; raise OSError when it cannot start.

    *os_name*, *run* and *popen* are for tests.
    """
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
             "close_fds": True, "env": env}
    if (os_name or os.name) != "nt":
        # A new session: closing the terminal or stopping this run does not reach it.
        (popen or subprocess.Popen)(list(argv), start_new_session=True, **quiet)
        return
    try:
        # Returns only when both go-betweens have closed the error pipe, so the second one's answer is in.
        done = (run or subprocess.run)(
            [sys.executable, "-I", os.path.abspath(__file__)], input=json.dumps(list(argv)), text=True,
            encoding="utf-8", errors="replace", stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env,
            creationflags=GO_BETWEEN_FLAGS, timeout=GO_BETWEEN_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired as exc:
        raise OSError("the program was not started in time") from exc
    lines = (done.stderr or "").strip().splitlines()
    # Only the marker proves a start; otherwise the last line says why there was none.
    if STARTED not in lines:
        raise OSError(lines[-1] if lines else f"the program was not started (exit {done.returncode})")


def wait_gone(pid: int, timeout_s: float = LEAVE_TIMEOUT_S) -> bool:
    """True once process *pid* has ended (Windows only); False when it is still there after *timeout_s*."""
    import ctypes  # noqa: PLC0415 - only the Windows go-between waits
    from ctypes import wintypes  # noqa: PLC0415

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    # Declared types: a handle cut to 32 bits would wait on the wrong thing.
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    synchronize = 0x00100000
    handle = kernel.OpenProcess(synchronize, False, pid)
    # No handle for this user's own process: it has already ended.
    if not handle:
        return True
    try:
        # 0 is "signaled": the process is over.
        return kernel.WaitForSingleObject(handle, int(timeout_s * 1000)) == 0
    finally:
        kernel.CloseHandle(handle)


def _first(stdin, popen: Callable) -> None:
    """The first go-between: hand the command to the second one and leave without waiting."""
    text = stdin.read()
    # No stderr argument: the second one inherits the caller's error pipe and answers on it.
    child = popen([sys.executable, "-I", os.path.abspath(__file__), AFTER, str(os.getpid())], stdin=subprocess.PIPE,
                  stdout=subprocess.DEVNULL, close_fds=True, creationflags=GO_BETWEEN_FLAGS, text=True,
                  encoding="utf-8")
    child.stdin.write(text)
    child.stdin.close()


def _second(parent: int, stdin, popen: Callable, wait: Callable[[int], bool]) -> None:
    """The second go-between: wait for the first to be gone, then start the program."""
    argv = json.loads(stdin.read())
    # Starting while the first one lives would leave the program inside the tree Stop ends.
    if not wait(parent):
        raise OSError("the go-between did not end, so nothing was started")
    popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
          creationflags=PROGRAM_FLAGS)
    print(STARTED, file=sys.stderr)


def main(args: list[str] | None = None, stdin=None, popen: Callable | None = None,
         wait: Callable[[int], bool] | None = None) -> int:
    """Either go-between, by its arguments; every parameter but *args* is for tests."""
    args = sys.argv[1:] if args is None else args
    try:
        if args[:1] == [AFTER]:
            _second(int(args[1]), stdin or sys.stdin, popen or subprocess.Popen, wait or wait_gone)
        else:
            _first(stdin or sys.stdin, popen or subprocess.Popen)
    except (OSError, ValueError, IndexError) as exc:
        # The last line of the error pipe is the reason the caller reports.
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
