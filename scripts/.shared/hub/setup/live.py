"""Live helpers for a real ``setup`` run: starting processes and asking winget for updates.

Why a module of its own: everything here touches the real PC (processes,
the package manager), so it is kept apart from the checks and fixers, which
tests drive with fakes. Nothing here runs at import time. Every function is
LOCAL-VERIFY: only the owner's Windows PC can confirm it.
"""
from __future__ import annotations

import csv
import datetime as _dt
import http.client
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from .tools import WINGET, command_text

# winget answers a query quickly; the cap keeps a hung source from blocking the check.
QUERY_TIMEOUT_S = 60


class SubprocessRunner:
    """``CommandRunner`` that starts real processes (LOCAL-VERIFY).

    ``run`` waits for the command and returns its exit code, with its output
    shown in the console so the user sees the installer's progress.
    ``spawn`` starts a program detached, so a started Ollama keeps running
    after ``setup`` exits.
    """

    def run(self, argv: list[str]) -> int:
        """Run *argv* in the foreground; the console shows its progress."""
        return subprocess.run(argv, check=False).returncode  # noqa: S603 - argv built by hub.setup.tools

    def spawn(self, argv: list[str]) -> None:
        """Start *argv* detached from this console; raise OSError when it cannot start.

        Refused (``NoGoAhead``) in an agent session: the only program spawned
        is the Ollama server, which an agent may not start. The status probe
        needs no go-ahead, so a stopped server shows as fixable there too and
        the refusal has to sit where the process would start.
        """
        _refuse_in_agent_session()
        from hub.engines import detach  # noqa: PLC0415 - only a clicked start starts a process
        from hub.pc_profile import active_store  # noqa: PLC0415 - registry read only when a start is clicked

        # Fix: the started server inherited this process's environment, which can carry a stale OLLAMA_MODELS from
        # the editor that launched the hub (an old folder). The saved OLLAMA_* values are put in, so Ollama starts on
        # the folder the owner set, never the old one (which it would otherwise recreate and write to).
        # ``detach`` keeps the server out of this run's process tree, so Stop never ends it.
        # The server's own output goes to a dated hub log (it went nowhere), so a failed start can be read.
        detach.start(argv, active_store.live_ollama_env(), log=detach.server_log(argv))


# taskkill and tasklist are short: a hung one must not hold the click.
_PROCESS_TIMEOUT_S = 20
# Windows flag: no console window for the child.
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
# Windows console tools (tasklist, taskkill) write the OEM code page, not UTF-8 and not the ANSI locale page.
_CONSOLE_ENCODING = "oem" if os.name == "nt" else "utf-8"


class WindowsProcessController:
    """``ProcessController`` over ``tasklist`` and ``taskkill`` (LOCAL-VERIFY: only the owner's PC confirms it).

    It does only what it is told; which names may be ended is decided in ``hub.setup.restart``.
    Ending is by process id (never by image name), so a name match cannot widen. Refused in an
    agent session, like ``SubprocessRunner.spawn``: an agent never ends the owner's programs.
    """

    def list_processes(self) -> list[tuple[int, str]]:
        """Every running program as ``(pid, executable name)``; OSError when the list cannot be read."""
        # Only Windows has tasklist; other platforms keep the instruction sentence.
        if sys.platform != "win32":
            raise OSError("process control is available on Windows only")
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], check=False, capture_output=True,  # noqa: S603, S607
                             text=True, timeout=_PROCESS_TIMEOUT_S, creationflags=_NO_WINDOW,
                             # tasklist writes the console OEM code page (as schtasks does in signin.py); replacement, never a crash.
                             encoding=_CONSOLE_ENCODING, errors="replace")
        # A failed listing must not read as "nothing is running": the restart would start a second Ollama.
        if out.returncode != 0:
            raise OSError("tasklist failed")
        rows: list[tuple[int, str]] = []
        for record in csv.reader((out.stdout or "").splitlines()):
            # Columns: image name, pid, session name, session number, memory.
            if len(record) >= 2 and record[1].isdigit():
                rows.append((int(record[1]), record[0]))
        return rows

    def terminate(self, pid: int) -> None:
        """End process *pid* (and nothing else); OSError when it cannot be ended."""
        _refuse_in_agent_session()
        out = subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], check=False,  # noqa: S603, S607
                             capture_output=True, text=True, timeout=_PROCESS_TIMEOUT_S,
                             # taskkill also writes the OEM code page; replacement, never a crash.
                             encoding=_CONSOLE_ENCODING, errors="replace", creationflags=_NO_WINDOW)
        # 128 = the process is already gone (it exited between the list and now): the goal is met.
        # Recorded with the stderr tail even for the ignored 128, so every taskkill answer is traceable.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note_exit(f"setup live terminate pid {pid}", out, ok_codes=(0, 128))
        if out.returncode not in (0, 128):
            why = (out.stderr or "").strip()
            raise OSError(why or "Windows could not stop the program; close it by hand, then try again")


