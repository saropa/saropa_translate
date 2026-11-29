"""Quality levels and jobs (WS11 task 10, contract C12).

* ``jobs_for``: the jobs a ``queue`` action makes at any C12 scope (string,
  selection, key, language, project, level). One job per (project, locale),
  listing exactly the queued keys, so a job never covers a string the owner
  did not pick.
* ``items_for``: the strings a job translates, from the project's current
  level rows. Only ``missing``, ``failed`` and ``outdated`` strings in the
  job's scope enter; ``blocked`` never does, even if it was queued before it
  was blocked (the rows are read again when the job starts).

Job results move levels only through WS09: the worker's commit callable is
``hub.write.commit_value``, which records the level change; this module and
the worker never write a level.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime

from . import schema, worker

BLOCKED = "blocked"
# Context hash until WS10 defines the context sent with a string (prompt
# contract); a change of it later re-translates nothing that already passed.
NO_CONTEXT = "none"


def jobs_for(project: str, rows: Iterable, owner: Mapping, now: datetime, *, window: str = schema.WINDOW_IDLE,
             priority: int = 0) -> list[dict]:
    """Job records for queued level *rows* (``hub.audit.levels.Row``) of one project.

    Rows whose level is not queueable (approved, translated, blocked) are
    dropped here as well as by C12, so no such string can reach a job.
    """
    by_locale: dict[str, dict[str, set]] = {}
    for row in rows:
        if row.level not in schema.QUEUEABLE_LEVELS:
            continue
        slot = by_locale.setdefault(row.locale, {"keys": set(), "levels": set()})
        slot["keys"].add(row.key)
        slot["levels"].add(row.level)
    jobs = []
    for locale in sorted(by_locale):
        slot = by_locale[locale]
        jobs.append(schema.new_job(owner, project, [locale], now, keys=sorted(slot["keys"]),
                                   levels=[lv for lv in schema.QUEUEABLE_LEVELS if lv in slot["levels"]],
                                   window=window, priority=priority))
    return jobs


def items_for(job: Mapping, rows: Iterable) -> list[worker.Item]:
    """The strings *job* translates now, from fresh level rows of its project."""
    scope = job["scope"]
    locales, levels = set(scope["locales"]), set(scope["levels"])
    keys = set(scope["keys"])
    out = []
    for row in rows:
        # Blocked strings never enter a job (C12), whatever the scope says.
        if row.level == BLOCKED or row.level not in levels or row.locale not in locales:
            continue
        # An empty key list means every key at the chosen levels.
        if keys and row.key not in keys:
            continue
        out.append(worker.Item(row.locale, row.key, row.english, row.source_hash, NO_CONTEXT))
    out.sort(key=lambda i: (i.locale, i.key))
    return out
