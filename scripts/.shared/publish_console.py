"""Console side of ``scripts/publish.py``: color, step progress, a live timer and the failure prompt.

Every failure of the release, in every step and mode, goes through
``Run.attempt``, which asks ``[I]gnore  [R]etry  [A]bort``. No failure ends
the run without that question. Patterns taken from the sibling projects (read,
not copied; see ``docs/PROVENANCE.md``):

* the prompt with no default, where end of input and Ctrl+C mean Abort and a
  release without a console aborts at once (a dry run records the failure as
  ignored and goes on): saropa.com
  ``scripts/modules/publish/step_failure_prompt.py``;
* recording an ignored step so the summary lists it: saropa_drift_advisor
  ``scripts/modules/utils.py`` (``append_ignored_result``);
* the elapsed-seconds ticker while a captured child runs: saropa_workspace
  ``scripts/modules/_utils.py`` (``run``);
* the hidden token paste: saropa_drift_advisor ``scripts/modules/ext_publish.py``.

Colors come from the hub's own ``i18n/term_color`` (honors ``NO_COLOR``, plain
text when stdout is not a terminal, virtual-terminal mode switched on for
Windows consoles). Tags are ASCII (``[OK]``, ``[FAIL]``) so every Windows code
page shows them. ``readline`` is never imported: the sibling notes record that
it corrupts prompts in the VS Code terminal.
"""
from __future__ import annotations

import getpass
import os
import sys
import threading
import time
from typing import Callable, Union

from entry_console import stdin_is_console
from i18n import term_color
from publish_log import COLOR_ENV

# A publish pipes build.py to log it, which would turn color off; the publish process sets this
# only when its own terminal shows color, and removes the codes again for the log file.
if os.environ.get(COLOR_ENV) == "1" and not os.environ.get("NO_COLOR"):
    term_color._USE_COLOR = True

# A message, or a function that builds it once the failure is known (the dirty file list, for one).
Text = Union[str, Callable[[], str]]

# Single letters and whole words both answer the prompt; anything else asks again.
CHOICES = {"i": "ignore", "r": "retry", "a": "abort"}
PROMPT = "  [I]gnore  [R]etry  [A]bort > "

# Colors per summary status; unknown statuses print plain.
STATUS_COLORS = {"PASS": "green", "DRY": "cyan", "IGNORED": "yellow", "SKIPPED": "gray",
                 "FAIL": "red", "BLOCKED": "red", "ABORTED": "red", "NOT RUN": "gray"}


class Aborted(Exception):
    """The owner chose Abort, pressed Ctrl+C, or no one can answer the prompt; the run stops with a summary."""


# --------------------------------------------------------------------------
# Text helpers
# --------------------------------------------------------------------------

def clock(moment: float | None = None) -> str:
    """Local time as a 12-hour clock with minutes, e.g. ``2:14 PM``."""
    return time.strftime("%I:%M %p", time.localtime(moment)).lstrip("0")


def elapsed(seconds: float) -> str:
    """Elapsed time as ``45s``, ``3m 05s`` or ``1h 02m``."""
    seconds = int(seconds)
    # Three ranges so short steps stay short and long runs stay readable.
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60:02d}s"
    return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"


def paint(color: str, text: str) -> str:
    """*text* in *color* when the console shows color; plain otherwise (``NO_COLOR``, a pipe, a file)."""
    return term_color.c(color, text)


def say(kind: str, text: str) -> None:
    """One tagged line: ``ok`` green, ``warn`` yellow, ``fail`` red, ``info`` cyan, anything else plain."""
    tags = {"ok": ("green", "[OK]"), "warn": ("yellow", "[WARN]"), "fail": ("red", "[FAIL]"),
            "info": ("cyan", "[INFO]")}
    color, tag = tags.get(kind, ("", "    "))
    # A multi-line message keeps its later lines under the first one's text.
    lines = text.splitlines() or [""]
    print(f"  {paint(color, tag) if color else tag} {lines[0]}")
    for line in lines[1:]:
        print(f"         {line}")
    sys.stdout.flush()


