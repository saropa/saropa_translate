#!/usr/bin/env python3
"""Command ``test``: run the unit tests with cache isolation.

Runs unittest discovery over ``scripts/.shared/tests`` (repo tooling) and
``scripts/.shared/i18n/tests`` (translation pipeline), and the other suites of
``suite_table``; the ``extension`` suite is ``npm test``, after
its generated string bundle is refreshed (``l10n_bundle``). The i18n suite imports
``_isolation`` first in every file, which points the MT cache at a temporary
folder and removes the owner go-ahead and target variables; this runner sets
the same environment up front as a second layer, so a test added without the
import still cannot reach the real cache.

Only the test files that cover what changed since the last release tag run
(``test_select``); ``--all-tests`` (or ``SAROPA_ALL_TESTS=1``) runs every file.

Usage:
    py -3 scripts/build.py test            # all suites, the files covering the changes
    py -3 scripts/build.py test --all-tests     # every test file
    py -3 scripts/build.py test i18n       # pipeline suite only
    py -3 scripts/build.py test tooling    # spelling/hook tooling only
    py -3 scripts/build.py test bench      # benchmark harness (fake engine, no sockets)
    py -3 scripts/build.py test hub        # hub library
    py -3 scripts/build.py test models     # model licenses, ranking and choice
    py -3 scripts/build.py test daemon     # daemon queue, admission, scheduler (fakes)
    py -3 scripts/build.py test extension  # npm test in extension/ (skipped without node_modules)
    py -3 scripts/build.py test tm         # dart test in tm/ (skipped without the Dart SDK or pub get)

    py -3 scripts/build.py test --force-tests   # every test, even when an identical pass is recorded

Every test file runs in a child process of its own, several at a time
(``test_parallel``: workers capped by cores and free memory; files that cannot
share the machine run alone, listed in ``test_parallel.SERIAL``). Before they
start, ``machine_load`` says how many workers run and, when something will slow
the run (low memory, a process using a full core), what to do about it. Each file's
report is printed whole when the file ends. A child that crashes, hangs or
reports fewer tests than it discovered fails the run.

A clean pass of the Python suites is recorded under a fingerprint of every
file, tool and setting the tests depend on (``test_reuse``); a later run with
the same fingerprint reuses it and says so plainly. ``--force-tests`` (or
``SAROPA_FORCE_TESTS=1``) runs everything. The ``extension`` suite always runs.

Under ``publish.py`` only (``publish_log.QUIET_ENV``) every test is counted
first, all output is marked for the publish log, and progress goes up as events
for its progress bar. Run any other way, the output is as above.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# This file is scripts/.shared/commands/cmd_test.py, so .shared is its
# grandparent folder; every suite path below hangs off it.
SHARED = Path(__file__).resolve().parents[1]
# The suite table lives in scripts/.shared/suite_table.py (data only), so
# build.py can read the names without loading this file. Guarded so a
# second load does not stack duplicate path entries.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
import l10n_bundle  # noqa: E402 - refreshes the generated string bundle
import machine_load  # noqa: E402 - why a run will be slow, with the fix
import publish_log  # noqa: E402
import suite_table  # noqa: E402
import test_parallel  # noqa: E402 - parallel children, crash and hang checks
import test_reuse  # noqa: E402 - the recorded clean pass and its fingerprint
import test_select  # noqa: E402 - which test files cover what changed
# Shared console look (12-hour clock, elapsed text, color honoring NO_COLOR and pipes) and
# the build's notes file, so a skipped suite reaches the build summary.
from entry_console import BUILD_NOTES_ENV, add_build_note  # noqa: E402
from publish_console import clock, elapsed, paint, status_color  # noqa: E402

# Suite name -> absolute test folder, in the table's order.
SUITES = {name: Path(os.path.normpath(SHARED / folder)) for name, folder in suite_table.SUITES.items()}
# Suites that are npm packages, not unittest folders.
NPM = suite_table.NPM
# Suites run by their own tool (npm, dart): one child each, judged by its exit code.
EXTERNAL = suite_table.EXTERNAL
# A Dart test case, for the progress total's estimate (dart cannot list tests without running).
_DART_TEST = re.compile(r"^\s*test\(", re.MULTILINE)
# Engine key variables (hub.keystore.store.ENV_PREFIX); a test pins the two together.
KEY_ENV_PREFIX = "SAROPA_TRANSLATE_KEY_"
# The repository the fingerprint covers: scripts/.shared is two folders below it.
REPO = SHARED.parents[1]
# Runs every test even when an identical clean pass is recorded. The variable is the same
# switch for a parent (build.py, publish.py) whose own words do not reach this command line.
FORCE_FLAG = "--force-tests"
FORCE_ENV = "SAROPA_FORCE_TESTS"
# Seconds assumed for a file with no recorded time: unknown files start early rather than last.
UNKNOWN_FILE_SECONDS = 5.0
# The npm suite compiles before it tests; it starts first so it never ends the run alone.
NPM_FIRST_SECONDS = 1_000.0
# Seconds after which a running test is named on the bar (or in a line of a direct run).
STALL_SECONDS = 15
# How many of the slowest tests the log lists after a run.
SLOWEST_SHOWN = 15


def main(argv: list[str]) -> int:
    """Run the selected suites in child processes; non-zero if any fails."""
    # The flags may sit anywhere among the suite names.
    force = FORCE_FLAG in argv or os.environ.get(FORCE_ENV) == "1"
    if test_select.ALL_FLAG in argv:
        os.environ[test_select.ALL_ENV] = "1"
    # --changed-since takes a value, so it is split off before the words are read as suite names.
    try:
        since, argv = test_select.split_since(argv)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    names = [word for word in argv if word not in (FORCE_FLAG, test_select.ALL_FLAG)] or list(SUITES)
    unknown = [n for n in names if n not in SUITES]
    if unknown:
        print(f"unknown suite(s): {unknown}; choose from {list(SUITES)}", file=sys.stderr)
        return 2
    # Under a publish this runner's own headings and summary belong to the log too; the
    # publish process shows the progress bar and the result instead.
    # Resolved before anything runs: an unknown ref is a usage error, not a silent full run.
    try:
        chosen = test_select.for_repo(REPO, since)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    # Before the output is redirected (the line belongs on a publish's terminal) and before the
    # pass record's fingerprint is taken (a refresh after it would leave the pass unrecorded).
    if not _refresh_bundle(names):
        return 1
    quiet = publish_log.quiet()
    stream = sys.stdout
    # Fix: the children's reports are now printed by this process; a pipe or file on a
    # legacy code page cannot show every character a test prints (U+2047 in a test name ended a run with
    # UnicodeEncodeError), so such characters are replaced instead.
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(errors="replace")
    with contextlib.redirect_stdout(publish_log.RawStream(stream)) if quiet else contextlib.nullcontext():
        # Only a real run reads and writes the pass record; tests of this runner call
        # _run_suites directly and leave the repository's record alone.
        return _run_suites(names, stream if quiet else None, remember=True, force=force,
                           chosen=chosen)


def _refresh_bundle(names: list[str]) -> bool:
    """Regenerate the extension's string bundle when its suite will run; False means stop.

    Fix: a stale bundle failed the extension test that compares it, so "Tests only" failed
    on something the tool repairs. Without node or node_modules the suite is skipped with
    its own reason, so there is nothing to refresh for.
    """
    node = shutil.which("node")
    for name in names:
        # Only an npm suite reads the bundle.
        if name in NPM and node and (SUITES[name] / "node_modules").is_dir():
            return l10n_bundle.refresh_and_report(SUITES[name], node, os.environ.copy(), "test")
    return True


def _test_env(cache: str) -> dict[str, str]:
    """The environment of every test child: isolated cache, no go-ahead, target, key or publish switch."""
    env = os.environ.copy()
    # Second isolation layer (the first is tests/_isolation.py); test_parallel gives each
    # child a cache folder of its own on top of this one.
    env["SAROPA_TRANSLATE_CACHE_DIR"] = cache
    for name in ("SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_TARGET",
                 "SAROPA_I18N_MACHINE_TRANSLATE", FORCE_ENV, test_select.ALL_ENV):
        env.pop(name, None)
    # No test child (Python or Node) may see a real engine key.
    for name in [n for n in env if n.upper().startswith(KEY_ENV_PREFIX)]:
        env.pop(name)
    env["PYTHONUTF8"] = "1"
    # The publish switches never reach a test: a test of this runner or of build.py must
    # see the normal output.
    env.pop(publish_log.QUIET_ENV, None)
    env.pop(publish_log.COLOR_ENV, None)
    # Fix: a test of _npm_unit inherited the build's notes file and wrote "skipped suite
    # extension" into it, so the build reported skips that had not happened.
    env.pop(BUILD_NOTES_ENV, None)
    # Unbuffered, so each result reaches this runner (and the bar) when it happens.
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _run_suites(names: list[str], events, remember: bool = False, force: bool = False,
                chosen: test_select.Selection | None = None) -> int:
    """Run *names*; *events* is the stream for publish progress, None for a direct run.

    *remember* reads and writes the pass record and the file timings (a real
    run only); *force* runs everything even when a recorded pass matches.
    *chosen* limits each suite to its selected files; None runs every file.
    """
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="saropa_translate_test_cache_") as tmp:
        run = _Run(_test_env(tmp), events, chosen)
        if chosen is not None:
            _announce(chosen, names, events)
        if events:
            # Counting imports every test file and takes a while, so the bar says what runs.
            publish_log.emit("plan", events, total=0)
            publish_log.emit("current", events, name="counting tests")
        python = [name for name in names if name not in EXTERNAL]
        # The fingerprint is taken before anything runs: it describes the files that were tested.
        # A pass of selected files must never stand in for a pass of different ones, so the
        # selected files are part of what the fingerprint describes.
        scope = python + sorted(f for f in chosen.files if f.endswith(".py")) if chosen else python
        key = test_reuse.fingerprint(REPO, scope, run.env) if remember and python else None
        reused = bool(key) and not force and _reuse(run, key, python)
        if remember and python and force:
            print(paint("cyan", f"[test] {FORCE_FLAG}: every test runs; a recorded pass is not reused"), flush=True)
        status = run.execute([] if reused else python, [name for name in names if name in EXTERNAL],
                             test_reuse.timings() if remember else {})
        if remember and run.outcomes:
            # Kept per whole file (the parts of a split file added up), so the split can follow it.
            seconds: dict[str, float] = {}
            for outcome in run.outcomes:
                seconds[outcome.unit.file_label] = seconds.get(outcome.unit.file_label, 0.0) + outcome.seconds
            test_reuse.save_timings(seconds)
        # Only a complete clean run of the Python suites is recorded, and only when no file
        # changed while it ran (a pass must describe exactly the files it tested).
        if key and not reused and not status:
            if test_reuse.fingerprint(REPO, scope, run.env) == key:
                test_reuse.record_pass(key, {"suites": sorted(python), **run.python_counts})
            else:
                print("[test] files changed while the tests ran, so this pass is not recorded for reuse",
                      flush=True)
    _summary(run.results, time.monotonic() - started)
    # Repeated after the result: by now the reason printed before the tests has scrolled away.
    if run.slow:
        print(paint("yellow", f"[test] {run.slow}"), flush=True)
    return status


def _announce(chosen: test_select.Selection, names: list[str], events) -> None:
    """Say how many test files of the asked-for suites run, and why, before anything does.

    Under a publish the line goes to the terminal (an unmarked line is shown there as
    well as logged); the per-file reasons go to the log only.
    """
    wanted: set[str] = set()
    for name in names:
        # A Dart suite always runs whole; it has no files in the selection.
        if name in suite_table.DART:
            continue
        if name in NPM:
            wanted |= {f for f in chosen.every if f.startswith(test_select.EXTENSION_TESTS)}
        else:
            folder = f"scripts/.shared/{suite_table.SUITES[name]}/"
            wanted |= {f for f in chosen.every
                       if f.startswith(folder) and "/" not in f[len(folder):]}
    line = f"[test] {chosen.headline(wanted)}"
    if events:
        events.write(line + "\n")
        events.flush()
    else:
        print(line, flush=True)
    for test in sorted(chosen.files & wanted):
        if test in chosen.why:
            print(f"[test]   selected {test} ({chosen.why[test]})")
    # With --changed-since a report states both what ran and what did not.
    if chosen.explicit:
        for test in test_select.not_run(chosen, wanted):
            print(f"[test]   not run {test}")


def _reuse(run: "_Run", key: str, python: list[str]) -> bool:
    """Reuse the recorded clean pass with fingerprint *key*; False when there is none.

    The terminal says plainly that the suites did not run and why that is safe,
    under a publish too (an event the publish shows on a line of its own).
    """
    entry = test_reuse.find_pass(key)
    if entry is None:
        return False
    passed, skipped = int(entry.get("passed", 0)), int(entry.get("skipped", 0))
    text = (f"[test] REUSED the clean pass of {test_reuse.when(entry)} for {', '.join(python)}: "
            f"{passed} passed, {skipped} skipped. No file, tool or setting they depend on has changed "
            f"(fingerprint {test_reuse.short(key)}), so they were not run again; {FORCE_FLAG} runs them.")
    # Under a publish the event puts the line on the terminal (and in the log once).
    if run.events:
        publish_log.emit("reused", run.events, text=text, passed=passed, skipped=skipped)
    else:
        print(paint("green", text), flush=True)
    # The skips of the reused pass stay visible: a reuse never upgrades them to plain PASS.
    for name in python:
        run.results.append((name, "PASS (reused)", 0.0))
    return True


class _Run:
    """One test run: its children, the counts they reported and the result per suite."""

    def __init__(self, env: dict[str, str], events, chosen: test_select.Selection | None = None) -> None:
        """*env* is every child's environment; *events* the publish stream or None; *chosen* the files to run."""
        self.env = env
        self.chosen = chosen
        self.events = events
        # (suite, PASS/FAIL/SKIPPED status text, seconds) per suite, for the closing summary.
        self.results: list[tuple[str, str, float]] = []
        self.outcomes: list[test_parallel.Outcome] = []
        # Results of the Python suites only: the part a later run may reuse.
        self.python_counts = {"tests": 0, "passed": 0, "skipped": 0}
        self.files_total = 0
        self.files_done = 0
        # Why this run has fewer workers than it could, with the fix; "" at full speed.
        self.slow = ""

    def execute(self, python: list[str], npm: list[str], timings: dict[str, float]) -> int:
        """Count, then run every file of *python* and each suite of *npm*; 0 when all passed."""
        units: list[test_parallel.Unit] = []
        estimate = 0
        for name in npm:
            skipped: list[str] = []
            # A Dart suite runs whole every time (the selection covers Python and the extension).
            if name in suite_table.DART:
                unit = _dart_unit(name, SUITES[name], self.env, skipped, self.events)
                if unit is None:
                    self.results.append((name, f"SKIPPED ({skipped[0]})", 0.0))
                    continue
                units.append(unit)
                estimate += count_dart_tests(SUITES[name])
                continue
            tests = None
            # An extension selection that is not every file runs just those; every file stays "npm test".
            if self.chosen and not self.chosen.all_reason:
                tests = self.chosen.extension()
            unit = _npm_unit(name, SUITES[name], self.env, skipped, self.events, tests)
            # A suite that cannot run is reported as SKIPPED with its reason, never as PASS.
            if unit is None:
                self.results.append((name, f"SKIPPED ({skipped[0]})", 0.0))
                continue
            units.append(unit)
            estimate += publish_log.count_node_tests(SUITES[name], tests)
        # suite -> the file names to run (None: every file); a suite with none selected is left out.
        only = {name: self.chosen.python(name) if self.chosen else None for name in python}
        for name in python:
            if only[name] == set():
                self.results.append((name, "NOT AFFECTED (no test file selected)", 0.0))
                continue
            units += _file_units(name, SUITES[name], timings, only[name])
        python = [name for name in python if only[name] != set()]
        # Nothing to run (every suite reused, skipped or unaffected): no bar, no workers.
        if not units:
            return 0
        counted = _count(python, self.env, only)
        # A suite that could not be counted would leave the bar's total short, and the bar would
        # read 100% with files still to run; the total is then marked as an estimate (stops at 99%).
        uncounted = [name for name, total in counted.items() if total is None]
        if uncounted:
            print(f"[test] could not count {', '.join(uncounted)}; the progress total is incomplete", flush=True)
        if self.events:
            # One total for the whole run: exact for unittest files, estimated for npm.
            publish_log.emit("plan", self.events, total=sum(v for v in counted.values() if v) + estimate,
                             estimate=bool(estimate or uncounted))
            publish_log.emit("current", self.events, name=f"0 of {len(units)} files")
        # Slowest first (last run's times), so the run does not end waiting on one long file.
        units.sort(key=lambda u: _expected_seconds(u, timings), reverse=True)
        free = test_parallel.free_memory_gb()
        workers, why = test_parallel.worker_count(len(units), free)
        self._speed(len(units), workers, free)
        self.files_total = len(units)
        serial = sorted({u.file_label for u in units if u.file_label in test_parallel.SERIAL})
        print(paint("bold", f"[test] {len(units)} test child(ren) of {', '.join(python + npm)} on {workers} "
                            f"worker(s) ({why}); started {clock()}")
              + (f"; run alone afterwards: {', '.join(serial)}" if serial else ""), flush=True)
        runner = test_parallel.Runner(self.env, self._on_event, self._on_done)
        # Names a test that runs long while it runs, so a stall is never an unchanging bar.
        stop = threading.Event()
        watcher = threading.Thread(target=self._watch_stalls, args=(runner, stop), daemon=True)
        watcher.start()
        try:
            self.outcomes = runner.run(units, workers)
        finally:
            stop.set()
            watcher.join(5)
        problems = test_parallel.problems(self.outcomes) + _count_problems(counted, self.outcomes)
        for problem in problems:
            print(paint("red", f"[test] INCOMPLETE: {problem}"), flush=True)
            # Reported as a failure the publish names, so a lost test can never read as a pass.
            if self.events:
                publish_log.emit("error", self.events, name=problem, suite=problem.split("/")[0].split(":")[0])
        status = 0
        for name in npm + python:
            mine = [o for o in self.outcomes if o.unit.suite == name]
            # A suite skipped above has no children and already has its result.
            if not mine:
                continue
            bad = any(not o.ok for o in mine) or any(p.startswith((f"{name}/", f"{name}:")) for p in problems)
            status = status or (1 if bad else 0)
            self.results.append((name, "FAIL" if bad else "PASS", sum(o.seconds for o in mine)))
        self._slowest()
        return status

    def _speed(self, units: int, workers: int, free: float | None) -> None:
        """Before the tests start: the workers chosen and anything that will slow the run, with its fix."""
        report = machine_load.assess(units, workers, free)
        self.slow = report.summary
        for color, text in report.lines:
            shown = paint(color, text) if color else text
            # Under a publish an unmarked line on the event stream reaches the terminal and the log.
            if self.events:
                publish_log.safe_write(self.events, shown + "\n")
                self.events.flush()
            else:
                print(shown, flush=True)
        # The publish repeats the reason after its test result and in its final summary.
        if self.events and self.slow:
            publish_log.emit("slow", self.events, reason=self.slow)

    def _on_event(self, unit: test_parallel.Unit, event: dict) -> None:
        """A test result from a child (called under the runner's lock): count it, pass it to the bar."""
        kind = event.get("kind")
        if kind == "test" and not unit.npm:
            self.python_counts["tests"] += 1
            outcome = event.get("outcome")
            # Failed tests are not counted here; a run with any failure is never recorded.
            if outcome in ("pass", "skip"):
                self.python_counts["passed" if outcome == "pass" else "skipped"] += 1
        if self.events:
            # The suite travels with the event: with files running side by side, the bar's
            # "current" name is not the suite a failure came from.
            publish_log.emit(kind, self.events, **{k: v for k, v in event.items() if k != "kind"},
                             suite=unit.suite)

    def _on_done(self, outcome: test_parallel.Outcome) -> None:
        """A finished child (called under the runner's lock): its report, whole, then the progress."""
        self.files_done += 1
        label = outcome.unit.label
        complete = outcome.unit.npm or (outcome.finished is not None and outcome.planned == outcome.tests)
        status = "PASS" if outcome.ok and complete else "FAIL"
        count = f"{outcome.tests} test(s), " if outcome.tests or not outcome.unit.npm else ""
        print(paint(status_color(status), f"[test] {label}: {status}") + f" - {count}{elapsed(outcome.seconds)}"
              f" ({self.files_done} of {self.files_total} files)", flush=True)
        for line in outcome.lines:
            # Replaced, not raised: a character the console's code page lacks must not end the run.
            publish_log.safe_write(sys.stdout, line + "\n")
        sys.stdout.flush()
        if not self.events:
            return
        # A crashed child names no failed test; the publish then shows its last lines.
        if outcome.code and not outcome.failed and not outcome.errors:
            publish_log.emit("broke", self.events, name=label, code=outcome.code)
        publish_log.emit("current", self.events, name=f"{self.files_done} of {self.files_total} files")

    def _watch_stalls(self, runner: test_parallel.Runner, stop: threading.Event) -> None:
        """Once a second: show the longest-running test by name when it has run STALL_SECONDS.

        Fix: a publish sat at "1984 of ~4015 - hub" for twenty minutes with no
        word of which test it waited on. Under a publish the bar's name says it;
        a direct run prints one line per stalled test.
        """
        told: set[str] = set()
        while not stop.wait(1.0):
            stalled = [item for item in runner.running() if item[2] >= STALL_SECONDS]
            # Nothing long-running: the bar keeps its file count.
            if not stalled:
                continue
            label, test, seconds = stalled[0]
            with runner.lock:
                if self.events:
                    publish_log.emit("current", self.events, name=f"{self.files_done} of {self.files_total} files;"
                                     f" {int(seconds)}s on {label}: {test}")
                elif test not in told:
                    told.add(test)
                    print(paint("yellow", f"[test] still running after {int(seconds)}s: {label}: {test}"),
                          flush=True)

    def _slowest(self) -> None:
        """The slowest tests and files of the run, for the log (a slow test is worth a look)."""
        tests = test_parallel.slowest(self.outcomes, SLOWEST_SHOWN)
        files = sorted(self.outcomes, key=lambda o: o.seconds, reverse=True)[:SLOWEST_SHOWN]
        print(f"[test] slowest files: " + ", ".join(f"{o.unit.label} {o.seconds:.1f}s" for o in files))
        print(f"[test] slowest tests: " + ", ".join(f"{name} {seconds:.2f}s" for seconds, name in tests),
              flush=True)


