"""Live helpers for a real ``setup`` run: starting processes and asking winget for updates.

Why a module of its own: everything here touches the real PC (processes,
the package manager), so it is kept apart from the checks and fixers, which
tests drive with fakes. Nothing here runs at import time. Every function is
LOCAL-VERIFY: only the owner's Windows PC can confirm it.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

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
        """Start *argv* detached from this console; raise OSError when it cannot start."""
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


__all__ = ["SubprocessRunner", "command_text", "parse_upgrade_listing", "which",
           "winget_upgrade_available"]
