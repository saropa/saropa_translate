"""The running daemon: lock, queue, signals, admission, runs, alerts, logs and the live server (WS11).

``Service`` ties the pieces together for ``translate.py daemon serve``:

* the instance lock (task 5): a second daemon is refused;
* the job queue from ``<hub>/daemon/journal.jsonl`` (plan 6.6), rotated once a
  day: jobs that ended before the log retention leave it;
* the live server on loopback with a fresh session token (task 8) and the
  session file ``<hub>/daemon/session.json`` (port and token), readable by
  the current user only;
* ``status.json`` (plan 6.8), rewritten every poll;
* the poll loop (``tick``, every ``POLL_SECONDS``): reload the settings
  (task 7), read the signals (task 4), and when the first runnable job is
  admitted (task 3), run it (task 2) under the GPU lock and keep-awake
  (task 6), with alerts and log records (task 7); when an overnight window
  closes, write the morning summary.

What a run needs from WS10 (the C7 engine) and WS09 (the catalog write) is
passed in as ``RunParts`` (``hub.translate.jobs.make_run_parts``, which
``translate.py daemon serve`` passes). A service built without them (tests
of other parts) keeps a queued job waiting with the reason ``engine``, and
no model is ever started here. When a job stops running, for any reason,
``RunParts.end`` is called so the job's model is unloaded.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import data_paths
import log_layout

from . import admission as adm
from . import alerts as al
from . import clock as _clock
from . import idle_jobs, job_inputs, locks, logs, runner, schema, worker
from . import journal as jn
from . import queue as q
from . import scheduler as sch
from . import server as srv
from . import settings as cfg
from . import signals as sg
from . import status as st
from . import waits

# Why a running idle-switch job gave way to a run someone queued; not an admission signal, so no back-off.
YIELD_OWNER_JOB = "owner_job"
# Why a running idle-switch job was canceled mid-run: the owner's project choices no longer cover it.
STOP_UNCOVERED = "idle_uncovered"
POLL_SECONDS = 2.0   # plan 6.5: signals are polled every 2 s while running
# How often ``status.json`` is rewritten while a job runs. A tick that runs a job spans the whole job, so the
# file otherwise kept what it said when the job started (idle or waiting) for hours.
STATUS_SECONDS = 30.0
# How often the translation memory service's health is asked (tm_hub_wiring plan, step 4).
MEMORY_CHECK_SECONDS = 30.0
FOLDER = "daemon"
JOURNAL = "journal.jsonl"
SESSION = "session.json"
STATUS = "status.json"
# The morning summary goes under the tool's reports folder (plan 9.4); data_paths moves it out of a
# bundled copy.
NIGHTLY = data_paths.reports_dir() / "nightly"
# The name part of a job's run log: <project>/reports/<day>/<stamp>_helper_translate.log (log_layout).
JOB_LOG_WHAT = "helper_translate"
# Kinds whose child does not take the GPU lock itself, so the helper takes it for them (Activity plan 5.3). Compare
# Models, the speed test and trials take it in the child (bench/gpu.py), and a second holder would wait on itself.
GPU_CHILD_KINDS = frozenset({schema.KIND_TRANSLATE, schema.KIND_REDO, schema.KIND_ADAPT})
# Python logging for the helper: ``translate.py daemon serve`` sends it to stderr, which the extension keeps in
# the hub's dated helper log, so a failure is never only in the JSON daemon log.
_log = logging.getLogger("saropa.daemon")


def error_fields(exc: BaseException) -> dict:
    """The daemon log fields of a failure: its type, its message and the redacted traceback.

    Fix (owner: "nothing for me to inspect"): failures were logged as the type name alone, so a job that failed
    said "KeyError" and nothing else.
    """
    from hub.keystore.redaction import format_exception, redact  # noqa: PLC0415 - WS20 redaction, loaded on use

    return {"error": type(exc).__name__, "message": redact(str(exc)), "traceback": format_exception(exc)}


def cause_of(exc: BaseException) -> str:
    """One plain line for a job's cause: an agent refusal in the owner's words, else ``Type: message``."""
    from hub.engines.gate import NoGoAhead, agent_variables  # noqa: PLC0415 - loaded on use
    from hub.keystore.redaction import redact  # noqa: PLC0415

    found = agent_variables(os.environ) if isinstance(exc, NoGoAhead) else []
    # The helper's own environment carries an agent variable: say which and what to do (the gate stays shut).
    if found:
        return schema.agent_refusal(found)
    return redact(f"{type(exc).__name__}: {exc}")


def cause_code_of(exc: BaseException) -> str | None:
    """The stable cause code of *exc* (``hub.causes.CODES``), or None when it has no known cause.

    Why: the job's ``cause`` is the error's own line ("OSError: [Errno 28] ..."), which the dashboard can only
    show as it is. The code lets the dashboard say the cause in plain words with what to do, the way the
    editor's run bar does (bugs: run failure causes, remaining gaps).
    """
    from hub import causes  # noqa: PLC0415 - loaded on use; classifying must never fail the daemon

    try:
        code = causes.classify(exc).code
    except Exception as classifier_exc:  # noqa: BLE001 - a classifier fault must not hide the failure it describes
        # The classifier's own fault is logged (was silent) while the job keeps the original error's line.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note("service cause_code classifier", classifier_exc)
        return None
    return None if code == causes.UNKNOWN else code


def daemon_folder(hub_root: Path) -> Path:
    """``<hub>/daemon``: journal, session, status and lock files."""
    return Path(hub_root) / FOLDER


def write_private(path: Path, text: str) -> None:
    """Write *text* readable by the current user only, replacing any old file atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    # 0o600 on POSIX; on Windows the per-user app data folder already limits access (LOCAL-VERIFY).
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def read_session(hub_root: Path) -> dict | None:
    """The running daemon's session file, or None when no daemon wrote one."""
    path = daemon_folder(hub_root) / SESSION
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) and data.get("schema") == "daemon-session.v1" else None


@dataclass(frozen=True)
class RunParts:
    """What a run needs from other workstreams.

    Fields:
        translate: the C7 engine call (WS10), as ``worker.Translate``.
        commit: the catalog write (WS09 ``commit_value``), as ``worker.Commit``.
        items: the strings a job translates now (``levels_jobs.items_for`` over fresh rows).
        model_vram_bytes: the model's VRAM need, when measured (plan 5.4).
        end: called with the job id whenever a job stops running (done,
            yielded, failed): the engine unloads the job's model (plan 5.6).
        skipped: called with the job id after ``items``: the languages that count left out because their
            file cannot be read (``hub.causes.skipped_rows`` rows), so the job's status names them.
        fixed: called with the job id after ``items``: the language files that count fixed before
            translating (duplicate texts; ``hub.write.duplicate_keys.fixed_rows``), for the status and Undo.
        registered: called with the job id after ``items``: the registration passes that count made in the project's
            own language lists (``hub.write.locale_register.row`` rows, each with its backup run), for the status and Undo.
    """

    translate: worker.Translate
    commit: worker.Commit
    items: Callable[[Mapping], list]
    model_vram_bytes: int | None = None
    end: Callable[[str], None] | None = None
    skipped: Callable[[str], list] | None = None
    fixed: Callable[[str], list] | None = None
    registered: Callable[[str], list] | None = None


