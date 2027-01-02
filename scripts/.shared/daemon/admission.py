"""Admission, yield and back-off: may a job start or keep running now (WS11 task 3, plan 6.4-6.5).

``decide`` checks every plan 6.4 rule against one snapshot (plus the
history for the timed rules) and returns every rule that fails, in the plan
6.5 preemption order (``status.REASONS``). The first reason is the one the
status bar names ("waiting: GPU busy"). A job is admitted only when no rule
fails. The daemon calls ``decide`` before a job starts and before every
string while it runs (the worker's ``should_yield``).

Starting versus running:

* user input: ignored at ``idle_seconds`` 0, the default: whether the PC is
  busy is then told by its load alone (processor, graphics card, memory, a
  fullscreen app, a build). Above 0, the user must be idle that long for a
  start, and while running any input since the previous poll yields
  (``GetLastInputInfo`` delta, plan 6.5).
* GPU: before our model is loaded, utilization must stay under the limit
  for the quiet window and free VRAM must cover the model's need plus the
  margin; once it is loaded, its own use is expected (V5), so only other
  processes' memory on the card counts.

Run now (proposal; whether admission applies to Run now is open in D1): the
owner pressed the button at the PC, so the idle wait, the busy-process wait,
the window and the back-off do not apply. Every other rule does, so a Run
now job still never starts under a game and still yields to it.

Memory has hysteresis: a job starts at ``free_ram_bytes`` but a running job
pauses only below ``Thresholds.running_ram_floor_bytes``.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from . import signals as sg
from . import status as st

# Longest a busy-process block may hold a job: a process that never ends (a stuck watcher, a misread
# command line) must not queue jobs for hours. Must stay below the history's keep window (600 s).
BUSY_CAP_SECONDS = 300.0
# Hysteresis for memory: a job starts at the full threshold but a running one pauses only below this share
# of it. Fix: runs were killed after ~27 min at "7.80 GB free, needs 8.0 GB" because the running job was
# judged by the start threshold, discarding progress for a few hundred MB.
RUNNING_RAM_FLOOR_RATIO = 0.625
GIB = 1024 ** 3
GB = 1000 ** 3


@dataclass(frozen=True)
class Thresholds:
    """Plan 6.4 starting values; user settings (task 7) replace them.

    Fields:
        idle_seconds: keyboard and mouse idle time before a start; 0 (the default) ignores them.
        vram_margin_bytes: free VRAM beyond the model's need (0.5 GiB).
        gpu_util_pct: other GPU load limit while our model is not loaded (15%).
        gpu_quiet_seconds: how long the GPU must stay under that limit (2 minutes).
        other_gpu_process_bytes: GPU memory one other process may hold on the card (1 GiB).
        free_ram_bytes: free RAM needed (8 GB).
        offload_ram_extra_bytes: added to the model's RAM share for an offload model (6 GB).
        cpu_pct: other-process CPU limit, averaged (40%).
        cpu_window_seconds: the averaging window (5 minutes).
        daily_cap_hours: GPU-hours per day (4); 0 means no limit.
        require_ac: refuse on battery.
    """

    # Fix: this was 300, so moving the mouse to look at a waiting job restarted its wait, and a started job stopped at
    # the next key press: on a quiet PC with someone at it, background runs hardly ever ran.
    idle_seconds: float = 0.0
    vram_margin_bytes: int = GIB // 2
    gpu_util_pct: float = 15.0
    gpu_quiet_seconds: float = 120.0
    other_gpu_process_bytes: int = GIB
    free_ram_bytes: int = 8 * GB
    offload_ram_extra_bytes: int = 6 * GB
    cpu_pct: float = 40.0
    cpu_window_seconds: float = 300.0
    daily_cap_hours: float = 4.0
    require_ac: bool = True
    # A build, test or publish may hold a job this long, then it is ignored (see ``BUSY_CAP_SECONDS``).
    busy_cap_seconds: float = BUSY_CAP_SECONDS
    # The same limit for the "PC is in use" start wait (see ``_user_input``).
    user_input_cap_seconds: float = BUSY_CAP_SECONDS

    @property
    def running_ram_floor_bytes(self) -> int:
        """Free RAM below which a RUNNING job pauses (5 GB at the 8 GB start threshold).

        Derived from ``free_ram_bytes`` so presets and user settings move both together (one source).
        """
        return int(self.free_ram_bytes * RUNNING_RAM_FLOOR_RATIO)


# The "Pause when the PC is busy" choice of Setup > Settings (UI plan 9.7): one word sets the nine busy
# thresholds together (catalog rows B19-B27). Only "sooner" waits for the keyboard and mouse to be left alone. The daily cap and the battery rule are their own settings,
# so no preset touches them. "Pause sooner" yields to the person's own work earlier (longer idle wait,
# more memory kept free, lower load limits, a shorter averaging window that notices load sooner);
# "Pause later" lets a background run keep going under more load. "recommended" is the plan 6.4 default,
# read from Thresholds itself so the two can never differ.
PRESET_SOONER, PRESET_RECOMMENDED, PRESET_LATER = "sooner", "recommended", "later"
PRESETS: tuple[str, ...] = (PRESET_SOONER, PRESET_RECOMMENDED, PRESET_LATER)
PRESET_FIELDS: tuple[str, ...] = ("idle_seconds", "vram_margin_bytes", "gpu_util_pct", "gpu_quiet_seconds",
                                  "other_gpu_process_bytes", "free_ram_bytes", "offload_ram_extra_bytes",
                                  "cpu_pct", "cpu_window_seconds")
_PRESET_VALUES: dict[str, dict[str, float | int]] = {
    PRESET_SOONER: {"idle_seconds": 600.0, "vram_margin_bytes": GIB, "gpu_util_pct": 5.0,
                    "gpu_quiet_seconds": 300.0, "other_gpu_process_bytes": GIB // 2, "free_ram_bytes": 12 * GB,
                    "offload_ram_extra_bytes": 8 * GB, "cpu_pct": 25.0, "cpu_window_seconds": 120.0},
    PRESET_LATER: {"idle_seconds": 0.0, "vram_margin_bytes": GIB // 4, "gpu_util_pct": 30.0,
                   "gpu_quiet_seconds": 60.0, "other_gpu_process_bytes": 2 * GIB, "free_ram_bytes": 4 * GB,
                   "offload_ram_extra_bytes": 4 * GB, "cpu_pct": 60.0, "cpu_window_seconds": 600.0},
}


def preset(name: str) -> dict[str, float | int]:
    """The nine busy thresholds of one preset word; KeyError for a word that is not a preset."""
    # The recommended set is the dataclass default, so a change to a default moves the preset with it.
    if name == PRESET_RECOMMENDED:
        defaults = Thresholds()
        return {key: getattr(defaults, key) for key in PRESET_FIELDS}
    return dict(_PRESET_VALUES[name])


# What the recommended and later presets saved for ``idle_seconds`` while they still waited for the keyboard and mouse.
_OLD_PRESET_IDLE = {PRESET_RECOMMENDED: 300.0, PRESET_LATER: 120.0}


def upgraded(values: dict) -> dict:
    """*values* with the idle wait of a preset saved before presets ignored the keyboard and mouse set to today's.

    A preset write saves all nine values, so only a complete old set counts; one threshold set by hand is kept.
    """
    if any(key not in values for key in PRESET_FIELDS):
        return dict(values)
    for name, idle in _OLD_PRESET_IDLE.items():
        if preset_of({**values, "idle_seconds": preset(name)["idle_seconds"]}) == name and values["idle_seconds"] == idle:
            return {**values, "idle_seconds": preset(name)["idle_seconds"]}
    return dict(values)


def preset_of(values: dict) -> str | None:
    """The preset word whose nine values *values* holds (a missing key counts as its default); None: custom."""
    defaults = Thresholds()
    current = {key: values.get(key, getattr(defaults, key)) for key in PRESET_FIELDS}
    try:
        # Compared as numbers: 300 saved by hand equals the 300.0 default.
        return next((name for name in PRESETS
                     if all(float(current[k]) == float(v) for k, v in preset(name).items())), None)
    except (TypeError, ValueError):
        # A value edited by hand into something that is not a number matches no preset.
        return None


@dataclass(frozen=True)
class Context:
    """What admission needs to know about the job and the daemon besides the signals.

    Fields:
        owner_ok: the job's owner record passed ``schema.check_owner`` (D1).
        running: the job is running now (yield rules) rather than waiting to start.
        run_now: the owner pressed Run now (see module doc).
        model_loaded: our model is in VRAM.
        model_vram_bytes: the model's VRAM need (plan 5.4; measured after the first load), or None.
        offload_ram_bytes: the model's RAM share when it is configured as an offload model, else None.
        repo_reason: ``debounce.repo_busy`` result for the job's project (None when clean).
        gpu_seconds_today: GPU time used today, all jobs.
        in_window: the job's run window is open (``scheduler``).
        night_cap_left: True unless the overnight GPU-hours cap is used up.
        backoff_until: no start before this time (plan 6.5 back-off), or None.
        expired: the job's expiry passed.
    """

    owner_ok: bool
    running: bool = False
    run_now: bool = False
    model_loaded: bool = False
    model_vram_bytes: int | None = None
    offload_ram_bytes: int | None = None
    repo_reason: str | None = None
    gpu_seconds_today: float = 0.0
    in_window: bool = True
    night_cap_left: bool = True
    backoff_until: datetime | None = None
    expired: bool = False


@dataclass(frozen=True)
class Decision:
    """The result: admitted, and every failing rule in preemption order.

    Fields:
        admitted: True when no rule fails.
        reasons: failing reason codes (``status.REASONS``), first one shown.
        params: values for the status text per reason (for example the GPU process name).
    """

    admitted: bool
    reasons: tuple = ()
    params: dict = field(default_factory=dict)

    @property
    def reason(self) -> str | None:
        """The reason to show: the first in preemption order, or None."""
        return self.reasons[0] if self.reasons else None


# Reasons Run now does not apply (module doc).
RUN_NOW_EXEMPT = frozenset({"user_input", "busy_process", "window", "backoff"})


def _user_input(snap: sg.Snapshot, history: sg.SignalHistory, ctx: Context, th: Thresholds) -> bool:
    """True when the user is (or became) active: the start and the running rule differ."""
    # 0: the keyboard and mouse say nothing about load, so neither they nor a missing reading hold a job.
    if th.idle_seconds <= 0:
        return False
    if snap.idle_seconds is None:
        return True
    if not ctx.running:
        if snap.idle_seconds >= th.idle_seconds:
            return False
        # Cap: a person who stays at the PC must not hold a start for ever. When the user was active in
        # most readings for ``user_input_cap_seconds`` the wait is ignored; a running job still yields
        # to input at once (branch below) and the yield back-off then spaces the retries.
        return not history.input_active_for(th.user_input_cap_seconds, th.idle_seconds)
    prev = history.previous()
    # Input since the previous poll: idle time is shorter than the time between polls.
    if prev is None:
        return snap.idle_seconds < th.idle_seconds
    return snap.idle_seconds < (snap.time - prev.time).total_seconds()


def decide(snap: sg.Snapshot, history: sg.SignalHistory, ctx: Context,
           th: Thresholds | None = None) -> Decision:
    """Every failing plan 6.4 rule for one snapshot; see the module doc.

    *history* must already hold *snap* as its newest entry (the daemon adds
    each reading before deciding), so the timed rules include it.
    """
    th = th or Thresholds()
    failing: dict[str, dict] = {}
    if not ctx.owner_ok:
        failing["owner_record"] = {}
    if ctx.expired:
        failing["expired"] = {}
    # Unknown notification state counts as fullscreen: it cannot be ruled out.
    if snap.notification_state is None or snap.notification_state in sg.FULLSCREEN_STATES:
        failing["fullscreen"] = {"state": snap.notification_state or "unknown"}
    if _user_input(snap, history, ctx, th):
        # The effective idle time and cap ride along so the wait text names the saved values, not the defaults.
        failing["user_input"] = {"idle_seconds": th.idle_seconds, "cap_seconds": th.user_input_cap_seconds}
    if not ctx.model_loaded:
        need = (ctx.model_vram_bytes or 0) + th.vram_margin_bytes
        if snap.free_vram_bytes is None or snap.free_vram_bytes < need:
            failing["vram"] = {"free": snap.free_vram_bytes, "need": need}
    listed = snap.other_gpu_process_bytes
    others = {name: size for name, size in (listed or {}).items()
              if size > th.other_gpu_process_bytes}
    # Utilization counts only while our model is not loaded (V5: its own use is expected).
    gpu_load = not ctx.model_loaded and not history.gpu_quiet(th.gpu_quiet_seconds, th.gpu_util_pct)
    # An unreadable process list (None, not empty) blocks: other GPU users cannot be ruled out.
    if listed is None or others or gpu_load:
        top = max(others.items(), key=lambda kv: kv[1]) if others else None
        failing["gpu_busy"] = {"process": top[0], "bytes": top[1]} if top else {"util": snap.gpu_util_pct}
    ram_need = th.free_ram_bytes
    # An offload model keeps part of itself in RAM: its share plus 6 GB (plan 6.4).
    if ctx.offload_ram_bytes is not None:
        ram_need = max(ram_need, ctx.offload_ram_bytes + th.offload_ram_extra_bytes)
    # A running job is judged against the lower floor, not the start threshold (hysteresis, see
    # ``RUNNING_RAM_FLOOR_RATIO``); the reported "need" is the floor so the pause text names the real limit.
    if ctx.running:
        ram_need = int(ram_need * RUNNING_RAM_FLOOR_RATIO)
    if snap.free_ram_bytes is None or snap.free_ram_bytes < ram_need:
        failing["ram"] = {"free": snap.free_ram_bytes, "need": ram_need}
    cpu = history.cpu_average(th.cpu_window_seconds)
    if cpu is None or cpu >= th.cpu_pct:
        # Ollama's part is carried for the report only; None means unknown, not zero.
        failing["cpu"] = {"pct": cpu, "ollama_pct": history.ollama_cpu_average(th.cpu_window_seconds)}
    # None means processes could not be listed, so a running build cannot be ruled out.
    # The cap: the same kind of block seen in every reading for busy_cap_seconds is ignored, so one
    # long-running process cannot hold a job forever. An unreadable list (None) is never capped.
    capped = bool(snap.busy_processes) and history.busy_for(th.busy_cap_seconds)
    if (snap.busy_processes is None or snap.busy_processes) and not capped:
        # The effective cap rides along so the wait text names the saved value, not the default.
        failing["busy_process"] = {"process": snap.busy_processes[0] if snap.busy_processes else None,
                                   "cap_seconds": th.busy_cap_seconds}
    if ctx.repo_reason:
        failing["repo_state"] = {"state": ctx.repo_reason}
    if th.require_ac and snap.on_ac is not True:
        failing["power"] = {}
    # 0 is the "No limit" choice, not a limit of no hours.
    if th.daily_cap_hours > 0 and ctx.gpu_seconds_today >= th.daily_cap_hours * 3600:
        failing["daily_cap"] = {"hours": th.daily_cap_hours}
    if not ctx.in_window:
        failing["window"] = {}
    if not ctx.night_cap_left:
        failing["night_cap"] = {}
    if ctx.backoff_until is not None and snap.time < ctx.backoff_until:
        failing["backoff"] = {"until": ctx.backoff_until.isoformat(timespec="seconds")}
    if ctx.run_now:
        for name in RUN_NOW_EXEMPT:
            failing.pop(name, None)
    reasons = tuple(r for r in st.REASONS if r in failing)
    return Decision(admitted=not reasons, reasons=reasons, params={r: failing[r] for r in reasons})


# Rules that depend on a queued job or the running daemon; one reading cannot judge them.
JOB_RULES = ("owner_record", "expired", "repo_state", "daily_cap", "window", "night_cap", "backoff")
# The reading each remaining rule looks at, to name it in the one-shot report.
RULE_READINGS = {"fullscreen": "notification_state", "user_input": "idle_seconds", "vram": "free_vram_bytes",
                 "gpu_busy": "other_gpu_process_bytes, gpu_util_pct", "ram": "free_ram_bytes",
                 "cpu": "other_cpu_pct", "busy_process": "busy_processes", "power": "on_ac"}


def decide_single_sample(snap: sg.Snapshot, th: Thresholds) -> Decision:
    """Whether the signal rules would let a job start, judged from one reading (``daemon signals``).

    The timed rules (GPU quiet, CPU average) are given this reading as if it
    had held for their whole window, so ``decide`` itself applies every rule.
    ``JOB_RULES`` are left out, and the model's VRAM need is unknown, so only
    the VRAM margin is checked.
    """
    span = max(th.cpu_window_seconds, th.gpu_quiet_seconds)
    history = sg.SignalHistory(keep_seconds=span)
    history.add(replace(snap, time=snap.time - timedelta(seconds=span)))
    history.add(snap)
    # One reading proves nothing about how long a build has run, so the busy cap must not apply: a cap
    # longer than the back-dated history is never covered, hence never reached.
    decision = decide(snap, history, Context(owner_ok=True),
                      replace(th, busy_cap_seconds=span + 1, user_input_cap_seconds=span + 1))
    reasons = tuple(r for r in decision.reasons if r not in JOB_RULES)
    return Decision(admitted=not reasons, reasons=reasons, params={r: decision.params[r] for r in reasons})


class YieldBackoff:
    """Plan 6.5: after 3 yields in 30 minutes, wait 10, 20, 40 minutes, capped at 2 hours.

    The step count goes back to zero once 30 minutes pass without a yield.
    """

    def __init__(self, burst: int = 3, span_minutes: float = 30.0, first_minutes: float = 10.0,
                 cap_minutes: float = 120.0):
        """Defaults are the plan 6.5 values."""
        self.burst = burst
        self.span = timedelta(minutes=span_minutes)
        self.first = timedelta(minutes=first_minutes)
        self.cap = timedelta(minutes=cap_minutes)
        self._yields: list[datetime] = []
        self._steps = 0
        self.until: datetime | None = None

    def record_yield(self, when: datetime) -> datetime | None:
        """Note a yield at *when*; returns the time before which no start is allowed, or None."""
        # A quiet half hour since the last yield ends the back-off sequence.
        if self._yields and when - self._yields[-1] >= self.span:
            self._steps = 0
        self._yields = [t for t in self._yields if when - t < self.span] + [when]
        if len(self._yields) >= self.burst:
            wait = min(self.first * (2 ** self._steps), self.cap)
            self._steps += 1
            self.until = when + wait
        # An old back-off that already ended is not returned as current.
        return self.active_until(when)

    def active_until(self, now: datetime) -> datetime | None:
        """The back-off end if it is still in the future, else None."""
        return self.until if self.until is not None and now < self.until else None
