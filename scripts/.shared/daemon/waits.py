"""What ends a wait: the daemon's own answer, written as ``daemon.wait`` in ``status.json``.

Why: the extension used to infer from the reason code and its parameters
whether a wait ends by itself. The parameters of a failed reading look like
those of a real condition (idle time, battery, processor load, GPU process
list), and only the daemon holds the readings, the memory totals and how long
a condition has lasted. So the daemon decides and the reader only words it.

``wait`` is ``{"ends": <WAIT_ENDS code>, "reason": <REASONS code>,
"job_id": <str>}``. ``reason`` is the failing rule that decides ``ends``; it
can differ from ``daemon.reason`` (the first failing rule) when a later rule
needs the user and the first does not.

Limits:

* A failed reading or a long condition is only reported after it has lasted
  (``UNREADABLE_SECONDS`` and so on); until then the wait counts as ending by
  itself. The timers start again when the daemon starts, and after a gap
  between polls (``GAP_SECONDS``: sleep, hibernation, a stalled process).
* "Never met" for memory needs the machine's total; without it only the
  duration rule applies.
* The service passes no repository state to admission today, so ``git_lock``
  is reached only once it does.
"""
from __future__ import annotations

from datetime import datetime

from . import admission as adm
from . import signals as sg
from . import status as st
from . import wait_text as wt

# A reading must fail this long before it counts: one missed read is not a broken PC.
UNREADABLE_SECONDS = 60.0
# Free memory short for this long is no longer expected to clear without the user.
MEMORY_SECONDS = 3600.0
# Polls are 2 s apart; a longer silence means nothing was watched, so no condition is known to have held.
GAP_SECONDS = 30.0
# Git holds index.lock for seconds; one that stays this long is left over from a crash.
LOCK_SECONDS = 600.0

# Which end wins when several rules fail: the later in this list, the more the user is needed.
# A job that can never start outranks every repair, since repairing would not start it.
_RANK = (st.ENDS_RUN_NOW, st.ENDS_SELF, st.ENDS_MEMORY_LONG, st.ENDS_GIT_LOCK, st.ENDS_READING,
         st.ENDS_ENGINE, st.ENDS_MEMORY_NEVER, st.ENDS_AGENT_ACCESS, st.ENDS_CANCEL)

# Memory rules and the snapshot field that holds the machine's total for each.
_TOTALS = {"vram": "total_vram_bytes", "ram": "total_ram_bytes"}


def unreadable(reason: str, snap: sg.Snapshot, ctx: adm.Context, th: adm.Thresholds) -> bool:
    """True when *reason* fails because its reading could not be taken (``admission.decide`` blocks on None)."""
    if reason == "fullscreen":
        return snap.notification_state is None
    if reason == "user_input":
        return snap.idle_seconds is None
    if reason == "vram":
        return snap.free_vram_bytes is None
    if reason == "ram":
        return snap.free_ram_bytes is None
    if reason == "cpu":
        # The latest reading, not the average: an average that is only too young is not a failure.
        return snap.other_cpu_pct is None
    if reason == "busy_process":
        return snap.busy_processes is None
    if reason == "power":
        return snap.on_ac is None
    if reason == "gpu_busy":
        listed = snap.other_gpu_process_bytes
        if listed is None:
            return True
        # A real other user of the card explains the block; otherwise only a missing load figure does.
        busy = any(size > th.other_gpu_process_bytes for size in listed.values())
        return not busy and not ctx.model_loaded and snap.gpu_util_pct is None
    return False


def never_met(reason: str, snap: sg.Snapshot, params: dict) -> bool:
    """True when the machine's whole memory is smaller than what the rule needs."""
    field = _TOTALS.get(reason)
    if field is None:
        return False
    total, need = getattr(snap, field), params.get("need")
    return total is not None and need is not None and total < need


def wait(ends: str, reason: str, job_id: str, text: str | None = None) -> dict:
    """The ``daemon.wait`` block; *text* (additive) is the plain sentence with the numbers and the end."""
    block = {"ends": ends, "reason": reason, "job_id": job_id}
    if text:
        block["text"] = text
    return block


# Waits that end by themselves after a cap: their progress line must not say "no time limit".
CAPPED_REASONS = frozenset({"busy_process", "user_input"})

# How often a wait that goes on says so again (the first line is written when the wait starts).
HEARTBEAT_SECONDS = 60.0