def _expected_seconds(unit: test_parallel.Unit, timings: dict[str, float]) -> float:
    """How long *unit* should take, from the last run: the start order puts the longest first."""
    # The npm suite compiles before it tests, so it always goes first.
    if unit.npm:
        return NPM_FIRST_SECONDS
    seconds = timings.get(unit.file_label, UNKNOWN_FILE_SECONDS)
    # A part of a split file takes its share of the whole file's time.
    return seconds / int(unit.part.split("/")[1]) if unit.part else seconds


def _file_units(name: str, start: Path, timings: dict[str, float],
                only: set[str] | None = None) -> list[test_parallel.Unit]:
    """One child per test file of a unittest suite (a slow file: one per part), each its own process.

    Fix (hub): one shared process let ``_hub_env``'s process-wide socket and
    subprocess blocks leak into files that did not import it, so two storage
    tests failed depending on discovery order. Every suite now runs this way,
    which also lets the files run side by side. A file that was slow last time
    (``timings``) is split into parts (``test_parallel.parts_for``).
    """
    # Sorted for a stable order; an empty folder still runs discovery once so the suite
    # reports "no tests ran" instead of passing with nothing.
    files = sorted(p.name for p in start.glob("test*.py")) or ["test*.py"]
    # A selection names the files to keep.
    if only is not None:
        files = [f for f in files if f in only]
    units = []
    for pattern in files:
        count = test_parallel.parts_for(timings.get(f"{name}/{pattern}"))
        # A file kept whole has no part argument, so it runs exactly as before.
        parts = [f"{i}/{count}" for i in range(1, count + 1)] if count > 1 else [""]
        units += [test_parallel.Unit(name, _runner_command("run", start, pattern, part), start, file=pattern,
                                     part=part) for part in parts]
    return units


