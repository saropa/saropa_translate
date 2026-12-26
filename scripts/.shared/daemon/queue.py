"""The job queue: order, priority, the plan 6.9 controls, limits and resume (WS11 task 2).

The queue's state is never kept only in memory: every change is a journal
event (``journal.py``), and ``JobQueue.open`` rebuilds the same state from
the journal after a restart or a crash.

Retention. ``rotate`` removes the jobs that ended more than ``keep_days``
days ago from the journal and from memory, so the file does not grow for
ever. Jobs that have not ended are never removed. The daemon's server thread
changes the queue while the poll thread rotates it, so ``record``, ``rotate``
and ``status_rows`` hold one lock.

Order. One list holds every job that has not ended. Priority (lower runs
first) decides where a job goes when it is added or its priority changes:
after the last job whose priority is the same or lower, so equal
priorities run in the order they were queued. Reorder moves a job to an
exact place, which wins until the next priority change. The next job to run
is the first runnable one in the list.

Controls (plan 6.9): run now, pause, resume, cancel, priority, reorder.
Limits per job: ``max_strings``, ``max_gpu_hours``, ``max_attempts`` (the
worker parks a string after that many consecutive validation failures).
"""
from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import clock as _clock
from . import journal as jn
from . import schema
from . import status as st

# Outcomes of a finished string.
OK = "ok"              # validated value, written or waiting for the batch write
PARKED = "parked"      # stopped after max_attempts failures, or stalled (plan 6.7)
REFUSED = "refused"    # the write path refused the value (WS09 RefusedWrite)
OUTCOMES = (OK, PARKED, REFUSED)
# Stop reasons recorded with a final state.
CANCELED = "canceled"
LIMIT_STRINGS = "limit_strings"
LIMIT_HOURS = "limit_hours"
EXPIRED = "expired"
# Activity plan 5.5: a job that was running when the helper stopped (PC restart, crash) waits paused for Resume Line.
HELPER_CLOSED = "helper_closed"
# Activity plan 5.4: Pause After {language} on a running translation.
REASON_AFTER_LANGUAGE = "after_language"
# Force Stop on a running job: its process tree is ended at once and the job waits paused, resumable.
FORCE_STOPPED = "force_stopped"
# Allowed state changes; anything else is a QueueError.
_MOVES: dict[str, frozenset[str]] = {
    st.QUEUED: frozenset({st.RUNNING, st.JOB_PAUSED, st.STOPPED}),
    st.RUNNING: frozenset({st.QUEUED, st.JOB_PAUSED, st.DONE, st.FAILED, st.STOPPED}),
    st.JOB_PAUSED: frozenset({st.QUEUED, st.STOPPED}),
}


class QueueError(ValueError):
    """A control that cannot apply; ``code`` is an ``api`` error code."""

    def __init__(self, code: str, message: str):
        """Keep the API error code beside the message."""
        super().__init__(message)
        self.code = code