def reason_detail(reason: str, params: dict, holder: dict | None = None) -> str | None:
    """A reason in plain words with its numbers ("waiting for memory: 7.99 GB free, needs 8.0 GB"), or None.

    Why: the status row said ``ram`` and the catalog text "not enough free memory", so a job that gave way at
    7.99 GB of an 8.0 GB threshold looked the same as one at 2 GB. Only the reasons whose readings are numbers
    or names have a detailed sentence; any other reason keeps its catalog text. *holder* is the GPU holder
    record, for ``gpu_lock``.
    """
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    params = params or {}
    # The service words this one itself: it names the held job and what Resume Line starts.
    if reason == "line_held" and params.get("text"):
        return params["text"]
    if reason == "gpu_lock":
        return t("daemon.wait.gpu_lock", holder=wt.holder_text(holder))
    if reason in ("ram", "vram"):
        return t(f"daemon.wait.{reason}", free=wt.gb_text(params.get("free")), need=wt.gb_text(params.get("need")))
    if reason == "busy_process":
        process = params.get("process")
        # The cap is named so the wait says when it ends on its own. The value is the one admission judged
        # with (the saved threshold, carried in *params*); the default applies only when it is absent.
        cap = params.get("cap_seconds", adm.BUSY_CAP_SECONDS)
        return (t("daemon.wait.busy_process", process=process, minutes=f"{cap / 60:g}")
                if process else t("daemon.wait.busy_process_unknown"))
    if reason == "user_input":
        # Idle time and cap are the ones admission judged with (saved thresholds, carried in *params*); the
        # Thresholds defaults apply only when absent. The sentence names the fix (stop using the PC, or Run
        # Now) and when the wait ends by itself (UI guide 7.11).
        defaults = adm.Thresholds()
        return t("daemon.wait.user_input", idle=f"{params.get('idle_seconds', defaults.idle_seconds) / 60:g}",
                 minutes=f"{params.get('cap_seconds', defaults.user_input_cap_seconds) / 60:g}")
    if reason == "gpu_busy":
        if params.get("process"):
            return t("daemon.wait.gpu_busy_process", process=params["process"], size=wt.gb_text(params.get("bytes")))
        util = params.get("util")
        return t("daemon.wait.gpu_busy_util", util=f"{util:.0f}") if util is not None else t("daemon.wait.gpu_busy_unknown")
    if reason == "daily_cap":
        return t("daemon.wait.daily_cap", hours=f"{params.get('hours', 0):g}")
    if reason == "backoff" and params.get("until"):
        until = wt.parse_since(params["until"])
        return t("daemon.wait.backoff", until=wt.clock_text(until)) if until else None
    return None


def ends_detail(ends: str, reason: str, holder: dict | None = None) -> str:
    """What ends the wait, in words; a GPU lock wait names the holder's end (the job finishing or yielding)."""
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    if reason == "gpu_lock" and ends == st.ENDS_SELF:
        return wt.holder_ends_text(holder)
    # The held line waits for a person, not for a condition.
    if reason == "line_held":
        return t("daemon.wait.ends.line_held")
    return t(f"daemon.wait.ends.{ends}")


class Heartbeat:
    """Says when a wait that goes on is due another line: at its start, then every ``HEARTBEAT_SECONDS``.

    A wait is told apart by the job and the reason, so a job moving on to another reason starts a new line at
    once, and a wait that ends (``clear``) starts from the beginning if it returns.
    """

    def __init__(self, every: float = HEARTBEAT_SECONDS):
        """Nothing is waiting yet; *every* is the gap between lines of one wait, in seconds."""
        self.every = every
        # (job_id, reason) -> (when this wait began, when its last line was written)
        self._state: dict[tuple[str, str], tuple[datetime, datetime]] = {}

    def clear(self) -> None:
        """No job waits any more: the next wait begins a new count."""
        self._state.clear()

    def due(self, key: tuple[str, str], now: datetime) -> float | None:
        """Seconds this wait has lasted when a line is due now, else None; the call counts as writing it."""
        began, last = self._state.get(key, (now, None))
        # Only the wait that is current stays: a different key means the earlier wait ended.
        if key not in self._state:
            self._state.clear()
        if last is None or (now - last).total_seconds() >= self.every:
            self._state[key] = (began, now)
            return (now - began).total_seconds()
        self._state[key] = (began, last)
        return None


