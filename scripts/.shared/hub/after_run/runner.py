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
the owner go-ahead, the click signal or the machine-translation switch, so a
step can never start a translation or a confirmed action on the strength of
this run.

Limits (review): a step is stopped, with every process it started, after
``STEP_TIMEOUT_SECONDS``; an output line is read in pieces of at most
``MAX_LINE_BYTES``; a log keeps at most ``MAX_LOG_BYTES``. The folder lock
names its holder (PID and start time), so a lock left by a crash is taken
over as soon as its holder is gone.
"""
from __future__ import annotations

import collections
import contextlib
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

import machine_defaults
from hub.l10n import t
from hub.project_config import AfterRunStep

from . import steps as _steps
from . import toolchain as _toolchain
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Lines of output a result document carries; the whole output is in the log.
TAIL_LINES = 200
# The longest output line kept as one line: a step that writes without line breaks (a progress bar redrawn with
# carriage returns) is cut into pieces of this size instead of being held in memory whole.
MAX_LINE_BYTES = 64 * 1024
# The most output one log keeps; past it the output is still read (so the step never blocks on a full pipe) and
# still streamed, but not written, and the log says so. Keeps a runaway step from filling the disk.
MAX_LOG_BYTES = 50 * 1024 * 1024
# A step still running after this long is stopped with every process it started: no setting can raise it, so a
# hung step (a prompt nobody sees, a stuck network call) never holds the folder's lock for good.
STEP_TIMEOUT_SECONDS = 3 * 60 * 60
# A lock whose holder cannot be identified (an empty or unreadable file, or a holder whose start time could not
# be read) is taken over after this long; a lock whose holder process is gone is taken over at once.
STALE_LOCK_SECONDS = 6 * 60 * 60
# The project's own folder for logs (plan 9.6: "the log goes in the project's reports folder").
PROJECT_LOG_FOLDER = ("reports", "after_run")
# Variables a step must never inherit: the owner go-ahead and the confirm click of this run, the test-isolation
# target and the machine-translation switch (the same list the extension drops, extension/src/pageGate.ts DROPPED).
# Fix (review): only the first two were dropped, so a step that calls the i18n tools inherited the switch that
# turns machine translation on.
_NOT_INHERITED = frozenset({"SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_CLICK", "SAROPA_TRANSLATE_TARGET",
                            "SAROPA_I18N_MACHINE_TRANSLATE"})
# Appended to a PowerShell command line (on its own lines, so a trailing comment in the command cannot swallow it).
# Fix (review): "powershell -Command" ends with 1 whenever the last command failed, so a step's exit_codes words
# (2 "lock held", ...) never matched a command line on Windows. This exits with the failed program's own code.
_PS_EXIT = "\n\nif (-not $?) { if ($LASTEXITCODE) { exit $LASTEXITCODE } else { exit 1 } }"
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
        # No profile: a person's profile script must not change what the step does. The command text is passed
        # as one argument; Popen quotes it, and PowerShell reads it back unchanged (pinned by a test), so what runs
        # is what the owner enabled. The tool's exit line follows it (_PS_EXIT).
        return [exe, "-NoProfile", "-NonInteractive", "-Command", command + _PS_EXIT]
    return ["/bin/sh", "-c", command]


def child_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The step's environment: this one, without the go-ahead and click signal, with UTF-8 output asked for."""
    # Compared in upper case: Windows variable names ignore case, so "saropa_translate_owner_go" is the go-ahead too.
    env = {k: v for k, v in (os.environ if environ is None else environ).items() if k.upper() not in _NOT_INHERITED}
    # A Python step writes UTF-8, so its output reads back the same on every code page; the step's own
    # choice wins when it already set one.
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _step_env(step: AfterRunStep, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """:func:`child_env`, with the folder of a Dart or Flutter SDK found off the PATH put first on the PATH.

    Why: an SDK named by ``FLUTTER_ROOT`` (or unpacked in a usual place) but missing from the PATH the editor was
    started with is found by ``toolchain.locate``; without this the step would fail where the check passed.
    """
    env = child_env(environ)
    folder = _toolchain.extra_path(step, environ)
    if folder:
        # The variable's own spelling is kept: Windows calls it "Path", and a second "PATH" key would be ignored.
        key = next((k for k in env if k.upper() == "PATH"), "PATH")
        env[key] = _toolchain.path_with(folder, env.get(key, ""))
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

    # Process id and start stamp (0 when it cannot be read): the next run asks whether this one still runs,
    # and the release below compares against it so only this run's own lock is ever removed.
    mine = f"{os.getpid()} {blobs._process_stamp(os.getpid()) or 0}"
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
            out.write(mine + "\n")
        break
    try:
        yield
    finally:
        # Only our own lock is removed: if it was judged stale and taken over (a run past the time limit), the
        # new holder keeps its lock.
        with contextlib.suppress(OSError):
            if safe_read.read_text(path, "runner.folder_lock", encoding="utf-8", errors="replace").strip() == mine:
                path.unlink()


def _now() -> _dt.datetime:
    """The local time with its offset, to the second."""
    return _dt.datetime.now().astimezone().replace(microsecond=0)


def result_words(step: AfterRunStep, code: int) -> str:
    """The exit result in plain words: done, the step's own meaning of its code, or failed. The number itself is
    never shown (UI guide 7.15); the result document and the log keep it."""
    meaning = step.exit_codes.get(code)
    # The step's own words come first, for 0 too (a step may say what "done" means for it).
    if meaning:
        return t("after_run.result.code", meaning=meaning)
    # A check (18b) reads as passed or found problems: its non-zero exit is a finding, not a breakdown.
    if step.when == "check":
        return t("after_run.result.passed") if code == 0 else t("after_run.result.check_failed")
    if code == 0:
        return t("after_run.result.ok")
    return t("after_run.result.failed")


def python_problem_words(info: dict) -> str:
    """Why a project script's Python cannot run it, with the fix (the card's Python picker)."""
    key = f"after_run.python.{info['problem']}"
    return t(key, path=info["path"], version=info["version"], requires=info.get("requires", ""))


def _inside(folder: Path, path: Path) -> bool:
    """True when *path*, with every link followed, is *folder* or inside it.

    Fix (review): ``cwd`` and ``script`` were joined to the project folder
    as written, so a junction or symbolic link in the project (``tools`` ->
    ``C:\\``) ran the step in, or started a script from, a folder outside the
    project. A ``:`` in a part (an alternate data stream on Windows) is
    refused too: it names a hidden stream, not a file a person can read.
    """
    try:
        real, base = path.resolve(strict=True), folder.resolve(strict=True)
    except OSError:
        # Cannot be followed (a broken link, no access): not known to be inside, so refused.
        return False
    relative = path.relative_to(folder) if path.is_relative_to(folder) else None
    # Every part the settings named is checked for a stream name; the drive of the project itself is not a part.
    if relative is None or any(":" in part for part in relative.parts):
        return False
    return real == base or real.is_relative_to(base)


def plan(hub: Path, project: _steps.Project, step: AfterRunStep) -> tuple[list[str] | None, Path, str | None]:
    """``(argv, working folder, None)``, or ``(None, folder, words)`` when the step cannot start, said with the fix.

    Checked before a process starts, so a missing folder, a missing script or
    a Python that does not meet the script's requirement is a plain
    "did not start" on the card instead of a traceback in the log.
    """
    cwd = project.folder.joinpath(*step.cwd.split("/")) if step.cwd else project.folder
    if not cwd.is_dir():
        return None, project.folder, t("after_run.result.no_folder", folder=step.cwd)
    # The settings check refused "..", drives and absolute paths; a link inside the project (a junction or a
    # symbolic link) can still lead out of it, so the real folder is checked here, where it is used.
    if not _inside(project.folder, cwd):
        return None, project.folder, t("after_run.result.outside", path=step.cwd)
    if step.script is None:
        # A step that starts flutter or dart needs that program on this PC: said before it starts, with the fix,
        # instead of the shell's "not recognized" line in a log (survey gap 4, Dart and Flutter discovery).
        missing = _toolchain.problem_words(step)
        if missing is not None:
            return None, cwd, missing
        return shell_argv(step.command), cwd, None
    script = project.folder.joinpath(*step.script.split("/"))
    if not script.is_file():
        return None, cwd, t("after_run.result.no_script", script=step.script)
    # Same check for the script file: it must really be in the project the owner enabled the step for.
    if not _inside(project.folder, script):
        return None, cwd, t("after_run.result.outside", path=step.script)
    # Imported on use: python.py imports this package's steps and presets, never the runner.
    from . import python as _python  # noqa: PLC0415

    info = _python.for_step(hub, project.folder, step)
    if not info["ok"]:
        return None, cwd, python_problem_words(info)
    # -u: unbuffered, so the card shows each line as the script writes it rather than all of it at the end.
    return [info["path"], "-u", str(script), *step.args], cwd, None


def kill_tree(proc: subprocess.Popen) -> None:
    """Stop *proc* and every process it started (a command line's PowerShell and the program it runs).

    Windows: ``taskkill /T /F`` walks the children of the PID. POSIX: the step
    leads its own process group (``start_new_session``), which is killed whole.
    The process itself is always killed last, as a fallback, so a step stops
    even when the tree could not be walked.
    """
    # Already ended: nothing to stop, and its PID may now belong to another process.
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            # The full path: the project folder must never supply a taskkill of its own.
            exe = Path(machine_defaults.system32(), "taskkill.exe")
            # stderr is captured (was discarded) so a refusal's own words reach errors.log with its exit code.
            done = subprocess.run([str(exe), "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note_exit(f"after_run kill_tree pid {proc.pid}", done)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError) as exc:
        # The tree could not be walked (taskkill missing, the group already gone): the process itself still goes.
        # Recorded (was silent) so a step that survived its stop can be traced.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note(f"after_run kill_tree walk of pid {proc.pid}", exc)
    with contextlib.suppress(OSError):
        proc.kill()


def run_step(hub: Path, project: _steps.Project, step: AfterRunStep, sink: Callable[[str], None],
             environ: Mapping[str, str] | None = None, timeout: float = STEP_TIMEOUT_SECONDS) -> dict:
    """Run *step* once and return its result document; every output line also goes to *sink*.

    The result is kept as the step's last result on this PC. The caller holds
    ``folder_lock``. A step still running after *timeout* seconds is stopped
    with every process it started.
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
            # start_new_session (POSIX): the step leads its own process group, so stopping it reaches every
            # process it started (kill_tree); on Windows the tree is found by taskkill instead.
            proc = subprocess.Popen(argv, cwd=str(cwd), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=_step_env(step, environ),
                                    creationflags=flags, start_new_session=os.name != "nt")
        except _Blocked as exc:
            status, words = NOT_STARTED, str(exc)
            out.write(f"# {words}\n")
        except OSError as exc:
            # The program is missing or cannot start: said as the result, never a stack trace.
            status, words = NOT_STARTED, t("after_run.result.not_started", detail=exc.strerror or type(exc).__name__)
            out.write(f"# {words}\n")
        else:
            # The time limit: a timer stops the step and everything it started; the read below then ends.
            timed_out = threading.Event()

            def _stop() -> None:
                """Called by the timer when the step is past STEP_TIMEOUT_SECONDS."""
                timed_out.set()
                kill_tree(proc)

            timer = threading.Timer(timeout, _stop)
            timer.daemon = True
            timer.start()
            try:
                assert proc.stdout is not None  # stdout=PIPE above
                written = 0
                capped = False
                # readline with a limit: a step that never writes a line break is read in pieces, not whole.
                for raw in iter(lambda: proc.stdout.readline(MAX_LINE_BYTES), b""):
                    # Bytes, decoded here: a step's code page is unknown, and a bad byte must not stop the read.
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    tail.append(line)
                    sink(line)
                    # Past the log's size limit the output is still read and streamed, only no longer kept.
                    # Once capped, nothing more is kept: a short line after a long one would leave a gap unsaid.
                    if not capped and written + len(raw) <= MAX_LOG_BYTES:
                        out.write(line + "\n")
                        out.flush()
                        written += len(raw)
                    elif not capped:
                        capped = True
                        out.write(f"# {t('after_run.result.log_capped', mb=MAX_LOG_BYTES // (1024 * 1024))}\n")
                code = proc.wait()
                if timed_out.is_set():
                    # Stopped by the time limit: a failure in plain words, whatever code the kill left.
                    status, words = FAILED, t("after_run.result.timed_out", hours=round(timeout / 3600, 1))
                else:
                    status, words = (DONE if code == 0 else FAILED), result_words(step, code)
            except KeyboardInterrupt:
                # Ctrl+C at the console: the step is stopped too, with every process it started, and the result
                # says so. Fix (review): only the first process was killed, so a command line's PowerShell died
                # and the program it started kept running (an upload, unseen, with nothing waiting for it).
                kill_tree(proc)
                code = proc.wait()
                status, words = FAILED, t("after_run.result.interrupted")
            except BaseException:
                # Anything else that ends the read (the console sink's stdout closed, a full disk for the log):
                # the step must not keep running unseen after this process gives up on it.
                kill_tree(proc)
                raise
            finally:
                timer.cancel()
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
