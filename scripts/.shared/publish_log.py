"""The publish log file and the quiet test progress of ``scripts/publish.py``.

Why: a publish ran every suite with its full report on the terminal, hundreds
of lines that hid the steps and the questions. A publish now keeps everything in
one dated log file under ``reports/`` (git-ignored) and shows, for the tests, one
progress bar and a short result.

Parts:

* ``session``: opens ``reports/<YYYYMMDD>/<YYYYMMDD_HHMMSS>_publish.log`` and
  copies this process's stdout and stderr into it, secrets masked;
* ``pump``: runs a child with a piped output and hands over one line at a time;
* the marker protocol: under ``QUIET_ENV`` the test commands mark their output
  as log-only (``RAW``) and report progress as events (``EVENT``);
* ``BuildView``: the publish side, which logs every line, hides the marked ones
  and draws the bar.

Only a publish sets ``QUIET_ENV``; ``build.py`` run directly behaves as before.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator

import data_paths

# Set by publish.py for its build.py child: report tests as marked lines and events.
QUIET_ENV = "SAROPA_PUBLISH_QUIET_TESTS"
# Set when the publish console shows color: the piped build keeps its colors.
COLOR_ENV = "SAROPA_PUBLISH_COLOR"
# Line markers. They start with a control character no test report prints, and one that
# str.splitlines does not treat as a line break.
RAW = "\x02@raw@"
EVENT = "\x02@event@"
# Color codes are for a terminal; the log file holds plain text.
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# How many failed test names the terminal lists; the log has them all.
FAILED_SHOWN = 20
# How many output lines the terminal shows when tests broke without naming a failed test.
TAIL_SHOWN = 10
BAR_WIDTH = 24


def quiet() -> bool:
    """Whether this process runs under a publish that wants marked test output."""
    return os.environ.get(QUIET_ENV) == "1"


def clean(text: str) -> str:
    """*text* without color codes, for the log file."""
    return _ANSI.sub("", text)


def safe_write(stream, text: str) -> None:
    """Write to a console, replacing characters its code page cannot show.

    A piped or legacy console is not UTF-8, and node's check marks would
    otherwise end the publish with ``UnicodeEncodeError``.
    """
    try:
        stream.write(text)
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "ascii"
        stream.write(text.encode(encoding, "replace").decode(encoding))


# --------------------------------------------------------------------------
# The log file
# --------------------------------------------------------------------------

class PublishLog:
    """One log file; every line is masked and stripped of color before it is written."""

    def __init__(self, path: Path, redact: Callable[[str], str]) -> None:
        """Open *path* for writing; *redact* masks secrets (``publish_flow.redact``)."""
        self.path = path
        self.redact = redact
        # "x": an existing log is never overwritten.
        self._file = path.open("x", encoding="utf-8", errors="replace", newline="\n")
        # The reader thread of a child and the main thread both write.
        self._lock = threading.Lock()

    def line(self, text: str) -> None:
        """Append one line and flush, so a crash loses nothing."""
        with self._lock:
            # A write after close (a late reader thread) is dropped, not an error.
            if not self._file.closed:
                self._file.write(self.redact(clean(text.rstrip("\r\n"))) + "\n")
                self._file.flush()

    def close(self) -> None:
        """Close the file."""
        with self._lock:
            self._file.close()


class _Tee:
    """A stdout or stderr stand-in that writes to the console and, line by line, to the log."""

    def __init__(self, console, log: PublishLog) -> None:
        """Keep the real stream and the log; ``partial`` holds an unfinished line."""
        self.console = console
        self.log = log
        self.partial = ""

    def write(self, text: str) -> int:
        """Show *text* and record each finished line."""
        safe_write(self.console, text)
        # Carriage-return redraws (the running timer, the bar) are screen effects, not records.
        if not text.startswith("\r"):
            *done, self.partial = (self.partial + text).split("\n")
            for line in done:
                self.log.line(line)
        return len(text)

    def flush(self) -> None:
        """Flush the console; the log flushes per line."""
        self.console.flush()

    def finish(self) -> None:
        """Record a last line that had no newline (a prompt left open)."""
        if self.partial:
            self.log.line(self.partial)
            self.partial = ""

    def __getattr__(self, name: str):
        """``isatty``, ``encoding``, ``fileno`` and the rest answer for the real console."""
        return getattr(self.console, name)


# The log of the running publish; None outside a publish.
_active: PublishLog | None = None


def active() -> PublishLog | None:
    """The open publish log, or None."""
    return _active


def logs_root() -> Path:
    """Where the dated log folders go (tests replace this with a temporary folder)."""
    return data_paths.reports_dir()


def new_log_path(root: Path, now: datetime) -> Path:
    """``<root>/<YYYYMMDD>/<YYYYMMDD_HHMMSS>_publish.log``, numbered if that second already has one."""
    folder = root / f"{now:%Y%m%d}"
    stem = f"{now:%Y%m%d_%H%M%S}_publish"
    path, number = folder / f"{stem}.log", 1
    # Two runs in the same second must not share or overwrite a file.
    while path.exists():
        number += 1
        path = folder / f"{stem}_{number}.log"
    return path


@contextlib.contextmanager
def session(redact: Callable[[str], str], title: str) -> Iterator[PublishLog | None]:
    """Log everything printed inside the block; yields None when no log file can be made."""
    global _active
    now = datetime.now()
    try:
        path = new_log_path(logs_root(), now)
        path.parent.mkdir(parents=True, exist_ok=True)
        log = PublishLog(path, redact)
    except OSError as error:
        # A full disk or a locked folder must not block a release: the output then stays on screen.
        print(f"[publish] no log file could be made ({error}); all output stays on the terminal")
        yield None
        return
    saved = sys.stdout, sys.stderr
    out, err = _Tee(saved[0], log), _Tee(saved[1], log)
    log.line(f"{title}, started {now:%Y-%m-%d} {now.strftime('%I:%M %p').lstrip('0')}")
    _active = log
    sys.stdout, sys.stderr = out, err
    try:
        print(f"[publish] log: {path}")
        yield log
        print(f"[publish] log: {path}")
    except BaseException:
        # A crash is printed after the streams are restored, so it is recorded here.
        log.line(traceback.format_exc())
        raise
    finally:
        out.finish()
        err.finish()
        sys.stdout, sys.stderr = saved
        _active = None
        log.close()


# --------------------------------------------------------------------------
# Running a child line by line
# --------------------------------------------------------------------------

def pump(args: list[str], cwd: str, env: dict[str, str], on_line: Callable[[str], None],
         on_idle: Callable[[], None] | None = None) -> int:
    """Run *args*, pass each output line (stderr included) to *on_line*; returns the exit code.

    *on_idle* is called a few times a second so an elapsed time keeps moving
    while a long test prints nothing.
    """
    # Fix (a release run hung 27 minutes on a test waiting at the console prompt until Ctrl+C): the
    # build and every test it starts inherited the owner's keyboard, so any test that reads input
    # blocked forever behind a progress bar that hid the question. Closed stdin makes such a read
    # end at once (EOF), as it does in CI, so the test fails or passes instead of hanging.
    process = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def read() -> None:
        """Drain the pipe; a failing handler must not stop the draining (the child would block)."""
        for raw in process.stdout:  # type: ignore[union-attr]
            try:
                on_line(raw.decode("utf-8", "replace").rstrip("\r\n"))
            except Exception as error:  # noqa: BLE001 - report and keep draining
                print(f"could not handle a line of output: {type(error).__name__}: {error}", file=sys.__stderr__)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        while reader.is_alive() and process.poll() is None:
            reader.join(0.2)
            if on_idle:
                on_idle()
        code = process.wait()
        # A grandchild (a VS Code window, a language server) can keep the pipe open after the
        # child ended; waiting for end of file without a limit would hang the publish.
        reader.join(10)
        # Closed only once drained: closing under a still-blocked reader would hang.
        if not reader.is_alive():
            process.stdout.close()  # type: ignore[union-attr]
    finally:
        # Ctrl+C or a crash: the child must not be left running.
        if process.poll() is None:
            process.kill()
    return code


# --------------------------------------------------------------------------
# Test side of the protocol (inside build.py's children)
# --------------------------------------------------------------------------

def emit(kind: str, stream=None, **data) -> None:
    """Send one progress event to the publish process."""
    stream = stream or sys.stdout
    stream.write(EVENT + json.dumps({"kind": kind, **data}) + "\n")
    stream.flush()


def forward(line: str, stream=None) -> None:
    """Pass a test child's line upward: events unchanged, everything else marked as log-only."""
    stream = stream or sys.stdout
    # A test that printed without a newline leaves its text in front of the next event.
    before, marker, event = line.partition(EVENT)
    if before or not marker:
        # Already marked lines are not marked twice.
        safe_write(stream, (before if before.startswith(RAW) else RAW + before) + "\n")
    if marker:
        safe_write(stream, EVENT + event + "\n")
    stream.flush()


