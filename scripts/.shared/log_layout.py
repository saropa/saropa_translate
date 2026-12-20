"""Where every log goes and what it looks like: the one definition of the log layout.

Owner ruling: everything is logged to dated folders and files,
``reports/YYYYMMDD/YYYYMMDD_HHMMSS_<what>.log``.

* A project's run goes in ``<project>/reports/``; a protected project
  (saropa_lints and the folders added on Setup) is never written to, so its
  logs go to the hub folder instead (``target_paths.is_protected``).
* Hub-level work (compare, trials, the background helper, engines, Ollama,
  llama-server, extension events) goes in the hub data folder's
  ``reports/`` (``%LOCALAPPDATA%\\saropa-translate\\reports``).
  ``SAROPA_TRANSLATE_LOG_DIR`` moves it (the tests point it at a
  temporary folder).

A log is opened when the work STARTS and appended live (``RunLog``), so a
run that hangs or crashes still leaves a file with everything it printed.
Its header names what ran, the project, the command line (never the
environment), the process id of the log's writer (the process that will
write the footer; both twins default to their own) and the start time; the
footer, written when
the work ends, holds the exit code, the cause and the duration. A log with
no footer whose process is gone ended without a result (crashed or killed).

The extension's twin is ``extension/src/logFile.ts`` (same folder, names,
header and footer keys); ``extension/test/unit/logLayout.test.ts`` reads the
constants below from this file and holds the two equal.

Imports nothing outside the standard library at load time, because
``target_paths`` and the daemon load it before the rest of the tool is on
``sys.path``.
"""
from __future__ import annotations

import os
import re
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Iterable

# --- The layout (the extension's logFile.ts holds the same values; a test compares them) ---
# The folder name under a project or the hub folder.
REPORTS = "reports"
# The dated subfolder: one per local day.
DAY_FORMAT = "%Y%m%d"
# The time stamp that starts every file name: local time to the second.
STAMP_FORMAT = "%Y%m%d_%H%M%S"
# The file extension of every log.
SUFFIX = ".log"
# Header and footer keys: "key: value" lines the lists read back.
HEADER_MARK = "# saropa-translate log"
END_MARK = "--- end ---"
# The old flat names, still listed: <stamp>_saropa_translate.log (extension runs) and
# <YYYYMMDD>_saropa_translate.log (the engine event log).
LEGACY_SUFFIX = "_saropa_translate.log"
# Moves the hub reports folder (tests, other machines).
LOG_DIR_ENV = "SAROPA_TRANSLATE_LOG_DIR"
# How much of a log's head and tail a list reads, so a folder of large logs stays cheap.
HEAD_BYTES = 4096
TAIL_BYTES = 4096

# A "what" becomes part of a file name: lower case letters, digits and underscores only.
_UNSAFE = re.compile(r"[^a-z0-9_]+")


def _hub_root() -> Path:
    """The hub data folder, as ``hub/settings/paths.py`` decides it (loaded by file, see data_paths)."""
    import data_paths  # noqa: PLC0415 - loaded on use; data_paths is standard-library only

    return data_paths._hub_root()  # noqa: SLF001 - the one copy of the hub folder rule


def hub_reports() -> Path:
    """The hub's own ``reports`` folder (not created here)."""
    env = os.environ.get(LOG_DIR_ENV, "").strip()
    # The override is how tests keep every log out of the real data folder.
    return Path(env) if env else _hub_root() / REPORTS


def project_reports(project: Path | str | None) -> Path:
    """Where a project's logs go: ``<project>/reports``, or the hub's for no project or a protected one."""
    # Without a project the work is hub-level by definition.
    if not project:
        return hub_reports()
    folder = Path(project)
    try:
        import target_paths  # noqa: PLC0415 - the one copy of the protected-folder rule

        protected = target_paths.is_protected(folder)
    except Exception:  # noqa: BLE001 - when the rule cannot be asked, nothing is written into the project
        protected = True
    # A protected project is read only (saropa_lints): its logs go to the hub folder.
    return hub_reports() if protected else folder / REPORTS


