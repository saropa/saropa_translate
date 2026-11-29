"""The job record ``job.v1``: owner record, scope, limits, priority and window (WS11 task 1).

A job is one owner request: translate these locales of this project, at
these quality levels, within these limits, now or in a window. The record
is data; the queue (``queue.py``) holds its state and the journal
(``journal.py``) persists both.

Shape::

    {"schema": "job.v1", "job_id": "j-...", "created_at": "<stamp>",
     "owner": {"actor": "owner", "surface": "cli" | "dashboard" | "extension",
               "confirmed_by": "prompt" | "click", "created_at": "<stamp>",
               "agent_env": [], "session_verified": true},
     "scope": {"project": "<registry name>", "locales": ["fr"],
               "levels": ["missing"], "keys": []},
     "priority": 0, "window": "now" | "idle" | "overnight",
     "limits": {"max_strings": null, "max_gpu_hours": null, "max_attempts": 3},
     "expires_at": null}

Owner record (ruling D1; how the daemon proves a job is owner-queued is
open, so this is the WS11 proposal in the plan's "Open items found"): a job
runs only when its owner record says a person created it interactively,
from a surface where an agent cannot: the CLI at an interactive prompt with
no agent environment variables, or a click on the dashboard or extension
with the per-session token checked (D27). There is no default owner record
and no "hub" actor: a job the hub would queue by itself (debounce, retry)
is refused until the owner decides whether D1 covers it.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Mapping
from datetime import datetime

from hub.validate.levels import LEVELS

from . import clock

SCHEMA = "job.v1"
OWNER = "owner"
# Surfaces an owner record may come from, and the confirmation each needs.
SURFACES: dict[str, str] = {"cli": "prompt", "dashboard": "click", "extension": "click"}
# Surfaces whose request reaches the daemon over the loopback API: the
# session token must have been checked before the record was made (D27).
TOKEN_SURFACES = frozenset({"dashboard", "extension"})
# When a job may run: at once (Run now), whenever admission passes, or only
# inside the overnight window (plan 6.9 and 9.3 "overnight | idle | manual").
WINDOW_NOW = "now"
WINDOW_IDLE = "idle"
WINDOW_OVERNIGHT = "overnight"
WINDOWS = (WINDOW_NOW, WINDOW_IDLE, WINDOW_OVERNIGHT)
# Levels a job may queue (contract C12 and task 10): only strings that need a
# translation. ``blocked`` never enters a job; approved values are not redone.
QUEUEABLE_LEVELS = ("missing", "failed", "outdated")
# Stop after this many consecutive validation failures on one string (plan 8.2 ``max_attempts``).
DEFAULT_MAX_ATTEMPTS = 3
LIMIT_FIELDS = ("max_strings", "max_gpu_hours", "max_attempts")
# Registry names and locale tags: plain identifiers, so a record can never carry a path.
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_LOCALE = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*$")
_JOB_ID = re.compile(r"^j-[0-9a-f]{32}$")

# Sanity check at import: every queueable level is a C12 level.
assert set(QUEUEABLE_LEVELS) <= set(LEVELS)


class JobRefused(ValueError):
    """A job record that the daemon will not hold; ``problems`` lists every reason."""

    def __init__(self, problems: list[str]):
        """Keep every problem so the caller can show all of them at once."""
        super().__init__("; ".join(problems))
        self.problems = problems


def new_job_id() -> str:
    """A fresh job id (``j-`` and 32 hex digits): unique without a counter file."""
    return "j-" + uuid.uuid4().hex


def owner_record(surface: str, now: datetime, *, agent_env: Iterable[str] = (),
                 session_verified: bool = False) -> dict:
    """The owner record for a job a person just created on *surface*.

    *agent_env* is the list of agent variables found when the job was
    created (``target_paths.agent_variables``); any name there makes the
    record invalid, so it is kept rather than dropped to show why.
    """
    if surface not in SURFACES:
        raise ValueError(f"unknown surface {surface!r}")
    record = {"actor": OWNER, "surface": surface, "confirmed_by": SURFACES[surface],
              "created_at": clock.stamp(now), "agent_env": sorted(agent_env)}
    # Only the API surfaces carry the token flag; the CLI proves itself at the prompt.
    if surface in TOKEN_SURFACES:
        record["session_verified"] = bool(session_verified)
    return record


def new_job(owner: Mapping, project: str, locales: Iterable[str], now: datetime, *,
            levels: Iterable[str] = ("missing",), keys: Iterable[str] = (), priority: int = 0,
            window: str = WINDOW_IDLE, limits: Mapping | None = None,
            expires_at: datetime | None = None) -> dict:
    """Build and check a job record; raises ``JobRefused`` with every problem."""
    merged = {"max_strings": None, "max_gpu_hours": None, "max_attempts": DEFAULT_MAX_ATTEMPTS}
    merged.update(dict(limits or {}))
    job = {"schema": SCHEMA, "job_id": new_job_id(), "created_at": clock.stamp(now),
           "owner": dict(owner),
           "scope": {"project": project, "locales": list(locales), "levels": list(levels),
                     "keys": list(keys)},
           "priority": priority, "window": window, "limits": merged,
           "expires_at": clock.stamp(expires_at) if expires_at else None}
    problems = check_job(job)
    if problems:
        raise JobRefused(problems)
    return job


def check_owner(owner: object) -> list[str]:
    """Every reason *owner* is not a valid owner record (empty when it is)."""
    if not isinstance(owner, Mapping):
        return ["owner: missing; a job runs only with an owner record (D1)"]
    problems = []
    # Only a person is an owner; there is no hub, agent or schedule actor.
    if owner.get("actor") != OWNER:
        problems.append("owner.actor: must be 'owner'")
    surface = owner.get("surface")
    if surface not in SURFACES:
        problems.append(f"owner.surface: must be one of {', '.join(SURFACES)}")
    elif owner.get("confirmed_by") != SURFACES[surface]:
        problems.append(f"owner.confirmed_by: {surface} needs {SURFACES[surface]!r}")
    if not clock.is_stamp(owner.get("created_at")):
        problems.append("owner.created_at: must be an ISO 8601 time with a zone")
    agent_env = owner.get("agent_env")
    # A missing list is not "no agent": the creator must have looked.
    if not isinstance(agent_env, list):
        problems.append("owner.agent_env: must list the agent variables found (empty when none)")
    elif agent_env:
        problems.append("owner.agent_env: created in an agent session; agents need \"run it\" (D1)")
    # An API request without a checked token could come from any local page.
    if surface in TOKEN_SURFACES and owner.get("session_verified") is not True:
        problems.append("owner.session_verified: the session token was not checked (D27)")
    return problems


def _limit_problems(limits: object) -> list[str]:
    """Problems of the limits block: positive numbers or null, attempts a whole number."""
    if not isinstance(limits, Mapping):
        return ["limits: must be an object"]
    problems = []
    unknown = sorted(set(limits) - set(LIMIT_FIELDS))
    if unknown:
        problems.append(f"limits: unknown field(s) {', '.join(unknown)}")
    strings = limits.get("max_strings")
    # null means no limit; a count must be a whole number of 1 or more.
    if strings is not None and not (whole(strings) and strings >= 1):
        problems.append("limits.max_strings: must be null or a whole number of 1 or more")
    hours = limits.get("max_gpu_hours")
    if hours is not None and not (isinstance(hours, (int, float)) and not isinstance(hours, bool) and hours > 0):
        problems.append("limits.max_gpu_hours: must be null or a number above 0")
    attempts = limits.get("max_attempts")
    if not (whole(attempts) and attempts >= 1):
        problems.append("limits.max_attempts: must be a whole number of 1 or more")
    return problems


def whole(value: object) -> bool:
    """An int that is not a bool (JSON true is not a count)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _scope_problems(scope: object) -> list[str]:
    """Problems of the scope block: one project, one or more locales, queueable levels."""
    if not isinstance(scope, Mapping):
        return ["scope: must be an object"]
    problems = []
    project = scope.get("project")
    # A registry name, never a path (C5: no absolute paths in shared documents).
    if not isinstance(project, str) or not _NAME.match(project):
        problems.append("scope.project: must be a registry project name")
    locales = scope.get("locales")
    if not isinstance(locales, list) or not locales:
        problems.append("scope.locales: must list one or more locales")
    else:
        bad = [str(x) for x in locales if not isinstance(x, str) or not _LOCALE.match(x)]
        if bad:
            problems.append(f"scope.locales: not locale tags: {', '.join(bad)}")
        elif len(set(locales)) != len(locales):
            problems.append("scope.locales: a locale is listed twice")
    levels = scope.get("levels")
    if not isinstance(levels, list) or not levels:
        problems.append(f"scope.levels: must list one or more of {', '.join(QUEUEABLE_LEVELS)}")
    else:
        # blocked and approved strings never enter a job (C12).
        bad = [str(x) for x in levels if x not in QUEUEABLE_LEVELS]
        if bad:
            problems.append(f"scope.levels: not queueable: {', '.join(bad)}")
    keys = scope.get("keys")
    # An empty list means every key at the chosen levels.
    if not isinstance(keys, list) or not all(isinstance(k, str) and k for k in keys):
        problems.append("scope.keys: must be a list of key names (empty for all)")
    return problems