class RawStream:
    """A stdout stand-in that marks every line as log-only; used for a test command's own headings."""

    def __init__(self, stream) -> None:
        """Keep the real stream and the unfinished line."""
        self.stream = stream
        self.partial = ""

    def write(self, text: str) -> int:
        """Mark each finished line."""
        *done, self.partial = (self.partial + text).split("\n")
        for line in done:
            forward(line, self.stream)
        return len(text)

    def flush(self) -> None:
        """Flush the real stream."""
        self.stream.flush()

    def __getattr__(self, name: str):
        """Everything else answers for the real stream."""
        return getattr(self.stream, name)


# --------------------------------------------------------------------------
# The extension suite (node --test)
# --------------------------------------------------------------------------

# A top-of-line it( or test( call, which is how the extension declares its tests.
_NODE_TEST = re.compile(r"^\s*(?:it|test)(?:\.\w+)?\(", re.MULTILINE)


def count_node_tests(folder: Path, only: list[str] | None = None) -> int:
    """Estimated test count of ``<folder>/test``: node cannot list tests without running them.

    *only* names the selected test files (repo-relative); the bar's total then covers just those.
    """
    total = 0
    paths = (folder / "test").rglob("*.test.ts") if only is None else [folder.parent / name for name in only]
    for path in paths:
        total += len(_NODE_TEST.findall(path.read_text(encoding="utf-8", errors="replace")))
    return total


