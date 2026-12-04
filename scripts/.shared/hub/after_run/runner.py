"""Run one after-run step in the project folder: stream its output, write its log, word its result (UI plan 9.6).

The caller decides whether the step may run (``hub.cli.after_run`` checks
the owner's enabling and consent); this module only runs it, and refuses
nothing except a second run in the same folder at the same time.

How a command runs:

* a list of arguments runs as is, without a shell (no quoting surprises);
* one command line runs through the platform shell: PowerShell on Windows
  (``pwsh`` when present, else Windows PowerShell), because the steps the
  plan names are written for it (``& python.exe script.py``), and ``/bin/sh``
  elsewhere.

A project script (work item 18b: ``script`` instead of ``command``) runs as
``<python> -u <script> <args>`` without a shell, the Python being the one
chosen on this PC (``hub.after_run.python``), after its version is checked
against ``requires_python``. Any step may run in a ``cwd`` inside the project.

The child gets no console input (stdin is closed): a step that would ask a
question cannot wait forever for an answer nobody sees. It does not inherit
the owner go-ahead or the click signal, so a step can never start a
translation or a confirmed action on the strength of this run.
"""
from __future__ import annotations

import collections
import contextlib
import datetime as _dt
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from hub.l10n import t
from hub.project_config import AfterRunStep

from . import steps as _steps

# Lines of output a result document carries; the whole output is in the log.
TAIL_LINES = 200
# A lock older than this was left by a run that ended without removing it (a crash, a killed window).
STALE_LOCK_SECONDS = 6 * 60 * 60
# The project's own folder for logs (plan 9.6: "the log goes in the project's reports folder").
PROJECT_LOG_FOLDER = ("reports", "after_run")
# Variables a step must never inherit: the owner go-ahead and the confirm click of this run.
_NOT_INHERITED = ("SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_CLICK")
# Status words of a result document (stable ids; the screens word them).
DONE, FAILED, NOT_STARTED = "done", "failed", "not_started"


class Busy(RuntimeError):
    """Another after-run step is running in this folder (two uploads must never run at once)."""


class _Blocked(Exception):
    """A step that cannot start (its text says why and what to do); caught in ``run_step`` only."""


def shell_argv(command: str | tuple[str, ...], *, os_name: str | None = None,
               which: Callable[[str], str | None] = shutil.which) -> list[str]:
    """The process arguments for *command* (see the module text for the shell choice)."""
    # A list runs as written: no shell parses it.
    if not isinstance(command, str):
        return list(command)
    if (os_name or os.name) == "nt":
        # pwsh first (PowerShell 7), then the Windows PowerShell every Windows has.
        exe = which("pwsh") or which("powershell") or "powershell"
        # No profile: a person's profile script must not change what the step does.
        return [exe, "-NoProfile", "-NonInteractive", "-Command", command]
    return ["/bin/sh", "-c", command]


