"""Starting, watching and stopping the translation memory service (the ``tm_hub_wiring`` plan step 4).

The daemon (``translate.py daemon serve``) owns one ``TmLauncher``: at its
start it starts ``saropa_tm serve`` for the hub folder, with the database
location ``hub.memory.tm_settings.resolve`` gives, replays the outbox
(``tm_sync.replay``) once the service answers, and stops the service when
the daemon stops. ``state`` is the ``memory`` block of the daemon's status
document, so the dashboard and the extension can say whether the memory is
working, and why not.

Which program runs (``command``), first match:

1. ``SAROPA_TRANSLATE_TM_EXE``: a compiled service (``dart compile exe``);
2. ``tm/build/bundle/bin/saropa_tm.exe`` (``saropa_tm`` off Windows) beside
   the hub's scripts: what ``dart build cli -o build`` writes in ``tm/``, and
   what ``build.py package`` ships inside the extension (the program, with its
   libraries in ``bundle/lib``);
3. ``dart run tm/bin/saropa_tm.dart`` when the Dart SDK is on ``PATH`` and
   the repository's ``tm/`` folder is there (a developer checkout).

None of them: the memory is ``unavailable`` with that reason, and the hub
works exactly as before (no reuse; writes are queued only once a manifest
exists). A service another process already started (``tm.service.json``
that answers ``health``) is used and left running.

LOCAL-VERIFY: process start and stop on Windows (no console window, the
service ending with the daemon).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from . import tm_client, tm_settings, tm_sync

EXE_ENV = "SAROPA_TRANSLATE_TM_EXE"
# The repository's tm/ folder: this file is scripts/.shared/hub/memory/tm_process.py.
TM_FOLDER = Path(__file__).resolve().parents[4] / "tm"
ENTRY = TM_FOLDER / "bin" / "saropa_tm.dart"
# "dart build cli" writes the program in bundle/bin and the libraries it loads in bundle/lib.
COMPILED = TM_FOLDER / "build" / "bundle" / "bin" / ("saropa_tm.exe" if sys.platform == "win32" else "saropa_tm")
# Seconds to wait for tm.service.json after a start: "dart run" compiles first on a cold start.
START_SECONDS = 60.0
POLL_SECONDS = 0.25

# ``memory`` block states.
UNAVAILABLE = "unavailable"   # no service program on this PC
STOPPED = "stopped"           # a program exists but the service is not running
STARTING = "starting"
READY = "ready"
REFUSED = "refused"           # the service runs but refused the database (plan 7.6)
WRITES_STOPPED = "writes_stopped"
FAILED = "failed"             # the start failed or the service ended
STATES = (UNAVAILABLE, STOPPED, STARTING, READY, REFUSED, WRITES_STOPPED, FAILED)


def command(hub_root: Path, database: Path, *, environ: Mapping[str, str] | None = None,
            which: Callable[[str], str | None] = shutil.which) -> list[str] | None:
    """The command line that serves the memory for *hub_root*, or None when no service program exists."""
    env = os.environ if environ is None else environ
    tail = ["serve", "--hub", str(hub_root), "--database", str(database)]
    exe = (env.get(EXE_ENV) or "").strip()
    # An explicit program wins; one that is not there is not silently replaced by another.
    if exe:
        return [exe, *tail] if Path(exe).is_file() else None
    if COMPILED.is_file():
        _make_runnable(COMPILED)
        return [str(COMPILED), *tail]
    dart = which("dart")
    if dart and ENTRY.is_file():
        return [dart, "run", str(ENTRY), *tail]
    return None


def _make_runnable(program: Path) -> None:
    """Give *program* its run permission off Windows: a .vsix unpacked by VS Code can lose it."""
    # Windows has no run bit; a program that already has one is left alone.
    if sys.platform == "win32" or os.access(program, os.X_OK):
        return
    try:
        program.chmod(program.stat().st_mode | 0o111)
    except OSError:
        # The start then fails and the memory block says so ("cannot start saropa_tm").
        pass


def database_for(hub_root: Path) -> Path:
    """The database location from the C15 shared settings (``tm_settings.resolve``)."""
    from hub import settings as hub_settings  # noqa: PLC0415 - settings import this package lazily
    try:
        shared = hub_settings.view(hub_root).get("shared")
    except hub_settings.SettingsError:
        # Damaged settings are reported by the settings screen; the default location still applies.
        shared = None
    return tm_settings.resolve(hub_root, shared).database


class TmLauncher:
    """One service process for one hub folder, owned by the daemon."""

    def __init__(self, hub_root: Path, *, popen: Callable = subprocess.Popen,
                 connect: Callable[[Path], tm_client.TmClient] | None = None,
                 command_for: Callable[[Path, Path], list[str] | None] | None = None,
                 sleep: Callable[[float], None] = time.sleep, start_seconds: float = START_SECONDS):
        """*popen*, *connect*, *command_for* and *sleep* are replaced in tests (no process, no socket)."""
        self.hub_root = Path(hub_root)
        self._popen = popen
        self._connect = connect or (lambda root: tm_client.connect(root, timeout=tm_sync.TIMEOUT))
        self._command_for = command_for or command
        self._sleep = sleep
        self._start_seconds = start_seconds
        self.process = None
        self.block: dict = {"state": STOPPED, "reason": None, "queued": 0, "replayed": None}

    def _set(self, state: str, reason: str | None = None, **extra) -> dict:
        """Replace the ``memory`` block (the outbox length is read each time)."""
        try:
            queued = len(tm_sync.read_outbox(self.hub_root))
        except tm_sync.OutboxError as exc:
            # A damaged outbox is a reason of its own: nothing in it is replayed until it is fixed.
            queued, reason = 0, reason or str(exc)
        self.block = {"state": state, "reason": reason, "queued": queued,
                      "replayed": extra.get("replayed", self.block.get("replayed"))}
        return self.block

    def _health(self) -> tm_client.Health | None:
        """The running service's health, or None when none answers."""
        try:
            return self._connect(self.hub_root).health()
        except (tm_client.TmError, OSError):
            return None

    def _from_health(self, health: tm_client.Health) -> dict:
        """The block for a service that answered; replays the outbox when it takes writes."""
        if health.database_state == "refused":
            return self._set(REFUSED, "the service refused the database file; see the service's output")
        if not health.writes_allowed:
            return self._set(WRITES_STOPPED, "the row count fell more than 1% below the manifest")
        try:
            replayed = tm_sync.replay(self.hub_root)
        except tm_sync.OutboxError as exc:
            return self._set(READY, str(exc))
        return self._set(READY, replayed=replayed)

    def start(self) -> dict:
        """Use a running service, or start one and wait for it; returns the ``memory`` block. Never raises."""
        health = self._health()
        if health is not None:
            return self._from_health(health)
        try:
            argv = self._command_for(self.hub_root, database_for(self.hub_root))
        except Exception as exc:  # noqa: BLE001 - a start problem is reported in the block, never fatal
            return self._set(FAILED, f"{type(exc).__name__}: {exc}")
        if argv is None:
            return self._set(UNAVAILABLE, f"no translation memory program: set {EXE_ENV}, build "
                                          f"tm/build (dart build cli), or put the Dart SDK on PATH")
        self._set(STARTING)
        try:
            # No console window on Windows; output goes to the daemon's own stderr (its log).
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.process = self._popen(argv, stdin=subprocess.DEVNULL, creationflags=flags)
        except OSError as exc:
            return self._set(FAILED, f"cannot start {Path(argv[0]).name}: {exc}")
        waited = 0.0
        while waited < self._start_seconds:
            # A service that ended (refused to bind, crashed) will not answer: say so at once.
            if self.process.poll() is not None:
                return self._set(FAILED, f"the service ended with exit code {self.process.returncode}")
            if tm_client.service_file(self.hub_root).is_file():
                health = self._health()
                if health is not None:
                    return self._from_health(health)
            self._sleep(POLL_SECONDS)
            waited += POLL_SECONDS
        return self._set(FAILED, f"the service did not answer within {self._start_seconds:.0f} s")

    def check(self) -> dict:
        """Refresh the block from the service (each daemon poll); restarts nothing by itself."""
        if self.block["state"] in (UNAVAILABLE, FAILED, STOPPED):
            return self._set(self.block["state"], self.block["reason"])
        health = self._health()
        if health is None:
            ended = self.process is not None and self.process.poll() is not None
            return self._set(FAILED, "the service ended" if ended else "the service does not answer")
        return self._from_health(health)

    def stop(self) -> dict:
        """Stop the process this launcher started (a service started elsewhere is left alone)."""
        if self.process is not None and self.process.poll() is None:
            # terminate is SIGTERM off Windows (a clean stop: tm.service.json is removed) and
            # TerminateProcess on Windows (LOCAL-VERIFY: the service file may stay until the next start).
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None
        return self._set(STOPPED)
