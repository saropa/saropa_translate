"""Idle-run jobs: one waiting job per opted-in project (UI reorganization plan 9.2, work item 17).

The owner turns on "Translate when the PC is idle" in the extension. That
switch is the owner's go-ahead for these scheduled jobs (project CLAUDE.md:
a job the owner schedules). The extension then posts one
``jobs.queue_idle`` action to the running helper, and this module decides,
per registered project, whether a job is queued:

* ``not_included``: the registry's ``active`` switch is off (the project's
  "Include This Project in Background Runs" choice);
* ``read_only``: the project is protected, so nothing may ever write it and nothing can allow that;
* ``changes_not_allowed``: the project's migration is not approved (D30), so
  the write path would refuse every text; queuing it would only fail later;
* ``already_queued``: an unfinished job for the project is in the queue, so a
  second one would translate the same texts twice;
* ``unreadable``: its translation files could not be read (the entry also says why, and which file);
* ``nothing_missing``: every text already has a translation.

Otherwise one job is queued with window ``idle`` and level ``missing`` over
the locales that have missing texts. Projects come in the owner's priority
order (``registry.load``, set on Setup > Projects), and each job's priority
is ``IDLE_PRIORITY_BASE`` plus the project's place in that order, so the
queue runs idle jobs in that order and an owner-started job (priority 0)
never waits behind an idle one (a running idle job also yields to one,
``service.py``). The helper's admission rules
(``admission.py``) keep it waiting until the PC has been idle long enough
and power and the graphics card allow it. Nothing here starts a model.

Each job is marked ``origin: idle_switch``. The go-ahead behind it is a
standing switch, so the job is canceled when the switch no longer covers it:

* the switch is turned off (``jobs.cancel_idle``);
* its project is left out, loses Allow Changes, is no longer registered or
  its language limit no longer covers the job (``uncovered``, swept every
  poll and before a running job's next text);
* the helper starts (the switch may have been turned off while it was down;
  an extension with the switch on asks for new jobs again).

A job the person pressed Run now on is their own run and is never dropped.

A check can take longer than a client waits for its answer, so the status
document says whether one runs and how the last one ended (``CheckState``).
"""
from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from hub.locale_tags import fold

from . import queue as q
from . import schema
from . import status as st

# Skip reasons, as codes: the extension turns each into a plain line with its fix.
NOT_INCLUDED = "not_included"
CHANGES_NOT_ALLOWED = "changes_not_allowed"
ALREADY_QUEUED = "already_queued"
UNREADABLE = "unreadable"
NOTHING_MISSING = "nothing_missing"
# Apart from CHANGES_NOT_ALLOWED: that one has a button (Allow Changes), a protected project has nothing to press.
READ_ONLY = "read_only"
SKIP_REASONS = (NOT_INCLUDED, READ_ONLY, CHANGES_NOT_ALLOWED, ALREADY_QUEUED, UNREADABLE, NOTHING_MISSING)
# Only missing texts: failed and outdated ones need the owner's look first (Review), not an unattended run.
IDLE_LEVELS = ("missing",)
# Idle jobs sit behind owner-started jobs (priority 0): the queue starts only its first job, so an idle job
# ahead of a "now" job would hold it until the PC is idle.
IDLE_PRIORITY_BASE = 100
# ``idle_check.refused`` of a helper that will refuse every idle ask: it was started from an AI agent session.
# A code, so the extension never has to read the refusal's words (idleRuns.ts, helperClick.ts).
REFUSED_AGENT_SESSION = "agent_session"


class CheckState:
    """The ``idle_check`` block of the status document: is a check running, and how did the last one end.

    Why: the client gives up an ask after a time limit while the check goes on. It follows the check here and
    reads the outcome here, so a check of any length ends in an answer and a busy helper never reads as hung.
    """

    def __init__(self):
        """No check yet."""
        # Names this helper process, so a client can tell a replacement helper from the one it asked.
        self.instance = uuid.uuid4().hex
        # (running, checks finished, last answer or None when it failed), replaced whole: a status request on
        # another thread never sees "finished" without its answer.
        self._state: tuple[bool, int, dict | None] = (False, 0, None)

    def begin(self) -> None:
        """A check starts; the last answer stays until this one ends."""
        _, finished, result = self._state
        self._state = (True, finished, result)

    def end(self, result: dict | None) -> None:
        """The check ended with *result* (``queued`` and ``skipped``), or None when it was refused or failed."""
        self._state = (False, self._state[1] + 1, result)

    def doc(self, refused: str | None) -> dict:
        """The block; *refused* is the code of a standing reason this helper refuses every check, or None."""
        running, finished, result = self._state
        return {"instance": self.instance, "running": running, "finished": finished, "result": result,
                "refused": refused}


