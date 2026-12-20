"""Plain words for waits: who holds the graphics card, how long, and what ends the wait.

Why a module of its own: the background helper (``daemon.waits`` and ``daemon.service``) and the benchmark
(``bench.gpu``, ``bench.admission``) both have to say the same thing about the same wait, and the benchmark
must not import the whole daemon to do it. Every sentence comes from the string catalog (``daemon.json``),
so it is translation-ready; times are on the 12-hour clock and numbers carry their unit, because these lines
are read by a person (the machine logs keep ISO stamps).

Nothing here reads a clock or a file by itself: the caller passes the records and the times, so tests need
no fakes of the system.
"""
from __future__ import annotations

from datetime import datetime

# Bytes in one decimal gigabyte, the unit the memory thresholds are written in (8 GB = 8,000,000,000).
GB = 1_000_000_000


def clock_text(when: datetime) -> str:
    """A clock time on the 12-hour clock in the local zone ("2:06 PM")."""
    return when.astimezone().strftime("%I:%M %p").lstrip("0")


def parse_since(text: str | None) -> datetime | None:
    """An ISO stamp from a holder record as a datetime; None when it is missing or unreadable."""
    try:
        return datetime.fromisoformat(text) if text else None
    except (TypeError, ValueError):
        return None


def duration_text(seconds: float) -> str:
    """A length of time in words with units ("1 h 12 min", "3 min 0 s", "45 s")."""
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    whole = max(0, int(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    # Seconds are dropped from an hour or more: they are noise next to hours.
    if hours:
        return t("daemon.duration.hours", hours=hours, minutes=minutes)
    if minutes:
        return t("daemon.duration.minutes", minutes=minutes, seconds=secs)
    return t("daemon.duration.seconds", seconds=secs)


def gb_text(value: float | None) -> str:
    """Decimal gigabytes with two decimals, and a trailing zero dropped ("7.99", "8.0"); "unknown" when missing."""
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    if value is None:
        return t("daemon.number.unknown")
    text = f"{value / GB:.2f}"
    return text[:-1] if text.endswith("0") else text


# The kinds of work a holder record can name; each has a word in the catalog (``daemon.gpu.doing.<kind>``).
_WORK_KINDS = frozenset({"translate", "redo", "bench", "speed", "trial", "compare"})


def _doing(record: dict) -> str:
    """The work a holder record names, in words; an unknown kind of work reads as using the card."""
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    what = str(record.get("what") or "")
    # A kind with no word in the catalog falls back to the general phrase, never to the raw code.
    return t(f"daemon.gpu.doing.{what}") if what in _WORK_KINDS else t("daemon.gpu.doing.other")


def holder_text(record: dict | None) -> str:
    """Who holds the graphics card, from the holder record ("helper job j-1 (contacts, translating since 2:06 PM)")."""
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    if not record:
        return t("daemon.gpu.holder.unknown")
    since = parse_since(record.get("since"))
    when = clock_text(since) if since else t("daemon.number.unknown")
    doing = _doing(record)
    if record.get("kind") == "helper":
        job = record.get("job_id") or ""
        project = record.get("project")
        if project:
            return t("daemon.gpu.holder.helper_project", job=job, project=project, doing=doing, since=when)
        return t("daemon.gpu.holder.helper", job=job, doing=doing, since=when)
    return t("daemon.gpu.holder.tool", pid=record.get("pid"), doing=doing, since=when)


def holder_ends_text(record: dict | None) -> str:
    """What ends a wait for the card: the holder's job finishing or yielding, or an unnamed tool finishing."""
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    if not record:
        # Nobody is named, so the one thing a person can do is close what still runs.
        return t("daemon.gpu.ends.unknown")
    if record.get("kind") == "helper":
        return t("daemon.gpu.ends.helper")
    return t("daemon.gpu.ends.tool")