def slug(what: str) -> str:
    """*what* as a file-name part: ``"translate run"`` -> ``"translate_run"``; never empty."""
    cleaned = _UNSAFE.sub("_", str(what).lower()).strip("_")
    # A name made only of unsafe characters still gets a readable file name.
    return cleaned[:60] or "work"


def log_path(reports: Path | str, what: str, now: datetime | None = None) -> Path:
    """A new, unused file ``<reports>/<YYYYMMDD>/<YYYYMMDD_HHMMSS>_<what>.log`` (folder created).

    A second log in the same second gets ``_2``, ``_3``... so no earlier log
    is ever overwritten.
    """
    when = now or datetime.now()
    folder = Path(reports) / when.strftime(DAY_FORMAT)
    folder.mkdir(parents=True, exist_ok=True)
    base = f"{when.strftime(STAMP_FORMAT)}_{slug(what)}"
    for n in range(1, 1000):
        candidate = folder / f"{base}{'' if n == 1 else f'_{n}'}{SUFFIX}"
        try:
            # "x" creates the file only if it does not exist, so two writers never share one.
            with candidate.open("x", encoding="utf-8"):
                pass
            return candidate
        except FileExistsError:
            continue
    # A thousand logs in one second is a runaway writer; the last name is reused rather than failing the work.
    return folder / f"{base}_{n}{SUFFIX}"


# --- Redaction: keys never reach a log ---
_REPLACED = "[removed]"
# Key and token shapes wherever they appear (logFile.ts SHAPES).
_SHAPES = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)"),
    re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|hf_[A-Za-z0-9]{20,})"),
    re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:fx\b", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
]
# "api_key=...", "Authorization: Bearer ...": the name stays, the value goes.
_NAMED = re.compile(r"((?:api[_-]?key|auth[_-]?key|access[_-]?token|token|secret|password|authorization)[\"']?\s*[:=]\s*"
                    r"(?:(?:Bearer|Basic|DeepL-Auth-Key)\s+)?[\"']?)([^\s\"',;&]{8,})", re.IGNORECASE)
# Console color and cursor codes: a log reads as plain text.
_ANSI = re.compile(r"\x1b\][^\x07]*\x07|\x1b\[[0-?]*[ -/]*[@-~]|\x1b.")


def clean(text: str) -> str:
    """*text* without color codes and with every key shape and stored key value replaced."""
    out = _ANSI.sub("", text)
    try:
        from hub.keystore.redaction import redact  # noqa: PLC0415 - stored key values (WS20), when the hub is importable

        out = redact(out)
    except Exception:  # noqa: BLE001 - before the hub is importable only the shapes below apply
        pass
    for shape in _SHAPES:
        out = shape.sub(_REPLACED, out)
    return _NAMED.sub(lambda m: m.group(1) + _REPLACED, out)


def clock_text(when: datetime | None = None) -> str:
    """A clock time on the 12-hour clock with seconds ("2:06:51 PM"): what a person reads in a run log.

    Machine records keep ISO stamps (the header's ``started`` and the footer's ``finished``); only the lines a
    person reads use this, as the style guide asks for the 12-hour clock.
    """
    return (when or datetime.now()).strftime("%I:%M:%S %p").lstrip("0")


