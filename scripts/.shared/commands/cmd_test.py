#!/usr/bin/env python3
"""Command ``test``: run the unit tests with cache isolation.

Runs unittest discovery over ``scripts/.shared/tests`` (repo tooling) and
``scripts/.shared/i18n/tests`` (translation pipeline), and the other suites of
``suite_table``; the ``extension`` suite is ``npm test``. The i18n suite imports
``_isolation`` first in every file, which points the MT cache at a temporary
folder and removes the owner go-ahead and target variables; this runner sets
the same environment up front as a second layer, so a test added without the
import still cannot reach the real cache.

Usage:
    py -3 scripts/build.py test            # all suites
    py -3 scripts/build.py test i18n       # pipeline suite only
    py -3 scripts/build.py test tooling    # spelling/hook tooling only
    py -3 scripts/build.py test bench      # benchmark harness (fake engine, no sockets)
    py -3 scripts/build.py test hub        # hub library (one child process per test file)
    py -3 scripts/build.py test models     # model licenses, ranking and choice
    py -3 scripts/build.py test daemon     # daemon queue, admission, scheduler (fakes)
    py -3 scripts/build.py test extension  # npm test in extension/ (skipped without node_modules)

Under ``publish.py`` only (``publish_log.QUIET_ENV``) every test is counted
first, all output is marked for the publish log, and progress goes up as events
for its progress bar. Run any other way, the output is as above.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# This file is scripts/.shared/commands/cmd_test.py, so .shared is its
# grandparent folder; every suite path below hangs off it.
SHARED = Path(__file__).resolve().parents[1]
# The suite table lives in scripts/.shared/suite_table.py (data only), so
# build.py can read the names without loading this file. Guarded so a
# second load does not stack duplicate path entries.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
import publish_log  # noqa: E402
import suite_table  # noqa: E402
# Shared console look (12-hour clock, elapsed text, color honoring NO_COLOR and pipes) and
# the build's notes file, so a skipped suite reaches the build summary.
from entry_console import BUILD_NOTES_ENV, add_build_note  # noqa: E402
from publish_console import clock, elapsed, paint, status_color  # noqa: E402

# Suite name -> absolute test folder, in the table's order.
SUITES = {name: Path(os.path.normpath(SHARED / folder)) for name, folder in suite_table.SUITES.items()}
# Suites whose files run one child process each (see _patterns).
PER_FILE = suite_table.PER_FILE
# Suites that are npm packages, not unittest folders.
NPM = suite_table.NPM
# Engine key variables (hub.keystore.store.ENV_PREFIX); a test pins the two together.
KEY_ENV_PREFIX = "SAROPA_TRANSLATE_KEY_"


def main(argv: list[str]) -> int:
    """Run the selected suites in child processes; non-zero if any fails."""
    names = argv or list(SUITES)
    unknown = [n for n in names if n not in SUITES]
    if unknown:
        print(f"unknown suite(s): {unknown}; choose from {list(SUITES)}", file=sys.stderr)
        return 2
    # Under a publish this runner's own headings and summary belong to the log too; the
    # publish process shows the progress bar and the result instead.
    quiet = publish_log.quiet()
    stream = sys.stdout
    with contextlib.redirect_stdout(publish_log.RawStream(stream)) if quiet else contextlib.nullcontext():
        return _run_suites(names, stream if quiet else None)


def _run_suites(names: list[str], events) -> int:
    """Run *names* in order; *events* is the stream for publish progress, None for a direct run."""
    status = 0
    # (suite, PASS/FAIL/SKIPPED status text, seconds) per suite, for the closing summary.
    results: list[tuple[str, str, float]] = []
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="saropa_translate_test_cache_") as tmp:
        env = os.environ.copy()
        # Second isolation layer (the first is tests/_isolation.py).
        env["SAROPA_TRANSLATE_CACHE_DIR"] = tmp
        for name in ("SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_TARGET",
                     "SAROPA_I18N_MACHINE_TRANSLATE"):
            env.pop(name, None)
        # No test child (Python or Node) may see a real engine key.
        for name in [n for n in env if n.upper().startswith(KEY_ENV_PREFIX)]:
            env.pop(name)
        env["PYTHONUTF8"] = "1"
        # The publish switches never reach a test: a test of this runner or of build.py must
        # see the normal output.
        env.pop(publish_log.QUIET_ENV, None)
        env.pop(publish_log.COLOR_ENV, None)
        # Fix: a test of _npm_test inherited the build's notes file and wrote "skipped suite
        # extension" into it, so the build reported skips that had not happened.
        env.pop(BUILD_NOTES_ENV, None)
        if events:
            # Unbuffered, so each result reaches the bar when it happens.
            env["PYTHONUNBUFFERED"] = "1"
            # Counting imports every test file and takes a while, so the bar says what runs.
            publish_log.emit("plan", events, total=0)
            publish_log.emit("current", events, name="counting tests")
            # Counted before anything runs, so the bar has one total for the whole run.
            publish_log.emit("plan", events, total=_count(names, env),
                             estimate=any(name in NPM for name in names))
        for index, name in enumerate(names, start=1):
            start = SUITES[name]
            suite_started = time.monotonic()
            # "suite N of M" leads the line (the established progress wording); percent done,
            # the 12-hour start time and the time so far follow, so a long run shows where it is.
            print(paint("bold", f"[test] suite {index} of {len(names)}: {name} ({start})")
                  + f" - {(index - 1) * 100 // len(names)}% done, started {clock()},"
                  f" {elapsed(suite_started - started)} elapsed", flush=True)
            # npm suites have no unittest files to discover.
            if name in NPM:
                skipped: list[str] = []
                code = _npm_test(name, start, env, skipped, events)
                status = status or code
                # A skip is reported as SKIPPED with its reason, never as PASS.
                results.append((name, f"SKIPPED ({skipped[0]})" if skipped else ("FAIL" if code else "PASS"),
                                time.monotonic() - suite_started))
                continue
            suite_code = 0
            if events:
                publish_log.emit("current", events, name=name)
            for pattern in _patterns(name, start):
                # -s start dir doubles as top-level dir, so the tests folder (and
                # its _isolation.py) is on sys.path for every test module.
                cmd = [sys.executable, "-m", "unittest", "discover", "-s", str(start), "-p", pattern, "-v"]
                if events:
                    code = publish_log.pump(_runner_command("run", start, pattern), str(start), env,
                                            lambda line: publish_log.forward(line, events))
                    # A crashed child names no failed test; the publish then shows its last lines.
                    if code:
                        publish_log.emit("broke", events, name=name, code=code)
                else:
                    code = subprocess.run(cmd, env=env, cwd=str(start), check=False).returncode
                suite_code = suite_code or code
            status = status or suite_code
            results.append((name, "FAIL" if suite_code else "PASS", time.monotonic() - suite_started))
    _summary(results, time.monotonic() - started)
    return status


def _runner_command(mode: str, start: Path, pattern: str) -> list[str]:
    """The publish form of one discovery: ``unit_progress_runner`` in place of ``-m unittest``.

    ``-c`` with ``runpy`` keeps the working folder as ``sys.path[0]``, as ``-m`` does.
    """
    code = "import runpy,sys;f=sys.argv.pop(1);runpy.run_path(f,run_name='__main__')"
    return [sys.executable, "-c", code, str(SHARED / "unit_progress_runner.py"), str(SHARED), mode,
            str(start), pattern]


def _count(names: list[str], env: dict[str, str]) -> int:
    """Tests in *names*: exact for unittest suites, estimated from the sources for the npm suite.

    A suite that cannot be counted adds nothing; running it reports why, and the
    bar's total grows with the done count.
    """
    total = 0
    for name in names:
        start = SUITES[name]
        if name in NPM:
            # A suite that will be skipped must not leave the bar short of its total.
            if (start / "node_modules").is_dir() and shutil.which("npm"):
                total += publish_log.count_node_tests(start)
            continue
        for pattern in _patterns(name, start):
            shown = subprocess.run(_runner_command("count", start, pattern), env=env, cwd=str(start),
                                   check=False, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace")
            for line in shown.stdout.splitlines():
                _before, marker, payload = line.partition(publish_log.EVENT)
                if marker:
                    total += json.loads(payload).get("total", 0)
    return total


def _summary(results: list[tuple[str, str, float]], total: float) -> None:
    """One colored line per suite, then the failed and skipped suites by name.

    Fix: the raw unittest output was the only record, so a failure in an early
    suite scrolled away and the run ended without naming which suites failed.
    """
    print("\n[test] suites:")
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


def _npm_test(name: str, start: Path, env: dict[str, str], skipped: list[str] | None = None,
              events=None) -> int:
    """Run ``npm test`` in *start*; a missing install is a printed skip, not a failure.

    The build never installs anything, so a checkout without
    ``node_modules`` (or a PC without Node) must still pass. A skip's reason
    is appended to *skipped* and to the build's notes file, so neither this
    runner's summary nor the build summary reports the suite as PASS.
    """
    if not (start / "node_modules").is_dir():
        print(paint("yellow", f"[test] {name}: SKIPPED, no node_modules in {start} "
                    "(run 'npm install' there to enable)"), flush=True)
        _record_skip(name, "no node_modules", skipped, events)
        return 0
    # The full path is needed on Windows, where npm is npm.cmd.
    npm = shutil.which("npm")
    if npm is None:
        print(paint("yellow", f"[test] {name}: SKIPPED, npm was not found on PATH"), flush=True)
        _record_skip(name, "npm not on PATH", skipped, events)
        return 0
    # Under a publish the output goes to the log and the progress to the bar.
    if events:
        return publish_log.run_npm_test(npm, start, env, events)
    return subprocess.run([npm, "test"], env=env, cwd=str(start), check=False).returncode


def _record_skip(name: str, reason: str, skipped: list[str] | None, events=None) -> None:
    """Note a skipped suite for this runner's summary and for the parent build's summary."""
    # The caller's list is optional: tests call _npm_test without one.
    if skipped is not None:
        skipped.append(reason)
    add_build_note(f"skipped suite {name}: {reason}")
    # The publish records the skip too, so its step and verdict never read as a plain pass.
    if events:
        publish_log.emit("skip_suite", events, name=name, reason=reason)


def _patterns(name: str, start: Path) -> list[str]:
    """Discovery patterns for one suite: one per file for PER_FILE suites, else the default.

    A PER_FILE suite runs each test file in its own child process, so the
    process-wide socket and subprocess blocks of ``_hub_env`` apply exactly
    to the files that import it. Fix: with one shared process, importing
    ``_hub_env`` in one file also blocked ``subprocess`` for
    ``test_storage.py``, whose ``platform.platform()`` call runs ``uname -p``
    on Linux, and two storage tests failed depending on discovery order.
    """
    if name not in PER_FILE:
        return ["test*.py"]
    # Sorted for a stable run order; an empty folder still runs discovery
    # once so the suite reports "Ran 0 tests" instead of printing nothing.
    files = sorted(p.name for p in start.glob("test*.py"))
    return files or ["test*.py"]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
