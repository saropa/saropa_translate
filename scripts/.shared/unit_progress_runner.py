"""Run (or count) one unittest discovery and report each test as a progress event.

Used by ``commands/cmd_test.py`` for every test file it runs. Same discovery
and verbosity as ``python -m unittest discover -s <start> -p <pattern> -v``;
the text report is kept by the parent (and goes to the publish log under a
publish). A result class reports outcomes, because parsing the text report
breaks as soon as a test prints something. A run also reports how many tests
it discovered (``file_plan``) and that it reached its end (``file_done``), so
the parent can tell a crashed or cut-short child from a finished one.

Arguments: ``<.shared folder> <run|count> <start folder> <pattern> [i/k]``. Started
with ``-c`` and ``runpy`` so ``sys.path[0]`` stays the working folder, as it is
with ``-m unittest``.
"""
from __future__ import annotations

import faulthandler
import importlib.util
import os
import sys
import threading
import time
import unittest
from pathlib import Path

# Seconds one test may run before the child reports it by name and ends. The slowest test takes
# under ten seconds on a busy PC; a test that waits on a console, a lock or the network would
# otherwise hang the whole run (a publish sat at one hub test for twenty minutes).
TEST_TIMEOUT_ENV = "SAROPA_TEST_TIMEOUT"
TEST_TIMEOUT = 120.0
# Exit code of a child ended by the per-test time limit.
TIMEOUT_EXIT = 3


def test_timeout() -> float:
    """The per-test limit in seconds: ``SAROPA_TEST_TIMEOUT`` when it is a positive number."""
    raw = os.environ.get(TEST_TIMEOUT_ENV, "").strip()
    try:
        value = float(raw) if raw else TEST_TIMEOUT
    except ValueError:
        # A typo must not switch the limit off.
        value = TEST_TIMEOUT
    return value if value > 0 else TEST_TIMEOUT