def owner_waiting(entries: Iterable, now: datetime) -> int:
    """Waiting jobs a person queued or scheduled themselves. That is their go-ahead, so a helper is wanted.

    Left out: the idle switch's own jobs (the switch says whether they run, and a starting helper drops them),
    an assistant's jobs, and a job that can never start (expired, or no valid owner record).
    """
    entries = list(entries)
    switch = {e.job_id for e in switch_jobs(entries)}
    return sum(1 for e in entries
               if e.state == st.QUEUED and e.job_id not in switch and q.agent_label(e.job) is None
               and not schema.is_expired(e.job, now) and not schema.check_owner(e.job.get("owner")))


def priority_for(rank: int) -> int:
    """Queue priority of the idle job of the project at *rank* (0 = the owner's first project)."""
    return IDLE_PRIORITY_BASE + rank


def switch_jobs(entries: Iterable, states: Iterable[str] | None = None) -> list:
    """The unfinished jobs the idle switch still owns (``queue.JobEntry`` values), optionally only in *states*.

    A job the person pressed Run now on is left out: that click made it their own run.
    """
    wanted = None if states is None else set(states)
    return [e for e in entries
            if e.job.get("origin") == schema.ORIGIN_IDLE_SWITCH and not e.run_now
            and e.state not in st.FINAL_STATES and (wanted is None or e.state in wanted)]


def uncovered(entries: Iterable, projects: Iterable) -> list[str]:
    """Ids of switch jobs the owner's project choices no longer cover (see module doc)."""
    known = {p.name: p for p in projects}
    out = []
    for e in switch_jobs(entries):
        project = known.get(e.job["scope"]["project"])
        # Gone from the registry, left out, or no longer allowed to be written: the go-ahead no longer holds.
        if project is None or not project.active or not project.migration_approved:
            out.append(e.job_id)
            continue
        limit = {fold(a) for a in getattr(project, "locales", ()) or ()}
        # A narrowed language limit drops the whole job; the next ask queues one inside the limit.
        if limit and any(fold(loc) not in limit for loc in e.job["scope"]["locales"]):
            out.append(e.job_id)
    return out


def cancel(queue: q.JobQueue, job_ids: Iterable[str]) -> list[str]:
    """Cancel each of *job_ids* still unfinished; returns the ids canceled."""
    done = []
    for job_id in job_ids:
        try:
            queue.cancel(job_id)
        except q.QueueError:
            # The job ended, or rotated away, since the list was read: nothing left to stop.
            continue
        done.append(job_id)
    return done


def reprioritize(entries: Iterable, projects: Iterable) -> list[tuple[str, int]]:
    """``(job_id, priority)`` for every waiting idle job whose priority no longer matches its project's place.

    The owner can reorder projects after their idle jobs were queued; this
    brings those jobs in line at the next ``jobs.queue_idle``. Only switch
    jobs move: a run the person queued themselves keeps its priority, even
    in the idle window (fix: such a run was pushed behind the idle jobs).
    """
    rank = {p.name: i for i, p in enumerate(projects)}
    out = []
    # Paused jobs too, so one resumed later is already in the right place; a running job is left alone.
    for e in switch_jobs(entries, (st.QUEUED, st.JOB_PAUSED)):
        name = e.job["scope"]["project"]
        # An unregistered project has no place; the sweep cancels its job.
        if name not in rank:
            continue
        wanted = priority_for(rank[name])
        if e.job.get("priority") != wanted:
            out.append((e.job["job_id"], wanted))
    return out


@dataclass
class IdlePlan:
    """What one ``jobs.queue_idle`` action decided.

    Fields:
        jobs: the job records to queue (``job.v1``), one per project.
        skipped: one ``{"project", "why"}`` per project that got no new job.
    """

    jobs: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)


def open_projects(entries: Iterable) -> set[str]:
    """Names of projects with an unfinished job in the queue (``queue.JobEntry`` values)."""
    # A paused or waiting job still counts: it will translate the same texts once it runs.
    return {e.job["scope"]["project"] for e in entries if e.state not in st.FINAL_STATES}


def set_aside_texts(entries: Iterable) -> dict[str, set]:
    """Per project, the ``(locale, key, source_hash)`` that finished jobs ended without writing.

    Fix: a job that set every text aside ended "done", the same texts were still missing, and the next idle
    check queued them again without end. A changed English text has a new hash and is queued again.
    """
    out: dict[str, set] = {}
    for e in entries:
        # Only a job that ran to its end has tried its texts; a failed or canceled one is asked again.
        if e.state != st.DONE:
            continue
        out.setdefault(e.job["scope"]["project"], set()).update(
            (locale, key, rec.get("source_hash"))
            for (locale, key), rec in e.finished.items() if rec["outcome"] != q.OK)
    return out