def cannot_start(snap: sg.Snapshot | None, ctx: adm.Context, th: adm.Thresholds, agent: bool) -> str | None:
    """Why the job of *ctx* cannot start as things stand (the ``ENDS_*`` code), or None when it can.

    Judged at the moment of a conditional cancel, from the job's record, the access level in force and
    the memory totals of *snap*; no new reading is taken. No snapshot proves nothing about memory.
    """
    if ctx.expired:
        return st.ENDS_CANCEL
    if not ctx.owner_ok:
        return st.ENDS_AGENT_ACCESS if agent else st.ENDS_CANCEL
    if snap is None:
        return None
    # A history of this reading alone: the daemon's own is being written by the poll thread.
    history = sg.SignalHistory()
    history.add(snap)
    decision = adm.decide(snap, history, ctx, th)
    never = any(never_met(reason, snap, decision.params.get(reason) or {}) for reason in decision.reasons)
    return st.ENDS_MEMORY_NEVER if never else None


class WaitTracker:
    """Judges each refused poll and remembers since when each condition has held."""

    def __init__(self):
        """Nothing is waiting yet."""
        # (job_id or "", reason, kind of condition) -> first poll that saw it, without a gap since.
        self._since: dict[tuple[str, str, str], datetime] = {}
        # The last judged poll, to notice a gap (the PC slept).
        self._polled: datetime | None = None

    def clear(self) -> None:
        """No job waits, or nothing could be read: every timer starts again."""
        self._since.clear()
        self._polled = None

    def judge(self, job_id: str, decision: adm.Decision, snap: sg.Snapshot, ctx: adm.Context,
              th: adm.Thresholds, *, agent: bool = False) -> dict:
        """The ``wait`` block for a refused *decision*; *agent* marks a job an agent queued."""
        # Time asleep must not count as time a condition held.
        if self._polled is not None and (snap.time - self._polled).total_seconds() > GAP_SECONDS:
            self._since.clear()
        self._polled = snap.time
        seen: set[tuple[str, str, str]] = set()
        found: list[tuple[int, str, str]] = []

        def lasted(reason: str, kind: str) -> float:
            """Seconds this condition has held without a gap, counting from this poll."""
            # Readings and free memory belong to the PC, so another job taking the head keeps their
            # timers; a git lock belongs to the job's project.
            key = (job_id if kind == "lock" else "", reason, kind)
            seen.add(key)
            return (snap.time - self._since.setdefault(key, snap.time)).total_seconds()

        for reason in decision.reasons:
            ends = self._ends(reason, snap, ctx, th, decision.params.get(reason) or {}, agent, lasted)
            found.append((_RANK.index(ends), ends, reason))
        # A condition that did not fail this poll has ended; it starts from zero if it returns.
        self._since = {k: v for k, v in self._since.items() if k in seen}
        # max keeps the first of equal ranks, which is the preemption order the status names.
        _, ends, reason = max(found, key=lambda item: item[0])
        return wait(ends, reason, job_id)

    @staticmethod
    def _ends(reason: str, snap: sg.Snapshot, ctx: adm.Context, th: adm.Thresholds, params: dict,
              agent: bool, lasted) -> str:
        """What ends the wait on this one rule."""
        if reason == "expired":
            return st.ENDS_CANCEL
        if reason == "owner_record":
            # An agent job is refused while its project's access level is lowered; raising it admits the job.
            return st.ENDS_AGENT_ACCESS if agent else st.ENDS_CANCEL
        if reason == "engine":
            return st.ENDS_ENGINE
        if reason == "signals":
            return st.ENDS_READING
        if unreadable(reason, snap, ctx, th):
            if lasted(reason, "unreadable") >= UNREADABLE_SECONDS:
                return st.ENDS_READING
        elif never_met(reason, snap, params):
            return st.ENDS_MEMORY_NEVER
        elif reason in _TOTALS:
            if lasted(reason, "short") >= MEMORY_SECONDS:
                return st.ENDS_MEMORY_LONG
        elif reason == "repo_state" and params.get("state") == "index_lock":
            if lasted(reason, "lock") >= LOCK_SECONDS:
                return st.ENDS_GIT_LOCK
        return st.ENDS_RUN_NOW if reason in adm.RUN_NOW_EXEMPT else st.ENDS_SELF
