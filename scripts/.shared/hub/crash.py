"""The one place an uncaught crash and a swallowed error become a record, a cause and an exit code.

Why this exists: a command that crashed before it printed any ``saropa-cause:`` line left only a Python
traceback on stderr. A screen could not turn that into a plain cause, a ``--json`` caller got no document at
all, and the traceback itself was lost once the terminal closed. ``run_guarded`` is the top-level handler of
the entry script's dispatcher; ``note`` is the shared way for best-effort code to leave a trace instead of a
bare ``except: pass``.

Contract (the extension reads it):

* stderr: one ``saropa-cause: {...}`` line (only under ``SAROPA_PROGRESS=json``, as every cause line) with the
  cause ``code`` and the plain ``what`` / ``why`` / ``todo`` words and the ``log`` path, then one plain
  sentence for a person at a console. Never a traceback.
* stdout, for a ``--json`` command only: ``{"ok": false, "v": 1, "cause": {code, what, why, todo},
  "detail": "...", "log": "<path or null>", "exit_code": 70}``.
* exit code ``EXIT_CRASH`` (70), distinct from usage (2), a command's own failure (1) and a stop (130).
* the full traceback, redacted, is appended to ``reports/errors.log`` in the hub folder.

Standard library plus ``causes`` and ``log_layout`` (both standard library only), so the handler cannot fail
on the thing that failed.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path

from . import causes

# Distinct from 0 (ok), 1 (a command's own failure), 2 (usage) and 130 (interrupted): an uncaught crash.
EXIT_CRASH = 70
# Version of the JSON envelope; a reader checks it before trusting the shape.
ENVELOPE_VERSION = 1
# The one append-only file every crash and noted error goes to, in the hub's reports folder.
ERRORS_LOG = "errors.log"
# Several threads (the helper's workers) may note at once; one lock keeps entries whole.
_LOCK = threading.Lock()

# Written instead of any text the scrubber could not clean: failing closed keeps a key out of the file.
SCRUB_FAILED = "[redacted: scrub failed]"
# Largest redacted body one entry keeps; a longer one is cut with a marker so one entry cannot fill the disk.
MAX_ENTRY_CHARS = 20000
# Largest context header (the "where" line) one entry keeps.
MAX_CONTEXT_CHARS = 500
# Size at which errors.log is rotated to errors.log.1 (replacing the older copy): the whole history is bounded.
MAX_LOG_BYTES = 2_000_000
# A repeated error (same call site, same error line) is written once, then summarized at most this often.
REPEAT_SUMMARY_S = 300.0
# The most distinct call sites tracked; past it the table is cleared so a stream of unique errors stays bounded.
MAX_TRACKED_SITES = 500
# Clock for the repeat window; a test replaces it instead of waiting.
_now: Callable[[], float] = time.monotonic
# key -> [time of the last written line, repeats held back since it, wall time of the first held repeat, wall time of
# the newest held repeat]; guarded by _LOCK. The wall times let the summary say WHEN the repeats happened.
_SEEN: dict[str, list] = {}

# Plain "why" per cause code the dispatcher can name. Anything else gets the generic sentence plus the
# error's own one-line detail, so no code is left without words.
_WHY: dict[str, str] = {
    "file_unreadable": "A file it needed could not be read, or its content is damaged.",
    "file_missing": "A file or folder it needed does not exist.",
    "file_locked": "A file could not be written, because another program holds it or the folder is protected.",
    "disk_full": "The disk is full.",
    "python_package_missing": "A Python package it needs is not installed.",
    "network": "A network request failed.",
    "pc_memory": "This PC ran out of memory.",
    "tool_settings_damaged": "The tool's settings file is damaged.",
    "tool_records_damaged": "One of the tool's record files is damaged.",
}
_WHY_GENERIC = "It hit an error that has no specific explanation yet."


def errors_log_path() -> Path:
    """Where the append-only error log lives: ``<hub reports>/errors.log`` (not created here)."""
    import log_layout  # noqa: PLC0415 - loaded on use; standard library only, on sys.path from the entry script

    return log_layout.hub_reports() / ERRORS_LOG


def _redact(text: str) -> str:
    """*text* with keys and tokens removed; a traceback can carry a key in a message or a local path.

    Fails closed: when the scrubber itself raises, the fixed ``SCRUB_FAILED`` marker is written instead of the
    raw text (it used to keep the first 20000 characters unredacted, which could put a key in the file).
    """
    try:
        import log_layout  # noqa: PLC0415

        return log_layout.clean(text)
    except Exception:  # noqa: BLE001 - redaction trouble must not stop the record, and must not leak the text
        return SCRUB_FAILED


def _cap(text: str, limit: int) -> str:
    """*text* cut to *limit* characters with a visible marker, so a cut entry never reads as a whole one."""
    return text if len(text) <= limit else text[:limit] + f"\n[cut: {len(text) - limit} more characters]"


def _site_key(context: str, body: str) -> str:
    """Identity of one call site's error: the context plus the body's last non-empty line (the exception line)."""
    lines = [ln for ln in body.splitlines() if ln.strip()]
    return f"{context}|{lines[-1] if lines else ''}"


def _wall() -> str:
    """The wall clock with its UTC offset, e.g. ``2026-12-21 09:08:48 -0500``: an entry read on another PC stays unambiguous."""
    return time.strftime("%Y-%m-%d %H:%M:%S %z")


def _throttle(key: str) -> tuple[bool, int, str, str]:
    """(write it?, repeats held back, wall time of the first, wall time of the last) for *key*.

    The first sight writes, repeats inside the window are counted. The two times are empty unless repeats were held.

    Why: a reader polled on every request (the helper's signal readers, the GPU sample, the Ollama request log)
    wrote the same traceback thousands of times and the log grew without limit. After the window one summary
    line (with the count) is written and the window restarts. Caller holds ``_LOCK``.
    """
    now = _now()
    seen = _SEEN.get(key)
    if seen is None:
        if len(_SEEN) >= MAX_TRACKED_SITES:
            _SEEN.clear()
        _SEEN[key] = [now, 0, "", ""]
        return True, 0, "", ""
    if now - seen[0] < REPEAT_SUMMARY_S:
        seen[1] += 1
        # The first held repeat fixes the start of the span; every one moves its end.
        seen[2] = seen[2] or _wall()
        seen[3] = _wall()
        return False, 0, "", ""
    held, first, last = seen[1], seen[2], seen[3]
    seen[0], seen[1], seen[2], seen[3] = now, 0, "", ""
    return True, held, first, last


def _rotate_if_big(path: Path) -> None:
    """Move a log past ``MAX_LOG_BYTES`` to ``<name>.1`` (replacing the older copy) so the history stays bounded."""
    try:
        if path.stat().st_size >= MAX_LOG_BYTES:
            os.replace(path, path.with_name(path.name + ".1"))
    except OSError:
        # Missing (nothing to rotate) or locked (try again next time): never a reason to lose the entry.
        pass


def _append_entry(context: str, body: str) -> str | None:
    """Append one redacted entry (*context* header, then *body*) to the errors log; the path, or None on failure.

    A repeat of the same call site and error inside ``REPEAT_SUMMARY_S`` is counted, not written (the path is
    still returned: the earlier entry is the record). The header is redacted and capped like the body.
    """
    try:
        path = errors_log_path()
        with _LOCK:
            # The log's own path is part of the key: a different log folder is a different record to keep.
            write, held, first, last = _throttle(f"{path}|{_site_key(context, body)}")
        if not write:
            return str(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Fix: the stamp had no time zone, so a log read after a clock change or on another PC could not be ordered.
        stamp = _wall()
        head = _cap(_redact(context), MAX_CONTEXT_CHARS)
        if held:
            # The summary of what was held back; the body is the same error, so it is not repeated in full.
            entry = f"=== {stamp} pid {os.getpid()} | {head}\n(repeated {held} more times, first {first}, last {last})\n"
        else:
            entry = f"=== {stamp} pid {os.getpid()} | {head}\n{_cap(_redact(body), MAX_ENTRY_CHARS)}\n"
        with _LOCK:
            _rotate_if_big(path)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(entry)
        return str(path)
    except Exception:  # noqa: BLE001 - see below: never let the log's own failure replace the real one
        return None


def append_log(context: str, exc: BaseException) -> str | None:
    """Append *exc*'s full traceback, with *context*, to the errors log; the log path, or None when it cannot be written.

    Returning None (not raising) is deliberate: the caller is already handling a failure, and a second one
    (read-only data folder, full disk) must not replace it. The caller then keeps the traceback on stderr so
    it is never lost.
    """
    return _append_entry(context, "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))


def note(where: str, exc: BaseException) -> None:
    """Leave a trace of an error a best-effort block chose to survive (never raises, never re-reports).

    Use in place of a bare ``except Exception: pass``: the block keeps its behavior (the work goes on), and
    the failure, with *where* it happened, is in ``errors.log`` for whoever asks why something was blank.
    """
    append_log(f"swallowed in {where}", exc)


# How much of a program's stderr an exit-code entry keeps: enough for the program's own sentence, no flood.
_STDERR_TAIL = 600


def note_exit(where: str, result: object, ok_codes: Sequence[int] = (0,)) -> bool:
    """Record a child program's non-success exit (code and the tail of its stderr); True when it was recorded.

    Why: ``taskkill``, ``pkill`` and ``typeperf`` calls ran with ``check=False`` and their result was dropped, so a
    refusal ("Access is denied", a missing process) left no trace. The caller keeps its behavior; this only
    leaves the evidence. *result* is a ``CompletedProcess`` or anything with ``returncode`` / ``stderr``; a result
    without an integer code (a test double, a launch that never ran) is ignored. Never raises.
    """
    try:
        code = getattr(result, "returncode", None)
        # Not a real exit status (None, a mock): nothing to record, and nothing to guess.
        if not isinstance(code, int) or isinstance(code, bool) or code in ok_codes:
            return False
        err = getattr(result, "stderr", None)
        if isinstance(err, bytes):
            err = err.decode("utf-8", errors="replace")
        tail = (err if isinstance(err, str) else "").strip()[-_STDERR_TAIL:]
        _append_entry(f"program exit code {code} in {where}", f"stderr tail: {tail or '(empty)'}")
        return True
    except Exception:  # noqa: BLE001 - recording must never break the call it observes
        return False


def wants_json(argv: Sequence[str]) -> bool:
    """True when the command line asks for a JSON document on stdout (``--json`` or ``--format json``)."""
    args = list(argv)
    if "--json" in args or "--format=json" in args:
        return True
    # ``--format json``: the value follows the flag.
    return any(a == "--format" and i + 1 < len(args) and args[i + 1] == "json" for i, a in enumerate(args))


def plain_words(exc: BaseException, command: str, log: str | None) -> dict:
    """The cause record for *exc*: ``code``, ``what``, ``why``, ``todo`` and the one-line ``detail`` (no traceback)."""
    cause = causes.classify(exc)
    detail = str(cause.facts.get("detail") or causes.one_line(str(exc)) or type(exc).__name__)
    what = f"The command '{command}' stopped before it finished."
    why = _WHY.get(cause.code, _WHY_GENERIC)
    if log:
        todo = "Open the error log for the full record, and report it if it happens again."
    else:
        # The log could not be written, so the traceback went to the console instead.
        todo = "The error log could not be written; the full record is in the console output. Report it if it happens again."
    return {"code": cause.code, "what": what, "why": why, "todo": todo, "detail": detail, "facts": cause.facts}


def envelope(words: dict, log: str | None) -> dict:
    """The ``--json`` error document (stable shape: see the module docstring)."""
    return {"ok": False, "v": ENVELOPE_VERSION,
            "cause": {k: words[k] for k in ("code", "what", "why", "todo")},
            "detail": words["detail"], "log": log, "exit_code": EXIT_CRASH}


def _emit_cause(words: dict, log: str | None) -> None:
    """The ``saropa-cause:`` line, carrying the plain words and the log path next to the classified code."""
    # Facts must not collide with the named arguments (code, detail, what, why, todo, log): a classified
    # error carrying one of those keys made report() raise "multiple values" inside the crash handler.
    reserved = {"code", "detail", "what", "why", "todo", "log"}
    facts = {k: v for k, v in words["facts"].items() if k not in reserved}
    causes.report(words["code"], detail=words["detail"], what=words["what"], why=words["why"],
                  todo=words["todo"], log=log, **facts)


# Exit code of a command whose reader closed the pipe (``translate.py list | head``): 128 + SIGPIPE, the shell convention.
EXIT_BROKEN_PIPE = 141


class _Tracking:
    """A stdout stand-in that notes whether anything was written, so a crash never adds a second JSON document."""

    def __init__(self, stream, flag: list):
        """Wrap *stream*; *flag* is a one-item list set True on the first non-empty write."""
        self._stream, self._flag = stream, flag

    def write(self, text):
        """Write through and note it."""
        if text:
            self._flag[0] = True
        return self._stream.write(text)

    def writelines(self, lines):
        """Write each line through ``write`` so each is noted."""
        for line in lines:
            self.write(line)

    @property
    def buffer(self):
        """The binary side, tracked the same way (``sys.stdout.buffer.write`` is also output)."""
        return _Tracking(self._stream.buffer, self._flag)

    def __getattr__(self, name):
        """Everything else (flush, isatty, encoding, fileno) is the real stream's."""
        return getattr(self._stream, name)


def _quiet_after_broken_pipe() -> None:
    """Point stdout at the null device so the interpreter's exit flush does not print "Exception ignored ..."."""
    try:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        # No real descriptor to redirect (a test stream): nothing is left to flush into a dead pipe.
        pass


def run_guarded(action: Callable[[], int], argv: Sequence[str], command: str = "") -> int:
    """Run *action* (a whole command); return its exit code, or ``EXIT_CRASH`` after reporting what it let escape.

    ``SystemExit`` passes through untouched (argparse prints its own usage line and picks the code).
    ``KeyboardInterrupt`` is a stop, not a crash: it keeps the ``canceled`` cause and the interrupt exit code.
    ``BrokenPipeError`` (the reader of ``... | head`` left) is neither: it exits quietly with 141, with no log
    entry and no document, because nobody is listening.
    """
    wrote = [False]
    real_stdout = sys.stdout
    tracker = _Tracking(real_stdout, wrote)
    sys.stdout = tracker
    try:
        return action()
    except SystemExit:
        # A command's own exit (usage error, --help, sys.exit(n)): the code and message are already right.
        raise
    except KeyboardInterrupt as exc:
        # The person stopped it: say so with the cause the screens already word, and do not log it as an error.
        causes.report_cause(causes.classify(exc))
        return 130
    except BrokenPipeError:
        # Expected when the reader closes early; not a defect, so no errors.log entry, no envelope, no sentence.
        sys.stdout = real_stdout
        _quiet_after_broken_pipe()
        return EXIT_BROKEN_PIPE
    except Exception as exc:  # noqa: BLE001 - this is the top-level net: everything is recorded and reported here
        sys.stdout = real_stdout
        name = command or (argv[0] if argv else "translate")
        log = append_log(f"uncaught in command '{name}' (argv: {len(list(argv))} items)", exc)
        words = plain_words(exc, name, log)
        _emit_cause(words, log)
        # The log could not be written: the traceback goes to stderr so it is not lost.
        if log is None:
            traceback.print_exc(file=sys.stderr)
        sentence = f"{words['what']} {words['why']} {words['todo']}"
        if log:
            sentence += f" Log: {log}"
        _write(sys.stderr, sentence + "\n")
        # A --json caller reads stdout, so it gets the document there, never a half-written one. When the
        # command already printed its own output, a second document would make stdout unparseable: the cause
        # line, the sentence and the exit code carry the failure instead.
        if wants_json(argv) and not wrote[0]:
            _write(sys.stdout, json.dumps(envelope(words, log), ensure_ascii=False) + "\n")
        return EXIT_CRASH
    finally:
        # Hand the real stream back (the handler above may already have).
        if sys.stdout is tracker:
            sys.stdout = real_stdout


def _write(stream, text: str) -> None:
    """Write and flush; a closed pipe must not turn the report into a second crash."""
    try:
        stream.write(text)
        stream.flush()
    except (OSError, ValueError):
        # The reader went away; the log already holds the record.
        pass
