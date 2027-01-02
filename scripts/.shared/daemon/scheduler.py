"""Scheduler: overnight window, stop-by, keep-awake and the morning summary (WS11 task 6, plan 9.3-9.4).

* ``Window``: a daily run window such as 23:30-06:30 on chosen days. A
  window that crosses midnight belongs to the day it starts on, so the
  Monday window runs from Monday 23:30 to Tuesday 06:30.
* ``Schedule``: the window plus the GPU-hours cap per night (plan 9.3:
  6 hours). ``job_window_open`` says whether a job may run now by its
  ``window`` field: ``now`` and ``idle`` jobs always, ``overnight`` jobs only
  inside the window and under the night cap.
* ``KeepAwakeGuard``: holds "keep the system awake" only while a job runs
  (D25: the display may sleep) and releases it when the job stops, at
  stop-by, or when the queue is empty. The Windows call
  (``SetThreadExecutionState``) is task 4; here it is an interface.
* ``morning_summary``: what ran in one window, built from the journal, and
  ``write_summary`` stores it as ``<date>.md`` and ``<date>.json`` in the
  nightly reports folder (plan 9.4).

Stop-by: the worker asks admission before every string, and admission is
told the window is closed once the clock passes stop-by, so a run never
continues past stop-by by more than the in-flight string (tested on a fake
clock).
"""
from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Protocol

from hub.l10n import t

from . import clock as _clock
from . import journal as jn
from . import queue as q
from . import schema

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
# Plan 9.3 defaults (user settings in task 7).
DEFAULT_WINDOW = "23:30-06:30"
DEFAULT_NIGHT_CAP_HOURS = 6.0
_SPAN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")
SUMMARY_SCHEMA = "nightly.v1"


@dataclass(frozen=True)
class Window:
    """A daily window, local time.

    Fields:
        start, stop: local times; stop before start means the window crosses midnight.
        days: the days (``DAYS`` names) a window may start on.
    """

    start: time
    stop: time
    days: tuple = DAYS

    @classmethod
    def parse(cls, span: str, days: tuple = DAYS) -> Window:
        """Read ``"HH:MM-HH:MM"``; raises ValueError on any other form or an empty window."""
        match = _SPAN.match(span.strip())
        if not match:
            raise ValueError(f"window must be HH:MM-HH:MM, got {span!r}")
        start = time(int(match.group(1)), int(match.group(2)))
        stop = time(int(match.group(3)), int(match.group(4)))
        # Equal times would be a window of zero length or of 24 hours; neither is meant.
        if start == stop:
            raise ValueError("window start and stop must differ")
        unknown = [d for d in days if d not in DAYS]
        if unknown or not days:
            raise ValueError(f"days must be some of {', '.join(DAYS)}")
        return cls(start, stop, tuple(days))

    def _instance(self, day: date, tz) -> tuple[datetime, datetime]:
        """The window that starts on *day*: (start, stop) as aware datetimes."""
        begin = datetime.combine(day, self.start, tzinfo=tz)
        end_day = day + timedelta(days=1) if self.stop <= self.start else day
        return begin, datetime.combine(end_day, self.stop, tzinfo=tz)

    def current(self, now: datetime) -> tuple[datetime, datetime] | None:
        """The window instance that contains *now*, or None."""
        # A window crossing midnight may have started yesterday.
        for back in (1, 0):
            day = now.date() - timedelta(days=back)
            if DAYS[day.weekday()] not in self.days:
                continue
            begin, end = self._instance(day, now.tzinfo)
            if begin <= now < end:
                return begin, end
        return None

    def next_open(self, now: datetime) -> tuple[datetime, datetime]:
        """The current window, or the next one to open after *now*."""
        found = self.current(now)
        if found:
            return found
        for ahead in range(0, 8):
            day = now.date() + timedelta(days=ahead)
            if DAYS[day.weekday()] not in self.days:
                continue
            begin, end = self._instance(day, now.tzinfo)
            if begin > now:
                return begin, end
        raise ValueError("no window day configured")  # unreachable: days is never empty


@dataclass(frozen=True)
class Schedule:
    """The overnight window and its cap (plan 9.3 ``schedule``)."""

    window: Window
    night_cap_hours: float = DEFAULT_NIGHT_CAP_HOURS

    @classmethod
    def default(cls) -> Schedule:
        """23:30-06:30 every day, 6 GPU-hours (plan 9.3)."""
        return cls(Window.parse(DEFAULT_WINDOW))

    def job_window_open(self, job: Mapping, now: datetime, queue: q.JobQueue) -> tuple[bool, bool]:
        """(window open, night cap left) for *job* at *now*.

        ``now`` and ``idle`` jobs are not bound to the window. An overnight
        job needs the window open and GPU time left under the night cap.
        """
        if job["window"] != schema.WINDOW_OVERNIGHT:
            return True, True
        found = self.window.current(now)
        if found is None:
            return False, True
        used = queue.gpu_seconds_between(found[0], found[1])
        # 0 is the "No limit" choice: only the window ends the night.
        return True, self.night_cap_hours <= 0 or used < self.night_cap_hours * 3600

    def seconds_to_stop(self, now: datetime) -> float | None:
        """Seconds until the current window's stop-by, or None outside a window."""
        found = self.window.current(now)
        return None if found is None else (found[1] - now).total_seconds()