class RunLog:
    """One live log: opened at the start, appended as the work goes, closed with its outcome.

    Every write is flushed at once, so a hang or a crash leaves everything
    printed so far. A write that fails (disk full, folder removed) never
    stops the work being logged: the log goes quiet and ``broken`` says why.
    """

    def __init__(self, path: Path, what: str, *, command: Iterable[str] | str | None = None,
                 project: str | None = None, cwd: str | None = None, label: str | None = None):
        """Open *path* and write the header; *command* is the command line (never the environment)."""
        self.path = Path(path)
        self.started = time.monotonic()
        self.broken: str | None = None
        self._lock = threading.Lock()
        self._closed = False
        self._handle = None
        try:
            self._handle = self.path.open("a", encoding="utf-8", newline="\n")
        except OSError as exc:
            # The work goes on without a log; the caller can still say where it tried.
            self.broken = f"{type(exc).__name__}: {exc}"
            return
        line = command if isinstance(command, str) else " ".join(str(c) for c in (command or []))
        head = [HEADER_MARK, f"what: {label or what}", f"project: {project or '-'}", f"command: {line or '-'}",
                f"cwd: {cwd or os.getcwd()}", f"pid: {os.getpid()}",
                f"started: {datetime.now().astimezone().isoformat(timespec='seconds')}", "--- output ---"]
        self.write("\n".join(head) + "\n")

    def write(self, text: str) -> None:
        """Append *text* (cleaned of keys and color codes) and flush it to disk."""
        # A closed or never-opened log takes nothing; the work it records goes on.
        if not text or self._handle is None or self._closed:
            return
        with self._lock:
            try:
                self._handle.write(clean(text))
                self._handle.flush()
            except (OSError, ValueError) as exc:
                self.broken = f"{type(exc).__name__}: {exc}"
                self._handle = None

    def line(self, text: str) -> None:
        """Append one line with the local time in front."""
        self.write(f"{clock_text()} {text.rstrip()}\n")

    def exception(self, exc: BaseException, what: str = "") -> None:
        """Append the full traceback of *exc*, with what was being done."""
        body = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        self.write(f"{clock_text()} ERROR{(' ' + what) if what else ''}\n{body}")

    def close(self, code: int | None, cause: str = "", reason: str = "exit") -> None:
        """Write the footer (reason, exit code, cause, duration) and close; a second close does nothing."""
        if self._closed:
            return
        seconds = time.monotonic() - self.started
        foot = [END_MARK, f"ended: {reason} {'' if code is None else code}".rstrip(),
                f"cause: {cause.strip() or '-'}", f"duration: {seconds:.1f} s",
                f"finished: {datetime.now().astimezone().isoformat(timespec='seconds')}"]
        self.write("\n" + "\n".join(foot) + "\n")
        self._closed = True
        with self._lock:
            if self._handle is not None:
                try:
                    self._handle.close()
                except OSError:
                    pass
                self._handle = None

    def release(self) -> None:
        """Close this process's handle WITHOUT a footer: a started program writes its own output to the file next.

        For a detached server (``ollama serve``) whose output is appended after the header; the list shows it
        "running" while the starting process lives and "ended" after, since the server's end is never written.
        """
        with self._lock:
            if self._handle is not None:
                try:
                    self._handle.close()
                except OSError:
                    pass
                self._handle = None
        # Closed for this process: later writes (and close) do nothing, so no footer lands mid-output.
        self._closed = True

    def __enter__(self) -> "RunLog":
        """Use as ``with RunLog(...) as log``: an exception is logged with its traceback, then re-raised."""
        return self

    def __exit__(self, kind, exc, tb) -> bool:
        """Close with exit 0, or with the exception's traceback and code 1; never swallows the exception."""
        if exc is None:
            self.close(0)
        elif isinstance(exc, SystemExit):
            # A command that exits on purpose keeps its own code; no traceback is noise for it.
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
            self.close(code, "" if code == 0 else str(exc.code))
        else:
            self.exception(exc)
            self.close(1, f"{type(exc).__name__}: {exc}")
        return False


def open_log(reports: Path | str, what: str, **header) -> RunLog:
    """A new live log ``<reports>/<day>/<stamp>_<what>.log``; never raises (a broken one says why)."""
    try:
        path = log_path(reports, what)
    except OSError as exc:
        # No folder can be made: a log object that writes nothing, so the work still runs.
        log = RunLog.__new__(RunLog)
        log.path, log.started, log.broken = Path(reports) / "unwritable.log", time.monotonic(), f"{type(exc).__name__}: {exc}"
        log._lock, log._closed, log._handle = threading.Lock(), True, None  # noqa: SLF001 - building the quiet log
        return log
    return RunLog(path, what, **header)


# --- Reading logs back (the Logs views list them) ---

