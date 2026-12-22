"""A log for every command typed in a terminal, and its path as the last line (logging audit, item 6).

Why: a command run from a terminal (``bench_run``, ``engines make-default``, a check) left no log of its own unless
the helper or the extension ran it, so what it printed was gone with the window. ``run_logged`` opens a dated run
log in the hub's reports folder (``log_layout``), copies everything the command prints into it, closes it with the
exit code, and prints ``Log: <path>`` as the last line. The line goes to stderr, so a command's stdout (a ``--json``
document, a path to pipe) is never changed.

Not done when the extension or the helper's child runs the command (``SAROPA_PROGRESS=json`` is set): each of them
keeps its own log of that run, and a second one would list the same run twice. Nothing is logged for the
background helper itself (``daemon serve``), which opens its own.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path

# Set by the extension and the helper's runner for every command they start (hub/cli/_common.py PROGRESS_ENV).
PROGRESS_ENV = "SAROPA_PROGRESS"
# A command that keeps its own, longer-lived log (the helper opens one for itself).
OWN_LOG = {("daemon", "serve")}


class _Tee:
    """A text stream that writes to the console and to the run log; everything else is the console's."""

    def __init__(self, stream, run_log, linkmark=None):
        """Keep the console stream and the log; *linkmark* (hub.linkmark) draws the places a message points at."""
        self.stream, self.run_log, self.linkmark = stream, run_log, linkmark
        # Decided once per stream: a terminal that draws links, a terminal that does not, or output that is read
        # by the dashboard or the extension (left as the markup they draw themselves).
        self.surface = linkmark.surface_for(stream) if linkmark else None

    def write(self, text: str) -> int:
        """Write to both; the log keeps its own copy cleaned of keys and color codes."""
        if self.linkmark is None:
            self.run_log.write(text)
            return self.stream.write(text)
        # A file cannot click: the log names each place with its full address so it can still be copied (owner
        # rule: a message that points elsewhere carries a real link). The console gets the form its surface draws.
        self.run_log.write(self.linkmark.render(text, self.linkmark.PLAIN))
        shown = self.linkmark.render(text, self.surface)
        # A terminal that draws links also gets every existing path in the line as a link (the path itself stays
        # the words, so the sentence reads the same).
        if self.surface == self.linkmark.TERMINAL:
            shown = self.linkmark.link_paths(shown)
        return self.stream.write(shown)

    def flush(self) -> None:
        """Flush the console stream (the log flushes every write)."""
        self.stream.flush()

    def __getattr__(self, name):
        """Encoding, isatty, buffer and the rest are the console stream's."""
        return getattr(self.stream, name)


def wanted(name: str, args: list[str], environ=None) -> bool:
    """True when this command run gets a log of its own (see the module text for the two cases that do not)."""
    env = os.environ if environ is None else environ
    if env.get(PROGRESS_ENV):
        return False
    return (name, args[0] if args else "") not in OWN_LOG


def run_logged(name: str, args: list[str], run: Callable[[], int], *, reports: Path | None = None,
               environ=None) -> int:
    """Run *run* with its output copied to a new dated log, then print ``Log: <path>`` last; returns its exit code.

    The log is closed with the exit code on every way out, including ``SystemExit`` (argparse) and Ctrl-C, which
    are then raised again unchanged. A log that cannot be written never stops the command: the line then says so.
    """
    if not wanted(name, args, environ):
        return run()
    import log_layout  # noqa: PLC0415 - scripts/.shared is on sys.path wherever the entry point runs
    from hub import linkmark  # noqa: PLC0415 - loaded on use, so help and usage stay free of the hub
    from hub.l10n import t  # noqa: PLC0415 - loaded on use, so help and usage stay free of the hub

    run_log = log_layout.open_log(reports or log_layout.hub_reports(), name, command=["translate.py", name, *args],
                                  label=f"translate.py {name}")
    out, err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = _Tee(out, run_log, linkmark), _Tee(err, run_log, linkmark)
    code: int | None = 1
    cause = ""
    try:
        code = run()
        return code
    except SystemExit as exc:
        # argparse and file commands exit this way; the code is the command's own.
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        raise
    except KeyboardInterrupt:
        code, cause = None, "interrupted"
        raise
    finally:
        sys.stdout, sys.stderr = out, err
        run_log.close(code, cause, reason="cancel" if code is None else "exit")
        # The path is the last line, on stderr: a command's stdout stays exactly what it printed.
        if run_log.broken:
            print(t("cli.log_not_written", reason=run_log.broken), file=sys.stderr)
        else:
            # The log path is the place the person is sent to next: a link in a terminal, the full path elsewhere.
            print(t("cli.log_line", path=linkmark.path_for_stream(run_log.path, err)), file=err)
