"""Run one job string by string with checkpoints (WS11 task 2, plan 6.5-6.6).

The worker is the only code that moves a job through its strings. It takes
its engine, its catalog write and its yield check as callables, so the
cloud tests drive it with fakes; the real ones are C7 (``hub.engines``,
WS10) and C6 (``hub.write.commit_value``, WS09).

Per string:

1. Ask *should_yield*; a reason stops the job at once (it goes back to
   queued with that reason, nothing in flight is lost).
2. Check the job's limits (``max_strings``, ``max_gpu_hours``).
3. Translate. An ``ok`` value is journaled with the value before anything
   else happens, so a crash after this point never needs the model again.
   An ``invalid`` value is an attempt; after ``max_attempts`` consecutive
   attempts the string is parked. A ``transient`` outcome (timeout, server
   down) is not an attempt (C7): the job yields and retries later.
4. Every ``batch_size`` strings or ``batch_seconds`` seconds, write the
   batch's values through *commit* and journal the batch.

On resume, values journaled as ``ok`` but not yet written are written first,
without translating them again.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from . import journal as jn
from . import queue as q
from . import status as st

# Plan 6.6: a batch is at most 20 strings or 60 seconds.
BATCH_SIZE = 20
BATCH_SECONDS = 60.0
# Engine outcome kinds.
OUT_OK = "ok"
OUT_INVALID = "invalid"
OUT_TRANSIENT = "transient"
OUT_STALLED = "stalled"   # no tokens for 30 s or output over 4x the source (plan 6.7): park, continue
# Worker results.
YIELDED = "yielded"


@dataclass(frozen=True)
class Item:
    """One string to translate for a job.

    Fields:
        locale: target locale.
        key: the string key.
        source: the English text.
        source_hash: hash of the English (resume skips a string whose hash did not change).
        context_hash: hash of the context (description, glossary) sent with it.
    """

    locale: str
    key: str
    source: str
    source_hash: str
    context_hash: str


@dataclass(frozen=True)
class Outcome:
    """What the engine returned for one string.

    Fields:
        kind: ``ok``, ``invalid``, ``transient`` or ``stalled``.
        value: the validated value (``ok`` only).
        finding: the check id that failed (``invalid``) or the reason (others).
    """

    kind: str
    value: str | None = None
    finding: str | None = None


@dataclass(frozen=True)
class RunResult:
    """How a worker run ended: the job's state and the reason."""

    state: str
    reason: str | None


# Callable shapes, named for the docs of run_job.
Translate = Callable[[Mapping, Item], Outcome]
# commit(job, locale, {key: value}) -> {key: refusal reason} for refused values (empty when all written).
Commit = Callable[[Mapping, str, Mapping[str, str]], Mapping[str, str]]
ShouldYield = Callable[[], "str | None"]