def _read_head(path: Path) -> str:
    """The first HEAD_BYTES of *path* as text; "" when it cannot be read."""
    try:
        with path.open("rb") as handle:
            return handle.read(HEAD_BYTES).decode("utf-8", "replace")
    except OSError:
        return ""


def _read_tail(path: Path, size: int) -> str:
    """The last TAIL_BYTES of *path* as text; "" when it cannot be read."""
    try:
        with path.open("rb") as handle:
            handle.seek(max(0, size - TAIL_BYTES))
            return handle.read().decode("utf-8", "replace")
    except OSError:
        return ""


def _field(text: str, key: str) -> str | None:
    """The value of a ``key: value`` line in *text*, or None."""
    match = re.search(rf"^{re.escape(key)}: ?(.*)$", text, re.MULTILINE)
    return match.group(1).strip() if match else None


def pid_alive(pid: int) -> bool:
    """True when a process with *pid* still runs (Windows: OpenProcess; never kills anything)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes  # noqa: PLC0415 - Windows only

        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        # PROCESS_QUERY_LIMITED_INFORMATION; os.kill on Windows would TERMINATE the process, so it is never used.
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
            # STILL_ACTIVE (259) is the exit code of a running process.
            return bool(ok) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def describe(path: Path) -> dict:
    """One log for a list: name, what ran, project, start, outcome (done, failed, stopped, running, ended, unknown)."""
    try:
        stat = path.stat()
    except OSError:
        return {"path": str(path), "name": path.name, "what": path.stem, "project": None, "at": None,
                "size": 0, "outcome": "unknown", "code": None, "cause": None}
    head = _read_head(path)
    info = {"path": str(path), "name": path.name, "what": path.stem, "project": None,
            "at": datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds"),
            "size": stat.st_size, "outcome": "unknown", "code": None, "cause": None}
    if head.startswith(HEADER_MARK):
        info["what"] = _field(head, "what") or info["what"]
        project = _field(head, "project")
        info["project"] = None if project in (None, "-") else project
        info["at"] = _field(head, "started") or info["at"]
        tail = _read_tail(path, stat.st_size)
        ended = _field(tail, "ended") if END_MARK in tail else None
        if ended is not None:
            reason, _, code = ended.partition(" ")
            info["code"] = int(code) if code.strip().lstrip("-").isdigit() else None
            cause = _field(tail, "cause")
            info["cause"] = None if cause in (None, "-") else cause
            # Only a normal exit with code 0 succeeded; a cancel was the person's own Stop.
            info["outcome"] = ("stopped" if reason in ("cancel", "paused") else
                               "done" if reason == "exit" and info["code"] == 0 else "failed")
        else:
            pid = _field(head, "pid")
            # No footer: still running while its process lives, else it ended without a result (crash, kill).
            info["outcome"] = "running" if pid and pid.isdigit() and pid_alive(int(pid)) else "ended"
    else:
        # An old flat log (logFile.ts before the dated layout): "label, command, started, ended <reason> <code>".
        lines = head.splitlines()
        # An old failed-check log starts "check <kind>" and has no footer: it was written only on failure.
        if lines and re.fullmatch(r"check [a-z]+", lines[0]):
            info["what"], info["outcome"] = lines[0], "failed"
            return info
        for line in lines[1:6]:
            match = re.match(r"^ended (\S+) ?(\S*)$", line)
            if match:
                info["what"] = lines[0] or info["what"]
                info["outcome"] = ("stopped" if match.group(1) == "cancel" else
                                   "done" if match.group(1) == "exit" and match.group(2) == "0" else "failed")
                break
    return info


def find_logs(folders: Iterable[Path | str], limit: int = 50) -> list[Path]:
    """The newest *limit* logs in *folders*: dated subfolders and the old flat files, newest first."""
    found: dict[str, tuple[float, Path]] = {}
    for root in folders:
        base = Path(root)
        if not base.is_dir():
            continue
        try:
            entries = list(base.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir() and re.fullmatch(r"\d{8}", entry.name):
                    # A dated day folder: every .log in it is ours.
                    for item in entry.iterdir():
                        if item.suffix == SUFFIX and item.is_file():
                            found[str(item.resolve())] = (item.stat().st_mtime, item)
                elif entry.is_file() and entry.name.endswith(LEGACY_SUFFIX):
                    # An old flat log from before the dated layout stays findable.
                    found[str(entry.resolve())] = (entry.stat().st_mtime, entry)
            except OSError:
                continue
    newest = sorted(found.values(), key=lambda pair: (pair[0], pair[1].name), reverse=True)
    return [path for _, path in newest[:limit]]


def kind_of(path: Path | str) -> str:
    """What a machine log is, from its name: daemon, setup, errors, engine, bench or other (``run`` is a dated run log)."""
    name = Path(path).name.lower()
    if name.startswith("daemon-") and name.endswith(".jsonl"):
        return "daemon"
    if name == "setup_fixes.jsonl":
        return "setup"
    if name == "errors.log":
        return "errors"
    if name == "results.jsonl":
        return "bench"
    # llama-server's own log and the llama.cpp install attempts.
    if "llama-server" in name or name.startswith("llamacpp-install-"):
        return "engine"
    return "other"


def find_other_logs(data: Path | str, legacy: Iterable[Path | str] = (), reports: Iterable[Path | str] = ()) -> list[Path]:
    """The tool's other logs: ``.jsonl`` records and model server logs, ``errors.log`` and benchmark run results.

    Why: ``find_logs`` lists only dated ``.log`` files, so the helper's JSON records, the setup changes, the error
    record, a model server's log and a benchmark run's ``results.jsonl`` were written but could not be found from a
    screen. *data* is the hub data folder, *legacy* older data folders that may still hold logs and *reports* the
    reports folders searched; a missing folder lists nothing. Twin of ``findOtherLogs`` in ``extension/src/logFile.ts``.
    """
    found: dict[str, Path] = {}

    def add(folder: Path, keep) -> None:
        """Add the files of *folder* that *keep* accepts; a folder that cannot be read adds nothing."""
        try:
            names = list(folder.iterdir())
        except OSError:
            return
        for item in names:
            try:
                if keep(item.name) and item.is_file():
                    found[str(item.resolve())] = item
            except OSError:
                # Removed while listing: not listed.
                continue

    for root in (Path(data), *map(Path, legacy)):
        add(root / "logs", lambda n: n.endswith(".jsonl") or n.endswith(SUFFIX))
        add(root / "llamacpp" / "logs", lambda n: n.endswith(SUFFIX))
    for folder in map(Path, reports):
        add(folder, lambda n: n == "errors.log")
        try:
            subfolders = [e for e in folder.iterdir() if e.is_dir()]
        except OSError:
            continue
        for sub in subfolders:
            # A day folder holds run logs (find_logs); any other folder with a results file is a benchmark run.
            if not re.fullmatch(r"\d{8}", sub.name):
                add(sub, lambda n: n == "results.jsonl")
    return list(found.values())


def log_id(path: Path | str) -> str:
    """A log's id for the Logs views: a short hash of its resolved path; a page sends this, never the path.

    Lower case first: Windows paths compare without case, so one file never gets two ids.
    """
    import hashlib  # noqa: PLC0415 - only the Logs views need it

    return hashlib.sha256(str(Path(path).resolve()).lower().encode("utf-8")).hexdigest()[:16]


def read_from(path: Path | str, offset: int = 0, most: int = 256 * 1024) -> tuple[str, int]:
    """Text of *path* from byte *offset* (at most *most* bytes) and the next offset, for a live tail."""
    target = Path(path)
    try:
        size = target.stat().st_size
        # A log read for the first time shows its newest part, not a megabyte from the top.
        start = max(0, size - most) if offset <= 0 else min(offset, size)
        with target.open("rb") as handle:
            handle.seek(start)
            data = handle.read(most)
        return data.decode("utf-8", "replace"), start + len(data)
    except OSError:
        return "", offset
