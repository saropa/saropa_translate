"""The daemon status document ``jobs.v2`` (WS11 task 1, hub plan 6.8; Activity plan 5.2).

``jobs.v2`` is ``jobs.v1`` with more fields on each job row (``kind``, ``label``, ``consent``, ``chain``,
``result``, ``progress``); ``docs/contracts/jobs.v2.md`` is the contract. Readers accept both schemas.

WS08 proposed ``jobs.v1`` for its Jobs and alerts page
(``hub.report.ops_views``). WS11 confirms that shape and adds one
``daemon`` block with the plan 6.8 fields the page and the WS13 status bar
need; ``ops_views.check_jobs`` ignores the extra block, so every document
built here also passes WS08's check (tested).

Shape::

    {"schema": "jobs.v1", "generated_at": "<stamp>",
     "daemon": {"state": "idle" | "waiting" | "translating" | "paused" | "error",
                "reason": null | "<reason code>", "reason_params": {},
                "wait": null | {"ends": "<WAIT_ENDS code>", "reason": "<reason code>", "job_id", "text"?},
                "current": null | {"job_id", "project", "locale", "key"},
                "model": null | "<tag>", "vram_bytes": null | int,
                "last_error": null | "<code>"},
     "jobs": [{"job_id", "project", "locales", "state", "priority", "window", "position",
               "done", "failed", "parked", "total", "started_at", "updated_at", "eta",
               "skipped": [{"locale", "resource", "file", "code", "detail", "key"?}],
               "fixed": [{"file", "locale", "collapsed", "removed", "meta_removed", "backup_run"}],
               "registered": [{"files", "added", "backup_run", "refused"}]}],
     "alerts": [{"time", "severity", "code", "params", "text"}]}

``reason`` is a code from ``REASONS`` (the blocking signal, plan 6.5 order);
the page shows ``t("daemon.reason.<code>", **reason_params)`` so the status
file holds no language. ``wait`` says what ends a wait (``waits.py``); a
helper from before it writes no such key, so readers must allow its absence,
and an older reader ignores it. ``wait.text`` (additive) is the same wait in plain words with the numbers and
what ends it; ``daemon.reason_text`` carries the reason's numbers ("7.99 GB free, needs 8.0 GB"). ``state`` values follow the WS13 status bar states.
A job row's ``skipped`` (additive, absent from an older helper) names the languages its
last count left out because their file cannot be read; the rest of the job runs.
``fixed`` (additive) lists the files the job fixed before translating (duplicate texts). ``registered`` (additive)
lists the passes that added the job's languages to the project's own language lists, each with its backup run.
Also additive on a job row: ``cause`` (what last went wrong, plain text), ``cause_code`` (its stable code from
``hub.causes.CODES``, or null, which the dashboard words in plain words), ``retry_at`` (stamp: when a job
waiting out an engine failure tries again), ``retries`` (failures in a row) and ``log`` (the path of the
job's newest run log, for Open Log). While the next job waits out that back-off the daemon block is
``waiting`` with reason ``retry`` and ``reason_params`` ``{cause, retry_at, seconds, job_id}``.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime

from hub.report.ops_views import ALERT_SEVERITIES, JOB_STATES, JOBS_SCHEMA, check_jobs

from . import clock

SCHEMA = JOBS_SCHEMA
# Daemon states (plan 6.8 status bar: idle, waiting with the blocking signal,
# translating n of m, paused, error).
IDLE = "idle"
WAITING = "waiting"
TRANSLATING = "translating"
PAUSED = "paused"
ERROR = "error"
DAEMON_STATES = (IDLE, WAITING, TRANSLATING, PAUSED, ERROR)
# Reason codes, one per admission signal or schedule rule (plan 6.4, 6.5, 9.4).
# Ordered as the plan 6.5 preemption order; admission.py reports in this order.
REASONS = (
    "owner_record",       # no valid owner record (D1): never runs
    "engine",             # no translation engine is available (C7, WS10)
    "signals",            # this PC's signals cannot be read (not Windows, or every reader failed)
    "gpu_lock",           # another Saropa tool holds the GPU lock (Local\\saropa-gpu-llm)
    "fullscreen",         # fullscreen app, game or presentation
    "user_input",         # user not idle long enough, or input while running
    "vram",               # not enough free VRAM for the model
    "gpu_busy",           # another program uses the GPU
    "ram",                # not enough free RAM
    "cpu",                # other processes use the CPU
    "busy_process",       # a build, test or publish is running
    "repo_state",         # merge, rebase, index lock or codegen in the project
    "power",              # on battery
    "daily_cap",          # the daily GPU-hours cap is used up
    "window",             # outside the job's run window
    "night_cap",          # the overnight GPU-hours cap is used up
    "backoff",            # waiting after repeated yields (plan 6.5)
    "expired",            # the job's owner record expired
    # Not an admission rule: the engine failed for a reason that is not the text's (timeout, server down) and the
    # job waits out its back-off; reason_params carry the cause text, retry_at and seconds. Additive (an older
    # reader shows the catalog text or the code).
    "retry",
    # Activity plan 5.5: jobs that were running when the helper stopped wait paused, and the line with them, until
    # the person clicks Resume Line. Additive.
    "line_held",
    # Activity plan 5.7: the next job has no go-ahead yet (queued by an agent); it waits for Allow This Run. Additive.
    "consent",
)
# What ends a wait (``daemon.wait.ends``, judged in ``waits.py``).
ENDS_SELF = "self"                  # the job starts once the condition is gone
ENDS_RUN_NOW = "self_or_run_now"    # the same, and Run now skips it
ENDS_CANCEL = "cancel_job"          # the job can never start (no valid owner record, or expired)
ENDS_AGENT_ACCESS = "agent_access"  # an agent job refused under the access level in force now
ENDS_ENGINE = "set_up_engine"       # the helper was built without an engine
ENDS_READING = "fix_reading"        # a reading of this PC keeps failing
ENDS_MEMORY_NEVER = "memory_never"  # the PC has less memory than the job needs
ENDS_MEMORY_LONG = "memory_long"    # free memory has stayed short for a long time
ENDS_GIT_LOCK = "git_lock"          # a git index.lock has stayed for a long time
WAIT_ENDS = (ENDS_SELF, ENDS_RUN_NOW, ENDS_CANCEL, ENDS_AGENT_ACCESS, ENDS_ENGINE, ENDS_READING,
             ENDS_MEMORY_NEVER, ENDS_MEMORY_LONG, ENDS_GIT_LOCK)
# Job states, confirmed from WS08's proposal: one place for both workstreams.
QUEUED, RUNNING, JOB_PAUSED, DONE, FAILED, STOPPED = JOB_STATES
# States a job never leaves.
FINAL_STATES = frozenset({DONE, FAILED, STOPPED})


def _count(value: object) -> bool:
    """A whole number of 0 or more (JSON true is not a count)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def daemon_block(state: str = IDLE, *, reason: str | None = None, reason_params: Mapping | None = None,
                 current: Mapping | None = None, model: str | None = None,
                 vram_bytes: int | None = None, last_error: str | None = None,
                 wait: Mapping | None = None) -> dict:
    """The ``daemon`` block; values are checked by ``check_status``."""
    return {"state": state, "reason": reason, "reason_params": dict(reason_params or {}),
            "wait": dict(wait) if wait else None,
            "current": dict(current) if current else None, "model": model,
            "vram_bytes": vram_bytes, "last_error": last_error}


