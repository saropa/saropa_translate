"""The running daemon: queue, status file, live server and the poll loop (WS11 tasks 8 and up).

``Service`` ties the pieces together for ``translate.py daemon serve``:

* the job queue from ``<hub>/daemon/journal.jsonl`` (plan 6.6);
* the live server on loopback with a fresh session token (task 8), and the
  session file ``<hub>/daemon/session.json`` (port and token) that the CLI
  and the extension read; it is written readable by the current user only;
* ``status.json`` (plan 6.8) rewritten every poll;
* the poll loop: every ``POLL_SECONDS`` it rebuilds the status. Jobs wait
  with the reason ``engine`` until WS10 provides the C7 engine; nothing
  here runs a model.

Every path is under the per-machine hub folder (``hub.settings.paths.hub_root``),
so a test passes a temp folder and nothing touches the real one.
"""
from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from pathlib import Path

from . import clock as _clock
from . import queue as q
from . import server as srv
from . import status as st

POLL_SECONDS = 2.0   # plan 6.5: signals are polled every 2 s while running
FOLDER = "daemon"
JOURNAL = "journal.jsonl"
SESSION = "session.json"
STATUS = "status.json"


def daemon_folder(hub_root: Path) -> Path:
    """``<hub>/daemon``: journal, session file and status file."""
    return Path(hub_root) / FOLDER


def write_private(path: Path, text: str) -> None:
    """Write *text* readable by the current user only, replacing any old file atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    # 0o600 on POSIX; on Windows the per-user app data folder already limits access (LOCAL-VERIFY).
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def read_session(hub_root: Path) -> dict | None:
    """The running daemon's session file, or None when no daemon wrote one."""
    path = daemon_folder(hub_root) / SESSION
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) and data.get("schema") == "daemon-session.v1" else None


class Service:
    """One daemon process's state; ``start`` serves, ``tick`` is one poll, ``stop`` ends it."""

    def __init__(self, hub_root: Path, *, clock: _clock.Clock | None = None,
                 make_backend: Callable | None = None, port: int = srv.DEFAULT_PORT):
        """Open the queue; the server starts in ``start``."""
        self.hub_root = Path(hub_root)
        self.clock = clock or _clock.SystemClock()
        self.folder = daemon_folder(self.hub_root)
        self.queue = q.JobQueue.open(self.folder / JOURNAL, self.clock)
        self.session = srv.Session(self.clock)
        self.port = port
        self.daemon_state = st.daemon_block(st.IDLE)
        self.alerts: list[dict] = []
        self._make_backend = make_backend
        self.server: srv.LiveServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # ---- status --------------------------------------------------------

    def status(self) -> dict:
        """The current ``jobs.v1`` document."""
        with self._lock:
            return st.build(self.clock.now(), self.daemon_state, self.queue.status_rows(), self.alerts[-50:])

    def write_status(self) -> Path:
        """Rewrite ``status.json`` (plan 6.8)."""
        path = self.folder / STATUS
        write_private(path, json.dumps(self.status(), ensure_ascii=False, indent=2) + "\n")
        return path

    def tick(self) -> dict:
        """One poll: set the daemon state, then write the status file."""
        with self._lock:
            queued = self.queue.next_job()
            # No C7 engine exists until WS10: a queued job waits and says why.
            if queued is not None:
                self.daemon_state = st.daemon_block(st.WAITING, reason="engine")
            else:
                self.daemon_state = st.daemon_block(st.IDLE)
        self.write_status()
        return self.daemon_state

    # ---- server --------------------------------------------------------

    def _backend(self):
        """The backend the server answers from (the real hub unless a test passes one)."""
        if self._make_backend is not None:
            return self._make_backend(self)
        from .hub_backend import HubBackend  # noqa: PLC0415 - pulls in the hub report stack
        return HubBackend(self.hub_root, self.queue, self.status, clock=self.clock)

    def start(self) -> str:
        """Serve on loopback in a thread, write the session file; returns a one-time browser link."""
        backend = self._backend()
        self.server = srv.LiveServer(lambda port: srv.App(backend, self.session, port), self.port)
        self.port = self.server.server_address[1]
        write_private(self.folder / SESSION,
                      json.dumps(srv.session_file_data(self.port, self.session, self.clock.now())) + "\n")
        self._thread = threading.Thread(target=self.server.serve_forever, name="daemon-http", daemon=True)
        self._thread.start()
        return self.open_url()

    def open_url(self) -> str:
        """A fresh one-time link that sets the session cookie in a browser."""
        return f"http://{srv.LOOPBACK}:{self.port}/open?code={self.session.new_code()}"

    def stop(self) -> None:
        """Stop serving and remove the session file (the token dies with the process)."""
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
        try:
            (self.folder / SESSION).unlink()
        except FileNotFoundError:
            pass
