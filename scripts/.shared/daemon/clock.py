"""Wall clock for the daemon: one interface, a system clock and a fake for tests.

Every module that needs "now" takes a ``Clock``, so the scheduler, debounce
and journal tests run on a fake clock and never sleep (task 6: fake clock
tests). Times are timezone-aware ``datetime`` values; stamps are ISO 8601
with a zone, the form ``hub.report.ops_views`` checks.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Protocol

# ISO 8601 with seconds and a zone; the same rule as hub.report.ops_views.
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")


class Clock(Protocol):
    """Source of the current time (aware datetime)."""

    def now(self) -> datetime:
        """The current time with a zone."""


class SystemClock:
    """The real clock, in the machine's local zone (the overnight window is local time)."""

    def now(self) -> datetime:
        """Local time with its UTC offset attached."""
        return datetime.now().astimezone()


class FakeClock:
    """A clock that moves only when a test moves it."""

    def __init__(self, start: datetime):
        """Start at *start*; a naive time is refused so zone bugs fail in the test."""
        # A naive datetime would compare wrongly with aware stamps read back from the journal.
        if start.tzinfo is None:
            raise ValueError("FakeClock needs an aware datetime")
        self._now = start

    def now(self) -> datetime:
        """The fake current time."""
        return self._now

    def advance(self, seconds: float = 0.0, **kwargs: float) -> datetime:
        """Move forward by *seconds* (plus any ``timedelta`` keywords); returns the new time."""
        self._now = self._now + timedelta(seconds=seconds, **kwargs)
        return self._now

    def set(self, when: datetime) -> None:
        """Jump to *when* (tests of a reboot or a sleep that skips time)."""
        if when.tzinfo is None:
            raise ValueError("FakeClock needs an aware datetime")
        self._now = when


def stamp(when: datetime) -> str:
    """ISO 8601 text with seconds and a zone; UTC is written with ``Z``."""
    if when.tzinfo is None:
        raise ValueError("stamp needs an aware datetime")
    text = when.isoformat(timespec="seconds")
    # One spelling for UTC so equal times compare equal as text in tests and logs.
    return text[:-6] + "Z" if text.endswith("+00:00") else text


def is_stamp(value: object) -> bool:
    """True for an ISO 8601 stamp with a zone."""
    return isinstance(value, str) and bool(_STAMP.match(value))


def parse(value: str) -> datetime:
    """Read a stamp written by ``stamp`` (or any ISO 8601 time with a zone)."""
    # Python before 3.11 does not accept a trailing Z in fromisoformat.
    when = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    if when.tzinfo is None:
        raise ValueError(f"time without a zone: {value!r}")
    return when


UTC = timezone.utc