def build(now: datetime, daemon: Mapping, jobs: Iterable[Mapping], alerts: Iterable[Mapping] = (),
          memory: Mapping | None = None) -> dict:
    """A ``jobs.v2`` document from the daemon block, the job rows and the alerts.

    *memory* is the translation memory service's block (``hub.memory.tm_process``:
    state, reason, queued, replayed); added only when the daemon manages the
    service, so documents without it keep their old shape.
    """
    doc = {"schema": SCHEMA, "generated_at": clock.stamp(now), "daemon": dict(daemon),
           "jobs": [dict(j) for j in jobs], "alerts": [dict(a) for a in alerts]}
    if memory is not None:
        doc["memory"] = dict(memory)
    return doc


def check_status(doc: object) -> list[str]:
    """Every problem of a daemon ``jobs.v2`` document: WS08's check, the daemon block and the v2 job fields."""
    problems = check_jobs(doc)
    # check_jobs already reported a non-object; nothing more to look at.
    if not isinstance(doc, Mapping):
        return problems
    block = doc.get("daemon")
    if not isinstance(block, Mapping):
        return problems + ["daemon: must be an object"]
    if block.get("state") not in DAEMON_STATES:
        problems.append(f"daemon.state: must be one of {', '.join(DAEMON_STATES)}")
    reason = block.get("reason")
    if reason is not None and reason not in REASONS:
        problems.append(f"daemon.reason: unknown reason {reason!r}")
    # Waiting without a reason is the status bar's "waiting: ?" case the plan rules out.
    if block.get("state") == WAITING and reason is None:
        problems.append("daemon.reason: required while waiting (plan 6.8 names the blocking signal)")
    # Absent or null is allowed (an older helper, or nothing waiting); a present one must be readable.
    wait = block.get("wait")
    if wait is not None and not (isinstance(wait, Mapping) and wait.get("ends") in WAIT_ENDS
                                 and wait.get("reason") in REASONS and isinstance(wait.get("job_id"), str)):
        problems.append("daemon.wait: must be null or {ends, reason, job_id}")
    current = block.get("current")
    if current is not None and not (isinstance(current, Mapping)
                                    and all(isinstance(current.get(k), str)
                                            for k in ("job_id", "project", "locale"))):
        problems.append("daemon.current: must be null or {job_id, project, locale, key}")
    if block.get("vram_bytes") is not None and not _count(block.get("vram_bytes")):
        problems.append("daemon.vram_bytes: must be null or a whole number")
    for i, job in enumerate(doc.get("jobs") or []):
        # The daemon adds parked and position; both are counts when present.
        if isinstance(job, Mapping) and not all(_count(job.get(k, 0)) for k in ("parked", "position")):
            problems.append(f"jobs[{i}]: parked and position must be whole numbers")
    for i, job in enumerate(doc.get("jobs") or []):
        # jobs.v2 rows: a progress block of counts, when present (a jobs.v1 row has none).
        progress = job.get("progress") if isinstance(job, Mapping) else None
        if progress is not None and not (isinstance(progress, Mapping)
                                         and _count(progress.get("done")) and _count(progress.get("total"))):
            problems.append(f"jobs[{i}].progress: must be null or {{done, total, item, pace}} with whole numbers")
    # The translation memory block (additive): absent or an object whose state names what it is doing.
    memory = doc.get("memory")
    if memory is not None and not (isinstance(memory, Mapping) and isinstance(memory.get("state"), str)
                                   and _count(memory.get("queued", 0))):
        problems.append("memory: must be null or {state, reason, queued, replayed}")
    for i, alert in enumerate(doc.get("alerts") or []):
        if isinstance(alert, Mapping) and alert.get("severity") in ALERT_SEVERITIES \
                and not isinstance(alert.get("code"), str):
            problems.append(f"alerts[{i}].code: must name the alert")
    return problems