def node_env(env: dict[str, str]) -> dict[str, str]:
    """*env* with node's readable report kept (for the log) and the progress reporter added."""
    reporter = (Path(__file__).resolve().parent / "node_progress_reporter.mjs").as_uri()
    flags = ("--test-reporter=spec --test-reporter-destination=stdout "
             f"--test-reporter={reporter} --test-reporter-destination=stdout")
    result = {k: v for k, v in env.items() if k not in (QUIET_ENV, COLOR_ENV)}
    result["NODE_OPTIONS"] = f"{result.get('NODE_OPTIONS', '')} {flags}".strip()
    return result


def run_npm_test(npm: str, folder: Path, env: dict[str, str], stream=None,
                 command: list[str] | None = None) -> int:
    """``npm test`` (or *command*, the selected tests) under a publish: log-only output, progress as events."""
    stream = stream or sys.stdout
    emit("current", stream, name="extension")
    code = pump(command or [npm, "test"], str(folder), node_env(env), lambda line: forward(line, stream))
    if code:
        emit("broke", stream, name="extension", code=code)
    return code


# --------------------------------------------------------------------------
# Publish side
# --------------------------------------------------------------------------

class TestTally:
    """What the events of one build said."""

    def __init__(self) -> None:
        """Nothing seen yet."""
        self.total = 0
        # The extension suite's total is counted from its sources, so it can be off.
        self.estimate = False
        self.done = 0
        self.passed = 0
        self.failed = 0
        self.skipped = 0
        self.current = ""
        self.failures: list[str] = []
        # Exact failure messages and recent raw lines captured per failed test or error event.
        self.failure_details: list[str] = []
        self._recent_raw: list[str] = []
        # (suite, reason) for each suite that did not run at all.
        self.skipped_suites: list[tuple[str, str]] = []
        # Suites (or test files) whose process failed, with its exit code.
        self.broke: list[tuple[str, int]] = []
        # The last output lines of each broken process, taken when it was reported: with files
        # running side by side, the run's last lines can belong to another file.
        self.broke_tails: dict[str, list[str]] = {}
        # Failed tests by name (not setup errors or lost files): a crash is explained by its
        # last lines only when no test failure already says what went wrong.
        self.failed_tests = 0
        self.started: float | None = None
        # True when a recorded clean pass stood in for (some of) the tests.
        self.reused = False
        # Why the run had fewer workers than it could, with the fix; "" for a full-speed run.
        self.slow = ""

    def skip_note(self) -> str:
        """What a passing step must still say: suites and tests that were skipped, ``""`` for none."""
        parts = []
        if self.skipped_suites:
            parts.append("SKIPPED suite(s): " + ", ".join(f"{n} ({r})" for n, r in self.skipped_suites))
        if self.skipped:
            parts.append(f"{self.skipped} test(s) SKIPPED")
        return "; ".join(parts)