def _refuse_in_agent_session() -> None:
    """Raise ``NoGoAhead`` when agent variables are in the environment (an agent never ends programs)."""
    # Loaded on use, like the other engine imports of this module.
    from hub.engines.gate import NoGoAhead, agent_variables  # noqa: PLC0415

    found = agent_variables(os.environ)
    if found:
        raise NoGoAhead(f"agent environment variables are present ({', '.join(found)})")


def job_running_probe(root: Path | None) -> Callable[[], bool]:
    """A ``SetupContext.job_running`` probe over the helper's own files: True while a job runs or cannot be ruled out.

    The helper (daemon) holds a lock file while it lives and writes ``status.json`` each poll.
    Not alive: no job runs. Alive and the status says translating (or any job running): busy.
    Alive and the status unreadable: busy, because a restart that kills a job is worse than a
    refusal the person can retry.
    """
    def probe() -> bool:
        """One look at the lock and the status file; read only."""
        from daemon import locks, service  # noqa: PLC0415 - loaded on use
        from hub.settings import paths  # noqa: PLC0415

        folder = service.daemon_folder(paths.hub_root(root))
        holder = locks.read_holder(folder / locks.LOCK_FILE)
        # No helper alive: nothing is translating.
        if holder is None or not holder.alive():
            return False
        try:
            status = json.loads((folder / service.STATUS).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True
        if not isinstance(status, dict):
            return True
        state = (status.get("daemon") or {}).get("state")
        jobs = status.get("jobs") or []
        return state == "translating" or any(isinstance(j, dict) and j.get("state") == "running"
                                              for j in jobs)

    return probe


def which(name: str) -> str | None:
    """``shutil.which``; a separate name so tests can pass their own."""
    return shutil.which(name)


def parse_upgrade_listing(text: str, package_id: str) -> str | None:
    """The newer version in ``winget list --upgrade-available`` output, or None.

    The listing is a table: Name, Id, Version, Available, Source. The row
    whose Id column equals *package_id* carries the available version just
    before the source name. A table without that row means no upgrade.
    """
    for line in text.splitlines():
        cols = line.split()
        # The id is matched as a whole column, never as a substring of a name.
        if package_id in cols:
            at = cols.index(package_id)
            rest = cols[at + 1:]
            # Version, Available and Source follow the id.
            if len(rest) >= 3:
                return rest[-2]
    return None


def winget_upgrade_available(package_id: str) -> str | None:
    """Ask winget whether *package_id* has a newer version; None when not (or unknown).

    Read only: ``winget list`` changes nothing. It contacts winget's online
    source, which is why ``setup check`` asks only with ``--updates``.
    """
    exe = which(WINGET)
    # No winget: updates cannot be looked up here.
    if not exe:
        return None
    argv = [exe, "list", "--id", package_id, "--exact", "--upgrade-available",
            "--accept-source-agreements", "--disable-interactivity"]
    try:
        out = subprocess.run(argv, check=False, capture_output=True, text=True,  # noqa: S603
                             timeout=QUERY_TIMEOUT_S, env=dict(os.environ),
                             # Replacement, never a crash, on bytes the locale code page cannot decode.
                             encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        # A broken or hung winget leaves the update state unknown, not an error; logged with context (was silent).
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note(f"winget upgrade lookup for {package_id}", exc)
        return None
    # A non-zero exit with no listing is also "unknown"; the head of stderr goes on record so it can be diagnosed.
    if out.returncode != 0 and not (out.stdout or "").strip():
        from hub import crash  # noqa: PLC0415

        crash.note(f"winget upgrade lookup for {package_id}",
                   RuntimeError(f"winget exited {out.returncode}: {(out.stderr or '').strip()[:300]}"))
    return parse_upgrade_listing(out.stdout or "", package_id)


def _client(surface: str, environ: Mapping[str, str] | None, transport):
    """A WS10 ``OllamaClient`` whose go-ahead is the person on *surface* (ruling R30).

    The owner record lists the agent variables found right now, so a call
    from an agent session is refused by the gate (``NoGoAhead``), never sent.
    """
    from daemon import schema  # noqa: PLC0415 - the D1 owner record, loaded on use
    from hub.engines.gate import GoAhead, agent_variables  # noqa: PLC0415
    from hub.engines.ollama import OllamaClient, urllib_transport  # noqa: PLC0415

    env = os.environ if environ is None else environ
    record = schema.owner_record(surface, _dt.datetime.now(_dt.timezone.utc),
                                 agent_env=agent_variables(env), session_verified=surface != "cli")
    return OllamaClient(GoAhead.owner_action(record, environ),
                        transport=transport or urllib_transport)


class OllamaPull:
    """``PullClient`` over the WS10 Ollama client, built only when a confirmed fix calls ``pull``.

    The client (and its go-ahead) is created at the moment of the pull,
    after ``apply`` has checked the confirmation and logged the go-ahead
    record, so a check or a preview never contacts Ollama.
    """

    def __init__(self, surface: str = "cli", *, environ: Mapping[str, str] | None = None,
                 transport=None):
        """*surface*: ``cli``, ``dashboard`` or ``extension``; *transport* for tests."""
        self.surface = surface
        self.environ = environ
        self.transport = transport

    def pull(self, tag: str) -> None:
        """Download *tag*; raises NoGoAhead, OllamaError or OllamaUnavailable on failure.

        Raises ``FixRefused`` (a plain sentence with the fix) instead when Ollama refuses the
        pull because it is too old for the model, as the Engines page's Download words it.
        """
        from hub.engines import actions  # noqa: PLC0415 - the shared refusal matcher, loaded on use
        from hub.engines.ollama import OllamaError  # noqa: PLC0415

        from .items import FixRefused  # noqa: PLC0415

        client = _client(self.surface, self.environ, self.transport)
        try:
            client.pull(tag)
        except OllamaError as exc:
            # Fix: an older Ollama's refusal showed as "failed (OllamaError)" with no fix; it now says to update.
            if actions.is_version_refusal(str(exc)):
                raise FixRefused("setup.fix.ollama_refused", {"tag": tag, "error": str(exc)}) from exc
            raise


def ollama_probe(*, transport=None) -> Callable[[], bool | None]:
    """A live "is the server up" probe for ``SetupContext.ollama_up``.

    Returns True or False from one GET /api/version on 127.0.0.1, or None when
    the answer does not settle it: too slow, or not as Ollama answers.

    No go-ahead (owner ruling: status reads need none, checks run by
    themselves): ``OllamaReader`` can only read. Fix: the probe used the
    go-ahead client, so the extension's automatic check reported "could not be
    checked" whenever another extension had put an agent variable into the
    environment VS Code hands to every child.
    """
    def probe() -> bool | None:
        """One GET /api/version through the read-only client."""
        # Loaded on use, like the other engine imports of this module.
        from hub.engines.ollama import (  # noqa: PLC0415
            OllamaError,
            OllamaReader,
            OllamaUnavailable,
        )

        try:
            OllamaReader(transport=transport).version()
        except OllamaUnavailable as exc:
            # A timeout is a busy server, not a stopped one: offering Start would run a second server.
            return None if exc.timeout else False
        except (OllamaError, http.client.HTTPException):
            # Another program holds the port (not Ollama, or not even HTTP): unknown, so no
            # Start Ollama fix is offered and the rest of the check still runs.
            return None
        return True

    return probe


__all__ = ["OllamaPull", "SubprocessRunner", "WindowsProcessController", "job_running_probe", "command_text", "ollama_probe",
           "parse_upgrade_listing", "which", "winget_upgrade_available"]
