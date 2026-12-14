"""Run the unit test files of ``commands/cmd_test.py`` in parallel child processes.

Why: the suites ran one file (or one suite) after another, about 4,000 tests in
close to 20 minutes of a publish, on a PC with many idle cores. Every test file
now runs in a child process of its own, several at a time.

Isolation: every child is a fresh Python process, so each one imports
``_isolation`` (or the suite's own ``_*_env``) itself and gets its own
temporary cache, settings and log folders; the runner also hands each child
its own temporary ``SAROPA_TRANSLATE_CACHE_DIR`` as a second layer. A file that
cannot share the machine with other tests is listed in ``SERIAL`` with the
reason and runs alone after the parallel part.

Nothing is dropped silently: each child reports how many tests it discovered
(``file_plan``) and that it finished (``file_done``); ``problems`` turns a
crash, a hang (killed after ``FILE_TIMEOUT``) or a count mismatch into a
failure of the run.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import publish_log

# Test files that must not run beside other tests: "<suite>/<file>" -> why. They run one at a
# time after the parallel part, with nothing else running.
SERIAL: dict[str, str] = {}

# Seconds one test file may run before it counts as hung and is killed. The slowest file
# takes well under a minute; a hang must fail the run, never stall the publish for good.
FILE_TIMEOUT = 300
# Memory budget per running child (a test process with its imports) and the memory left
# for everything else on the PC; workers are capped so the run never pushes the PC into swap.
MEMORY_PER_WORKER_GB = 0.3
MEMORY_RESERVE_GB = 2.0
# An optional cap on the worker count (a whole number); 1 runs every file one after another.
WORKERS_ENV = "SAROPA_TEST_WORKERS"
# Seconds to wait for a killed or finished child's pipe to close (a grandchild can hold it open).
_DRAIN_WAIT = 10
# A file that took longer than this (last run) is split into parts run side by side, at most
# MAX_PARTS, so one slow file does not set the length of the whole run.
SPLIT_SECONDS = 6.0
MAX_PARTS = 4


def find_dart() -> str | None:
    """Full path of the Dart SDK entry point, with its real on-disk spelling, or None.

    Bug fixed: ``shutil.which`` on Windows appends the extension exactly as PATHEXT
    spells it (``dart.EXE``). Dart's native-assets hook runner then sees an
    executable that does not end in lower-case ``.exe`` and appends one, so the
    sqlite3 build hook was launched as ``dart.EXE.exe`` and the tm suite failed.
    Resolving the path through the file system returns the actual name (``dart.exe``).
    """
    found = shutil.which("dart")
    if found is None:
        return None
    # Only Windows spells the extension from PATHEXT; elsewhere the path is already exact.
    if os.name != "nt":
        return found
    path = Path(found)
    try:
        # os.path.realpath on Windows returns the on-disk casing of the final name.
        real = Path(os.path.realpath(path))
        if real.name.lower() == path.name.lower():
            return str(path.with_name(real.name))
    except OSError:
        pass
    # Fallback when the file system cannot be asked: force the canonical lower-case extension.
    return str(path.with_suffix(path.suffix.lower()))


def parts_for(seconds: float | None) -> int:
    """How many parts a file that last took *seconds* is split into (1: not split)."""
    # Unknown time (a new file, the first run): kept whole.
    if not seconds or seconds <= SPLIT_SECONDS:
        return 1
    return min(MAX_PARTS, int(-(-seconds // SPLIT_SECONDS)))


@dataclass
class Unit:
    """One child process of a test run: one unittest file, or one npm suite."""

    suite: str
    # The command and its working folder.
    args: list[str]
    cwd: Path
    # The file name for a unittest file; "" for an npm suite.
    file: str = ""
    # True for an npm suite, which reports no discovered count.
    npm: bool = False
    # This child's own environment (the npm suite adds node's reporter); None takes the run's.
    env: dict[str, str] | None = None
    # "i/k" when this child runs part i of a file split into k parts; "" for the whole file.
    part: str = ""

    @property
    def file_label(self) -> str:
        """``suite/file`` for a unittest file, the suite name for an npm suite (parts share it)."""
        return f"{self.suite}/{self.file}" if self.file else self.suite

    @property
    def label(self) -> str:
        """The file label, with ``[i/k]`` for a part of a split file."""
        return f"{self.file_label}[{self.part}]" if self.part else self.file_label


@dataclass
class Outcome:
    """What one child did."""

    unit: Unit
    code: int | None = None
    seconds: float = 0.0
    # Its output lines that are not events (the readable report), in order.
    lines: list[str] = field(default_factory=list)
    # Tests the child discovered (``file_plan``); None when it never said.
    planned: int | None = None
    # The child's closing report (``file_done``); None when it never got there.
    finished: dict | None = None
    # Test results it reported, by outcome.
    tests: int = 0
    failed: int = 0
    skipped: int = 0
    # Failures outside any test (an import or setUpClass error).
    errors: int = 0
    timed_out: bool = False
    # (seconds, test id) per test, for the slow-test list in the log.
    durations: list[tuple[float, str]] = field(default_factory=list)
    # The test running now and since when (monotonic seconds); "" between tests.
    current: str = ""
    current_since: float = 0.0
    # The test the child stopped on its per-test time limit, if any.
    hung_test: str = ""

    @property
    def ok(self) -> bool:
        """Passed: exit 0, nothing failed, and (for a unittest file) the full count reported."""
        return self.code == 0 and not self.failed and not self.errors and not self.timed_out


def free_memory_gb() -> float | None:
    """Free physical memory in GB, or None when this platform does not say (standard library only)."""
    # Windows: GlobalMemoryStatusEx is the documented call; no extra package is needed.
    if os.name == "nt":
        class _Status(ctypes.Structure):
            """MEMORYSTATUSEX, the layout the Windows call fills in."""

            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                        ("total_phys", ctypes.c_ulonglong), ("avail_phys", ctypes.c_ulonglong),
                        ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong),
                        ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong),
                        ("avail_extended", ctypes.c_ulonglong)]

        status = _Status()
        status.length = ctypes.sizeof(_Status)
        # A failed call (returns 0) means unknown, not zero memory.
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
            return None
        return status.avail_phys / 1024 ** 3
    # Linux names the free pages; macOS has no such name and gets None.
    try:
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024 ** 3
    except (ValueError, OSError, AttributeError):
        return None


def worker_count(units: int, free: float | None = None) -> tuple[int, str]:
    """How many children run at once, and why: capped by cores, free memory and the files to run.

    *free* is the free memory in GB when the caller already measured it (so the
    speed report names the same number); None measures it here.
    """
    cores = os.cpu_count() or 1
    free = free_memory_gb() if free is None else free
    # Unknown memory leaves the cores as the only limit.
    by_memory = cores if free is None else int((free - MEMORY_RESERVE_GB) / MEMORY_PER_WORKER_GB)
    count = max(1, min(cores, by_memory, units))
    reason = f"{cores} cores, " + (f"{free:.1f} GB free memory" if free is not None else "free memory unknown")
    raw = os.environ.get(WORKERS_ENV, "").strip()
    # The owner's cap only ever lowers the count; a bad value is named and left out.
    if raw:
        if raw.isdigit() and int(raw) >= 1:
            if int(raw) < count:
                count, reason = int(raw), f"{reason}, capped by {WORKERS_ENV}={raw}"
        else:
            reason += f", {WORKERS_ENV}={raw!r} ignored (not a whole number above 0)"
    return count, reason


def _child_env(env: dict[str, str]) -> tuple[dict[str, str], tempfile.TemporaryDirectory]:
    """*env* with a temporary cache folder of this child's own, so no two children share one."""
    folder = tempfile.TemporaryDirectory(prefix="saropa_translate_test_cache_")
    return {**env, "SAROPA_TRANSLATE_CACHE_DIR": folder.name}, folder