def run_job(queue: q.JobQueue, job_id: str, items: Iterable[Item], translate: Translate, commit: Commit,
            should_yield: ShouldYield, *, batch_size: int = BATCH_SIZE,
            batch_seconds: float = BATCH_SECONDS, limits_source: Callable[[], Mapping] | None = None,
            on_string: Callable[[q.JobEntry], None] | None = None) -> RunResult:
    """Run *job_id* over *items* until it ends, yields or hits a limit; see the module doc.

    *limits_source*, when given, is read at the start and after every batch
    (task 7: a changed setting takes effect on the next batch); otherwise the
    job's own limits apply. *on_string* is called after each finished string
    (progress alerts).
    """
    entry = queue.get(job_id)
    job = entry.job
    clock = queue.clock
    items = list(items)
    queue.set_state(job_id, st.RUNNING, entry.reason if entry.reason == "run_now" else None)
    # The total is journaled once per run so the status shows "n of m".
    if entry.total != len(items):
        queue.record(jn.JOB_TOTAL, job_id=job_id, total=len(items))
    _flush(queue, entry, commit)
    limits = dict(limits_source()) if limits_source else job["limits"]
    batch: list[tuple[str, str]] = []
    batch_start = clock.now()

    def end(state: str, reason: str | None) -> RunResult:
        """Write the open batch, then move the job to its end state."""
        _flush(queue, entry, commit)
        # A pause or cancel from the owner already set the state; keep it.
        if entry.state == st.RUNNING:
            try:
                queue.set_state(job_id, state, reason)
            except q.QueueError:
                # Fix: a pause or cancel from the server thread after the check raised out of the run.
                pass
        return RunResult(entry.state, entry.reason)

    for item in items:
        # Already finished with this exact English and context: skip (resume).
        if entry.is_finished(item.locale, item.key, item.source_hash, item.context_hash):
            continue
        while True:
            # The owner paused or canceled through the API since the last string.
            if entry.state != st.RUNNING:
                return end(entry.state, entry.reason)
            reason = should_yield()
            if reason:
                return end(st.QUEUED, reason)
            limit = _limit_hit(entry, limits)
            if limit:
                return end(st.STOPPED, limit)
            started = clock.now()
            outcome = translate(job, item)
            seconds = max(0.0, (clock.now() - started).total_seconds())
            # GPU time is journaled per string so the daily cap survives a crash.
            if seconds:
                queue.record(jn.GPU_TIME, job_id=job_id, seconds=seconds)
            if outcome.kind == OUT_OK:
                queue.record(jn.STRING_DONE, job_id=job_id, locale=item.locale, key=item.key,
                              source_hash=item.source_hash, context_hash=item.context_hash,
                              outcome=q.OK, value=outcome.value)
                batch.append((item.locale, item.key))
                break
            if outcome.kind == OUT_TRANSIENT:
                # Not an attempt (C7): yield and retry this string later.
                return end(st.QUEUED, "transient")
            if outcome.kind == OUT_STALLED:
                queue.record(jn.STRING_DONE, job_id=job_id, locale=item.locale, key=item.key,
                              source_hash=item.source_hash, context_hash=item.context_hash,
                              outcome=q.PARKED, reason=outcome.finding or "stalled")
                break
            # invalid: one attempt; park after max_attempts in a row.
            queue.record(jn.ATTEMPT_FAILED, job_id=job_id, locale=item.locale, key=item.key,
                          source_hash=item.source_hash, finding=outcome.finding)
            if entry.attempts.get((item.locale, item.key, item.source_hash), 0) >= limits["max_attempts"]:
                queue.record(jn.STRING_DONE, job_id=job_id, locale=item.locale, key=item.key,
                              source_hash=item.source_hash, context_hash=item.context_hash,
                              outcome=q.PARKED, reason=f"max_attempts:{outcome.finding}")
                break
        if on_string is not None:
            on_string(entry)
        # Batch boundary: size or age (plan 6.6).
        if len(batch) >= batch_size or (clock.now() - batch_start).total_seconds() >= batch_seconds:
            _flush(queue, entry, commit)
            batch = []
            batch_start = clock.now()
            # Settings changed since the last batch apply from here on.
            if limits_source:
                limits = dict(limits_source())
    return end(st.DONE, None)


def _limit_hit(entry: q.JobEntry, limits: Mapping) -> str | None:
    """The limit that stops the job before its next string, or None."""
    strings = limits.get("max_strings")
    # Parked and refused strings used model time too, so they count.
    if strings is not None and len(entry.finished) >= strings:
        return q.LIMIT_STRINGS
    hours = limits.get("max_gpu_hours")
    if hours is not None and entry.gpu_seconds >= hours * 3600:
        return q.LIMIT_HOURS
    return None


def _flush(queue: q.JobQueue, entry: q.JobEntry, commit: Commit) -> None:
    """Write every pending value, one call per locale, and journal each batch."""
    by_locale: dict[str, dict[str, str]] = {}
    for locale, key in sorted(entry.pending):
        rec = entry.finished[(locale, key)]
        by_locale.setdefault(locale, {})[key] = rec["value"]
    for locale, values in by_locale.items():
        refused = dict(commit(entry.job, locale, values) or {})
        queue.record(jn.BATCH_COMMITTED, job_id=entry.job_id, locale=locale,
                      keys=sorted(values), refused=refused)