def child_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The step's environment: this one, without the go-ahead and click signal, with UTF-8 output asked for."""
    env = {k: v for k, v in (os.environ if environ is None else environ).items() if k not in _NOT_INHERITED}
    # A Python step writes UTF-8, so its output reads back the same on every code page; the step's own
    # choice wins when it already set one.
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _safe(text: str) -> str:
    """A file-name part from a step or project name (other characters become ``_``)."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("._-")[:60] or "step"


def log_folder(hub: Path, project: _steps.Project) -> Path:
    """Where this project's step logs go.

    The project's ``reports/after_run`` when the owner allows changes to the
    project and it is not a protected folder; otherwise the tool's data folder,
    because writing into a project the owner has not approved is refused
    everywhere else in the tool too.
    """
    # Imported on use: the gate module is only needed when a log is placed.
    from hub.engines.gate import _target_paths  # noqa: PLC0415

    if project.approved and not _target_paths().is_protected(project.folder):
        return project.folder.joinpath(*PROJECT_LOG_FOLDER)
    return _steps.data_folder(hub) / "logs" / _safe(project.name)


def _holder(path: Path) -> tuple[int, int] | None:
    """The ``(pid, start stamp)`` a lock file names, or None when it cannot be read.

    A lock written before the start stamp was kept holds the id alone; its
    stamp reads as 0, which the liveness test counts as "same process" (so an
    old lock is only taken over once its process is gone).
    """
    try:
        parts = path.read_text(encoding="utf-8").split()
        return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    except (OSError, ValueError, IndexError):
        return None


def _holder_alive(holder: tuple[int, int] | None) -> bool:
    """True while the very process that took the lock (same id AND start) still runs.

    Fix: a run killed with its window (or a crash) left its lock behind, and
    every later run was refused as busy for six hours with no way to clear
    it. The holder is now asked: a lock whose process is gone is taken over
    at once. An unreadable lock is treated as held, so a half-written lock of
    a run that is just starting is never stolen; the age limit still frees it.
    """
    if holder is None:
        return True
    # Imported on use: the same process test the model copier uses (OpenProcess on Windows, never os.kill there).
    from hub.engines import blobs  # noqa: PLC0415

    return blobs.pid_alive(*holder)


@contextlib.contextmanager
def folder_lock(hub: Path, project: _steps.Project) -> Iterator[None]:
    """Hold this folder's run lock for the block; raises ``Busy`` when another run holds it.

    A file created exclusively: it works across processes (two windows, the
    extension and a console). It names the holder's process id and start
    time; a lock whose process no longer runs (a crash, a killed window) is
    taken over at once, and any lock older than ``STALE_LOCK_SECONDS`` too,
    so a crash cannot block the steps.
    """
    name = hashlib.sha256(_steps.folder_key(project.folder).encode("utf-8")).hexdigest()[:16]
    path = _steps.data_folder(hub) / "locks" / f"{name}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Imported on use, like in _holder_alive: the start stamp defeats a reused process id.
    from hub.engines import blobs  # noqa: PLC0415

    # Two tries: the second follows the removal of a stale lock.
    for attempt in range(2):
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
            except OSError:
                # Removed between the two calls: the other run just ended, so try again.
                age = STALE_LOCK_SECONDS + 1
            # A lock left by a process that is gone, or an old one, is taken over on the first try only.
            if attempt == 0 and (age > STALE_LOCK_SECONDS or not _holder_alive(_holder(path))):
                path.unlink(missing_ok=True)
                continue
            raise Busy(str(path)) from None
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            # Process id and start stamp (0 when it cannot be read): the next run asks whether this one still runs.
            out.write(f"{os.getpid()} {blobs._process_stamp(os.getpid()) or 0}\n")
        break
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def _now() -> _dt.datetime:
    """The local time with its offset, to the second."""
    return _dt.datetime.now().astimezone().replace(microsecond=0)


def result_words(step: AfterRunStep, code: int) -> str:
    """The exit result in plain words: done, the step's own meaning of its code, or failed with the code."""
    meaning = step.exit_codes.get(code)
    # The step's own words come first, for 0 too (a step may say what "done" means for it).
    if meaning:
        return t("after_run.result.code", code=code, meaning=meaning)
    # A check (18b) reads as passed or found problems: its non-zero exit is a finding, not a breakdown.
    if step.when == "check":
        return t("after_run.result.passed") if code == 0 else t("after_run.result.check_failed", code=code)
    if code == 0:
        return t("after_run.result.ok")
    return t("after_run.result.failed", code=code)


def python_problem_words(info: dict) -> str:
    """Why a project script's Python cannot run it, with the fix (the card's Python picker)."""
    key = f"after_run.python.{info['problem']}"
    return t(key, path=info["path"], version=info["version"], requires=info.get("requires", ""))


def plan(hub: Path, project: _steps.Project, step: AfterRunStep) -> tuple[list[str] | None, Path, str | None]:
    """``(argv, working folder, None)``, or ``(None, folder, words)`` when the step cannot start, said with the fix.

    Checked before a process starts, so a missing folder, a missing script or
    a Python that does not meet the script's requirement is a plain
    "did not start" on the card instead of a traceback in the log.
    """
    cwd = project.folder.joinpath(*step.cwd.split("/")) if step.cwd else project.folder
    if not cwd.is_dir():
        return None, project.folder, t("after_run.result.no_folder", folder=step.cwd)
    if step.script is None:
        return shell_argv(step.command), cwd, None
    script = project.folder.joinpath(*step.script.split("/"))
    if not script.is_file():
        return None, cwd, t("after_run.result.no_script", script=step.script)
    # Imported on use: python.py imports this package's steps and presets, never the runner.
    from . import python as _python  # noqa: PLC0415

    info = _python.for_step(hub, project.folder, step)
    if not info["ok"]:
        return None, cwd, python_problem_words(info)
    # -u: unbuffered, so the card shows each line as the script writes it rather than all of it at the end.
    return [info["path"], "-u", str(script), *step.args], cwd, None


