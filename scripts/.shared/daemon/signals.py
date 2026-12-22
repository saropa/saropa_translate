"""The machine signals admission reads, as one interface with a fake (WS11 task 3, plan 6.4).

``Signals.read()`` returns one ``Snapshot``: every reading at one time. The
Windows implementation (``signals_windows.py``, task 4, LOCAL-VERIFY) fills
it from ``GetLastInputInfo``, ``SHQueryUserNotificationState``,
``GlobalMemoryStatusEx``, NVML or ``nvidia-smi``, PDH counters and
``GetSystemPowerStatus``. ``FakeSignals`` is what every cloud test uses.

A reading the platform could not take is ``None``. Admission treats an
unknown reading as blocking: the daemon cannot prove the GPU or RAM is free,
so it waits instead of guessing (plan 6.4 "all must hold").

``SignalHistory`` keeps recent snapshots for the rules measured over time
(GPU under 15% for 2 minutes, CPU averaged over 5 minutes).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Protocol

from . import clock as _clock

# SHQueryUserNotificationState results, by the names of the QUNS_ constants.
NOTIFY_ACCEPTS = "accepts_notifications"   # QUNS_ACCEPTS_NOTIFICATIONS: normal desktop
NOTIFY_NOT_PRESENT = "not_present"         # QUNS_NOT_PRESENT: screen saver, locked, fast user switch
NOTIFY_BUSY = "busy"                       # QUNS_BUSY: a fullscreen app (not D3D)
NOTIFY_D3D_FULLSCREEN = "running_d3d_full_screen"  # QUNS_RUNNING_D3D_FULL_SCREEN: a game
NOTIFY_PRESENTATION = "presentation_mode"  # QUNS_PRESENTATION_MODE
NOTIFY_QUIET_TIME = "quiet_time"           # QUNS_QUIET_TIME: first hour after a new install
NOTIFY_APP = "app"                         # QUNS_APP: a Windows Store app fullscreen
NOTIFY_STATES = (NOTIFY_ACCEPTS, NOTIFY_NOT_PRESENT, NOTIFY_BUSY, NOTIFY_D3D_FULLSCREEN, NOTIFY_PRESENTATION,
                 NOTIFY_QUIET_TIME, NOTIFY_APP)
# Plan 6.4: these three block a run. QUNS_APP is a fullscreen app too, so it
# blocks as well (WS11 open item: the plan lists three; the fourth is added).
FULLSCREEN_STATES = frozenset({NOTIFY_BUSY, NOTIFY_D3D_FULLSCREEN, NOTIFY_PRESENTATION, NOTIFY_APP})


@dataclass(frozen=True)
class Snapshot:
    """Every signal at one time; ``None`` means the reading could not be taken.

    Fields:
        time: when the readings were taken.
        idle_seconds: seconds since the last keyboard or mouse input.
        notification_state: one of ``NOTIFY_STATES``.
        free_vram_bytes: free dedicated GPU memory.
        gpu_util_pct: GPU utilization in percent.
        other_gpu_process_bytes: GPU memory resident on the card per other process
            (name -> bytes), the daemon's own and Ollama's excluded; empty
            means no other user, ``None`` means the list could not be read.
        free_ram_bytes: available physical memory.
        total_vram_bytes, total_ram_bytes: the card's and the machine's whole memory; only
            ``waits.py`` reads them, to tell a need that can never be met.
        other_cpu_pct: total CPU use minus the daemon's own, in percent.
        ollama_cpu_pct: the part of that used by Ollama processes, same interval
            and scale; reported only, no rule reads it.
        on_ac: running on mains power.
        busy_processes: names of running builds, tests or publish scripts;
            empty means none, ``None`` means processes could not be listed.
    """

    time: datetime
    idle_seconds: float | None = 3600.0
    notification_state: str | None = NOTIFY_ACCEPTS
    free_vram_bytes: int | None = 16 * 1024 ** 3
    gpu_util_pct: float | None = 0.0
    other_gpu_process_bytes: dict | None = field(default_factory=dict)
    free_ram_bytes: int | None = 32 * 1000 ** 3
    other_cpu_pct: float | None = 5.0
    on_ac: bool | None = True
    busy_processes: tuple | None = ()
    ollama_cpu_pct: float | None = 0.0
    # Unknown by default: no admission rule reads the totals.
    total_vram_bytes: int | None = None
    total_ram_bytes: int | None = None


class Signals(Protocol):
    """A source of snapshots (Windows in production, a fake in tests)."""

    def read(self) -> Snapshot:
        """Take every reading now."""


class FakeSignals:
    """Test signals: a snapshot the test edits, stamped with the fake clock on each read."""

    def __init__(self, clock: _clock.Clock, **values: object):
        """Start from an idle, quiet machine; *values* override fields of ``Snapshot``."""
        self.clock = clock
        self._snap = replace(Snapshot(time=clock.now()), **values)

    def set(self, **values: object) -> None:
        """Change some readings (for example ``idle_seconds=0`` for a key press)."""
        self._snap = replace(self._snap, **values)

    def read(self) -> Snapshot:
        """The current fake readings at the fake clock's time."""
        return replace(self._snap, time=self.clock.now())


# Share of readings in a cap window that must show the block for it to count as held (see ``busy_for``).
CAP_SHARE = 0.5
# Leading part of a cap window in which at least one reading must show the block (see ``_held``).
CAP_ONSET_SHARE = 0.2


