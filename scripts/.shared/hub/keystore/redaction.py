"""Redaction: no stored key value reaches a log, report, audit file, error message or console (R26).

The store tells this module every key value it reads or writes
(``remember``). ``redact(text)`` then replaces each known value with
``[redacted]``. The helpers below apply it on every output path the hub
has:

* ``redact_obj``: report and audit JSON (C5) before it is written.
* ``RedactingFilter`` / ``install_log_redaction``: the ``logging`` path,
  including formatted tracebacks.
* ``guard`` / ``guarded``: wrap engine code; an exception leaving them
  carries only the redacted message, and the original exception is
  scrubbed (``guard``) or not linked at all (``guarded``), because it
  would otherwise still hold the key.
* ``format_exception`` / ``install_excepthook``: console output of an
  uncaught error in a command-line tool.

Values are matched as exact substrings. ``store.set_key`` only accepts
printable ASCII without spaces or quotes, so ``repr`` and ``json.dumps`` of
a key are the key itself and a plain substring match covers them; the
percent-encoded form (a key in a URL) is remembered as well.
"""
from __future__ import annotations

import contextlib
import logging
import sys
import threading
import traceback
import urllib.parse
from typing import Any, Callable, Iterator, TypeVar

# Return type of a function run by guarded().
T = TypeVar("T")

# The replacement text; one literal so every output path shows the same thing.
REDACTED = "[redacted]"

# Every key value this process has seen, plus its URL-encoded form.
_known: set[str] = set()
_lock = threading.Lock()


def _forms(value: str) -> set[str]:
    """The text forms of *value* that can reach an output: as is, and percent-encoded."""
    forms = {value}
    quoted = urllib.parse.quote(value, safe="")
    # Only add the encoded form when it differs; most keys have no characters to encode.
    if quoted != value:
        forms.add(quoted)
    return forms


def remember(value: str) -> None:
    """Register a key value for redaction (the store calls this on every read and write)."""
    # An empty value would match everywhere and blank every message.
    if not value:
        return
    with _lock:
        _known.update(_forms(value))


def forget(value: str) -> None:
    """Stop redacting *value* (after it is deleted from the store)."""
    with _lock:
        _known.difference_update(_forms(value))


def clear() -> None:
    """Forget every value (tests only, so one test's fake keys never affect another)."""
    with _lock:
        _known.clear()


def redact(text: str) -> str:
    """Return *text* with every known key value replaced by ``[redacted]``."""
    # Non-text values (None, numbers) pass through unchanged; there is nothing to match.
    if not isinstance(text, str) or not text:
        return text
    with _lock:
        values = sorted(_known, key=len, reverse=True)
    # Longest first, so a key that contains another key is replaced whole.
    for value in values:
        if value in text:
            text = text.replace(value, REDACTED)
    return text


def redact_obj(obj: Any) -> Any:
    """Return a copy of a JSON-like value (report, audit JSON) with every string redacted.

    Dictionary keys are redacted too: a key value used as a dictionary key
    would otherwise reach the file.
    """
    # Strings are the only leaves that can hold a key.
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {redact(k) if isinstance(k, str) else k: redact_obj(v) for k, v in obj.items()}
    # Tuples stay tuples and lists stay lists, so the caller's structure is unchanged.
    if isinstance(obj, (list, tuple)):
        return type(obj)(redact_obj(v) for v in obj)
    return obj


def format_exception(exc: BaseException) -> str:
    """The full traceback text of *exc*, redacted (for a console or a log file)."""
    # Three-argument form: works on every Python 3 version the cloud and the owner run.
    return redact("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))


class RedactingFilter(logging.Filter):
    """A logging filter that redacts the message, its arguments and any traceback text.

    Attach it to handlers (``install_log_redaction`` does): a filter on a
    logger does not see records propagated from child loggers, a filter
    on a handler sees every record it writes.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Rewrite *record* in place with redacted text; never drops a record."""
        # getMessage() applies the %-arguments, so a key passed as an argument is caught too.
        record.msg = redact(record.getMessage())
        record.args = None
        # Format the traceback now, redacted; the formatter reuses exc_text instead of re-formatting.
        if record.exc_info and record.exc_info[1] is not None:
            record.exc_text = format_exception(record.exc_info[1])
        elif record.exc_text:
            record.exc_text = redact(record.exc_text)
        # Stack text (stack_info=True) can hold source lines with a key in them.
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


def install_log_redaction(logger: logging.Logger | None = None) -> RedactingFilter:
    """Add one ``RedactingFilter`` to every handler of *logger* (default: the root logger).

    Call it after the handlers are configured. A handler that already has
    a redacting filter is left as it is, so calling twice adds nothing.
    """
    logger = logger or logging.getLogger()
    filt = RedactingFilter()
    for handler in logger.handlers:
        # Skip handlers that already redact, so repeated calls do not stack filters.
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(filt)
    return filt


class RedactedError(RuntimeError):
    """An error raised by guarded code, carrying only the redacted message and the original type name."""

    def __init__(self, type_name: str, message: str):
        """Keep the original exception's type name next to its redacted message."""
        super().__init__(f"{type_name}: {message}")
        self.type_name = type_name


def _scrub(exc: BaseException | None) -> None:
    """Redact an exception chain in place: messages redacted, tracebacks (frames and their locals) dropped.

    Used where Python itself attaches the original exception as context
    (a ``with`` block's ``__exit__`` always runs while the original is being
    handled), so whatever stays reachable holds no key. Attributes other
    than ``args`` (an HTTP library's request object) are not walked: engine
    code (WS10) must not put a key on its exceptions in the first place.
    """
    seen: set[int] = set()
    # Walk __context__ and __cause__; the id set stops a cycle.
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        exc.args = tuple(redact(a) if isinstance(a, str) else REDACTED for a in exc.args)
        exc.__traceback__ = None
        if exc.__cause__ is not None:
            _scrub(exc.__cause__)
        exc = exc.__context__


@contextlib.contextmanager
def guard() -> Iterator[None]:
    """Run engine code; re-raise any exception as a ``RedactedError``.

    The original exception can hold the key in its message, arguments or
    frame locals. Python links it as the new error's ``__context__`` no
    matter how a context manager re-raises, so it is scrubbed in place
    (``_scrub``) and the link is suppressed (``from None``): tracebacks
    print only the redacted error. ``guarded`` gives an error with no link
    at all.
    """
    try:
        yield
    except Exception as exc:  # noqa: BLE001  every engine error must pass through redaction
        failure = RedactedError(type(exc).__name__, redact(str(exc)))
        _scrub(exc)
        raise failure from None


def guarded(func: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """Call ``func(*args, **kwargs)``; on failure raise a ``RedactedError`` with no exception chain at all."""
    failure: RedactedError | None = None
    try:
        return func(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001  every engine error must pass through redaction
        failure = RedactedError(type(exc).__name__, redact(str(exc)))
        _scrub(exc)
    # Raised outside the except block, where no exception is being handled, so __context__ stays None.
    raise failure


def install_excepthook() -> None:
    """Print uncaught errors redacted (for command-line tools such as ``translate.py keys``)."""

    def hook(exc_type, exc, tb):
        """Redact the traceback text before it reaches stderr."""
        sys.stderr.write(redact("".join(traceback.format_exception(exc_type, exc, tb))))

    sys.excepthook = hook
