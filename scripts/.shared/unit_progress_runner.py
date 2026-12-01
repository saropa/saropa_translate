"""Run (or count) one unittest discovery and report each test as a publish progress event.

Used by ``commands/cmd_test.py`` only under a publish. Same discovery and
verbosity as ``python -m unittest discover -s <start> -p <pattern> -v``; the
text report goes to the publish log. A result class reports outcomes, because
parsing the text report breaks as soon as a test prints something.

Arguments: ``<.shared folder> <run|count> <start folder> <pattern>``. Started
with ``-c`` and ``runpy`` so ``sys.path[0]`` stays the working folder, as it is
with ``-m unittest``.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path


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

        def startTest(self, test):  # noqa: N802 - unittest's name
            """A new test starts as passed until something says otherwise."""
            self._running, self._outcome = test, "pass"
            super().startTest(test)

        def stopTest(self, test):  # noqa: N802
            """Report the outcome once, however many subtests failed."""
            super().stopTest(test)
            emit("test", name=test.id(), outcome=self._outcome)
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


def main(argv: list[str]) -> int:
    """Count or run; the exit code matches ``unittest``'s (5: no tests ran)."""
    shared, mode, start, pattern = argv
    protocol = _load_protocol(Path(shared))
    # This runner's own arguments must not reach a test that parses sys.argv.
    del sys.argv[1:]
    suite = unittest.defaultTestLoader.discover(start, pattern=pattern)
    if mode == "count":
        protocol.emit("count", sys.__stdout__, total=suite.countTestCases())
        return 0

    def emit(kind, **data):
        """Events go to the real stdout, past any test that redirects it."""
        protocol.emit(kind, sys.__stdout__, **data)

    runner = unittest.TextTestRunner(verbosity=2, resultclass=result_class(emit),
                                     warnings=None if sys.warnoptions else "default")
    result = runner.run(suite)
    if result.testsRun == 0 and not result.skipped and sys.version_info >= (3, 12):
        return 5
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