def missing_locales(rows: Iterable, allowed: Iterable[str] = ()) -> list[str]:
    """Sorted locales that have at least one ``missing`` row, limited to *allowed* when it lists any.

    *allowed* is the registry's ``locales`` list for the project; empty means every locale.
    """
    # Compared folded: the registry may say pt-BR where the file is named pt_BR.
    limit = {fold(a) for a in allowed}
    found = {r.locale for r in rows if r.level in IDLE_LEVELS}
    # The registry limit is the owner's choice of languages for that project; others are left alone.
    return sorted(loc for loc in found if not limit or fold(loc) in limit)


def _is_read_only(entry) -> bool:
    """True when the project is protected, so the write path refuses it whatever its approval says."""
    from hub.write.approval import is_read_only  # noqa: PLC0415 - loaded on use, as _fixable does
    return is_read_only(entry.path)


def unreadable_detail(entry, exc: BaseException, hub_root: Path | None = None) -> dict:
    """Why a project's translation files could not be read, for its card: ``cause``, ``reason`` and ``file``.

    The screen needs the reason and the file to name a fix. Fix: the error was dropped here, so the card could
    only say that the read failed. ``file`` is None when no existing file can be named.
    """
    from hub import project_config  # noqa: PLC0415 - loaded on use, as project_rows does
    from hub.settings import paths  # noqa: PLC0415
    held = paths.hub_config_file(hub_root, entry.name) if hub_root else None
    file = None
    if isinstance(exc, project_config.ConfigError):
        # The settings themselves are at fault: the file that was read is the one to open.
        file = project_config.config_path(entry.path) or (held if held and held.is_file() else None)
        if file is None:
            # No settings anywhere has its own fix (save them), so it gets its own cause.
            return {"cause": "no_settings", "reason": "", "file": None}
    # The adapter's error is wrapped by the audit; the operating system's own error names the file.
    system = exc if isinstance(exc, OSError) else exc.__cause__
    if file is None and isinstance(system, OSError) and system.filename:
        file = Path(system.filename)
    # An OSError's text repeats the full path, which the card shows as a link instead.
    text = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
    first = next((line.strip() for line in text.splitlines() if line.strip()), type(exc).__name__)
    return {"cause": "error", "reason": first[:300], "file": str(file) if file and Path(file).is_file() else None}


def plan(projects: Iterable, rows_for: Callable[[object], list], open_names: set[str],
         owner: Mapping, now: datetime, hub_root: Path | None = None,
         set_aside: Mapping[str, set] | None = None) -> IdlePlan:
    """Decide the idle jobs for every registered project (*projects*: ``registry.RegisteredProject``).

    *rows_for* returns a project's C12 level rows (injected so the tests read
    no real project). Every project ends either with one job or one skip
    reason, so the screen can say why a project is not waiting.
    """
    out = IdlePlan()
    # No history given (a first check) means nothing was set aside.
    set_aside = set_aside or {}
    # *projects* is in the owner's priority order; the place becomes the job's queue priority.
    for rank, entry in enumerate(projects):
        name = entry.name
        # The order of checks is the order of fixes: include it, allow changes, then wait for its job.
        if not entry.active:
            out.skipped.append({"project": name, "why": NOT_INCLUDED})
            continue
        # Before the approval: a protected project cannot be allowed, so asking for that would be a dead end.
        if _is_read_only(entry):
            out.skipped.append({"project": name, "why": READ_ONLY})
            continue
        if not entry.migration_approved:
            out.skipped.append({"project": name, "why": CHANGES_NOT_ALLOWED})
            continue
        if name in open_names:
            out.skipped.append({"project": name, "why": ALREADY_QUEUED})
            continue
        try:
            rows = rows_for(entry)
        except Exception as exc:  # noqa: BLE001 - one unreadable project must not stop the others' jobs
            # Recorded with its traceback, and sent with the answer so the card can say what to fix.
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises
            crash.note(f"idle_jobs.plan project {name}", exc)
            out.skipped.append({"project": name, "why": UNREADABLE, **unreadable_detail(entry, exc, hub_root)})
            continue
        # Texts an earlier job already set aside are not queued again: that job would complete nothing.
        aside = set_aside.get(name, set())
        fresh = [r for r in rows if (r.locale, getattr(r, "key", None), getattr(r, "source_hash", None)) not in aside]
        locales = missing_locales(fresh, getattr(entry, "locales", ()) or ())
        if not locales:
            # The count lets a screen tell "set aside" from "nothing missing".
            held = sum(1 for r in rows if r.level in IDLE_LEVELS) - sum(1 for r in fresh if r.level in IDLE_LEVELS)
            out.skipped.append({"project": name, "why": NOTHING_MISSING, **({"set_aside": held} if held else {})})
            continue
        # Empty keys: every missing text of those locales, read again when the job starts (levels_jobs.items_for).
        out.jobs.append(schema.new_job(owner, name, locales, now, levels=IDLE_LEVELS, window=schema.WINDOW_IDLE,
                                       priority=priority_for(rank), origin=schema.ORIGIN_IDLE_SWITCH))
    return out