class Runner:
    """Runs units, a few at a time; kills every running child when the run is stopped."""

    def __init__(self, env: dict[str, str], on_event: Callable[[Unit, dict], None],
                 on_done: Callable[[Outcome], None], timeout: float = FILE_TIMEOUT) -> None:
        """*on_event* sees each test result as it happens, *on_done* each finished child."""
        self.env = env
        self.on_event = on_event
        self.on_done = on_done
        self.timeout = timeout
        # Callbacks run on worker threads; one lock keeps their output whole.
        self.lock = threading.Lock()
        self._running: set[subprocess.Popen] = set()
        # Outcome of every child running now, so a long test can be named while it runs.
        self._active: dict[int, Outcome] = {}
        self._stopped = False

    def run(self, units: list[Unit], workers: int) -> list[Outcome]:
        """Run *units*: the parallel ones *workers* at a time, then each SERIAL one alone."""
        parallel = [u for u in units if u.file_label not in SERIAL]
        serial = [u for u in units if u.file_label in SERIAL]
        outcomes: list[Outcome] = []
        pool = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="test-unit")
        try:
            # Submitted in the caller's order (slowest first), so the long files start early.
            for outcome in pool.map(self._run_one, parallel):
                outcomes.append(outcome)
        except BaseException:
            # Ctrl+C or a crash: nothing new starts and nothing keeps running.
            self.stop()
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        # The serial files run only once nothing else does.
        for unit in serial:
            outcomes.append(self._run_one(unit))
        return outcomes

    def stop(self) -> None:
        """Kill every running child; units not started yet are not started."""
        self._stopped = True
        for process in list(self._running):
            # A child that ended meanwhile needs nothing.
            if process.poll() is None:
                process.kill()

    def _run_one(self, unit: Unit) -> Outcome:
        """Run one unit to its end (or its time limit) and collect what it said."""
        outcome = Outcome(unit)
        # A stopped run starts nothing new; the unit counts as not finished.
        if self._stopped:
            outcome.lines.append("not started: the run was stopped")
            return outcome
        env, cache = _child_env(unit.env if unit.env is not None else self.env)
        started = time.monotonic()
        try:
            process = subprocess.Popen(unit.args, cwd=str(unit.cwd), env=env, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        except OSError as error:
            # A child that cannot start is a failure, never a silent gap.
            outcome.lines.append(f"could not start: {error}")
            cache.cleanup()
            self._finish(outcome)
            return outcome
        self._running.add(process)
        self._active[id(outcome)] = outcome
        reader = threading.Thread(target=self._read, args=(process, outcome), daemon=True)
        reader.start()
        try:
            outcome.code = process.wait(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            # Second line of defense (the child's own per-test limit is the first): a hung file
            # is killed and reported, naming the test it was in; the rest of the run goes on.
            process.kill()
            outcome.code = process.wait()
            outcome.timed_out = True
            where = f" in {outcome.current}" if outcome.current else ""
            outcome.lines.append(f"killed: no result after {int(self.timeout)}s{where}")
        finally:
            self._running.discard(process)
            self._active.pop(id(outcome), None)
        # A grandchild (git, node) can hold the pipe open after the child ended.
        reader.join(_DRAIN_WAIT)
        if not reader.is_alive():
            process.stdout.close()  # type: ignore[union-attr]
        outcome.seconds = time.monotonic() - started
        # Windows can still hold a file of the child's for a moment; leftovers are the OS temp folder's.
        try:
            cache.cleanup()
        except OSError:
            pass
        self._finish(outcome)
        return outcome

    def _finish(self, outcome: Outcome) -> None:
        """Hand a finished child to the caller, one at a time."""
        with self.lock:
            self.on_done(outcome)

    def _read(self, process: subprocess.Popen, outcome: Outcome) -> None:
        """Sort the child's lines: events update the outcome (and reach the caller), the rest is kept."""
        for raw in process.stdout:  # type: ignore[union-attr]
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            before, marker, payload = line.partition(publish_log.EVENT)
            # Text a test printed without a newline sits in front of the event; it is output.
            if before or not marker:
                outcome.lines.append(before)
            if not marker:
                continue
            try:
                event = json.loads(payload)
                kind = event["kind"]
            except (ValueError, KeyError, TypeError):
                # A damaged event is kept as output rather than lost.
                outcome.lines.append(payload)
                continue
            self._event(outcome, kind, event)

    def running(self) -> list[tuple[str, str, float]]:
        """``(child label, test name, seconds)`` of every test running now, longest first."""
        now = time.monotonic()
        found = [(o.unit.label, o.current, now - o.current_since) for o in list(self._active.values())
                 if o.current]
        return sorted(found, key=lambda item: item[2], reverse=True)

    def _event(self, outcome: Outcome, kind: str, event: dict) -> None:
        """Apply one event of a child."""
        if kind == "start":
            # Remembered so a test that runs long can be shown by name while it runs.
            outcome.current, outcome.current_since = str(event.get("name", "?")), time.monotonic()
            return
        if kind == "timeout":
            # The child stopped itself on its per-test limit; the run fails naming the test.
            outcome.errors += 1
            outcome.hung_test = str(event.get("name", "?"))
            event = {"kind": "error", "name": f"{outcome.hung_test}: ran longer than "
                                              f"{event.get('seconds', '?')}s and was stopped (a hang)"}
            with self.lock:
                self.on_event(outcome.unit, event)
            return
        if kind == "file_plan":
            outcome.planned = int(event.get("total", 0))
            return
        if kind == "file_done":
            outcome.finished = event
            return
        if kind == "test":
            outcome.current = ""
            outcome.tests += 1
            # A failed test is counted apart; a skip is never a pass.
            if event.get("outcome") == "fail":
                outcome.failed += 1
            elif event.get("outcome") == "skip":
                outcome.skipped += 1
            if "seconds" in event:
                outcome.durations.append((float(event["seconds"]), str(event.get("name", "?"))))
        elif kind == "error":
            outcome.errors += 1
        else:
            # Other events ("current") describe the child's own progress; the runner names the files itself.
            return
        with self.lock:
            self.on_event(outcome.unit, event)


def problems(outcomes: list[Outcome]) -> list[str]:
    """Why the run cannot count as complete: a child that crashed, hung or ran fewer tests than it found.

    Checked for every unittest file, so a file that died before or during its
    run fails the run even when it named no failed test.
    """
    found: list[str] = []
    for outcome in outcomes:
        label = outcome.unit.label
        if outcome.timed_out:
            found.append(f"{label}: no result after {FILE_TIMEOUT}s; killed (a hang)")
            continue
        # An npm suite has no discovered count to compare; its exit code speaks for it.
        if outcome.unit.npm:
            continue
        if outcome.planned is None or outcome.finished is None:
            found.append(f"{label}: ended (exit {outcome.code}) before reporting all its tests")
        elif outcome.tests != outcome.planned:
            found.append(f"{label}: discovered {outcome.planned} test(s) but {outcome.tests} reported a result")
    return found


def slowest(outcomes: list[Outcome], count: int = 15) -> list[tuple[float, str]]:
    """The *count* slowest tests of the run, slowest first, for the log."""
    every = [(seconds, f"{o.unit.suite}: {name}") for o in outcomes for seconds, name in o.durations]
    return sorted(every, reverse=True)[:count]