class KeepAwake(Protocol):
    """System keep-awake: ``SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`` on Windows."""

    def hold(self) -> None:
        """Keep the system (not the display) awake."""

    def release(self) -> None:
        """Let the system sleep again."""


class FakeKeepAwake:
    """Records calls so tests can see when the PC was kept awake."""

    def __init__(self):
        """Start released."""
        self.held = False
        self.calls: list[str] = []

    def hold(self) -> None:
        """Note a hold."""
        self.held = True
        self.calls.append("hold")

    def release(self) -> None:
        """Note a release."""
        self.held = False
        self.calls.append("release")


class KeepAwakeGuard:
    """Holds keep-awake exactly while a job runs (D25)."""

    def __init__(self, backend: KeepAwake):
        """Wrap the platform call; starts released."""
        self.backend = backend
        self.held = False

    def update(self, job_running: bool) -> None:
        """Hold when a job runs, release otherwise; calls the platform only on a change."""
        if job_running and not self.held:
            self.backend.hold()
            self.held = True
        elif not job_running and self.held:
            self.backend.release()
            self.held = False


# ---- morning summary ---------------------------------------------------

def morning_summary(queue: q.JobQueue, start: datetime, stop: datetime, stop_reason: str | None,
                    estimate_seconds: float | None = None) -> dict:
    """What ran between *start* and *stop*, from the journal (plan 9.4 morning summary).

    Per project and locale: strings done, parked and refused, validation
    findings (failed attempts), and GPU time; with the total time used
    against the estimate and why the run stopped.
    """
    rows: dict[tuple[str, str], dict] = {}
    gpu = 0.0
    for rec in queue.history:
        when = _clock.parse(rec["time"])
        # Only what happened inside this window instance.
        if not (start <= when < stop):
            continue
        if rec["event"] == jn.GPU_TIME:
            gpu += rec["seconds"]
            continue
        if rec["event"] not in (jn.STRING_DONE, jn.ATTEMPT_FAILED, jn.BATCH_COMMITTED):
            continue
        entry = queue.entries.get(rec["job_id"])
        if entry is None:
            continue
        row = rows.setdefault((entry.job["scope"]["project"], rec["locale"]),
                              {"done": 0, "parked": 0, "refused": 0, "findings": 0, "parked_keys": []})
        if rec["event"] == jn.ATTEMPT_FAILED:
            row["findings"] += 1
        elif rec["event"] == jn.BATCH_COMMITTED:
            # A refused write turns a done string into a refused one.
            refused = len(rec.get("refused") or {})
            row["refused"] += refused
            row["done"] -= refused
        elif rec["outcome"] == q.OK:
            row["done"] += 1
        elif rec["outcome"] == q.PARKED:
            row["parked"] += 1
            row["parked_keys"].append(rec["key"])
    # A refusal of a string finished before the window must not make the count negative.
    for vals in rows.values():
        vals["done"] = max(0, vals["done"])
    projects = [{"project": p, "locale": loc, **vals} for (p, loc), vals in sorted(rows.items())]
    return {"schema": SUMMARY_SCHEMA, "start": _clock.stamp(start), "stop": _clock.stamp(stop),
            "date": start.date().isoformat(), "stop_reason": stop_reason, "gpu_seconds": round(gpu, 1),
            "estimate_seconds": estimate_seconds, "rows": projects}


def render_summary(summary: Mapping) -> str:
    """The summary as Markdown; every word comes from the ``daemon`` catalog."""
    lines = [t("daemon.summary.title", date=summary["date"]), "",
             t("daemon.summary.window", start=summary["start"], stop=summary["stop"]),
             t("daemon.summary.stopped", reason=t(f"daemon.stop.{summary['stop_reason'] or 'queue_empty'}")),
             t("daemon.summary.gpu", minutes=round(summary["gpu_seconds"] / 60))]
    # The estimate line appears only when an estimate existed (plan 9.2 is unmeasured until runs).
    if summary.get("estimate_seconds") is not None:
        lines.append(t("daemon.summary.estimate", minutes=round(summary["estimate_seconds"] / 60)))
    lines.append("")
    if not summary["rows"]:
        lines.append(t("daemon.summary.nothing"))
        return "\n".join(lines) + "\n"
    lines.append(t("daemon.summary.table_head"))
    lines.append("|---|---|---|---|---|---|")
    for row in summary["rows"]:
        lines.append(f"| {row['project']} | {row['locale']} | {row['done']} | {row['parked']} | "
                     f"{row['refused']} | {row['findings']} |")
    parked = [(r["project"], r["locale"], k) for r in summary["rows"] for k in r["parked_keys"]]
    if parked:
        lines += ["", t("daemon.summary.parked_head")]
        lines += [f"- {p} [{loc}] `{k}`" for p, loc, k in parked]
    return "\n".join(lines) + "\n"


def write_summary(folder: Path, summary: Mapping) -> tuple[Path, Path]:
    """Write ``<date>.md`` and ``<date>.json`` into *folder* (atomic replace each); returns both paths."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    md = folder / f"{summary['date']}.md"
    js = folder / f"{summary['date']}.json"
    for path, text in ((md, render_summary(summary)),
                       (js, json.dumps(dict(summary), ensure_ascii=False, indent=2, sort_keys=True) + "\n")):
        tmp = path.with_suffix(path.suffix + ".tmp")
        # newline="\n" keeps LF on Windows, like every other hub report file.
        with tmp.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    return md, js