def project_rows(entry, hub_root: Path | None = None) -> list:
    """The project's level rows without the texts no model translates, plus one row per pending rule locale.

    The same filter as the job runner (``hub.translate.jobs.JobRunner.items``), so a project whose only
    missing texts are rule-made or base-covered is not queued for model work. A rule-made English locale
    with something the rules would still write gets a stand-in row, so a job is queued to write it.
    """
    from hub import project_config  # noqa: PLC0415 - loaded on use, as hub_backend does
    from hub.audit import levels as audit_levels  # noqa: PLC0415
    from hub.settings import paths  # noqa: PLC0415
    from hub.variants.generate import engine_rows, rule_made_locales  # noqa: PLC0415
    # Fix: a project whose settings are kept in the tool's folder (not yet saved into the project) read as
    # "could not be read" here, while every command read it: the fallback copy was not passed.
    held = paths.hub_config_file(hub_root, entry.name) if hub_root else None
    config = project_config.load(entry.path, entry.name, fallback=held)
    # Owner rule: a language without issues is never blocked. An unreadable language file is left out here (its
    # language queues nothing), so the other languages are still queued; the job's own count names the skipped one
    # in its status row (JobRunner.skipped), and the Translate home names it with its fix.
    unreadable: list = []
    rows = engine_rows(audit_levels.collect(entry.path, config, unreadable=unreadable), config)
    # Read only when the project has rule-made English at all.
    if rule_made_locales(config):
        rows.extend(_rule_stand_ins(entry, held, hub_root))
    # Owner decision: a file with duplicate texts is fixed, not skipped. Its texts cannot be counted before the fix,
    # so one stand-in missing row queues its language; the job's own count fixes the file (with a backup and Undo on
    # its status row) and then translates it. Nothing is written here: planning only decides what to queue.
    from hub.adapters.base import DuplicateKeysError, DuplicateKeysLockedError  # noqa: PLC0415
    for u in unreadable:
        if isinstance(u.error, DuplicateKeysError) and not isinstance(u.error, DuplicateKeysLockedError)                 and _fixable(entry.path, u.path):
            rows.append(_DuplicateStandIn(u.locale, u.resource))
    return rows


def _rule_stand_ins(entry, held: Path | None, hub_root: Path | None) -> list:
    """One stand-in row per rule-made English locale the rules would still write; none when they cannot be read."""
    from hub.write.commit import ProjectRef  # noqa: PLC0415 - loaded on use, as above

    from . import rule_english  # noqa: PLC0415
    try:
        project = ProjectRef.load(entry.path, entry.name, None, fallback=held)
        locales = rule_english.pending_locales(project, hub_root)
    except Exception as exc:  # noqa: BLE001 - rule English must not stop the project's other languages
        from hub import crash  # noqa: PLC0415
        crash.note(f"idle_jobs.rule_english {entry.name}", exc)
        return []
    return [_DuplicateStandIn(locale, "") for locale in locales]


def _fixable(root, path: str) -> bool:
    """True when the job's fix of *path* can succeed: the folder may be written and the fix works on the file's bytes.

    Fix (review): a stand-in was added for every duplicate, so a file the fix always refuses (a protected folder,
    a duplicate the fix cannot remove) queued the same empty job at every idle pass. Read-only here: plan_bytes
    only works out the fix. A file held open by another program is found by the job itself, which then names it.
    """
    from pathlib import Path  # noqa: PLC0415

    from hub.write import duplicate_keys  # noqa: PLC0415
    from hub.write.approval import is_read_only  # noqa: PLC0415
    if is_read_only(root):
        return False
    try:
        plan = duplicate_keys.plan_bytes((Path(root) / path).read_bytes(), path)
    except (duplicate_keys.DuplicateFixError, OSError):
        return False
    # Nothing to change (fixed since the read): no job is needed for it.
    return plan.updated is not None


@dataclass(frozen=True)
class _DuplicateStandIn:
    """A level row standing for work with no text row of its own, so ``missing_locales`` queues its language.

    Used for a file with duplicate texts and for a rule-made English locale with values to write.
    """

    locale: str
    resource_name: str
    level: str = IDLE_LEVELS[0]
    key: str = ""
