"""Rule-made English for the background helper: what the rules still have to write, and writing it (no model).

Why: the helper's jobs were given regional English (en-GB and the like), which
the job's model plan leaves out, so every such text was set aside and the
project was queued again. Those texts are now left out of the model work and
made here by the same rule path the ``variants`` command uses.

A value that does not stick (refused, restored, or a write that raised) is
tried ``MAX_ATTEMPTS`` times and then remembered in the hub folder, so it does
not queue another job at every idle check.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence
from pathlib import Path

from hub.variants import generate
from hub.write.commit import ProjectRef, end_run

_log = logging.getLogger(__name__)

# How often one value is tried before it is given up: enough to outlast a passing lock, never an endless queue.
MAX_ATTEMPTS = 3
# Seconds before the second and the third try: quick idle checks must not use the tries up while a disk is full
# or a file is locked for a short while.
RETRY_AFTER = (300, 1800)
# The counts of this process, for when the file cannot be saved (a full disk): the limit must hold then too.
_COUNTS: dict[str, dict[str, list]] = {}


def _tries_file(hub_root: Path, name: str) -> Path:
    """Where the failed tries of project *name* are counted (the hub folder, never the project)."""
    return Path(hub_root) / "daemon" / "rule_tries" / f"{name}.json"


def _tries(hub_root: Path, name: str) -> dict[str, list]:
    """``[tries, time of the last one]`` per value; the higher of the saved and the in-memory count."""
    file = _tries_file(hub_root, name)
    try:
        saved = {k: [int(n), float(at)] for k, (n, at) in json.loads(file.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, TypeError, AttributeError):
        # Nothing saved yet, or damaged: the values get their tries again.
        saved = {}
    for key, entry in _COUNTS.get(str(file), {}).items():
        saved[key] = max(entry, saved.get(key, [0, 0.0]))
    return saved


def _too_soon(count: int, last: float) -> bool:
    """True while the wait after try number *count* has not passed."""
    return 0 < count < MAX_ATTEMPTS and time.time() - last < RETRY_AFTER[count - 1]


def _held(hub_root: Path | None, name: str) -> set[tuple]:
    """The values not pending now: given up after ``MAX_ATTEMPTS``, or waiting for their next try."""
    if hub_root is None:
        return set()
    return {tuple(json.loads(key)) for key, (count, last) in _tries(hub_root, name).items()
            if count >= MAX_ATTEMPTS or _too_soon(count, last)}


def _count(hub_root: Path, name: str, failed: set[tuple], stuck: set[tuple] = frozenset()) -> None:
    """Add one try to each *failed* value and forget the ones that *stuck*; a failed save is logged, never fatal."""
    tries = _tries(hub_root, name)
    for value in stuck:
        tries.pop(json.dumps(value), None)
    for value in failed:
        key = json.dumps(value)
        count, last = tries.get(key, [0, 0.0])
        # A job run for other texts soon after a failure does not use up another try.
        if not _too_soon(count, last):
            tries[key] = [count + 1, time.time()]
    file = _tries_file(hub_root, name)
    _COUNTS[str(file)] = tries
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(tries, sort_keys=True), encoding="utf-8")
    except OSError:
        _log.exception("could not save the tried rule values of %s", name)


def _values(plan) -> set[tuple]:
    """What *plan* would still make: each value, and each missing file as a value with no key."""
    found = {(w.ref.path, w.key, w.locale, w.value) for w in plan.writes}
    return found | {(path, "", locale, "") for path, locale in plan.missing_files}


def pending_locales(project: ProjectRef, hub_root: Path | None, only: Sequence[str] = ()) -> list[str]:
    """Rule-made locales with a value or a file the rules would still write; reads only.

    A missing text whose English needs no respelling is not pending: the rules never write it, so counting it
    would queue a job at every idle check.
    """
    # The value is part of the key: a changed rule or English text is a new value and is tried again.
    left = _values(generate.plan_variants(project, only)) - _held(hub_root, project.name)
    return sorted({locale for _path, _key, locale, _value in left})


def make(project: ProjectRef, hub_root: Path, only: Sequence[str], run_id: str) -> int:
    """Write the rule-made values of the *only* locales (backed up under *run_id*); returns the number written."""
    # An empty *only* means "every locale" to plan_variants, which is not what an empty job scope asks here.
    if not only:
        return 0
    plan = generate.plan_variants(project, only)
    asked = _values(plan)
    try:
        if plan.missing_refs:
            generate.create_missing(project, plan, run_id)
            # Planned again: the plan made before the files existed holds no values for them.
            plan = generate.plan_variants(project, only)
            asked |= _values(plan)
        result = generate.apply_plan(project, plan, run_id)
        # The run-end check re-reads every written value and restores a bad one.
        for line in end_run(run_id).restored:
            _log.warning("run %s: %s", run_id, line)
        # Whatever was asked for and is still owed did not stick: refused, restored or never created.
        owed = asked & _values(generate.plan_variants(project, only))
    except Exception:
        # Fix: any error, a backup or locked file included, counts as one try, so the job is queued again only
        # until the limit. Before, a disk error was retried without end and any other error never.
        _count(hub_root, project.name, asked)
        raise
    _count(hub_root, project.name, owed, asked - owed)
    return result.written