def check_job(job: object) -> list[str]:
    """Every problem of a ``job.v1`` record (empty when valid)."""
    if not isinstance(job, Mapping):
        return ["top: must be an object"]
    problems = []
    if job.get("schema") != SCHEMA:
        problems.append(f"schema: must be {SCHEMA!r}")
    if not isinstance(job.get("job_id"), str) or not _JOB_ID.match(job["job_id"]):
        problems.append("job_id: must be 'j-' and 32 hex digits")
    if not clock.is_stamp(job.get("created_at")):
        problems.append("created_at: must be an ISO 8601 time with a zone")
    problems.extend(check_owner(job.get("owner")))
    problems.extend(_scope_problems(job.get("scope")))
    priority = job.get("priority")
    if not (whole(priority) and priority >= 0):
        problems.append("priority: must be a whole number of 0 or more (lower runs first)")
    if job.get("window") not in WINDOWS:
        problems.append(f"window: must be one of {', '.join(WINDOWS)}")
    problems.extend(_limit_problems(job.get("limits")))
    expires = job.get("expires_at")
    if expires is not None and not clock.is_stamp(expires):
        problems.append("expires_at: must be null or an ISO 8601 time with a zone")
    return problems


def is_expired(job: Mapping, now: datetime) -> bool:
    """True when the job carries an expiry that has passed (an expired job never starts)."""
    expires = job.get("expires_at")
    return bool(expires) and clock.parse(expires) <= now
