"""What the sign-in entry runs: start Ollama with no window, then note whether it answered.

Why a launcher: an entry that ran ``ollama.exe serve`` itself left a console
window open (a PC without the Ollama tray app), and nothing recorded whether
the server ever came up. The entry runs this file with ``pythonw.exe``, which
has no console, and the program gets a hidden console that its own helpers
share, so none of them opens a window either.

``hub.engines.signin`` copies this file into the user's own settings folder,
beside ``launch.json`` (the command and the port), so the entry does not point
into a checkout or an extension version that an update removes. It therefore
uses the standard library only and imports nothing of the tool.

It asks ``GET /api/version`` only, so no model is loaded. It waits a bounded
time, writes ``last.json`` and ends. Under ``pythonw`` there is no console to
print to: the record is the only output.
"""
from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

CONFIG_NAME = "launch.json"
LAST_NAME = "last.json"
SCHEMA = "engines-signin-last.v1"
# The results a record holds.
CHECKING, ANSWERED, NO_ANSWER, START_FAILED = "checking", "answered", "no_answer", "start_failed"
# A PC that has just signed in is busy, so the wait is longer than the one of a clicked start.
WAIT_S = 120
POLL_S = 2.0
ASK_TIMEOUT_S = 3.0
# Windows creation flags: its own process group, and a console that is never shown. Not "detached": a program
# with no console at all makes each console helper it starts open a visible one.
NEW_PROCESS_GROUP = 0x00000200
NO_WINDOW = 0x08000000


def answers(port: int, opener: Callable | None = None) -> bool:
    """True when an Ollama server on this PC answers its version request."""
    # No proxy: the address is this PC, and a proxy variable must not send the question elsewhere.
    ask = opener or urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    try:
        with ask(f"http://127.0.0.1:{int(port)}/api/version", timeout=ASK_TIMEOUT_S) as reply:
            body = json.loads(reply.read().decode("utf-8", "replace"))
    except (OSError, ValueError, http.client.HTTPException, urllib.error.URLError):
        return False
    # Another program may hold the port; only an answer shaped like Ollama's counts.
    return isinstance(body, dict) and "version" in body


def write_record(folder: Path, result: str, when: str, *, already: bool = False, detail: str = "") -> None:
    """Replace ``last.json`` in one step, so a reader never sees half a record."""
    doc = {"schema": SCHEMA, "time": when, "result": result, "already": already, "wait_s": WAIT_S, "detail": detail}
    target = folder / LAST_NAME
    temp = folder / (LAST_NAME + ".tmp")
    temp.write_text(json.dumps(doc), encoding="utf-8")
    os.replace(temp, target)


def launch(folder: Path, *, ask: Callable[[int], bool] = answers, popen: Callable | None = None,
           sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> str:
    """Start what ``launch.json`` in *folder* names unless Ollama already answers; returns the result written."""
    when = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        config = json.loads((folder / CONFIG_NAME).read_text(encoding="utf-8"))
        argv = [str(a) for a in config["argv"]]
        port = int(config["port"])
        # An empty command would be an error from the system with no useful words.
        if not argv:
            raise ValueError("no command")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        write_record(folder, START_FAILED, when, detail=str(exc))
        return START_FAILED
    # Written first: a sign-out during the wait leaves this, which a reader reports as not finished.
    write_record(folder, CHECKING, when)
    # Something else started it first: a second server would only fail on the busy port.
    if ask(port):
        write_record(folder, ANSWERED, when, already=True)
        return ANSWERED
    flags = {"creationflags": NEW_PROCESS_GROUP | NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    try:
        (popen or subprocess.Popen)(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, close_fds=True, **flags)
    except (OSError, ValueError) as exc:
        write_record(folder, START_FAILED, when, detail=str(exc))
        return START_FAILED
    deadline = clock() + WAIT_S
    while not ask(port):
        # The wait is bounded: this process must not stay for the whole session.
        if clock() >= deadline:
            write_record(folder, NO_ANSWER, when)
            return NO_ANSWER
        sleep(POLL_S)
    write_record(folder, ANSWERED, when)
    return ANSWERED


if __name__ == "__main__":
    # The folder this copy sits in holds its configuration and gets the record.
    sys.exit(0 if launch(Path(__file__).resolve().parent) == ANSWERED else 1)