@dataclass
class JobEntry:
    """One job and everything the journal says about it.

    Fields:
        job: the ``job.v1`` record.
        state: one of ``status.JOB_STATES``.
        reason: why it is in that state (stop reason, yield reason), or None.
        run_now: the owner pressed Run now (skips the window; see admission).
        total: strings in scope when the worker counted them (0 until then).
        finished: (locale, key) -> the ``string_done`` record (latest wins).
        pending: (locale, key) of OK strings not yet written to the catalog.
        attempts: (locale, key, source_hash) -> consecutive validation failures.
        gpu_seconds: model time used by this job.
        skipped: languages the last count of the job left out because their file cannot be read
            (``hub.causes.skipped_rows`` rows); the status names them, so the error is never hidden.
        fixed: language files the job fixed before translating (duplicate texts;
            ``hub.write.duplicate_keys.fixed_rows`` rows, each with its backup run for Undo), oldest first.
        started_at, updated_at: stamps.
        cause: the plain text of what last went wrong (the engine's transient cause, or the error that failed the
            job), or None; shown with the job so a wait or a failure always says why.
        retry_at: after a transient engine failure, when the job may run again (stamp), else None.
        retries: transient failures in a row (the back-off doubles with each; a finished text resets it).
        log: the path of the job's newest run log (``log_layout``), or None before its first run.
        result: what an ended job did (Activity plan 5.2), from its final state record, or None.
        progress: a child job's live progress (in memory only), empty when it reported none.
    """

    job: dict
    state: str = st.QUEUED
    reason: str | None = None
    run_now: bool = False
    total: int = 0
    finished: dict = field(default_factory=dict)
    pending: set = field(default_factory=set)
    attempts: dict = field(default_factory=dict)
    gpu_seconds: float = 0.0
    skipped: list = field(default_factory=list)
    fixed: list = field(default_factory=list)
    # Registration passes the job made in the project's own language lists (hub.write.locale_register.row rows).
    registered: list = field(default_factory=list)
    started_at: str | None = None
    updated_at: str | None = None
    cause: str | None = None
    # The stable code of the failure behind ``cause`` (hub.causes.CODES), or None: the dashboard words it in plain
    # words with what to do. Set with a failed job's cause; cleared with it.
    cause_code: str | None = None
    retry_at: str | None = None
    retries: int = 0
    log: str | None = None
    # Activity plan 5.2: what a finished job did (verdict, counts, next action, backup id for Undo This Run), from
    # the final state record; None until the job ends or for a job that reported none.
    result: dict | None = None
    # Live progress of a child job (done, total, item, words), set by the runner in memory only: never journaled per
    # tick (plan 5.2), so after a restart it is empty until the child reports again.
    progress: dict = field(default_factory=dict)

    @property
    def job_id(self) -> str:
        """The job's id."""
        return self.job["job_id"]

    def count(self, outcome: str) -> int:
        """Finished strings with *outcome*."""
        return sum(1 for r in self.finished.values() if r["outcome"] == outcome)

    def is_finished(self, locale: str, key: str, source_hash: str, context_hash: str) -> bool:
        """True when this exact string (same English and context) already has an outcome."""
        rec = self.finished.get((locale, key))
        # A changed English or context makes an earlier result stale: translate again.
        return bool(rec) and rec.get("source_hash") == source_hash and rec.get("context_hash") == context_hash