def _runner_command(mode: str, start: Path, pattern: str, part: str = "") -> list[str]:
    """One discovery under ``unit_progress_runner`` in place of ``-m unittest``; *part* is ``i/k`` or "".

    ``-c`` with ``runpy`` keeps the working folder as ``sys.path[0]``, as ``-m`` does.
    """
    code = "import runpy,sys;f=sys.argv.pop(1);runpy.run_path(f,run_name='__main__')"
    return [sys.executable, "-B", "-c", code, str(SHARED / "unit_progress_runner.py"), str(SHARED), mode,
            str(start), pattern, *([part] if part else [])]


def _count(names: list[str], env: dict[str, str],
           only: dict[str, set[str] | None] | None = None) -> dict[str, int | None]:
    """Tests per unittest suite, one counting process per suite, all suites at once.

    None for a suite that could not be counted; running it reports why. Fix:
    the hub suite was counted one file per process, one after another, which
    took about half a minute of every publish before the first test ran.
    """
    def one(name: str) -> int | None:
        """Discover one suite (or its selected files) in a child and read its count event."""
        wanted = (only or {}).get(name)
        # The counting child takes several file names joined by "|".
        pattern = "test*.py" if wanted is None else "|".join(sorted(wanted))
        shown = subprocess.run(_runner_command("count", SUITES[name], pattern), env=env,
                               cwd=str(SUITES[name]), check=False, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        for line in shown.stdout.splitlines():
            _before, marker, payload = line.partition(publish_log.EVENT)
            if marker:
                return int(json.loads(payload).get("total", 0))
        # No count event: the child failed or printed nothing. The exit code was ignored; it now reaches errors.log
        # with the stderr tail, so "could not be counted" has a reason.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note_exit(f"cmd_test count of suite {name}", shown)
        return None

    # No suites (all reused) needs no pool.
    if not names:
        return {}
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        return dict(zip(names, pool.map(one, names)))


def _count_problems(counted: dict[str, int | None], outcomes: list[test_parallel.Outcome]) -> list[str]:
    """Suites whose files, run one by one, discovered a different number of tests than the suite count.

    Each file's own count is already checked against its results; this catches a
    test file that was never run at all.
    """
    found = []
    for name, total in counted.items():
        planned = sum(o.planned or 0 for o in outcomes if o.unit.suite == name)
        # An uncounted suite has nothing to compare; its files' own checks still apply.
        if total is not None and planned != total:
            found.append(f"{name}: counted {total} test(s) before the run, its files discovered {planned}")
    return found


def _summary(results: list[tuple[str, str, float]], total: float) -> None:
    """One colored line per suite, then the failed and skipped suites by name.

    Fix: the raw unittest output was the only record, so a failure in an early
    suite scrolled away and the run ended without naming which suites failed.
    The seconds per suite add up its files, which ran side by side.
    """
    print("\n[test] suites (time: its files added up):")
    for name, status, seconds in results:
        # A skipped suite is a warning here (yellow), not the neutral gray of a step never reached.
        color = "yellow" if status.startswith("SKIPPED") else status_color(status)
        print(f"  {name:<10} {paint(color, status) if color else status}  {elapsed(seconds)}")
    failed = [name for name, status, _s in results if status == "FAIL"]
    skipped = [name for name, status, _s in results if status.startswith("SKIPPED")]
    # Failures first and in red: they are what the owner must act on.
    if failed:
        print(paint("red", f"[test] FAILED suite(s): {', '.join(failed)}; {elapsed(total)} total"), flush=True)
    elif skipped:
        # Passed, but not completely: the skipped suites are named so the result never reads as clean.
        print(paint("yellow", f"[test] passed with SKIPPED suite(s): {', '.join(skipped)}; "
                    f"{elapsed(total)} total"), flush=True)
    else:
        print(paint("green", f"[test] every suite passed; {elapsed(total)} total"), flush=True)


def _npm_unit(name: str, start: Path, env: dict[str, str], skipped: list[str] | None = None,
              events=None, tests: list[str] | None = None) -> test_parallel.Unit | None:
    """The ``npm test`` child of *start*, or None (a printed skip) when it cannot run.

    The build never installs anything, so a checkout without ``node_modules``
    (or a PC without Node) must still pass. A skip's reason is appended to
    *skipped* and to the build's notes file, so neither this runner's summary
    nor the build summary reports the suite as PASS.
    """
    if not (start / "node_modules").is_dir():
        print(paint("yellow", f"[test] {name}: SKIPPED, no node_modules in {start} "
                    "(run 'npm install' there to enable)"), flush=True)
        _record_skip(name, "no node_modules", skipped, events)
        return None
    # The full path is needed on Windows, where npm is npm.cmd.
    npm = shutil.which("npm")
    if npm is None:
        print(paint("yellow", f"[test] {name}: SKIPPED, npm was not found on PATH"), flush=True)
        _record_skip(name, "npm not on PATH", skipped, events)
        return None
    # Under a publish node also reports each test as an event for the bar (node_env adds the reporter).
    command = [npm, "test"] if tests is None else test_select.extension_command(tests)
    return test_parallel.Unit(name, command, start, npm=True,
                              env=publish_log.node_env(env) if events else None)


def _dart_unit(name: str, start: Path, env: dict[str, str], skipped: list[str] | None = None,
               events=None) -> test_parallel.Unit | None:
    """The ``dart test`` child of *start*, or None (a printed skip) when it cannot run.

    Like the npm suite: the build never installs anything, so a PC without
    the Dart SDK, or a checkout where ``dart pub get`` has not run in the
    folder (no ``.dart_tool``), still passes, with the skip and its reason in
    both summaries instead of a PASS.
    """
    if not (start / ".dart_tool").is_dir():
        print(paint("yellow", f"[test] {name}: SKIPPED, no .dart_tool in {start} "
                    "(run 'dart pub get' there to enable)"), flush=True)
        _record_skip(name, "dart pub get has not run", skipped, events)
        return None
    # The full path: on Windows the SDK's entry point is dart.exe (or a .bat shim).
    # find_dart returns the canonical dart.exe spelling: a PATHEXT-cased dart.EXE made Dart's own
    # build hooks launch "dart.EXE.exe".
    dart = test_parallel.find_dart()
    if dart is None:
        print(paint("yellow", f"[test] {name}: SKIPPED, dart was not found on PATH"), flush=True)
        _record_skip(name, "dart not on PATH", skipped, events)
        return None
    # npm=True: the unit has no discovered count to compare, so its exit code is the result.
    return test_parallel.Unit(name, [dart, "test"], start, npm=True)


def count_dart_tests(folder: Path) -> int:
    """Estimated test count of ``<folder>/test`` for the progress total (``test(`` calls)."""
    return sum(len(_DART_TEST.findall(path.read_text(encoding="utf-8", errors="replace")))
               for path in (folder / "test").rglob("*_test.dart"))


def _record_skip(name: str, reason: str, skipped: list[str] | None, events=None) -> None:
    """Note a skipped suite for this runner's summary and for the parent build's summary."""
    # The caller's list is optional: tests call _npm_unit without one.
    if skipped is not None:
        skipped.append(reason)
    add_build_note(f"skipped suite {name}: {reason}")
    # The publish records the skip too, so its step and verdict never read as a plain pass.
    if events:
        publish_log.emit("skip_suite", events, name=name, reason=reason)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
