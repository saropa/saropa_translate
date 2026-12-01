"""Live helpers for a real ``setup`` run: starting processes and asking winget for updates.

Why a module of its own: everything here touches the real PC (processes,
the package manager), so it is kept apart from the checks and fixers, which
tests drive with fakes. Nothing here runs at import time. Every function is
LOCAL-VERIFY: only the owner's Windows PC can confirm it.
"""
from __future__ import annotations

import datetime as _dt
import http.client
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping

from .tools import WINGET, command_text

# winget answers a query quickly; the cap keeps a hung source from blocking the check.
QUERY_TIMEOUT_S = 60
# Windows creation flags for a started server: no console, own process group.
_DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP (Windows)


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
        # Loaded on use, like the other engine imports of this module.
        from hub.engines.gate import NoGoAhead, agent_variables  # noqa: PLC0415

        found = agent_variables(os.environ)
        if found:
            raise NoGoAhead(f"agent environment variables are present ({', '.join(found)})")
        kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                        "stderr": subprocess.DEVNULL, "close_fds": True}
        # Windows: no console window and no tie to this console's Ctrl+C.
        if sys.platform == "win32":
            kwargs["creationflags"] = _DETACHED
        else:
            # POSIX: a new session, so closing the terminal does not stop it.
            kwargs["start_new_session"] = True
        subprocess.Popen(argv, **kwargs)  # noqa: S603 - argv built by hub.setup.tools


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
                             timeout=QUERY_TIMEOUT_S, env=dict(os.environ))
    except (OSError, subprocess.TimeoutExpired):
        # A broken or hung winget leaves the update state unknown, not an error.
        return None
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
        """Download *tag*; raises NoGoAhead, OllamaError or OllamaUnavailable on failure."""
        _client(self.surface, self.environ, self.transport).pull(tag)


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


__all__ = ["OllamaPull", "SubprocessRunner", "command_text", "ollama_probe",
           "parse_upgrade_listing", "which", "winget_upgrade_available"]