class JobQueue:
    """The daemon's jobs, rebuilt from and written to one journal."""

    def __init__(self, journal: jn.Journal):
        """Use ``JobQueue.open``; this constructor expects a loaded journal."""
        self.journal = journal
        self.clock = journal.clock
        self.entries: dict[str, JobEntry] = {}
        self.order: list[str] = []
        # GPU seconds per local calendar day ("YYYY-MM-DD"), for the daily cap.
        self.gpu_by_day: dict[str, float] = {}
        # Every record replayed or written, in order (morning summary, window caps).
        self.history: list[dict] = []
        # Held while the journal and the state change together (see module doc).
        self._lock = threading.RLock()

    # ---- loading -------------------------------------------------------

    @classmethod
    def open(cls, path: Path, clock: _clock.Clock) -> JobQueue:
        """Load the journal at *path* and replay it into a queue."""
        journal = jn.Journal(path, clock)
        queue = cls(journal)
        for record in journal.load():
            queue._apply(record)
        # A job that was running when the process died is runnable again:
        # nothing finished is lost, and the worker resumes it.
        for entry in queue.entries.values():
            if entry.state == st.RUNNING:
                entry.state = st.QUEUED
                entry.reason = "resumed"
        return queue

    def _apply(self, rec: Mapping) -> None:
        """Replay one journal record (the same code path as a live change)."""
        event = rec["event"]
        self.history.append(dict(rec))
        # job_added creates the entry; every other job event needs it.
        if event == jn.JOB_ADDED:
            entry = JobEntry(job=dict(rec["job"]), updated_at=rec["time"])
            self.entries[entry.job_id] = entry
            self._place(entry.job_id)
            return
        if event == jn.JOB_ORDER:
            self.order = [j for j in rec["order"] if j in self.entries]
            return
        if event == jn.TORN_TAIL:
            return
        entry = self.entries.get(rec.get("job_id"))
        # An event for an unknown job means the journal was edited; refuse to guess.
        if entry is None:
            raise jn.JournalError(f"journal record {rec.get('seq')}: unknown job {rec.get('job_id')!r}")
        entry.updated_at = rec["time"]
        if event == jn.JOB_STATE:
            entry.state = rec["state"]
            entry.reason = rec.get("reason")
            entry.run_now = bool(rec.get("run_now", entry.run_now))
            # A transient yield carries its back-off; any other state change (a run, Run now, pause, cancel, an end)
            # ends that wait. The cause stays until a newer one replaces it or a text finishes, so a failed or waiting
            # job keeps saying what went wrong.
            entry.retry_at = rec.get("retry_at")
            if "retries" in rec:
                entry.retries = int(rec.get("retries") or 0)
            if rec.get("cause"):
                entry.cause = str(rec["cause"])
                # A newer cause replaces the code with it: a cause with no code must not keep an old one.
                entry.cause_code = str(rec["cause_code"]) if rec.get("cause_code") else None
            # The run log rides on the state record that starts a run (no new event: an older helper's journal
            # loader refuses unknown events, so a downgrade would not open the journal).
            if rec.get("log"):
                entry.log = str(rec["log"])
            # The result rides on the final state record, for the same reason (no new event an older helper refuses).
            if isinstance(rec.get("result"), Mapping):
                entry.result = dict(rec["result"])
            # The first move to running is the job's start time.
            if entry.state == st.RUNNING and entry.started_at is None:
                entry.started_at = rec["time"]
            # An ended job leaves the run order.
            if entry.state in st.FINAL_STATES and entry.job_id in self.order:
                self.order.remove(entry.job_id)
        elif event == jn.JOB_PRIORITY:
            entry.job["priority"] = rec["priority"]
            self.order.remove(entry.job_id)
            self._place(entry.job_id)
        elif event == jn.JOB_TOTAL:
            entry.total = rec["total"]
        elif event == jn.JOB_SKIPPED:
            # The newest count wins: a language fixed since then is no longer named.
            entry.skipped = [dict(r) for r in rec.get("skipped") or []]
            # Every fix stays listed (each has its own Undo); a repeat of the same fix is not added twice. Keyed on the
            # file with its backup run. Fix (review): keyed on the run alone, every fix whose Undo record could not be
            # written (backup_run None) looked like the first one, so a later fix of another file was dropped.
            seen = {(r.get("file"), r.get("backup_run")) for r in entry.fixed}
            entry.fixed += [dict(r) for r in rec.get("fixed") or [] if (r.get("file"), r.get("backup_run")) not in seen]
            # Every pass stays listed with its own Undo; keyed on its backup run, a repeat is not added twice. A pass with
            # no Undo record (backup_run None) is listed once per distinct set of languages.
            done_runs = {(r.get("backup_run"), tuple(r.get("added") or [])) for r in entry.registered}
            entry.registered += [dict(r) for r in rec.get("registered") or []
                                 if (r.get("backup_run"), tuple(r.get("added") or [])) not in done_runs]
        elif event == jn.STRING_DONE:
            sid = jn.string_id(rec)
            entry.finished[sid] = dict(rec)
            entry.attempts = {k: v for k, v in entry.attempts.items() if k[:2] != sid}
            # Only a validated value waits for the batch write.
            if rec["outcome"] == OK:
                entry.pending.add(sid)
                # The engine answered again: the transient back-off starts over and its cause no longer applies.
                entry.retries = 0
                entry.cause = None
                entry.cause_code = None
            else:
                entry.pending.discard(sid)
        elif event == jn.ATTEMPT_FAILED:
            akey = (rec["locale"], rec["key"], rec["source_hash"])
            entry.attempts[akey] = entry.attempts.get(akey, 0) + 1
        elif event == jn.BATCH_COMMITTED:
            for key in rec["keys"]:
                entry.pending.discard((rec["locale"], key))
            # A refused write is a final outcome for that string (it is not retried blindly).
            for key, why in (rec.get("refused") or {}).items():
                sid = (rec["locale"], key)
                if sid in entry.finished:
                    entry.finished[sid] = dict(entry.finished[sid], outcome=REFUSED, reason=why)
                entry.pending.discard(sid)
        elif event == jn.GPU_TIME:
            entry.gpu_seconds += rec["seconds"]
            day = _clock.parse(rec["time"]).astimezone(self.clock.now().tzinfo).date().isoformat()
            self.gpu_by_day[day] = self.gpu_by_day.get(day, 0.0) + rec["seconds"]

    def _place(self, job_id: str) -> None:
        """Insert *job_id* after the last job with the same or a lower priority."""
        priority = self.entries[job_id].job["priority"]
        index = 0
        for i, other in enumerate(self.order):
            # Equal priorities keep queue order, so a new job goes behind them.
            if self.entries[other].job["priority"] <= priority:
                index = i + 1
        self.order.insert(index, job_id)

    def record(self, event: str, **fields: object) -> dict:
        """Journal one event, then apply it, so memory never differs from disk."""
        with self._lock:
            rec = self.journal.append(event, **fields)
            self._apply(rec)
        return rec

    # ---- retention -----------------------------------------------------

    def rotate(self, keep_days: int) -> list[str]:
        """Drop jobs that ended more than *keep_days* days ago; returns their ids.

        The journal is rewritten first (atomically) and memory changes only
        after that succeeded, so a failed write loses nothing.
        """
        with self._lock:
            now = self.clock.now()
            oldest = now - timedelta(days=keep_days)
            # updated_at is the job's last event, so a late batch record keeps it longer.
            gone = {job_id for job_id, entry in self.entries.items()
                    if entry.state in st.FINAL_STATES and _clock.parse(entry.updated_at) < oldest}
            # Nothing expired: the file is not touched.
            if not gone:
                return []
            kept = [rec for rec in (_without(r, gone, oldest) for r in self.history) if rec is not None]
            # Replaying an order that lacks the removed jobs can place a later job
            # differently, so the current order is stated once at the end.
            kept.append({"seq": max(int(r.get("seq") or 0) for r in self.history) + 1,
                         "time": _clock.stamp(now), "event": jn.JOB_ORDER, "order": list(self.order)})
            self.journal.rewrite(kept)
            # New objects, not deletions: a reader that holds the old ones is not disturbed.
            self.history = kept
            self.entries = {job_id: e for job_id, e in self.entries.items() if job_id not in gone}
        return sorted(gone)

    # ---- controls (plan 6.9) ------------------------------------------

    def add(self, job: Mapping, *, agent_level: str | None = None) -> JobEntry:
        """Queue a job record; raises ``schema.JobRefused`` when it is not valid or has expired.

        *agent_level* is the agent access level in force for the job's
        project; only an agent job (D36) needs it.
        """
        problems = schema.check_job(job, agent_level=agent_level)
        if not problems and schema.is_expired(job, self.clock.now()):
            problems = ["expires_at: the job expired before it was queued"]
        if problems:
            raise schema.JobRefused(problems)
        # The same job queued twice would run twice.
        if job["job_id"] in self.entries:
            raise QueueError("refused", f"job {job['job_id']} is already queued")
        self.record(jn.JOB_ADDED, job=dict(job))
        return self.entries[job["job_id"]]

    def get(self, job_id: str) -> JobEntry:
        """The entry for *job_id*; ``QueueError("not_found")`` when there is none."""
        entry = self.entries.get(job_id)
        if entry is None:
            raise QueueError("not_found", f"no job {job_id}")
        return entry

    def set_state(self, job_id: str, state: str, reason: str | None = None, **extra: object) -> JobEntry:
        """Move a job to *state* when the move is allowed (``_MOVES``)."""
        # Checked and recorded under one lock: the server thread and the poll thread both move jobs.
        with self._lock:
            entry = self.get(job_id)
            if state not in _MOVES.get(entry.state, frozenset()):
                raise QueueError("refused", f"job {job_id} is {entry.state}; it cannot become {state}")
            self.record(jn.JOB_STATE, job_id=job_id, state=state, reason=reason, **extra)
        return entry

    def pause(self, job_id: str, *, after_language: bool = False) -> JobEntry:
        """Hold a queued or running job (the worker stops at the next string).

        *after_language* (a running translation child only, Activity plan 5.4): the child finishes the language under
        way first (the runner writes ``after-language`` to its pause file).
        """
        return self.set_state(job_id, st.JOB_PAUSED, REASON_AFTER_LANGUAGE if after_language else "owner")

    def force_stop(self, job_id: str) -> JobEntry:
        """Force Stop: hold a RUNNING job as paused (reason ``force_stopped``) so the runner ends its tree now.

        Paused, not stopped: a stopped job is final (no move leaves it), while a force stop only loses the string in
        flight; every finished string stays finished, so Resume carries on from what was written. Refused for a job
        that is not running, so a click on a stale card cannot pause a waiting job under another name.
        """
        # Checked and recorded under one lock, so the job cannot finish between the check and the move.
        with self._lock:
            entry = self.get(job_id)
            if entry.state != st.RUNNING:
                raise QueueError("refused", f"job {job_id} is {entry.state}; only a running job can be force stopped")
            return self.set_state(job_id, st.JOB_PAUSED, FORCE_STOPPED)

    # ---- the held line (Activity plan 5.5) -------------------------------

    def hold_after_close(self) -> list[str]:
        """Pause every job that was running when the helper stopped; returns their ids.

        Called once by the helper as it starts (never by a reader of the journal). ``open`` made such a job queued
        with reason ``resumed``; it becomes paused with reason ``helper_closed`` and the time it was last heard of, so
        the line waits for the one Resume Line click instead of starting a model by itself after a restart or crash.
        """
        held = []
        with self._lock:
            for job_id in list(self.order):
                entry = self.entries[job_id]
                if entry.state == st.QUEUED and entry.reason == "resumed":
                    self.record(jn.JOB_STATE, job_id=job_id, state=st.JOB_PAUSED, reason=HELPER_CLOSED,
                                closed_at=entry.updated_at)
                    held.append(job_id)
        return held

    def line_held(self) -> bool:
        """True while a job waits paused because the helper stopped under it (Resume Line releases it)."""
        # Fix: iterated ``entries`` with no lock, while the status beat thread (service._status_beat) calls this as
        # the tick thread or an HTTP request adds or rotates a job, which raises "dictionary changed size during
        # iteration" and skips that status write. Every other reader and writer of the entries holds this lock.
        with self._lock:
            return any(e.state == st.JOB_PAUSED and e.reason == HELPER_CLOSED for e in self.entries.values())

    def line_snapshot(self) -> tuple[list[JobEntry], list[JobEntry]]:
        """(jobs held by the helper's stop, jobs waiting to run), in run order, read under the queue lock.

        For the status text of a held line: the service used to walk ``order`` and ``entries`` unlocked from the
        status beat thread while the tick thread changed them; one locked snapshot gives it a consistent view.
        """
        with self._lock:
            entries = [e for j in self.order if (e := self.entries.get(j)) is not None]
        held = [e for e in entries if e.state == st.JOB_PAUSED and e.reason == HELPER_CLOSED]
        waiting = [e for e in entries if e.state == st.QUEUED]
        return held, waiting

    def resume_line(self) -> list[str]:
        """Resume Line: make every job the helper's stop paused runnable again, in its place; returns their ids.

        The job keeps its go-ahead (the owner queued it; project rule: pause and resume of a queued job are covered).
        """
        with self._lock:
            ids = [j for j in self.order if self.entries[j].state == st.JOB_PAUSED
                   and self.entries[j].reason == HELPER_CLOSED]
            for job_id in ids:
                self.record(jn.JOB_STATE, job_id=job_id, state=st.QUEUED, reason="owner")
        return ids

    def resume(self, job_id: str) -> JobEntry:
        """Make a paused job runnable again."""
        return self.set_state(job_id, st.QUEUED, "owner")

    def cancel(self, job_id: str) -> JobEntry:
        """End a job; finished strings stay finished."""
        return self.set_state(job_id, st.STOPPED, CANCELED)

    def cancel_if(self, job_id: str, cannot_start: Callable[[JobEntry], bool]) -> JobEntry:
        """Cancel a waiting job only while *cannot_start* still holds for it.

        The check and the cancel share the queue lock, so no other change to the job comes between.
        """
        with self._lock:
            entry = self.get(job_id)
            if entry.state not in (st.QUEUED, st.JOB_PAUSED):
                raise QueueError("refused", f"job {job_id} is {entry.state}; it was not canceled")
            if not cannot_start(entry):
                raise QueueError("refused", f"job {job_id} was not canceled: it is no longer found unable to start")
            return self.cancel(job_id)

    def run_now(self, job_id: str) -> JobEntry:
        """Move a queued or paused job to the front and mark it Run now."""
        # Check and records under one lock, so a cancel cannot land between them and be undone.
        with self._lock:
            entry = self.get(job_id)
            if entry.state not in (st.QUEUED, st.JOB_PAUSED):
                raise QueueError("refused", f"job {job_id} is {entry.state}; Run now needs a queued or paused job")
            self.reorder(job_id, 0)
            # A paused job is resumed by Run now; a queued one only gains the flag.
            self.record(jn.JOB_STATE, job_id=job_id, state=st.QUEUED, reason="run_now", run_now=True)
        return entry

    def set_priority(self, job_id: str, priority: int) -> JobEntry:
        """Change a job's priority and place it again by the priority rule."""
        # Locked: a job ended between the check and the record would damage the journal.
        with self._lock:
            entry = self.get(job_id)
            if not (schema.whole(priority) and priority >= 0):
                raise QueueError("invalid", "priority must be a whole number of 0 or more")
            if entry.state in st.FINAL_STATES:
                raise QueueError("refused", f"job {job_id} has ended")
            self.record(jn.JOB_PRIORITY, job_id=job_id, priority=priority)
        return entry

    def reorder(self, job_id: str, position: int) -> JobEntry:
        """Move a job to *position* in the run order (0 is next; past the end is last)."""
        # Locked: the new order is built from the one in force when it is recorded.
        with self._lock:
            entry = self.get(job_id)
            if job_id not in self.order:
                raise QueueError("refused", f"job {job_id} has ended")
            if not (schema.whole(position) and position >= 0):
                raise QueueError("invalid", "position must be a whole number of 0 or more")
            order = [j for j in self.order if j != job_id]
            order.insert(min(position, len(order)), job_id)
            self.record(jn.JOB_ORDER, order=order)
        return entry

    # ---- worker hooks --------------------------------------------------

    def retry_waiting(self, now: datetime) -> list[str]:
        """Ids of queued jobs still inside their transient back-off at *now* (they are not picked yet)."""
        out = []
        for job_id in self.order:
            entry = self.entries[job_id]
            # Run now skips the back-off: the person asked for a try at once.
            if entry.state == st.QUEUED and entry.retry_at and not entry.run_now \
                    and _clock.parse(entry.retry_at) > now:
                out.append(job_id)
        return out

    def next_job(self, runnable: Iterable[str] | None = None) -> JobEntry | None:
        """The first queued job in run order (optionally only among *runnable* ids)."""
        allowed = None if runnable is None else set(runnable)
        for job_id in self.order:
            entry = self.entries[job_id]
            if entry.state == st.QUEUED and (allowed is None or job_id in allowed):
                return entry
        return None

    def gpu_seconds_on(self, when: datetime) -> float:
        """GPU seconds used on the local calendar day of *when* (the daily cap, plan 6.4)."""
        return self.gpu_by_day.get(when.date().isoformat(), 0.0)

    def gpu_seconds_between(self, start: datetime, stop: datetime) -> float:
        """GPU seconds journaled at or after *start* and before *stop* (the overnight cap, plan 9.3)."""
        return sum(r["seconds"] for r in self.history
                   if r["event"] == jn.GPU_TIME and start <= _clock.parse(r["time"]) < stop)

    def status_rows(self, now: datetime | None = None, current: Mapping | None = None) -> list[dict]:
        """The ``jobs`` rows of the status document, in run order, then ended jobs.

        *now* times the pace (the queue's clock when absent); *current* is the daemon block's current text of the
        strings worker ({job_id, locale, key}), shown as that job's item.
        """
        # Locked so a rotation cannot remove a job halfway through the listing.
        with self._lock:
            return self._status_rows(now or self.clock.now(), current)

    def _status_rows(self, now: datetime, current: Mapping | None) -> list[dict]:
        """The body of ``status_rows``; the caller holds the lock."""
        ended = [j for j in self.entries if j not in self.order]
        rows = []
        for job_id in self.order + ended:
            entry = self.entries[job_id]
            scope = entry.job["scope"]
            done = entry.count(OK)
            failed = entry.count(PARKED) + entry.count(REFUSED)
            rows.append({"job_id": job_id, "project": scope["project"], "locales": list(scope["locales"]),
                         "state": entry.state, "reason": entry.reason, "priority": entry.job["priority"],
                         "window": entry.job["window"], "run_now": entry.run_now,
                         "position": self.order.index(job_id) if job_id in self.order else 0,
                         "done": done, "failed": failed, "parked": entry.count(PARKED),
                         # total is at least what finished, so done + failed never exceeds it.
                         "total": max(entry.total, done + failed),
                         "started_at": entry.started_at, "updated_at": entry.updated_at, "eta": None,
                         # WS25 (D36): an agent job is labeled with its client's name, as given.
                         "agent": agent_label(entry.job),
                         # Additive: languages left out because their file cannot be read, each with its cause code
                         # (duplicate_keys has the Remove Duplicate Texts fix); empty when none.
                         "skipped": [dict(r) for r in entry.skipped],
                         # Additive: files fixed before translating (duplicate texts), each with its backup run.
                         "fixed": [dict(r) for r in entry.fixed],
                         # Additive: registration passes in the project's own language lists, each with its backup run.
                         "registered": [dict(r) for r in entry.registered],
                         # Additive: what last went wrong in plain words (engine cause, failure), or null.
                         "cause": entry.cause,
                         # Additive: the stable code behind the cause (hub.causes.CODES), or null.
                         "cause_code": entry.cause_code,
                         # Additive: after a transient engine failure, when the job tries again (stamp), or null.
                         "retry_at": entry.retry_at,
                         # Additive: transient failures in a row (the back-off doubles with each).
                         "retries": entry.retries,
                         # Additive: the path of the job's newest run log (Open Log), or null before its first run.
                         "log": entry.log,
                         # jobs.v2 (Activity plan 5.2): the job's kind, display label, go-ahead, chain, result and
                         # progress worked out once here for every reader.
                         **v2_fields(entry, done, failed, now, current)})
        return rows