def run_step(hub: Path, project: _steps.Project, step: AfterRunStep, sink: Callable[[str], None],
             environ: Mapping[str, str] | None = None) -> dict:
    """Run *step* once and return its result document; every output line also goes to *sink*.

    The result is kept as the step's last result on this PC. The caller holds
    ``folder_lock``.
    """
    started = _now()
    folder = log_folder(hub, project)
    log = folder / f"{started.strftime('%Y%m%d-%H%M%S')}_{_safe(step.name)}.log"
    tail: collections.deque[str] = collections.deque(maxlen=TAIL_LINES)
    clock = time.monotonic()
    status, code, words = FAILED, None, ""
    folder.mkdir(parents=True, exist_ok=True)
    argv, cwd, blocked = plan(hub, project, step)
    with log.open("w", encoding="utf-8", newline="\n") as out:
        # The header says what ran, where and when, so the log alone explains itself later.
        shown = subprocess.list2cmdline(argv) if argv and step.script is not None else _steps.command_text(step)
        out.write(f"# {step.name}\n# folder: {cwd}\n# command: {shown}\n"
                  f"# started: {started.isoformat()}\n")
        out.flush()
        try:
            # Checked before starting (folder, script, Python version): said as the result, the fix included.
            if blocked is not None:
                raise _Blocked(blocked)
            # CREATE_NO_WINDOW: when the extension starts this, no console window flashes up on Windows.
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            proc = subprocess.Popen(argv, cwd=str(cwd), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=child_env(environ),
                                    creationflags=flags)
        except _Blocked as exc:
            status, words = NOT_STARTED, str(exc)
            out.write(f"# {words}\n")
        except OSError as exc:
            # The program is missing or cannot start: said as the result, never a stack trace.
            status, words = NOT_STARTED, t("after_run.result.not_started", detail=exc.strerror or type(exc).__name__)
            out.write(f"# {words}\n")
        else:
            try:
                assert proc.stdout is not None  # stdout=PIPE above
                for raw in proc.stdout:
                    # Bytes, decoded here: a step's code page is unknown, and a bad byte must not stop the read.
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    out.write(line + "\n")
                    out.flush()
                    tail.append(line)
                    sink(line)
                code = proc.wait()
                status, words = (DONE if code == 0 else FAILED), result_words(step, code)
            except KeyboardInterrupt:
                # Ctrl+C at the console: the step is stopped too, and the result says so.
                proc.kill()
                code = proc.wait()
                status, words = FAILED, t("after_run.result.interrupted")
            out.write(f"# {words}\n")
    finished = _now()
    result = {"name": step.name, "status": status, "exit_code": code, "result": words,
              "started": started.isoformat(), "finished": finished.isoformat(),
              "seconds": round(time.monotonic() - clock, 1), "log": str(log)}
    _steps.record_result(hub, project.folder, result)
    return {**result, "tail": list(tail)}


def console_sink(line: str) -> None:
    """Print one output line to the console as the step writes it."""
    # Replace what this console cannot show rather than stop the run on a UnicodeEncodeError.
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    sys.stdout.write(line.encode(encoding, errors="replace").decode(encoding) + "\n")  # l10n-ignore: the step's own output
    sys.stdout.flush()


def stderr_sink(line: str) -> None:
    """Send one output line to stderr, so stdout keeps only the result document (``--json``)."""
    try:
        sys.stderr.write(line + "\n")  # l10n-ignore: the step's own output
        sys.stderr.flush()
    except (OSError, ValueError, UnicodeEncodeError):
        # The reader went away or cannot hold the text: the output is still in the log.
        pass