class Service:
    """One daemon process; ``start`` serves, ``tick`` is one poll, ``stop`` ends it."""

    def __init__(self, hub_root: Path, *, clock: _clock.Clock | None = None, make_backend: Callable | None = None,
                 port: int = srv.DEFAULT_PORT, signals: sg.Signals | None = None, parts: RunParts | None = None,
                 settings_loader: Callable[[], cfg.DaemonSettings] | None = None, keep_awake=None,
                 gpu_lock: locks.GpuLock | None = None, nightly: Path = NIGHTLY,
                 child_runner: runner.ChildRunner | None = None, tm_launcher=None):
        """Open the queue; the lock and the server are taken in ``start``.

        *child_runner* runs the jobs of every kind but ``strings`` (Activity plan Step 3); tests pass one with a fake
        process.

        *tm_launcher* (``hub.memory.tm_process.TmLauncher``) runs the translation memory service with the daemon
        (tm_hub_wiring plan, step 4); None (tests of other parts) leaves the memory alone.
        """
        self.hub_root = Path(hub_root)
        self.clock = clock or _clock.SystemClock()
        self.folder = daemon_folder(self.hub_root)
        self.queue = q.JobQueue.open(self.folder / JOURNAL, self.clock)
        self.session = srv.Session(self.clock)
        self.port = port
        self.signals = signals
        self.parts = parts
        self.load_settings = settings_loader or (lambda: cfg.load(self.hub_root))
        self.settings = self.load_settings()
        self.history = sg.SignalHistory()
        self.backoff = adm.YieldBackoff()
        # Since when each blocking condition has held, for daemon.wait.
        self.waits = waits.WaitTracker()
        # The job at the head of the line that waits, and its reason in plain words with numbers (job rows show it).
        self._row_reason: tuple[str | None, str | None] = (None, None)
        # Whether Run Now would start each queued job, as judged at the last poll; absent means not judged.
        self._run_now: dict[str, bool] = {}
        # The head job while it cannot start and clicks may go ahead of it; None otherwise.
        self._blocked_head: str | None = None
        # Ended jobs whose agent request has been told how they ended.
        self._settled: set[str] = set()
        # Seconds between rewrites of status.json while a job runs (tests set a small one).
        self.status_seconds = STATUS_SECONDS
        # When a wait that goes on is due another line in the logs (every minute, with the numbers so far).
        self.beat = waits.Heartbeat()
        # True from taking the GPU lock until this helper lets go of it (``_release_gpu``).
        self._gpu_held = False
        self.alerter = al.Alerter(self.settings.alerts)
        self.log = logs.DaemonLog(self.hub_root, self.clock, self.settings.logs)
        self.awake = sch.KeepAwakeGuard(keep_awake or sch.FakeKeepAwake())
        # The holder record sits in this helper's own folder, so a waiting tool reads the one this helper wrote.
        self.gpu = gpu_lock or locks.GpuLock(folder=self.folder)
        self.nightly = Path(nightly)
        self.children = child_runner or runner.ChildRunner(self.queue, pause_folder=self.folder / "pause")
        self.daemon_state = st.daemon_block(st.IDLE)
        self.alerts: list[dict] = []
        self.instance: locks.InstanceLock | None = None
        self._make_backend = make_backend
        self.server: srv.LiveServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._window: tuple[datetime, datetime] | None = None
        self._pruned_on = None
        self.tm = tm_launcher
        # When the memory block was last refreshed (each refresh is one loopback call).
        self._tm_checked: datetime | None = None

    # ---- status --------------------------------------------------------

    def status(self) -> dict:
        """The current ``jobs.v2`` document.

        Fix: this took the poll lock, which ``tick`` holds for a whole run, so no status request was
        answered while a job translated and readers took the helper for stopped. No lock is needed: the
        daemon block is replaced whole, the slice copies the alerts and the queue locks its own rows.
        """
        now = self.clock.now()
        # The strings worker's current text is the item of its job row (jobs.v2 progress).
        current = self.daemon_state.get("current") if isinstance(self.daemon_state, Mapping) else None
        rows = self.queue.status_rows(now, current)
        held_text = self._line_held_text() if self.queue.line_held() else None
        waiting_id, waiting_text = self._row_reason
        for row in rows:
            # Every row says why it is not running, with the numbers (was the bare code: "ram").
            text = None
            if row["state"] == st.JOB_PAUSED and row["reason"] == q.HELPER_CLOSED:
                text = held_text
            elif row["state"] == st.QUEUED and row["job_id"] == waiting_id:
                text = waiting_text
            row["reason_text"] = text
        self._add_run_order(rows, now)
        return st.build(now, self.daemon_state, rows, self.alerts[-50:],
                        memory=self.tm.block if self.tm is not None else None)

    def _add_run_order(self, rows: list, now) -> None:
        """Say on each waiting row when it will really run, and whether Run Now clears its wait.

        ``run_order`` is the line with only the queued places rearranged: the clicks that pass a blocked head come
        first, jobs waiting out a back-off last. A paused row keeps its place. ``goes_ahead`` marks the passing
        clicks. ``run_now_helps`` is False where Run Now would not start the job, None where not judged.
        """
        line = [r for r in rows if r["state"] not in st.FINAL_STATES and r["state"] != st.RUNNING]
        queued = [r["job_id"] for r in line if r["state"] == st.QUEUED]
        backing_off = self.queue.retry_waiting(now)
        head = self._blocked_head
        jumpers = [e.job_id for e in self._jumpers(head, backing_off)] if head in queued else []
        ordered = jumpers + [j for j in queued if j not in jumpers and j not in backing_off] \
            + [j for j in queued if j in backing_off and j not in jumpers]
        slots = iter(ordered)
        order = {}
        for place, row in enumerate(line):
            # A paused row holds its own place; every queued place takes the next job in run order.
            order[next(slots) if row["state"] == st.QUEUED else row["job_id"]] = place
        for row in rows:
            job_id = row["job_id"]
            row["run_order"] = order.get(job_id)
            row["goes_ahead"] = job_id in jumpers
            row["run_now_helps"] = self._run_now.get(job_id) if row["state"] == st.QUEUED else None

    def write_status(self) -> Path:
        """Rewrite ``status.json`` (plan 6.8)."""
        path = self.folder / STATUS
        write_private(path, json.dumps(self.status(), ensure_ascii=False, indent=2) + "\n")
        return path

    @contextlib.contextmanager
    def _status_beat(self):
        """Rewrite ``status.json`` every ``status_seconds`` while the block runs (a job).

        Fix: ``write_status`` ran only when a tick ended, and a tick that runs a job lasts the whole job, so
        ``daemon status`` showed the file from the moment the job started (hours old, "idle" or "waiting")
        while the helper was translating. The thread only reads the live document and writes the file; the
        tick itself writes nothing until the job is over, so two writers never overlap.
        """
        stop = threading.Event()

        def beat() -> None:
            """Write the file each interval until stopped; a failed write is logged and the beat goes on."""
            while not stop.wait(self.status_seconds):
                try:
                    self.write_status()
                except Exception as exc:  # noqa: BLE001 - a status write must never end the job it reports on
                    self.report("warning", "status_write", exc)

        thread = threading.Thread(target=beat, name="daemon-status", daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            # Joined before the tick writes its own copy, so the temporary file is never shared.
            thread.join(timeout=5)

    def _alert(self, record: dict | None) -> None:
        """Keep an alert for the page and log it."""
        if record is None:
            return
        self.alerts.append(record)
        self.log.log("warning" if record["severity"] != "info" else "info", "alert",
                     code=record["code"], params=record["params"], toast=record["toast"])

    def report(self, level: str, event: str, exc: BaseException, **fields: object) -> None:
        """Log a failure with its message and traceback to the daemon log AND to stderr (the helper log)."""
        detail = error_fields(exc)
        self.log.log(level, event, **fields, **detail)
        # stderr goes to the extension's dated helper log; the traceback there is the same redacted text.
        _log.log(logging.ERROR if level == "error" else logging.WARNING, "%s %s: %s: %s\n%s", event,
                 " ".join(f"{k}={v}" for k, v in fields.items()), detail["error"], detail["message"],
                 detail["traceback"])

    def _set(self, state: str, reason: str | None = None, params: Mapping | None = None,
             wait: Mapping | None = None, current: Mapping | None = None) -> dict:
        """Set the daemon block with the reason's text from the catalog.

        Fix: *params* is one mapping, not keyword arguments. The fullscreen and
        repo_state readings are named ``state``, which collided with this
        method's *state* and raised TypeError, ending ``daemon serve``.
        """
        from hub.l10n import t  # noqa: PLC0415
        params = dict(params or {})
        block = st.daemon_block(state, reason=reason, reason_params=params, wait=wait, current=current)
        # The page shows this text as is; the code stays for the extension.
        block["reason_text"] = t(f"daemon.reason.{reason}") if reason else None
        # Where the readings are numbers or names, the text carries them ("7.99 GB free, needs 8.0 GB"), so a
        # job that missed its threshold by 13 MB no longer reads like one that is far short.
        detail = waits.reason_detail(reason, params, params.get("holder")) if reason else None
        if detail:
            block["reason_text"] = detail
        # A CPU block also says how much of the load is Ollama's.
        if reason == "cpu" and "ollama_pct" in params:
            def shown(value):
                """A percent, or the word for unknown (never 0 for a missing reading)."""
                return t("daemon.cpu.unknown") if value is None else f"{value:.0f}%"
            # No average yet (just started, or a reading failed): do not claim other programs are busy.
            block["reason_text"] = t("daemon.cpu.unmeasured") if params.get("pct") is None else \
                t("daemon.cpu.detail", other=shown(params["pct"]), ollama=shown(params["ollama_pct"]))
        self.daemon_state = block
        return block

    # ---- the poll ------------------------------------------------------

    def _reload(self) -> None:
        """Task 7: settings are read again every poll, so a change applies on the next batch."""
        self.settings = self.load_settings()
        self.alerter.settings = self.settings.alerts
        self.log.settings = self.settings.logs

    def _read(self) -> sg.Snapshot | None:
        """One snapshot into the history, or None without signals."""
        if self.signals is None:
            return None
        snap = self.signals.read()
        self.history.add(snap)
        return snap

    def agent_level(self, job: Mapping) -> str | None:
        """The agent access level in force now for *job*'s project (D36); None for an owner job."""
        if not schema.is_agent(job.get("owner")):
            return None
        from hub.mcp import access  # noqa: PLC0415 - loaded only for agent jobs
        return access.for_project(self.hub_root, job["scope"]["project"]).effective

    def _context(self, entry: q.JobEntry, running: bool) -> adm.Context:
        """Admission context for one job now."""
        now = self.clock.now()
        open_, cap_left = self.settings.schedule.job_window_open(entry.job, now, self.queue)
        # An agent job is checked against the level in force now, so lowering it stops the job (D36).
        owner_ok = not schema.check_owner(entry.job["owner"], agent_level=self.agent_level(entry.job))
        return adm.Context(owner_ok=owner_ok, running=running,
                           run_now=entry.run_now, model_loaded=running,
                           model_vram_bytes=self.parts.model_vram_bytes if self.parts else None,
                           gpu_seconds_today=self.queue.gpu_seconds_on(now), in_window=open_,
                           night_cap_left=cap_left, backoff_until=self.backoff.active_until(now),
                           expired=schema.is_expired(entry.job, now))

    def _projects(self) -> list:
        """The registered projects; none when the registry cannot be read (replaceable in tests)."""
        from hub.settings import registry  # noqa: PLC0415 - loaded on use, as hub_backend does

        try:
            return registry.load(self.hub_root)
        except (registry.RegistryError, OSError) as exc:
            # No proof any project is still included: switch jobs are dropped and queued again later.
            self.report("warning", "registry_unreadable", exc)
            return []

    def _drop_uncovered(self) -> list[str]:
        """Cancel idle-switch jobs whose project the owner no longer includes (``idle_jobs.uncovered``)."""
        entries = list(self.queue.entries.values())
        # The registry is read only when there is a switch job to judge.
        if not idle_jobs.switch_jobs(entries):
            return []
        gone = idle_jobs.cancel(self.queue, idle_jobs.uncovered(entries, self._projects()))
        if gone:
            self.log.log("info", "idle_jobs_dropped", jobs=len(gone), why="uncovered")
        return gone

    def _owner_waiting(self, running: q.JobEntry) -> bool:
        """True when a run someone queued stands ahead of the running idle-switch job and may run now."""
        if running not in idle_jobs.switch_jobs([running]):
            return False
        for job_id in list(self.queue.order):
            # Only jobs ahead in run order matter.
            if job_id == running.job_id:
                break
            other = self.queue.entries.get(job_id)
            if other is None or other.state != st.QUEUED or idle_jobs.switch_jobs([other]):
                continue
            ctx = self._context(other, False)
            # A job outside its window or without a valid record could not use the card anyway.
            if ctx.owner_ok and not ctx.expired and ctx.in_window and ctx.night_cap_left:
                return True
        return False

    def tick(self) -> dict:
        """One poll; returns the daemon block."""
        with self._lock:
            self._reload()
            # Before rotation: an ended job must settle its agent request while it is still in history.
            job_inputs.sweep(self.hub_root, list(self.queue.entries.values()))
            self._settle_agent_jobs()
            self._housekeeping()
            self._check_memory()
            self._agent_requests()
            # Ended jobs no longer need their input files.
            job_inputs.sweep(self.hub_root, list(self.queue.entries.values()))
            snap = self._read()
            # Before picking: a project left out since its job was queued must not be translated.
            self._drop_uncovered()
            # Jobs waiting out an engine failure's back-off are not picked; another queued job may run meanwhile.
            backing_off = self.queue.retry_waiting(self.clock.now())
            entry = (self.queue.next_job([j for j in self.queue.order if j not in backing_off]) if backing_off
                     else self.queue.next_job())
            # Judged again on every poll: only the branches below that pass a blocked head set them.
            self._blocked_head = None
            self._judge_run_now(snap)
            if self.queue.line_held():
                # Activity plan 5.5: after the helper stopped under a running job, nothing runs until Resume Line.
                self.awake.update(False)
                held = next(e for e in self.queue.entries.values() if e.reason == q.HELPER_CLOSED)
                text = self._line_held_text()
                block = self._set(st.WAITING, "line_held", {"job_id": held.job_id, "text": text})
                self._wait_note(held, block)
            elif entry is not None and schema.job_kind(entry.job) in schema.CHILD_KINDS:
                # A job a person started (a click, a terminal) runs when the line reaches it: the PC admission rules
                # are for background jobs only (plan 5.3). One without a go-ahead waits for Allow This Run.
                if entry.job.get("consent"):
                    block = self._run_child(entry)
                    # Fix: a click that waits for a held graphics card held the clicks that do not need it.
                    if block.get("reason") == "gpu_lock":
                        self._card_held()
                        block = self._pass_blocked(entry, backing_off) or block
                else:
                    # Fix: a job waiting for Allow This Run held every click behind it.
                    block = self._pass_blocked(entry, backing_off) \
                        or self._set(st.WAITING, "consent", {"job_id": entry.job_id})
            elif entry is None and backing_off:
                # Fix: a job requeued after a timeout showed an idle helper. It is waiting, with the cause and time.
                self._clear_waits()
                self.awake.update(False)
                block = self._retry_wait(self.queue.entries[backing_off[0]])
            elif entry is None:
                self._clear_waits()
                self.awake.update(False)
                block = self._set(st.IDLE)
            elif self.parts is None:
                # Fix: a click waited behind a background job that waits for an engine; it runs ahead of it.
                block = self._pass_blocked(entry, backing_off) \
                    or self._set(st.WAITING, "engine", wait=waits.wait(st.ENDS_ENGINE, "engine", entry.job_id))
            elif snap is None:
                # Fix: the same for a head that waits for this PC's readings.
                block = self._pass_blocked(entry, backing_off)
                if block is None:
                    self._clear_waits()
                    block = self._set(st.WAITING, "signals",
                                      wait=waits.wait(st.ENDS_READING, "signals", entry.job_id))
            else:
                ctx = self._context(entry, False)
                decision = adm.decide(snap, self.history, ctx, self.settings.thresholds)
                # Fix (review): only the head job was considered, so a background job refused here (the person is using
                # the PC) held every click behind it (Approve, Save, Remove Keys, Undo), which admission never gates.
                passed = None
                if not decision.admitted:
                    passed = self._pass_blocked(entry, backing_off)
                if passed is not None:
                    block = passed
                elif not decision.admitted:
                    block = self._set(st.WAITING, decision.reason, decision.params.get(decision.reason),
                                      self._judge(entry, decision, snap, ctx))
                    # One line when the wait starts and one a minute while it goes on, with the numbers.
                    self._wait_note(entry, block)
                    self._row_reason = (entry.job_id, block["reason_text"])
                else:
                    # Admitted: nothing blocks, so the timers start again. The heartbeat is kept: the card may
                    # still be taken, and that wait goes on until the lock is held (``_take_gpu``).
                    self.waits.clear()
                    block = self._run(entry)
                    # The head waits for the graphics card: clicks that do not need it go ahead.
                    if block.get("reason") == "gpu_lock":
                        self._card_held()
                        block = self._pass_blocked(entry, backing_off) or block
        self.write_status()
        return block

    def _judge_run_now(self, snap: sg.Snapshot | None) -> None:
        """Work out for every queued job whether Run Now would start it, so no card offers one that leads to a wait.

        Run Now puts a job first and lifts the rules in ``RUN_NOW_EXEMPT``; a click needs no admission at all, a
        background job needs an engine, readings and every other rule.
        """
        judged = {}
        for job_id in list(self.queue.order):
            entry = self.queue.entries.get(job_id)
            if entry is None or entry.state != st.QUEUED:
                continue
            if schema.job_kind(entry.job) in schema.CHILD_KINDS:
                judged[job_id] = bool(entry.job.get("consent"))
            elif self.parts is None or snap is None:
                judged[job_id] = False
            else:
                ctx = replace(self._context(entry, False), run_now=True)
                judged[job_id] = adm.decide(snap, self.history, ctx, self.settings.thresholds).admitted
        self._run_now = judged

    def _card_held(self) -> None:
        """Another program holds the graphics card: Run Now starts nothing that needs it."""
        for job_id in list(self._run_now):
            entry = self.queue.entries.get(job_id)
            kind = schema.job_kind(entry.job) if entry else None
            if kind is not None and (kind not in schema.CHILD_KINDS or kind in GPU_CHILD_KINDS):
                self._run_now[job_id] = False

    def _pass_blocked(self, head: q.JobEntry, backing_off: list) -> dict | None:
        """Run the first click behind *head*, which cannot start now; None when no job may pass it."""
        self._blocked_head = head.job_id
        for entry in self._jumpers(head.job_id, backing_off):
            kind = schema.job_kind(entry.job)
            if kind in GPU_CHILD_KINDS:
                # Asked before starting it: a wait noted for a passing click would replace the head's own reason and
                # its once-a-minute log line. A click that needs a held card must not starve the ones behind it.
                if not self._take_gpu(entry, kind):
                    self._card_held()
                    continue
                self._release_gpu()
            return self._run_child(entry)
        return None

    def _jumpers(self, head_id: str, backing_off: list) -> list:
        """The jobs behind *head_id* that a person started and that may run while it waits, in line order.

        Steps after translation stay behind a waiting translation of their project, and pass otherwise (the one they
        follow has already run). The steps before a translation pass: a clicked Translate waits for them.
        """
        order = list(self.queue.order)
        # The head can leave the line between a poll and a status request.
        if head_id not in order:
            return []
        found = []
        at = order.index(head_id)
        # The projects with a clicked translation still waiting: their after-translation steps must not overtake it.
        waiting = set()
        for job_id in order[:at + 1]:
            self._note_translation(self.queue.entries.get(job_id), waiting)
        for job_id in order[at + 1:]:
            entry = self.queue.entries.get(job_id)
            if entry is None or entry.state != st.QUEUED or job_id in backing_off or not entry.job.get("consent"):
                continue
            kind = schema.job_kind(entry.job)
            # An agent's consent is not a person waiting at the screen: it keeps its turn.
            args = list((entry.job.get("command") or {}).get("args") or [])
            follows = kind == schema.KIND_AFTER_RUN and args[-3:-1] != ["--when", "before"] \
                and entry.job["scope"].get("project") in waiting
            self._note_translation(entry, waiting)
            if kind in schema.CHILD_KINDS and not follows and not schema.is_agent(entry.job.get("owner")):
                found.append(entry)
        return found

    def _note_translation(self, entry: q.JobEntry | None, waiting: set) -> None:
        """Add *entry*'s project to *waiting* when it is a clicked translation that has not run yet."""
        if entry is not None and entry.state == st.QUEUED and schema.job_kind(entry.job) in GPU_CHILD_KINDS:
            waiting.add(entry.job["scope"].get("project"))

    def _retry_wait(self, entry: q.JobEntry) -> dict:
        """The waiting block of a job inside its engine-failure back-off: the cause, the retry time and seconds."""
        from hub.l10n import t  # noqa: PLC0415

        now = self.clock.now()
        at = _clock.parse(entry.retry_at) if entry.retry_at else now
        seconds = max(0, int((at - now).total_seconds()))
        params = {"job_id": entry.job_id, "cause": entry.cause or worker.TRANSIENT, "retry_at": entry.retry_at,
                  "seconds": seconds}
        # Run now skips the back-off, so that is the wait's other end besides time.
        block = self._set(st.WAITING, "retry", params, waits.wait(st.ENDS_RUN_NOW, "retry", entry.job_id))
        # The page shows the cause (it names the fix) and the local retry time on the 12-hour clock.
        block["reason_text"] = t("daemon.retry.detail", time=at.astimezone().strftime("%I:%M %p").lstrip("0"),
                                 cause=params["cause"])
        return block

    def _judge(self, entry: q.JobEntry, decision: adm.Decision, snap: sg.Snapshot, ctx: adm.Context) -> dict:
        """What ends the wait of *entry*, refused by *decision* (``daemon.wait``)."""
        wait = self.waits.judge(entry.job_id, decision, snap, ctx, self.settings.thresholds,
                                agent=schema.is_agent(entry.job.get("owner")))
        # The same wait in plain words: the deciding rule's reading with its numbers, and what ends the wait.
        return self._wait_block(entry, wait["ends"], wait["reason"], decision.params.get(wait["reason"]))

    def cancel_stuck(self, job_id: str) -> q.JobEntry:
        """Cancel *job_id* only if it still cannot start now (the ``jobs.cancel_stuck`` action).

        Called on the server thread. It takes no lock the poll holds during a run, so it never waits for
        one: settings and the access level are read anew, the memory totals come from the latest reading.
        """
        thresholds = self.load_settings().thresholds
        snap = self.history.last()

        def stuck(entry: q.JobEntry) -> bool:
            agent = schema.is_agent(entry.job.get("owner"))
            return waits.cannot_start(snap, self._context(entry, False), thresholds, agent) is not None

        return self.queue.cancel_if(job_id, stuck)

    def _agent_requests(self) -> None:
        """Queue the job requests agents left in the inbox (WS25, D36); a failure never stops the daemon."""
        from hub.mcp import requests  # noqa: PLC0415 - loaded on use

        def queue_job(job: dict, level: str | None) -> str:
            return self.queue.add(job, agent_level=level).job_id

        try:
            results = requests.ingest(self.hub_root, queue_job, self.clock.now())
        except OSError as exc:
            self.report("warning", "agent_inbox_error", exc)
            return
        for result in results:
            self.log.log("info", "agent_request", request_id=result.get("request_id"), state=result.get("state"),
                         job_id=result.get("job_id"))

    def _job_log(self, entry: q.JobEntry) -> log_layout.RunLog:
        """A new run log for *entry* in its project's ``reports`` (the hub's for a protected or unknown project).

        Owner: "log everything to reports dated folder and files". Opened when the run starts and written live,
        so a hang or a crash still leaves what happened; the path goes on the job for Open Log.
        """
        job = entry.job
        name = job["scope"]["project"]
        folder = None
        try:
            from hub.engines.gate import _target_paths  # noqa: PLC0415 - puts target_paths on sys.path

            _target_paths()
            from hub.settings import registry  # noqa: PLC0415

            found = registry.find(self._projects(), name)
            folder = found.path if found is not None else None
        except Exception:  # noqa: BLE001 - no project folder: the hub's reports folder takes the log
            folder = None
        return log_layout.open_log(log_layout.project_reports(folder), JOB_LOG_WHAT,
                                   command=f"background helper job {entry.job_id}", project=name,
                                   label=f"Background helper: translate {name} ({', '.join(job['scope']['locales'])})")

    @staticmethod
    def _close_job_log(run_log: log_layout.RunLog, entry: q.JobEntry, result: worker.RunResult) -> None:
        """Close the run log with the job's outcome: done, stopped (paused, yielded, canceled) or failed."""
        reason = result.reason or ""
        if result.state == st.DONE:
            run_log.close(0, f"{entry.count(q.OK)} texts written, {entry.count(q.PARKED)} parked")
        elif result.state == st.FAILED:
            run_log.close(1, entry.cause or reason)
        elif result.state == st.QUEUED and reason == worker.TRANSIENT:
            # An engine failure: the job retries by itself, but this run failed and the list shows it red.
            run_log.close(1, f"{entry.cause or reason} (tries again at {entry.retry_at})")
        elif result.state == st.STOPPED and reason == q.CANCELED:
            run_log.close(None, "canceled", reason="cancel")
        elif result.state == st.STOPPED:
            # A limit was reached: the run ended as asked.
            run_log.close(0, reason)
        else:
            # Paused by the owner or given way to the PC (a yield): stopped, not failed.
            run_log.close(None, reason, reason="paused")

    def _take_gpu(self, entry: q.JobEntry, what: str) -> bool:
        """Take the GPU lock for *entry*, writing who holds it (this helper, the job, its project, the work).

        The holder record is what a waiting benchmark or a second helper reads to say who it waits for; the
        mutex alone cannot name its owner. A lock a stand-in without ``who`` handles is simply set on it.
        """
        self.gpu.who = {"kind": "helper", "what": what, "job_id": entry.job_id,
                        "project": entry.job["scope"].get("project")}
        taken = self.gpu.acquire(0)
        # The card is ours: any wait for it has ended, so a later wait counts from zero.
        if taken:
            self.beat.clear()
            self._gpu_held = True
        return taken

    def _release_gpu(self) -> None:
        """Release the GPU lock if this helper holds it, once.

        The job frees the card right after its run, and the outer ``finally`` frees it on every other way
        out; this keeps the second call from reaching the lock at all (a stand-in lock counts calls).
        """
        if self._gpu_held:
            self._gpu_held = False
            self.gpu.release()

    def _gpu_wait(self, entry: q.JobEntry) -> dict:
        """The waiting block of a job whose GPU lock is held by another tool, naming who holds it.

        The holder record (``gpu_holder.json``) is read each poll; a stale one is ignored, and without a record
        the text says the holder is unknown and what to do, instead of "another tool".
        """
        holder = locks.read_gpu_holder(self.folder)
        wait = self._wait_block(entry, st.ENDS_SELF, "gpu_lock", {"holder": holder}, holder)
        block = self._set(st.WAITING, "gpu_lock", {"holder": holder}, wait)
        self._wait_note(entry, block)
        self._row_reason = (entry.job_id, block["reason_text"])
        return block

    def _job_name(self, entry: q.JobEntry) -> str:
        """A job as a person names it: its label, else its project, else its id."""
        return entry.job.get("label") or entry.job["scope"].get("project") or entry.job_id

    def _line_held_text(self) -> str:
        """Why the whole line is stopped, which job holds it, and what Resume Line will start.

        Why: the text said only "the helper stopped; the line waits for Resume Line", and the daemon log wrote
        ``line_held jobs: 1``, so nothing said that no other job would run, which job caused it, or what a
        click would start. Resume Line makes the held jobs runnable in their place, so they come first, then
        the jobs already waiting behind them.
        """
        from hub.l10n import t  # noqa: PLC0415
        from . import wait_text as wt  # noqa: PLC0415

        # One snapshot under the queue lock: this runs on the status beat thread while the tick thread edits the queue.
        held, waiting = self.queue.line_snapshot()
        if not held:
            return t("daemon.reason.line_held")
        names = ", ".join(self._job_name(e) for e in held)
        # The job was paused when the helper started again, so its last update is the restart.
        closed = wt.parse_since(held[0].updated_at)
        when = wt.clock_text(closed) if closed else t("daemon.number.unknown")
        if not waiting:
            return t("daemon.line_held.alone", time=when, held=names)
        # Three names are enough to recognize the line; the count says how many more.
        shown = ", ".join(self._job_name(e) for e in waiting[:3]) + (f" +{len(waiting) - 3}" if len(waiting) > 3 else "")
        return t("daemon.line_held.then", time=when, held=names, count=len(waiting), others=shown)

    @staticmethod
    def _outcome_text(outcome: worker.Outcome) -> str:
        """One string's result for the run log: ok, or why it was held back with model, attempts and check names.

        Fix: every ladder park was labeled ``stalled`` with only the code ``parked:findings``, so the log could not
        say which model tried, how often, or which checks failed. ``stalled`` stays for a real no-token stall.
        """
        from hub.l10n import t  # noqa: PLC0415

        if outcome.kind == worker.OUT_OK:
            return outcome.kind
        finding = outcome.finding or ""
        note = outcome.note or {}
        if outcome.kind == worker.OUT_STALLED and finding.startswith("parked:"):
            reason = finding.split(":", 1)[1]
            checks = ", ".join(note.get("checks") or [])
            # A park by failed checks names them; any other park names its reason.
            head = t("daemon.parked.checks", checks=checks) if reason == "findings" and checks \
                else t("daemon.parked.reason", reason=reason)
            tail = t("daemon.parked.facts", model=note.get("model") or t("daemon.number.unknown"),
                     attempts=note.get("attempts", 0), step=note.get("step") or t("daemon.number.unknown")) \
                if note else ""
            return f"{head}; {tail}" if tail else head
        return f"{outcome.kind}: {finding}" if finding else outcome.kind

    def _log_start_numbers(self, entry: q.JobEntry, run_log) -> None:
        """Say why the job started, with the memory numbers it was admitted on, in its run log and the daemon log.

        Why: a job that ran 26 minutes and gave way at 7.99 GB of 8.0 GB showed no start reading, so the
        threshold's flapping could not be seen from either log.
        """
        from hub.l10n import t  # noqa: PLC0415
        from . import wait_text as wt  # noqa: PLC0415

        snap = self.history.last()
        need = self.settings.thresholds.free_ram_bytes
        free = snap.free_ram_bytes if snap is not None else None
        if free is None:
            return
        # The floor is what a RUNNING job is judged against (hysteresis), so the line names it as the give-way point.
        floor = self.settings.thresholds.running_ram_floor_bytes
        run_log.line(t("daemon.run.started_ram", free=wt.gb_text(free), need=wt.gb_text(need),
                       floor=wt.gb_text(floor)))
        self.log.log("info", "job_admitted", job_id=entry.job_id, free_ram_bytes=free, need_ram_bytes=need)

    def _stop_text(self, reason: str | None, params: Mapping | None) -> str:
        """A stop or yield reason in words with its numbers, for the run log and the job's closing line."""
        from hub.l10n import get_localizer, t  # noqa: PLC0415

        if not reason:
            return ""
        detail = waits.reason_detail(reason, dict(params or {}))
        if detail:
            return detail
        key = f"daemon.stop.{reason}"
        # A reason with no sentence of its own (a limit, a cancel) is shown as its code, never dropped.
        return t(key) if get_localizer().has(key) else reason

    def _wait_block(self, entry: q.JobEntry, ends: str, reason: str, params: Mapping | None,
                    holder: dict | None = None) -> dict:
        """The ``daemon.wait`` block of *entry* with its plain sentence: the reason with numbers, and what ends it."""
        from hub.l10n import t  # noqa: PLC0415

        params = dict(params or {})
        detail = waits.reason_detail(reason, params, holder) or t(f"daemon.reason.{reason}")
        text = t("daemon.wait.status", text=detail, ends=waits.ends_detail(ends, reason, holder))
        return waits.wait(ends, reason, entry.job_id, text)

    def _wait_note(self, entry: q.JobEntry, block: dict) -> None:
        """Write the wait to the logs when it starts and again every minute it goes on, with the numbers so far.

        Why: a wait showed only a status code in the status file, and the helper log said nothing, so a
        16-minute wait looked like a hang. The line says what, how long, that there is no time limit and what
        ends it; it goes to the daemon log (machine, with the readings) and to the helper's own log.
        """
        from hub.l10n import t  # noqa: PLC0415
        from . import wait_text as wt  # noqa: PLC0415

        reason = block.get("reason")
        if not reason:
            return
        seconds = self.beat.due((entry.job_id, reason), self.clock.now())
        # Not due yet: the last line is less than a minute old.
        if seconds is None:
            return
        wait = block.get("wait") or {}
        holder = (block.get("reason_params") or {}).get("holder")
        # Fix: a capped wait (busy process, PC in use) ended by itself yet its line said "no time limit".
        key = "daemon.wait.heartbeat_capped" if reason in waits.CAPPED_REASONS else "daemon.wait.heartbeat"
        line = t(key, text=block.get("reason_text") or reason, waited=wt.duration_text(seconds),
                 ends=waits.ends_detail(wait.get("ends", st.ENDS_SELF), reason, holder))
        params = {k: v for k, v in (block.get("reason_params") or {}).items() if k != "holder"}
        self.log.log("info", "wait", job_id=entry.job_id, reason=reason, waited_s=int(seconds), text=line,
                     numbers=params, holder=holder)
        _log.info("job %s: %s", entry.job_id, line)

    def _clear_waits(self) -> None:
        """No job waits: every wait's timer and heartbeat start again if one returns."""
        self.waits.clear()
        self.beat.clear()
        self._row_reason = (None, None)

    def _run(self, entry: q.JobEntry) -> dict:
        """Run one admitted job under the GPU lock; the lock is released on every way out of the job.

        Fix: after ``acquire`` succeeded, opening the job log, the run-log lines, the skipped/fixed/registered
        hooks, the log records and the status writes ran outside any ``try``. An exception in one of them
        escaped the tick (the poll loop logs it and goes on) and left the mutex held with no job running, so
        no other tool could take the card until the helper ended. The outer ``finally`` releases it on every
        path; ``GpuLock.release`` is safe to repeat, so the inner release right after the run (which frees
        the card before the job's closing records are written) stays.
        """
        if not self._take_gpu(entry, "translate"):
            return self._gpu_wait(entry)
        try:
            with self._status_beat():
                return self._run_held(entry)
        finally:
            self._release_gpu()

    def _run_held(self, entry: q.JobEntry) -> dict:
        """The body of ``_run``: everything that happens while this helper holds the GPU lock."""
        job = entry.job
        # It runs now: its row no longer shows a waiting reason.
        self._row_reason = (None, None)
        # What the PC allows once this job ends is not known, so no other row is judged while it runs.
        self._run_now = {}
        run_log = self._job_log(entry)
        log_path = None if run_log.broken else str(run_log.path)
        run_log.line(f"job {entry.job_id}: project {job['scope']['project']}, languages "
                     f"{', '.join(job['scope']['locales'])}, levels {', '.join(job['scope']['levels'])}")
        try:
            items = self.parts.items(job)
        except Exception as exc:  # noqa: BLE001 - an unreadable project fails its job, never the daemon
            self._release_gpu()
            cause = cause_of(exc)
            run_log.exception(exc, "counting the job's texts")
            # A queued job reaches failed through running (the queue's allowed moves).
            try:
                self.queue.set_state(entry.job_id, st.RUNNING, **({"log": log_path} if log_path else {}))
                self.queue.set_state(entry.job_id, st.FAILED, type(exc).__name__, cause=cause,
                                     cause_code=cause_code_of(exc))
            except q.QueueError:
                # Fix: a cancel or pause from the server thread got there first, and the refused move
                # ended the daemon. The person's change stands.
                pass
            self.report("error", "job_error", exc, job_id=entry.job_id, log=log_path)
            run_log.close(1, cause)
            return self._set(st.IDLE)
        # Languages the count left out (an unreadable file): journaled for the job's status row and logged, so the
        # rest of the job runs and the skipped language is still named with its cause. Parts without the hook (tests)
        # skip nothing.
        skipped_of = self.parts.skipped
        skipped = skipped_of(entry.job_id) if callable(skipped_of) else []
        # Files the count fixed first (owner decision: duplicates are fixed, not skipped), kept for the row's Undo.
        fixed = self.parts.fixed(entry.job_id) if callable(self.parts.fixed) else []
        # Languages the count added to the project's own language lists (same notice a manual run sends), kept for Undo.
        registered = self.parts.registered(entry.job_id) if callable(self.parts.registered) else []
        if skipped or fixed or registered or entry.skipped:
            try:
                self.queue.record(jn.JOB_SKIPPED, job_id=entry.job_id, skipped=skipped, fixed=fixed, registered=registered)
            except q.QueueError:
                # The job was removed meanwhile; nothing is left to describe.
                pass
        for row in fixed:
            self.log.log("info", "duplicates_fixed", job_id=entry.job_id, locale=row["locale"], file=row["file"],
                         collapsed=len(row["collapsed"]), removed=len(row["removed"]), run=row["backup_run"])
            run_log.line(f"fixed duplicate texts in {row['file']} ({row['locale']}); Undo run {row['backup_run']}")
        for row in registered:
            self.log.log("info", "locales_registered", job_id=entry.job_id, locales=", ".join(row["added"]),
                         run=row["backup_run"])
            run_log.line(f"added {', '.join(row['added'])} to the project's language lists; Undo run {row['backup_run']}")
        if skipped:
            self.log.log("warning", "languages_skipped", job_id=entry.job_id,
                         locales=", ".join(r["locale"] for r in skipped), file=skipped[0]["file"], code=skipped[0]["code"])
            for row in skipped:
                run_log.line(f"skipped {row['locale']}: {row['file']} cannot be read ({row['code']})")
        if self.settings.keep_awake == "while_running":
            self.awake.update(True)
        # The job is named: a pause, cancel or yield leaves no running row while the block still says
        # translating, and readers then counted "0 of 0". No single string is named, so key is empty.
        self._set(st.TRANSLATING, current={"job_id": entry.job_id, "project": job["scope"]["project"],
                                           "locale": ", ".join(job["scope"]["locales"]), "key": ""})
        self._alert(self.alerter.started(job, self.clock.now()))
        self.log.log("info", "job_start", job_id=entry.job_id, project=job["scope"]["project"], strings=len(items),
                     log=log_path)
        run_log.line(f"{len(items)} texts to translate")
        self._log_start_numbers(entry, run_log)
        if self.gpu.last == "abandoned":
            self.log.log("warning", "gpu_lock_abandoned", job_id=entry.job_id)
            run_log.line("the GPU lock was abandoned by a tool that ended; taken over")

        # Readings behind the last yield reason, for the log and the status.
        why: dict[str, dict] = {}

        # The refusal behind the last yield, to say what ends the wait that follows.
        refused: list[tuple] = []

        def should_yield() -> str | None:
            snap = self._read()
            refused.clear()
            why.clear()
            # Left out mid-run: the job is canceled, and the worker stops before the next text.
            if entry.job_id in self._drop_uncovered():
                return STOP_UNCOVERED
            if self._owner_waiting(entry):
                return YIELD_OWNER_JOB
            if snap is None:
                return "signals"
            ctx = self._context(entry, True)
            decision = adm.decide(snap, self.history, ctx, self.settings.thresholds)
            if not decision.admitted:
                refused.append((decision, snap, ctx))
            if decision.reason:
                why[decision.reason] = decision.params.get(decision.reason, {})
            return decision.reason

        def translate(job_rec: Mapping, item: worker.Item) -> worker.Outcome:
            """The engine call, with each text's outcome and any traceback written to the run log."""
            try:
                outcome = self.parts.translate(job_rec, item)
            except Exception as exc:
                run_log.exception(exc, f"translating {item.locale} {item.key}")
                raise
            run_log.line(f"{item.locale} {item.key}: {self._outcome_text(outcome)}")
            return outcome

        def on_string(e: q.JobEntry) -> None:
            done = e.count(q.OK) + e.count(q.PARKED) + e.count(q.REFUSED)
            self._alert(self.alerter.progress(job, done, e.total, self.clock.now()))

        def limits() -> Mapping:
            # Re-read at every batch boundary (task 7).
            self._reload()
            return cfg.effective_limits(job, self.settings)

        try:
            result = worker.run_job(self.queue, entry.job_id, items, translate, self.parts.commit,
                                    should_yield, limits_source=limits, on_string=on_string, run_log=log_path)
        except Exception as exc:  # noqa: BLE001 - a failed run is reported, never a dead daemon (plan 6.7)
            cause = cause_of(exc)
            if entry.state == st.RUNNING:
                try:
                    self.queue.set_state(entry.job_id, st.FAILED, type(exc).__name__, cause=cause,
                                         cause_code=cause_code_of(exc))
                except q.QueueError:
                    # A pause or cancel landed after the check; it stands.
                    pass
            run_log.exception(exc, "running the job")
            self.report("error", "job_error", exc, job_id=entry.job_id, log=log_path)
            result = worker.RunResult(entry.state, type(exc).__name__)
        finally:
            self._end_parts(entry.job_id)
            self._release_gpu()
            self.awake.update(False)
        # Empty when the run ended for another reason than a failed admission rule.
        params = why.get(result.reason, {})
        self.log.log("info", "job_end", job_id=entry.job_id, state=result.state, reason=result.reason,
                     reason_params=params, cause=entry.cause if result.state != st.DONE else None)
        # The reason in words with its numbers ("Waiting for memory: 7.99 GB free, needs 8.0 GB"); the raw
        # readings stay in the daemon log's reason_params.
        run_log.line(f"ended: {result.state}" + (f". {self._stop_text(result.reason, params)}" if result.reason else ""))
        self._close_job_log(run_log, entry, result)
        # Giving way to a queued run is not the PC being busy, so it never builds up a back-off.
        if result.state == st.QUEUED and result.reason not in (None, worker.TRANSIENT, YIELD_OWNER_JOB):
            # A yield: back off after repeated yields (plan 6.5).
            self.backoff.record_yield(self.clock.now())
        self._alert(self.alerter.ended(job, result.state, result.reason, entry.count(q.OK),
                                       max(entry.total, len(entry.finished)), self.clock.now()))
        if result.state == st.QUEUED and result.reason == worker.TRANSIENT:
            # Fix: an engine failure showed an idle helper; the status says waiting, why and until when.
            self.log.log("warning", "job_retry", job_id=entry.job_id, cause=entry.cause, retry_at=entry.retry_at,
                         retries=entry.retries)
            _log.warning("job %s waits until %s after an engine failure: %s", entry.job_id, entry.retry_at,
                         entry.cause)
            return self._retry_wait(entry)
        if result.state != st.QUEUED or result.reason not in st.REASONS:
            return self._set(st.IDLE)
        # A yield on a failed rule is judged like a refused start; one on missing signals has no decision.
        wait = (self._judge(entry, *refused[0]) if refused
                else waits.wait(st.ENDS_READING, result.reason, entry.job_id))
        block = self._set(st.WAITING, result.reason, params, wait)
        # The job row says why it is back in the line, with the numbers it gave way on.
        self._row_reason = (entry.job_id, block["reason_text"])
        # Judged again at once, so the status written now offers no Run Now that leads back to this wait.
        self._judge_run_now(refused[0][1] if refused else None)
        return block

    def _child_log(self, entry: q.JobEntry) -> log_layout.RunLog:
        """A new dated run log for a child job, in its project's reports (the hub's for tool-wide work)."""
        job = entry.job
        name = job["scope"].get("project")
        folder = None
        if name:
            try:
                from hub.engines.gate import _target_paths  # noqa: PLC0415 - puts target_paths on sys.path

                _target_paths()
                from hub.settings import registry  # noqa: PLC0415

                found = registry.find(self._projects(), name)
                folder = found.path if found is not None else None
            except Exception:  # noqa: BLE001 - no project folder: the hub's reports folder takes the log
                folder = None
        kind = schema.job_kind(job)
        return log_layout.open_log(log_layout.project_reports(folder), f"helper_{kind}",
                                   command=f"background helper job {entry.job_id}", project=name,
                                   label=job.get("label") or f"Background helper: {kind}")

    def _run_child(self, entry: q.JobEntry) -> dict:
        """Run one child job to its end, a pause or a stop (``runner.ChildRunner``); every line goes to its log."""
        job = entry.job
        kind = schema.job_kind(job)
        gpu = kind in GPU_CHILD_KINDS
        if gpu and not self._take_gpu(entry, kind):
            return self._gpu_wait(entry)
        try:
            with self._status_beat():
                return self._run_child_held(entry, kind, gpu)
        finally:
            # Fix: ``_child_log``, the state change and the log record sat between the acquire and the
            # ``try`` that released, so an exception there leaked the lock. Released here on every path
            # (a second release is harmless).
            if gpu:
                self._release_gpu()

    def _run_child_held(self, entry: q.JobEntry, kind: str, gpu: bool) -> dict:
        """The body of ``_run_child``: everything that happens after the GPU lock (when the kind takes it) is held."""
        job = entry.job
        self._row_reason = (None, None)
        run_log = self._child_log(entry)
        log_path = None if run_log.broken else str(run_log.path)
        try:
            self.queue.set_state(entry.job_id, st.RUNNING, **({"log": log_path} if log_path else {}))
        except q.QueueError:
            # Paused or canceled between the pick and the start: the person's change stands.
            if gpu:
                self._release_gpu()
            run_log.close(None, "not started", reason="cancel")
            return self._set(st.IDLE)
        self._set(st.TRANSLATING, current={"job_id": entry.job_id, "project": job["scope"].get("project") or "",
                                           "locale": ", ".join(job["scope"].get("locales") or []), "key": ""})
        self.log.log("info", "job_start", job_id=entry.job_id, kind=kind, log=log_path)
        if self.settings.keep_awake == "while_running":
            self.awake.update(True)
        try:
            outcome = self.children.run(entry, run_log.line)
        except Exception as exc:  # noqa: BLE001 - a runner failure fails its job, never the helper
            run_log.exception(exc, "running the job")
            self.report("error", "job_error", exc, job_id=entry.job_id, log=log_path)
            outcome = runner.ChildOutcome(st.FAILED, type(exc).__name__, {"verdict": "failed"}, cause=cause_of(exc),
                                          cause_code=cause_code_of(exc))
        finally:
            if gpu:
                self._release_gpu()
            self.awake.update(False)
        self._end_child(entry, outcome)
        if outcome.state == st.DONE:
            run_log.close(0, f"{outcome.result.get('written', 0)} texts written")
        elif outcome.state == st.FAILED:
            run_log.close(1, outcome.cause or "failed")
        else:
            run_log.close(None, outcome.state, reason="cancel" if outcome.state == st.STOPPED else "paused")
        self.log.log("info", "job_end", job_id=entry.job_id, kind=kind, state=outcome.state, reason=outcome.reason)
        return self._set(st.IDLE)

    def _end_child(self, entry: q.JobEntry, outcome: runner.ChildOutcome) -> None:
        """Record how a child job ended; a pause or stop the person asked for keeps its own record."""
        extra: dict = {"result": outcome.result}
        if outcome.cause:
            extra.update(cause=outcome.cause, cause_code=outcome.cause_code)
        current = self.queue.entries.get(entry.job_id)
        try:
            # Fix: a Resume pressed before the paused child had exited left the job queued, and this part's result (its
            # counts and backup run) was dropped.
            resumed = outcome.state == st.JOB_PAUSED and current is not None and current.state == st.QUEUED
            if current is not None and (current.state == outcome.state or resumed):
                # Already paused or stopped by the person's click: only the result is added, on the same state.
                self.queue.record(jn.JOB_STATE, job_id=entry.job_id, state=current.state, reason=current.reason,
                                  **extra)
            elif current is not None and current.state == st.RUNNING:
                self.queue.set_state(entry.job_id, outcome.state, outcome.reason, **extra)
        except q.QueueError as exc:
            # A change from the server thread landed between the read and the record; it stands, and is logged.
            self.report("warning", "job_end_record", exc, job_id=entry.job_id)

    def _end_parts(self, job_id: str) -> None:
        """Tell the run parts the job stopped (model unload); a failure there is logged, never raised."""
        if self.parts is None or self.parts.end is None:
            return
        try:
            self.parts.end(job_id)
        except Exception as exc:  # noqa: BLE001 - an unload problem must not kill the daemon
            self.report("warning", "job_end_hook", exc, job_id=job_id)

    def _settle_agent_jobs(self) -> None:
        """Say how each newly ended job ended to the agent request that asked for it.

        Fix: a translation job records no end of its own, so its request said "queued" after the job was done,
        removed or failed, and for good once the job left history (which is why this runs before rotation).
        """
        ended = {j: e.state for j, e in list(self.queue.entries.items())
                 if e.state in st.FINAL_STATES and j not in self._settled}
        if not ended:
            return
        from hub.mcp import requests  # noqa: PLC0415 - loaded on use

        # A record that could not be written is tried again at the next poll.
        self._settled |= set(ended) - requests.settle_gone(self.hub_root, ended)

    def _housekeeping(self) -> None:
        """Daily log pruning and journal rotation, and the morning summary when an overnight window closes."""
        now = self.clock.now()
        if self._pruned_on != now.date():
            self.log.prune()
            self._rotate_journal()
            self._pruned_on = now.date()
        current = self.settings.schedule.window.current(now)
        # The window that was open at the last poll has closed: summarize it once.
        if self._window is not None and current != self._window:
            start, stop = self._window
            summary = sch.morning_summary(self.queue, start, stop, "stop_by")
            if summary["rows"]:
                sch.write_summary(self.nightly, summary)
                self.log.log("info", "nightly_summary", date=summary["date"])
        self._window = current

    def _rotate_journal(self) -> None:
        """Drop ended jobs older than the log retention (WS11 item 8); a failure never stops the daemon."""
        try:
            gone = self.queue.rotate(self.settings.logs.keep_days)
        except OSError as exc:
            # The old journal is still whole (atomic replace); the next day's poll tries again.
            self.report("warning", "journal_rotate_error", exc)
            return
        if gone:
            self.log.log("info", "journal_rotated", jobs=len(gone))

    # ---- server --------------------------------------------------------

    def server_error(self, method: str, path: str, reference: str, exc: BaseException) -> None:
        """An unexpected failure answering a request: method, path and reference, never the token or the body."""
        self.report("error", "request_error", exc, method=method, path=path, reference=reference)

    def _accepted(self, action: Mapping, entry: q.JobEntry, position: int) -> None:
        """A job a client queued: one line in the daemon log, so a client that never saw the answer can be told it is in.

        Why: when a terminal's request timed out or the helper was replaced mid-request, nothing logged whether the
        job had been added, and the terminal said "not running" for a job that was in the line.
        """
        self.log.log("info", "job_queued", job_id=entry.job_id, job_kind=action.get("job_kind"),
                     consent=action.get("consent"), label=entry.job.get("label"), position=position + 1)
        _log.info("job queued (%s from %s): %s, place %s", action.get("job_kind"), action.get("consent") or "click",
                  entry.job_id, position + 1)

    def _refused(self, kind: str, problems: list[str]) -> None:
        """A refused job (an agent session, an invalid record): one line in the daemon log and on stderr."""
        self.log.log("warning", "job_refused", kind=kind, problems=problems)
        _log.warning("job refused (%s): %s", kind, "; ".join(problems))

    def _backend(self):
        """The backend the server answers from (the real hub unless a test passes one)."""
        if self._make_backend is not None:
            return self._make_backend(self)
        from .hub_backend import HubBackend  # noqa: PLC0415 - pulls in the hub report stack
        return HubBackend(self.hub_root, self.queue, self.status, clock=self.clock,
                          cancel_stuck=self.cancel_stuck, on_refused=self._refused, on_accepted=self._accepted)

    def start(self) -> str:
        """Take the instance lock, serve on loopback, write the session file; returns a browser link."""
        self.instance = locks.InstanceLock(self.folder)
        self.instance.acquire()
        # The idle switch may have been turned off while no helper ran: waiting switch jobs from the last
        # run are dropped, and a window with the switch still on queues them again.
        stale = idle_jobs.cancel(self.queue, [e.job_id for e in
                                              idle_jobs.switch_jobs(self.queue.entries.values(), (st.QUEUED,))])
        if stale:
            self.log.log("info", "idle_jobs_dropped", jobs=len(stale), why="helper_start")
        # Activity plan 5.5: a job that was running when the helper last stopped waits paused, with the line, for the
        # person's Resume Line; nothing starts a model by itself after a PC restart or a crash.
        held = self.queue.hold_after_close()
        if held:
            # The held jobs are named (was only a count), with what Resume Line will start.
            self.log.log("info", "line_held", jobs=len(held), job_ids=held, text=self._line_held_text())
        backend = self._backend()
        self.server = srv.LiveServer(lambda port: srv.App(backend, self.session, port, on_error=self.server_error),
                                     self.port)
        self.port = self.server.server_address[1]
        write_private(self.folder / SESSION,
                      json.dumps(srv.session_file_data(self.port, self.session, self.clock.now())) + "\n")
        self._thread = threading.Thread(target=self.server.serve_forever, name="daemon-http", daemon=True)
        self._thread.start()
        # The translation memory starts beside the daemon, on its own thread: a cold "dart run" compiles
        # first, and the live page must not wait for it. Its block in the status says how it went.
        if self.tm is not None:
            threading.Thread(target=self._start_memory, name="daemon-tm", daemon=True).start()
        self.log.log("info", "daemon_start", port=self.port)
        return self.open_url()

    def _start_memory(self) -> None:
        """Start (or find) the translation memory service and log the outcome."""
        block = self.tm.start()
        self.log.log("info" if block["state"] == "ready" else "warning", "memory_start", state=block["state"],
                     reason=block["reason"], queued=block["queued"], replayed=block.get("replayed"))

    def _check_memory(self) -> None:
        """Refresh the memory block every MEMORY_CHECK_SECONDS (each poll would be one call too many)."""
        if self.tm is None or self.tm.block.get("state") == "starting":
            return
        now = self.clock.now()
        if self._tm_checked is not None and (now - self._tm_checked).total_seconds() < MEMORY_CHECK_SECONDS:
            return
        self._tm_checked = now
        before = self.tm.block.get("state")
        block = self.tm.check()
        # Only a change is logged, so a stopped memory does not fill the log every half minute.
        if block["state"] != before:
            self.log.log("warning" if block["state"] != "ready" else "info", "memory_state", state=block["state"],
                         reason=block["reason"])

    def open_url(self) -> str:
        """A fresh one-time link that sets the session cookie in a browser."""
        return f"http://{srv.LOOPBACK}:{self.port}/open?code={self.session.new_code()}"

    def stop(self) -> None:
        """Stop serving, stop the memory service it started, remove the session file and release the lock."""
        if self.tm is not None:
            self.tm.stop()
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
        try:
            (self.folder / SESSION).unlink()
        except FileNotFoundError:
            pass
        self.awake.update(False)
        if self.instance is not None:
            self.instance.release()
        self.log.log("info", "daemon_stop")