# Style guide 6.2: a pace is shown only after this many finished items and this many seconds of running.
PACE_MIN_ITEMS = 3
PACE_MIN_SECONDS = 10


def pace(done: int, total: int, started_at: str | None, now: datetime) -> dict | None:
    """Items a minute and the expected end of a running job, or None while it is still measuring (style guide 6.2).

    Worked out once, here, for the extension, the browser dashboard and the CLI (Activity plan 5.2), which each
    computed their own before.
    """
    if not started_at or done < PACE_MIN_ITEMS:
        return None
    seconds = (now - _clock.parse(started_at)).total_seconds()
    if seconds < PACE_MIN_SECONDS:
        return None
    per_minute = done * 60.0 / seconds
    left = max(total - done, 0)
    ends = now + timedelta(minutes=left / per_minute) if per_minute > 0 else None
    return {"per_minute": round(per_minute, 1), "ends_at": _clock.stamp(ends) if ends else None}


def row_consent(job: Mapping) -> Mapping | None:
    """The go-ahead a status row reports for *job*; None only while a child job really waits for one.

    Fix: a ``strings`` job (``job.v1``) has no ``consent`` field, so its row reported null and Activity said
    "Waits for your go-ahead" for a job the helper never holds for one (``service.tick`` gates only
    ``CHILD_KINDS``). Its go-ahead is its owner record (D1) or agent record (D36), so that is what the row says:
    the idle switch is ``schedule``, a terminal ``terminal``, a dashboard or extension click ``click``.
    """
    if isinstance(job.get("consent"), Mapping):
        return job["consent"]
    owner = job.get("owner")
    # A child job with no consent stays null: the helper holds it (service.tick).
    if schema.job_kind(job) != schema.KIND_STRINGS or not isinstance(owner, Mapping):
        return None
    if schema.is_agent(owner):
        by = schema.CONSENT_AGENT
    elif job.get("origin") == schema.ORIGIN_IDLE_SWITCH:
        # Queued by the "Translate when the PC is idle" switch, not by a click on this job.
        by = schema.CONSENT_SCHEDULE
    else:
        by = schema.CONSENT_TERMINAL if owner.get("surface") == "cli" else schema.CONSENT_CLICK
    return {"by": by, "at": owner.get("created_at")}


