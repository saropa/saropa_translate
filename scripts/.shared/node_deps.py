"""Node dependencies for the release scripts: detect a missing or stale ``node_modules`` and install it.

``publish.py`` (preflight, the test step, the package step) needs ``extension/node_modules``: tsc for the
compile, vsce for the package and the upload. Before this module a missing folder stopped the run with
"run npm ci" and left the typing to the owner. ``ensure`` does that step itself, once, only when needed.

Reads the package folder, runs ``npm ci`` (lock file present) or ``npm install`` (none) as a child process
with its output written to a log file, and writes nothing else. Runs no model, translates nothing.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from hub import linkmark as _links

# The most an install may run before it is called hung (a stalled registry connection shows no output).
INSTALL_TIMEOUT_SECONDS = 900
# npm's own record of the last install; its time is when the folder was last made current.
_HIDDEN_LOCK = ".package-lock.json"
# Last log lines quoted in a failure message so the cause is visible without opening the log.
_TAIL_LINES = 8


def _is_empty_or_missing(folder: Path) -> bool:
    """True when *folder* is absent, unreadable, a broken junction, or has no entries."""
    # isdir follows a Windows junction, so a junction whose target is gone counts as missing here.
    try:
        if not folder.is_dir():
            return True
        # An empty folder (left by an aborted install or a stub junction) holds nothing to run.
        with os.scandir(folder) as entries:
            return next(entries, None) is None
    except OSError:
        # An unreadable folder cannot serve a build either; installing replaces it.
        return True


def _installed_at(modules: Path) -> float:
    """When the folder was last made current: npm's hidden lock file time, else the folder's own."""
    hidden = modules / _HIDDEN_LOCK
    try:
        return (hidden if hidden.is_file() else modules).stat().st_mtime
    except OSError:
        return 0.0


def _binary_present(package_dir: Path, binary: str) -> bool:
    """True when the required file (a path under the package folder, e.g. a tool's entry script) exists."""
    return (package_dir / binary).is_file()


def need(package_dir: Path, required: tuple[str, ...] = ()) -> str:
    """Why *package_dir* needs an install, or ``""`` when its dependencies are current.

    *required* are paths relative to *package_dir* that must exist (tsc, vsce entry scripts): a folder that
    exists but lacks them was only partly installed.
    """
    modules = package_dir / "node_modules"
    if _is_empty_or_missing(modules):
        return "node_modules is missing or empty"
    # A partly installed folder (an interrupted install) is not current however new it looks.
    for binary in required:
        if not _binary_present(package_dir, binary):
            return f"{binary} is missing from node_modules"
    installed = _installed_at(modules)
    # A manifest edited after the last install means the folder no longer matches it.
    for manifest in ("package-lock.json", "package.json"):
        path = package_dir / manifest
        try:
            if path.is_file() and path.stat().st_mtime > installed:
                return f"{manifest} is newer than node_modules"
        except OSError:
            # A manifest that cannot be read now is reported by npm itself if it matters.
            continue
    return ""


def command_for(package_dir: Path, npm: str) -> list[str]:
    """``npm ci`` when a lock file exists (exact, reproducible), else ``npm install``."""
    if (package_dir / "package-lock.json").is_file():
        return [npm, "ci"]
    return [npm, "install"]


def _tail(log: Path) -> str:
    """The last lines of the install log, for the failure message (empty when unreadable)."""
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-_TAIL_LINES:])


def ensure(package_dir: Path, required: tuple[str, ...], log_dir: Path, *,
           say: Callable[[str, str], None] = lambda kind, text: print(f"[{kind}] {text}"),
           run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
           which: Callable[[str], str | None] = shutil.which,
           clock: Callable[[], float] = time.monotonic,
           now: Callable[[], datetime] = datetime.now) -> list[str]:
    """Install *package_dir*'s dependencies when ``need`` says so; the problems found, ``[]`` when it is ready.

    Skips (and says nothing beyond one line) when the dependencies are current. The install's output goes to
    ``<log_dir>/<YYYYMMDD_HHMMSS>_npm_install.log``; a failure names what failed, why, what to do and links
    that log (and the folder) so nothing needs the log's path typed by hand.
    """
    reason = need(package_dir, required)
    if not reason:
        say("ok", f"dependencies current in {package_dir}")
        return []
    npm = which("npm")
    # Without npm nothing can be installed; the fix is outside this script.
    if not npm:
        return [f"dependencies are needed in {package_dir} ({reason}) but npm is not on PATH; "
                "install Node.js (it includes npm), reopen the terminal, then press R"]
    command = command_for(package_dir, npm)
    name = " ".join(["npm", *command[1:]])
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"{now().strftime('%Y%m%d_%H%M%S')}_npm_install.log"
    say("info", f"{reason}: running {name} in {package_dir} (output: {log})")
    started = clock()
    try:
        with open(log, "w", encoding="utf-8", errors="replace") as sink:
            done = run(command, cwd=str(package_dir), stdin=subprocess.DEVNULL, stdout=sink,
                       stderr=subprocess.STDOUT, timeout=INSTALL_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        return [_failure(name, package_dir, log, f"it ran longer than {INSTALL_TIMEOUT_SECONDS // 60} minutes "
                         "without finishing (a stalled network connection)", "check the connection")]
    except OSError as error:
        return [_failure(name, package_dir, log, f"it could not start ({error})", "check that npm runs")]
    elapsed = clock() - started
    if done.returncode != 0:
        return [_failure(name, package_dir, log, f"it exited with code {done.returncode}",
                         "read the lines below, fix the cause (a network error, or package.json and "
                         "package-lock.json out of step: run npm install once by hand to update the lock)")]
    # A successful install that still lacks a required tool names the tool, not a vague failure.
    still = need(package_dir, required)
    if still:
        return [_failure(name, package_dir, log, f"it finished but {still}", "check the log for a skipped package")]
    say("ok", f"{name} finished in {elapsed:.0f}s")
    return []


def _failure(name: str, package_dir: Path, log: Path, why: str, todo: str) -> str:
    """One failure message: what failed, why, what to do, with the folder and log drawn as links."""
    folder, where = _links.path_for_stream(package_dir), _links.path_for_stream(log)
    tail = _tail(log)
    quoted = f"\n{tail}" if tail else ""
    return (f"{name} failed in {folder}: {why}. To fix: {todo}, then press R. Full log: {where}{quoted}")