def status_color(status: str) -> str:
    """The color of a summary status by its leading word(s), ``""`` for an unknown one."""
    for key, color in STATUS_COLORS.items():
        # Statuses carry a reason after the key ("SKIPPED (--skip-open-vsx)"), so match the start.
        if status.startswith(key):
            return color
    return ""


def _resolve(text: Text) -> str:
    """A message given as text or as a function that builds it."""
    return text() if callable(text) else text


# --------------------------------------------------------------------------
# Live timer while a captured child runs
# --------------------------------------------------------------------------

class Ticker:
    """Rewrites one line once a second with the running time of a captured child process.

    Captured children (uploads, git push, gh) print nothing until they end, so
    without this a long upload looks like a hang. Only on a terminal: a log
    file or pipe would collect hundreds of carriage-return lines. Children that
    stream their own output (``build.py``) get no ticker, since the two would
    overwrite each other.
    """

    def __init__(self, label: str, stream=None, interval: float = 1.0) -> None:
        """Remember what runs and where to draw; nothing starts until ``with``."""
        self.label = label
        self.stream = stream or sys.stdout
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._drawn = 0

    def _enabled(self) -> bool:
        """Draw only on a terminal; ``isatty`` can be missing on replaced streams."""
        try:
            return bool(self.label) and self.stream.isatty()
        except (AttributeError, ValueError):
            # A closed or unusual stream cannot be drawn on.
            return False

    def _loop(self, started: float) -> None:
        """Redraw until stopped; the first draw waits one interval so quick commands show nothing."""
        while not self._stop.wait(self.interval):
            line = f"  ... {self.label}: running {elapsed(time.monotonic() - started)} (started {clock()})"
            # Pad over a longer previous line so no old characters remain.
            self.stream.write("\r" + line.ljust(self._drawn))
            self.stream.flush()
            self._drawn = len(line)

    def __enter__(self) -> "Ticker":
        """Start the drawing thread (a daemon, so a crash never leaves the process waiting on it)."""
        if self._enabled():
            started = time.monotonic()
            self._thread = threading.Thread(target=self._loop, args=(started,), daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        """Stop the thread and blank the line, so the child's output starts on a clean line."""
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join()
        # Only clear when something was drawn; otherwise the line is already empty.
        if self._drawn:
            self.stream.write("\r" + " " * self._drawn + "\r")
            self.stream.flush()


# --------------------------------------------------------------------------
# Questions
# --------------------------------------------------------------------------

def ask_failure(title: str, problems: list[str], *, fix: Text = "", ignore_effect: Text = "",
                allow_ignore: bool = True, ignore_refusal: str = "",
                interactive: bool | None = None, input_fn: Callable[[str], str] | None = None,
                no_console: str = "abort") -> str:
    """Show a failure, how to fix it and what Ignore would mean; return ``ignore``, ``retry`` or ``abort``.

    No default answer: an empty line asks again, so a stray Enter never
    publishes. End of input and Ctrl+C return ``abort`` (never ``retry``,
    which would loop forever on a closed stdin). Without a console nobody can
    answer, so the answer is *no_console* straight away: ``abort`` for a real
    release, ``ignore`` for a dry run, which changes nothing and should report
    every failure instead of only the first.
    """
    print()
    say("fail", paint("red", title))
    for problem in problems:
        say("", problem)
    fix_text = _resolve(fix)
    # The fix line is the most useful part, so it is colored to stand out.
    if fix_text:
        say("", paint("cyan", "how to fix: ") + fix_text)
    effect = _resolve(ignore_effect) if allow_ignore else ignore_refusal
    if effect:
        say("", paint("yellow", "ignore: " if allow_ignore else "ignore not possible: ") + effect)
    interactive = stdin_is_console() if interactive is None else interactive
    # An unattended run cannot answer. A release stops; a dry run (which writes nothing)
    # records the failure as ignored so the rest of the checks still report.
    if not interactive:
        # Ignore is only honored where it is allowed; otherwise the safe answer is Abort.
        if no_console == "ignore" and allow_ignore:
            say("warn", "no console to answer Ignore, Retry or Abort; the dry run records it as ignored "
                        "and goes on.")
            return "ignore"
        say("warn", "no console to answer Ignore, Retry or Abort; aborting.")
        return "abort"
    read = input_fn or input
    while True:
        try:
            raw = read(paint("bold", PROMPT)).strip().lower()
        except (EOFError, KeyboardInterrupt):
            # Ctrl+Z, Ctrl+D or Ctrl+C at the prompt: stop cleanly instead of looping.
            print()
            return "abort"
        # Fix (review): any answer starting with i, r or a was taken ("rm", "artifact"), so a
        # stray word could ignore a failure. Only the letter or the full word counts now;
        # anything else asks again.
        choice = CHOICES.get(raw) or (raw if raw in CHOICES.values() else None)
        # Ignore is refused only where continuing cannot work at all; the reason was printed above.
        if choice == "ignore" and not allow_ignore:
            say("warn", f"Ignore is not possible here: {ignore_refusal} Enter R or A.")
            continue
        if choice:
            return choice
        say("warn", "Enter I, R or A.")


def ask_secret(name: str, hint: str, *, interactive: bool | None = None,
               getpass_fn: Callable[[str], str] | None = None) -> str:
    """Read a token without echoing it; ``""`` when skipped, at end of input or without a console.

    The value is never printed or written anywhere; the caller keeps it in this
    process's environment only, for the child processes of this run.
    """
    interactive = stdin_is_console() if interactive is None else interactive
    # getpass would fall back to a visible prompt (or read end of file) without a console.
    if not interactive:
        return ""
    read = getpass_fn or getpass.getpass
    try:
        return (read(f"  paste {name} (hidden; Enter {hint}): ") or "").strip()
    except (EOFError, KeyboardInterrupt):
        # Leaving the paste prompt only skips the paste; the re-check still runs.
        print()
        return ""


# --------------------------------------------------------------------------
# One run: step progress, attempts, summary
# --------------------------------------------------------------------------

class Run:
    """Step progress (step N of total, percent done, start time, elapsed), attempts and the summary."""

    def __init__(self, steps: tuple[str, ...], *, interactive: bool | None = None,
                 input_fn: Callable[[str], str] | None = None, no_console: str = "abort") -> None:
        """Start the run clock; *interactive* and *input_fn* are replaced by tests.

        *no_console* is the answer when nobody can be asked: ``abort`` for a
        release, ``ignore`` for a dry run. Fix (review): an unattended dry run
        stopped at its first failure, so it reported one problem instead of all.
        """
        self.no_console = no_console
        self.steps = steps
        self.started = time.monotonic()
        self.status: dict[str, str] = {}
        # Step name -> what a passing step still left out (skipped suites), shown with its status.
        self.notes: dict[str, str] = {}
        # Step name -> why its tests ran below full speed, with the fix; repeated in the summary.
        self.slow: dict[str, str] = {}
        # (what failed, first problem line) for every ignored failure, in order.
        self.ignored: list[tuple[str, str]] = []
        self.current = ""
        self.interactive = interactive
        self.input_fn = input_fn

    def begin(self, name: str) -> None:
        """Announce a step: its number of the total, percent done before it, start time and time so far."""
        index = self.steps.index(name) + 1
        self.current = name
        done = (index - 1) * 100 // len(self.steps)
        head = paint("bold", f"step {index} of {len(self.steps)} ({done}% done): {name}")
        print(f"\n{paint('magenta', '[publish]')} {head}"
              f" - started {clock()}, {elapsed(time.monotonic() - self.started)} elapsed", flush=True)

    def end(self, name: str, status: str) -> None:
        """Record a step's result for the summary and print it in its color."""
        self.status[name] = status
        color = "yellow" if status.startswith("PASS,") else status_color(status)
        print(f"  {name}: {paint(color, status) if color else status}", flush=True)

    def attempt(self, what: str, action: Callable[[], list[str]], *, fix: Text = "", ignore_effect: Text = "",
                on_retry: Callable[[], None] | None = None, on_ignore: Callable[[], None] | None = None,
                allow_ignore: bool = True, ignore_refusal: str = "") -> bool:
        """Run *action* until it passes, is ignored or is aborted; True passed, False ignored.

        *action* returns its problems (empty means passed). Retry runs it again
        after *on_retry* (a re-read of a token, say). Ignore records the failure
        and runs *on_ignore* (which turns off a target that cannot work). Abort,
        Ctrl+C and an unanswerable prompt raise ``Aborted``.
        """
        while True:
            try:
                problems = action()
            except KeyboardInterrupt:
                # Ctrl+C while a step runs ends the run cleanly, like Abort.
                raise Aborted(f"{what}: interrupted (Ctrl+C)") from None
            except Exception as error:  # noqa: BLE001 - any crash is a failure the owner decides about
                problems = [f"{type(error).__name__}: {error}"]
            # An empty list is a pass; the caller prints its own success line.
            if not problems:
                return True
            choice = ask_failure(f"{what} failed", problems, fix=fix, ignore_effect=ignore_effect,
                                 allow_ignore=allow_ignore, ignore_refusal=ignore_refusal,
                                 interactive=self.interactive, input_fn=self.input_fn,
                                 no_console=self.no_console)
            if choice == "abort":
                raise Aborted(f"{what}: {problems[0].splitlines()[0]}")
            if choice == "ignore":
                self.ignored.append((what, problems[0].splitlines()[0]))
                say("warn", f"ignored: {what}")
                # The ignore hook may switch a target off; it runs once, after the choice.
                if on_ignore:
                    on_ignore()
                return False
            # Retry: refresh whatever the fix changed, then the loop runs the real check again.
            if on_retry:
                try:
                    on_retry()
                except KeyboardInterrupt:
                    raise Aborted(f"{what}: interrupted (Ctrl+C)") from None
            say("info", f"retrying {what} at {clock()}")

    def step(self, name: str, action: Callable[[], list[str]], **options) -> bool:
        """``begin``, ``attempt`` and ``end`` for one whole step; True passed, False ignored."""
        self.begin(name)
        passed = self.attempt(name, action, **options)
        # A pass with a skipped part is named in the status, never a plain PASS.
        note = self.notes.get(name, "")
        self.end(name, (f"PASS, {note}" if note else "PASS") if passed else "IGNORED")
        return passed

    def summary(self, verdict: str, ok: bool, dry_run: bool) -> None:
        """One colored line per step (never reached: NOT RUN), the ignored failures, then the verdict."""
        print(f"\n{paint('magenta', '[publish]')} summary" + (" (dry run)" if dry_run else "") + ":")
        for name in self.steps:
            status = self.status.get(name, "NOT RUN")
            # A pass with a skip is a warning (yellow), not a clean green.
            color = "yellow" if status.startswith("PASS,") else status_color(status)
            print(f"  {name:<22} {paint(color, status) if color else status}")
        # Ignored failures are listed by name, so a release with gaps never reads as clean.
        if self.ignored:
            print(paint("yellow", f"  ignored failures ({len(self.ignored)}):"))
            for what, reason in self.ignored:
                print(paint("yellow", f"    - {what}: {reason}"))
        # A throttled test run explains the total time below; the text carries its own fix.
        for name, reason in self.slow.items():
            if reason:
                print(paint("yellow", f"  {name}: {reason}"))
        line = f"[publish] {verdict} at {clock()}; {elapsed(time.monotonic() - self.started)} total"
        color = "green" if ok else "red"
        # A good verdict with skipped tests repeats them, in the warning color.
        skipped = [f"{name}: {note}" for name, note in self.notes.items() if note]
        if skipped:
            line += "; with skips - " + "; ".join(skipped)
            color = "yellow" if ok else color
        print(paint(color, line), flush=True)