def v2_fields(entry: JobEntry, done: int, failed: int, now: datetime, current: Mapping | None) -> dict:
    """The fields ``jobs.v2`` adds to a job row (``docs/contracts/jobs.v2.md``)."""
    job = entry.job
    kind = schema.job_kind(job)
    consent = row_consent(job)
    live = entry.progress
    if kind == schema.KIND_STRINGS:
        # The in-process worker: its counts are the finished texts; its item is the daemon's current text.
        p_done, p_total = done + failed, max(entry.total, done + failed)
        here = current if current and current.get("job_id") == entry.job_id else None
        item = {"locale": here.get("locale"), "key": here.get("key")} if here else None
    else:
        # A child job reports its own progress lines (Contract C-A); none yet is 0 of an unknown total.
        p_done, p_total = int(live.get("done") or 0), int(live.get("total") or 0)
        item = dict(live["item"]) if isinstance(live.get("item"), Mapping) else None
    running = entry.state == st.RUNNING
    return {"kind": kind, "label": job.get("label"), "chain": job.get("chain"),
            "consent": {"by": consent.get("by"), "at": consent.get("at")} if consent else None,
            # "unwritten" is the runner's own bookkeeping for the next part; no reader of the status needs it.
            "result": {k: v for k, v in entry.result.items() if k != "unwritten"} if entry.result else None,
            "progress": {"done": p_done, "total": p_total, "item": item,
                         # A pace only while running and measured; a child that counts words reports its own.
                         "pace": (dict(live["pace"]) if isinstance(live.get("pace"), Mapping) else
                                  pace(p_done, p_total, entry.started_at, now)) if running else None}}


def agent_label(job: Mapping) -> str | None:
    """The client name of an agent job (shown on the jobs page and in toasts); None for an owner job."""
    owner = job.get("owner")
    if not schema.is_agent(owner):
        return None
    return str(owner.get("client") or "agent")


def _without(rec: Mapping, gone: set[str], oldest: datetime) -> dict | None:
    """*rec* with every trace of the *gone* jobs removed, or None when nothing is left of it."""
    event = rec["event"]
    # job_added carries the id inside the job record; every other job event beside it.
    job_id = rec["job"]["job_id"] if event == jn.JOB_ADDED else rec.get("job_id")
    if job_id in gone:
        return None
    # A torn-tail note belongs to no job; it ages out by its own time.
    if event == jn.TORN_TAIL and _clock.parse(rec["time"]) < oldest:
        return None
    # An order names several jobs: only the removed ones leave it.
    if event == jn.JOB_ORDER:
        order = [j for j in rec["order"] if j not in gone]
        return dict(rec, order=order) if order else None
    return dict(rec)