class SignalHistory:
    """Snapshots of the last ``keep_seconds`` seconds, oldest first."""

    def __init__(self, keep_seconds: float = 600.0):
        """Keep enough for the longest window rule (CPU over 5 minutes) with room to spare."""
        self.keep = timedelta(seconds=keep_seconds)
        self._items: deque[Snapshot] = deque()

    def add(self, snap: Snapshot) -> None:
        """Add a snapshot and drop those older than the keep window."""
        self._items.append(snap)
        while self._items and snap.time - self._items[0].time > self.keep:
            self._items.popleft()

    def last(self) -> Snapshot | None:
        """The newest snapshot, or None."""
        return self._items[-1] if self._items else None

    def previous(self) -> Snapshot | None:
        """The snapshot before the newest, or None."""
        return self._items[-2] if len(self._items) >= 2 else None

    def _window(self, seconds: float) -> list[Snapshot] | None:
        """Snapshots inside the last *seconds*, or None when history does not reach back that far."""
        newest = self.last()
        if newest is None:
            return None
        start = newest.time - timedelta(seconds=seconds)
        # Without a sample at or before the window start, the window is not covered:
        # a daemon that just started cannot claim "quiet for 2 minutes".
        if self._items[0].time > start:
            return None
        return [s for s in self._items if s.time >= start]

    def busy_for(self, seconds: float) -> bool:
        """True when a busy process shows in most readings of the last *seconds* (history must reach back that far).

        Fix: this used to demand EVERY reading busy. A reading that flipped to idle for one poll (a process
        ended and the next build began, or one command line could not be read) restarted the count, so a
        wait never reached its cap and a job sat behind node.exe for 11+ minutes. A share of ``CAP_SHARE``
        tolerates those flips while a block that really ended (mostly idle readings) still clears.
        """
        return self._held(seconds, lambda s: bool(s.busy_processes))

    def input_active_for(self, seconds: float, idle_limit: float) -> bool:
        """True when the user was active (idle time known and under *idle_limit*) in most readings of the last *seconds*.

        Why: a person at the PC all day would otherwise hold a start wait for ever; this lets the caller cap
        the "PC in use" wait the same way as the busy-process wait, with the same tolerance for flips.
        """
        return self._held(seconds, lambda s: s.idle_seconds is not None and s.idle_seconds < idle_limit)

    def _held(self, seconds: float, test) -> bool:
        """True when *test* held across the WHOLE last *seconds*, tolerating flips.

        Fix: the share rule alone counted only readings inside the window, so a block that began 2.5 minutes
        into a 5-minute window already passed the 50% share and ended "wait 5 minutes" after ~2.5. Now the
        reading at or before the window start (the anchor) or one reading in the first ``CAP_ONSET_SHARE`` of
        the window must also pass *test*: the block was already there when the window opened. The share then
        tolerates later flips.
        """
        window = self._window(seconds)
        if not window:
            return False
        start = self.last().time - timedelta(seconds=seconds)
        onset_end = start + timedelta(seconds=seconds * CAP_ONSET_SHARE)
        # The latest reading at or before the start; _window guarantees one exists.
        anchor = [s for s in self._items if s.time <= start][-1:]
        onset = anchor + [s for s in window if s.time <= onset_end]
        if not any(test(s) for s in onset):
            return False
        return self._share(window, test)

    @staticmethod
    def _share(window: list[Snapshot], test) -> bool:
        """True when at least ``CAP_SHARE`` of the readings in *window* pass *test*."""
        return sum(1 for s in window if test(s)) >= CAP_SHARE * len(window)

    def gpu_quiet(self, seconds: float, max_pct: float) -> bool:
        """True when every GPU reading in the last *seconds* is known and under *max_pct*."""
        window = self._window(seconds)
        return bool(window) and all(s.gpu_util_pct is not None and s.gpu_util_pct < max_pct for s in window)

    def cpu_average(self, seconds: float) -> float | None:
        """Mean other-process CPU over the last *seconds*; None when not covered or unknown."""
        return self._average("other_cpu_pct", seconds)

    def ollama_cpu_average(self, seconds: float) -> float | None:
        """Mean Ollama CPU over the same window; None when not covered or unknown."""
        return self._average("ollama_cpu_pct", seconds)

    def _average(self, name: str, seconds: float) -> float | None:
        """Mean of the snapshot field *name* over the window, weighted by the time each reading covers.

        Fix: a plain mean counted readings, not time. A running job reads before
        every string and reads under a second apart repeat the last value, so a
        minute of fast strings outweighed four busy minutes of slow ones.
        """
        window = self._window(seconds)
        # One unknown reading makes the mean unknown (it would hide a busy minute).
        if not window or any(getattr(s, name) is None for s in window):
            return None
        start = self.last().time - timedelta(seconds=seconds)
        # A CPU reading is the rate since the reading before it, so that gap (cut at
        # the window start) is its weight. The oldest kept item has none before it.
        items = list(self._items)
        before = {id(later): earlier for earlier, later in zip(items, items[1:])}
        weights = [(s.time - max(before[id(s)].time, start)).total_seconds() if id(s) in before else 0.0
                   for s in window]
        total = sum(weights)
        # No time between the readings (a zero-length window): the plain mean.
        if total <= 0:
            return sum(getattr(s, name) for s in window) / len(window)
        return sum(getattr(s, name) * w for s, w in zip(window, weights)) / total