def _load_protocol(shared: Path):
    """Load publish_log by path without leaving ``.shared`` on the tests' ``sys.path``.

    A permanent entry would let a test that forgot its own path setup pass
    here and fail when run directly.
    """
    sys.path.append(str(shared))
    try:
        spec = importlib.util.spec_from_file_location("_publish_log_protocol", shared / "publish_log.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    finally:
        sys.path.remove(str(shared))
    return module


def result_class(emit):
    """A text result that also calls *emit* once per finished test."""

    class ProgressResult(unittest.TextTestResult):
        """Remembers the running test's outcome and reports it when the test stops."""

        _running = None
        _outcome = "pass"
        _started = 0.0

        def startTest(self, test):  # noqa: N802 - unittest's name
            """A new test starts as passed until something says otherwise; the parent hears its name."""
            self._running, self._outcome = test, "pass"
            # Timed per test so the log can name the slowest ones and the watchdog can stop a hang.
            self._started = time.perf_counter()
            # The parent shows a test that runs long by name, so a stall is never anonymous.
            emit("start", name=test.id())
            super().startTest(test)

        def stopTest(self, test):  # noqa: N802
            """Report the outcome once, however many subtests failed, with the seconds it took."""
            super().stopTest(test)
            emit("test", name=test.id(), outcome=self._outcome,
                 seconds=round(time.perf_counter() - self._started, 4))
            self._running = None

        def _failed(self, test):
            """Mark the running test failed, or report a failure outside any test (setUpClass)."""
            if self._running is None:
                emit("error", name=getattr(test, "description", None) or test.id())
            else:
                self._outcome = "fail"

        def addError(self, test, err):  # noqa: N802
            """An exception is a failure."""
            super().addError(test, err)
            self._failed(test)

        def addFailure(self, test, err):  # noqa: N802
            """A failed assertion."""
            super().addFailure(test, err)
            self._failed(test)

        def addUnexpectedSuccess(self, test):  # noqa: N802
            """unittest counts this as not successful, so the bar does too."""
            super().addUnexpectedSuccess(test)
            self._failed(test)

        def addSubTest(self, test, subtest, err):  # noqa: N802
            """A failing subtest fails its test."""
            super().addSubTest(test, subtest, err)
            if err is not None:
                self._failed(test)

        def addSkip(self, test, reason):  # noqa: N802
            """A skip is counted apart, never as a pass."""
            super().addSkip(test, reason)
            if self._running is not None:
                self._outcome = "skip"

    return ProgressResult


def _tests(suite: unittest.TestSuite) -> list[unittest.TestCase]:
    """Every test of *suite* in discovery order (nested suites flattened)."""
    found: list[unittest.TestCase] = []
    for item in suite:
        # A suite holds suites (one per module and class) and tests.
        if isinstance(item, unittest.TestSuite):
            found += _tests(item)
        else:
            found.append(item)
    return found


def shard(suite: unittest.TestSuite, part: str) -> unittest.TestSuite:
    """Part ``i/k`` of *suite*: every k-th test, starting at the i-th, in discovery order.

    Why: one slow file (real git repositories, say) set the length of the whole
    parallel run; split over k children it finishes k times sooner. unittest
    still runs each class's and module's setup once per child that has its tests.
    """
    index, count = (int(x) for x in part.split("/"))
    return unittest.TestSuite(t for n, t in enumerate(_tests(suite)) if n % count == index - 1)


def _watch(results: list, emit, limit: float) -> None:
    """End this child when one test runs longer than *limit* seconds, naming the test.

    A daemon thread looks twice a second. On a hang it reports a ``timeout``
    event with the test's name, writes every thread's stack to the report (where
    it was stuck) and ends the process; the parent then fails the run. The
    process ends itself: the hung test cannot be interrupted from inside.
    """
    def run() -> None:
        """Watch the running test of the (single) result."""
        while True:
            time.sleep(0.5)
            result = results[0] if results else None
            test = getattr(result, "_running", None)
            # Between tests (or before the first) there is nothing to time.
            if test is None or time.perf_counter() - result._started <= limit:
                continue
            emit("timeout", name=test.id(), seconds=int(limit))
            print(f"\nTIMEOUT: {test.id()} ran longer than {int(limit)}s; stacks of every thread:",
                  file=sys.__stdout__, flush=True)
            faulthandler.dump_traceback(file=sys.__stdout__, all_threads=True)
            sys.__stdout__.flush()
            os._exit(TIMEOUT_EXIT)

    threading.Thread(target=run, name="test-timeout", daemon=True).start()


def count(start: str, pattern: str) -> int:
    """Tests in the files of *start* that *pattern* names (a glob, or file names joined by ``|``).

    One file at a time, each looked up in *start* first. Fix: one discovery over the hub
    suite crashed, because an earlier test file puts the i18n tests on ``sys.path`` and
    both folders have a ``test_progress.py``. The publish then had no hub count, and its
    bar read "4365 of 4365 (100%)" with 41 files still to run.
    """
    if "|" in pattern:
        names = pattern.split("|")
    else:
        names = sorted(p.name for p in Path(start).glob(pattern))
    total = 0
    for name in names:
        # This folder wins over any a test file added, and a same-named module is loaded anew.
        sys.path.insert(0, str(Path(start).resolve()))
        sys.modules.pop(name.removesuffix(".py"), None)
        total += unittest.TestLoader().discover(start, pattern=name).countTestCases()
    return total


def main(argv: list[str]) -> int:
    """Count or run; the exit code matches ``unittest``'s (5: no tests ran).

    An optional fifth argument ``i/k`` runs only that part of the file (``shard``).
    """
    shared, mode, start, pattern, *part = argv
    protocol = _load_protocol(Path(shared))
    # This runner's own arguments must not reach a test that parses sys.argv.
    del sys.argv[1:]
    if mode == "count":
        protocol.emit("count", sys.__stdout__, total=count(start, pattern))
        return 0
    suite = unittest.defaultTestLoader.discover(start, pattern=pattern)
    if part:
        suite = shard(suite, part[0])

    def emit(kind, **data):
        """Events go to the real stdout, past any test that redirects it."""
        protocol.emit(kind, sys.__stdout__, **data)

    # The parent compares this count with the results it receives, so a child that dies
    # part-way can never pass as complete.
    emit("file_plan", total=suite.countTestCases())
    results: list = []

    def resultclass(*args, **kwargs):
        """Make the result and keep it, so the watchdog can see which test runs."""
        made = result_class(emit)(*args, **kwargs)
        results.append(made)
        return made

    _watch(results, emit, test_timeout())
    runner = unittest.TextTestRunner(verbosity=2, resultclass=resultclass,
                                     warnings=None if sys.warnoptions else "default")
    result = runner.run(suite)
    # Reached only when the whole file ran; its absence tells the parent the child crashed.
    emit("file_done", ran=result.testsRun, failures=len(result.failures), errors=len(result.errors),
         skipped=len(result.skipped))
    # An empty part of a split file is expected (fewer tests than parts); a whole file with
    # no tests is not.
    if result.testsRun == 0 and not result.skipped and not part and sys.version_info >= (3, 12):
        return 5
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