class BuildView:
    """Reads the piped build output: logs all of it, shows the unmarked lines, draws the test bar."""

    def __init__(self, log: PublishLog, console=None) -> None:
        """*console* is the real terminal (not the tee), so bar redraws never reach the log."""
        self.log = log
        stdout = sys.stdout
        self.console = console or getattr(stdout, "console", stdout)
        try:
            self.tty = self.console.isatty()
        except (AttributeError, ValueError):
            self.tty = False
        self.tally = TestTally()
        self.tail: list[str] = []
        self._drawn = 0
        # Last tenth reported without a terminal.
        self._tenth = -1
        self._lock = threading.RLock()

    # -- drawing -----------------------------------------------------------

    def _bar_text(self) -> str:
        """``tests [####----] 120 of 300 (40%) 35s elapsed - hub``; elapsed only, no estimate."""
        from publish_console import elapsed  # noqa: PLC0415 - publish_console imports are one way at load

        tally = self.tally
        # An estimated total never reads below the done count.
        total = max(tally.total, tally.done)
        percent = self._percent()
        filled = BAR_WIDTH * percent // 100
        # "~" marks a total that includes an estimate.
        shown = f"~{total}" if tally.estimate else str(total)
        text = (f"  tests [{'#' * filled}{'-' * (BAR_WIDTH - filled)}] {tally.done} of {shown} ({percent}%) "
                f"{elapsed(time.monotonic() - (tally.started or time.monotonic()))} elapsed")
        if tally.failed:
            text += f", {tally.failed} failed"
        if tally.current:
            text += f" - {tally.current}"
        return text

    def _percent(self) -> int:
        """Percent done; an estimated total stops at 99 until the run has ended."""
        total = max(self.tally.total, self.tally.done)
        percent = self.tally.done * 100 // total if total else 0
        return min(percent, 99) if self.tally.estimate else percent

    def _clear(self) -> None:
        """Blank the bar line so the next line starts clean."""
        if self._drawn:
            self.console.write("\r" + " " * self._drawn + "\r")
            self._drawn = 0

    def redraw(self) -> None:
        """Show the bar: rewritten in place on a terminal, one line per tenth otherwise."""
        with self._lock:
            if self.tally.started is None:
                return
            if self.tty:
                # A wrapped line cannot be rewritten with a carriage return, so it is cut to fit.
                line = self._bar_text()[:max(20, shutil.get_terminal_size().columns - 1)]
                self.console.write("\r" + line.ljust(self._drawn))
                self._drawn = len(line)
            else:
                tenth = self._percent() // 10
                if tenth == self._tenth:
                    return
                self._tenth = tenth
                safe_write(self.console, self._bar_text() + "\n")
            self.console.flush()

    def _show(self, text: str) -> None:
        """Print a line on the terminal, above the bar."""
        self._clear()
        safe_write(self.console, text + "\n")
        self.console.flush()

    # -- input -------------------------------------------------------------

    def line(self, line: str) -> None:
        """One line of build output."""
        with self._lock:
            before, marker, payload = line.partition(EVENT)
            if marker:
                # Anything in front of an event is test output.
                if before.replace(RAW, ""):
                    self._raw(before.replace(RAW, ""))
                self._event(payload)
            elif line.startswith(RAW):
                self._raw(line[len(RAW):])
            else:
                self.log.line(line)
                self._show(self.log.redact(line))

    def _raw(self, text: str) -> None:
        """Log-only output; the last lines are kept to explain a failure that named no test."""
        self.log.line(text)
        if text.strip():
            cleaned = self.log.redact(clean(text))
            self.tail = [*self.tail, cleaned][-TAIL_SHOWN:]
            stripped = cleaned.strip()
            # Skip unittest headers, pass lines, summaries, and dividers from parallel workers.
            if (
                not stripped.endswith("... ok")
                and not re.match(r"^test_\w+\s+\([\w.]+\)$", stripped)
                and not re.match(r"^(?:Ran \d+ tests? in |OK$|-+|\[test\] .+: PASS\b)", stripped)
            ):
                suite_key = str(getattr(self.tally, "current", "") or "_default")
                by_suite = self.tally.__dict__.setdefault("_recent_raw_by_suite", {})
                suite_lines = [*by_suite.get(suite_key, ()), cleaned][-TAIL_SHOWN:]
                by_suite[suite_key] = suite_lines
                self.tally._recent_raw = suite_lines

    def _event(self, payload: str) -> None:
        """Apply one event to the tally and redraw."""
        try:
            event = json.loads(payload)
            kind = event["kind"]
        except (ValueError, KeyError, TypeError):
            # A damaged event line is kept as output rather than dropped.
            self._raw(payload)
            return
        tally = self.tally
        if kind == "plan":
            tally.total += int(event.get("total", 0))
            tally.estimate = tally.estimate or bool(event.get("estimate"))
            if tally.started is None:
                tally.started = time.monotonic()
        elif kind == "current":
            tally.current = str(event.get("name", ""))
        elif kind == "test":
            outcome = event.get("outcome")
            tally.done += 1
            if outcome == "fail":
                label = f"{self._suite(event)}: {event.get('name', '?')}"
                tally.failed += 1
                tally.failed_tests += 1
                tally.failures.append(label)
                # Self-heal missing attributes if an older TestTally instance is still active.
                recent_raw = tally.__dict__.setdefault("_recent_raw", [])
                failure_details = tally.__dict__.setdefault("failure_details", [])
                useful_raw = [
                    line for line in recent_raw
                    if not line.strip().endswith("... ok")
                    and not re.match(r"^(?:Ran \d+ tests? in |OK$|-+$)", line.strip())
                ]
                detail = str(event.get("detail") or "").strip() or " / ".join(useful_raw[-4:])
                if detail:
                    failure_details.append(f"{label} -> {detail}")
                # Record full failure context directly into the log file for immediate inspection.
                self.log.line(f"[failure-context] {label}")
                for ctx_line in useful_raw[-6:]:
                    self.log.line(f"  | {ctx_line}")
                recent_raw.clear()
            elif outcome == "skip":
                tally.skipped += 1
            else:
                tally.passed += 1
        elif kind == "error":
            # A setup or import failure that belongs to no counted test, or a lost test file.
            label = f"{self._suite(event)}: {event.get('name', '?')}"
            tally.failed += 1
            tally.failures.append(label)
            # Self-heal missing attributes if an older TestTally instance is still active.
            recent_raw = tally.__dict__.setdefault("_recent_raw", [])
            failure_details = tally.__dict__.setdefault("failure_details", [])
            detail = str(event.get("detail") or "").strip() or " / ".join(recent_raw[-4:])
            if detail:
                failure_details.append(f"{label} -> {detail}")
            recent_raw.clear()
        elif kind == "reused":
            # A recorded clean pass stands in for the run: its counts join the tally (skips stay
            # skips) and the reason is shown on the terminal, never only in the log.
            passed, skipped = int(event.get("passed", 0)), int(event.get("skipped", 0))
            tally.total += passed + skipped
            tally.done += passed + skipped
            tally.passed += passed
            tally.skipped += skipped
            tally.reused = True
            if tally.started is None:
                tally.started = time.monotonic()
            self.log.line(str(event.get("text", "")))
            self._show(self.log.redact(str(event.get("text", ""))))
        elif kind == "slow":
            # Kept to be repeated after the result, where the long run time raises the question.
            tally.slow = str(event.get("reason", ""))
        elif kind == "skip_suite":
            tally.skipped_suites.append((str(event.get("name", "")), str(event.get("reason", ""))))
        elif kind == "broke":
            name = str(event.get("name", ""))
            tally.broke.append((name, int(event.get("code", 1))))
            # The child's report was logged just before this event, so the tail is its own.
            tally.broke_tails[name] = list(self.tail)
        self.redraw()

    def _suite(self, event: dict) -> str:
        """The suite a result came from: named in the event when files run side by side."""
        # Older children name no suite; the suite running at the time is then the one.
        return str(event.get("suite") or self.tally.current)

    def finish(self, ok: bool) -> None:
        """The result of the tests: counts, skips and, on failure, the failed names and the log path."""
        from publish_console import elapsed, paint  # noqa: PLC0415 - see _bar_text

        with self._lock:
            tally = self.tally
            if tally.started is not None:
                tally.current = ""
                # A complete run's real count replaces the estimate, so the bar ends at 100%. A run
                # that stopped short of its total keeps the estimate.
                if tally.estimate and (ok or (tally.failures and tally.done >= tally.total)):
                    tally.total, tally.estimate = tally.done, False
                # The final bar is always shown, also without a terminal.
                self._tenth = -1
                self.redraw()
                if self.tty:
                    self.console.write("\n")
                    self._drawn = 0
            lines: list[tuple[str, str]] = []
            if tally.started is not None:
                color = "red" if tally.failed or tally.broke else ("yellow" if tally.skip_note() else "green")
                # A reused pass is named in the result line too, so it never reads as a fresh run.
                reused = " (including a REUSED earlier pass)" if tally.reused else ""
                lines.append((color, f"  tests: {tally.passed} passed, {tally.failed} failed, "
                                     f"{tally.skipped} skipped{reused}; "
                                     f"{elapsed(time.monotonic() - tally.started)}"))
            if tally.slow:
                lines.append(("yellow", f"  {tally.slow}"))
            for name, reason in tally.skipped_suites:
                lines.append(("yellow", f"  SKIPPED suite {name}: {reason}"))
            if not ok:
                for name in tally.failures[:FAILED_SHOWN]:
                    lines.append(("red", f"  failed: {name}"))
                if len(tally.failures) > FAILED_SHOWN:
                    lines.append(("red", f"  ... and {len(tally.failures) - FAILED_SHOWN} more (see the log)"))
                # A compile error or a crashed process names no failed test; its own last lines say
                # why. Lost-file errors do not count here: they say that it broke, not why.
                if tally.broke and not tally.failed_tests:
                    for name, code in tally.broke:
                        lines.append(("red", f"  {name}: exit {code} without a failed test; last output:"))
                        lines += [("", f"    {text}") for text in tally.broke_tails.get(name, self.tail)]
                # Print captured failure details on both the terminal and the log up to FAILED_SHOWN.
                for item in getattr(tally, "failure_details", ())[:FAILED_SHOWN]:
                    lines.append(("red", f"  detail: {item}"))
                for item in getattr(tally, "failure_details", ())[FAILED_SHOWN:]:
                    self.log.line(f"  detail: {item}")
                # Write a compact failure excerpt into the log from lines already recorded in self.log.path.
                try:
                    self.log._file.flush()
                    log_lines = self.log.path.read_text(encoding="utf-8", errors="replace").splitlines()
                    for idx, raw_line in enumerate(log_lines):
                        if raw_line.startswith(("FAIL:", "ERROR:")):
                            self.log.line(f"[failure-excerpt] {raw_line}")
                            for ctx in log_lines[idx + 1 : min(len(log_lines), idx + 12)]:
                                self.log.line(f"  {ctx}")
                except OSError as exc:
                    self.log.line(f"[failure-excerpt] could not read log ({exc})")
                lines.append(("", f"  full log: {self.log.path}"))
            for color, text in lines:
                self.log.line(text)
                self._show(paint(color, text) if color else text)