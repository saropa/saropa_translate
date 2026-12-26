"""The job records ``job.v1`` and ``job.v2``: owner record, scope, limits, priority and window (WS11 task 1).

``job.v2`` (Activity plan section 5.2, ``docs/contracts/jobs.v2.md``) adds a job *kind*, so one queue holds every
kind of work, not only "translate these strings". A ``job.v1`` record reads as kind ``strings`` and is still
written for that kind, so a journal stays readable by an older helper until a job of another kind is queued.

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

``job.v2`` adds::

    {"schema": "job.v2", ...the job.v1 fields...,
     "kind": "strings" | "translate" | "redo" | "compare" | ... (KINDS),
     "label": null | "<plain words, display only>",
     "command": null | {"script": "translate", "args": ["run", ...]},   # every kind but strings
     "consent": null | {"by": "click" | "terminal" | "schedule" | "agent", "surface": "<surface>", "at": "<stamp>"},
     "log": null | "<dated log path>", "result": null | {...}, "chain": null | "<job id it follows>"}

For a kind other than ``strings`` the scope's project may be null (a download is for every project), its
locales may be empty, and levels and keys are not used. ``consent`` null means the job waits for the
owner's go-ahead (an agent job before Allow This Run); its ``by`` must match the owner record's surface.

A job the "Translate when the PC is idle" switch queued also carries
``"origin": "idle_switch"`` (``idle_jobs.py`` says when such a job is dropped).

Owner record (ruling D1; how the daemon proves a job is owner-queued is
open, so this is the WS11 proposal in the plan's "Open items found"): a job
runs only when its owner record says a person created it interactively,
from a surface where an agent cannot: the CLI at an interactive prompt with
no agent environment variables, or a click on the dashboard or extension
with the per-session token checked (D27). There is no default owner record
and no "hub" actor: a job the hub would queue by itself (debounce, retry)
is refused until the owner decides whether D1 covers it.

Agent record (ruling D36, WS25). An agent job queued through the MCP server
(``translate.py mcp``) carries its own record, never an owner one::

    {"actor": "agent", "surface": "mcp", "confirmed_by": "client_prompt" | "setting",
     "client": "<name the MCP client sent>", "access": "<level when queued>",
     "created_at": "<stamp>", "agent_env": [...]}

``client_prompt``: the user directed it (level ``user_directed``; the agent
client asked the user before the tool call). ``setting``: an unattended
agent (level ``unattended``, inside the project's caps). The record is
accepted only when the access level in force *now* allows it
(``check_owner(..., agent_level=...)``), so lowering ``agents.access``
stops queued agent jobs at the next admission. ``agent_env`` is expected to
be non-empty here (the MCP server runs inside the agent); the daemon that
runs the job still refuses to run in an agent session. The client name is
shown as given and trusted for nothing.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Mapping
from datetime import datetime

from hub.validate.levels import LEVELS

from . import clock

SCHEMA = "job.v1"
# Activity plan 5.2: the record with a job kind. Both are read; v1 is still written for kind strings.
SCHEMA_V2 = "job.v2"
SCHEMAS = (SCHEMA, SCHEMA_V2)
# Job kinds (Activity plan 5.1). ``strings`` is the helper's own in-process worker; every other kind runs a CLI
# child (daemon/runner.py, Step 3) from its ``command``.
KIND_STRINGS = "strings"
KIND_TRANSLATE = "translate"
KIND_REDO = "redo"
KIND_COMPARE = "compare"
KIND_SPEED_TEST = "speed_test"
KIND_TRIAL = "trial"
KIND_MEANING_CHECK = "meaning_check"
KIND_DOWNLOAD_MODEL = "download_model"
KIND_REMOVE_MODEL = "remove_model"
KIND_INSTALL_ENGINE = "install_engine"
KIND_AFTER_RUN = "after_run"
KIND_COMMIT = "commit"
# A screen's click that writes a project's files without a model (an edit, a level change, a restore): in the line so
# it never writes beside a running job. Its child gets no go-ahead (runner.job_env).
KIND_CHANGE = "change"
# Regional texts adapted by the model: a model job that holds the graphics card, with no clean pause point.
KIND_ADAPT = "adapt"
KINDS = (KIND_STRINGS, KIND_TRANSLATE, KIND_REDO, KIND_COMPARE, KIND_SPEED_TEST, KIND_TRIAL, KIND_MEANING_CHECK,
         KIND_DOWNLOAD_MODEL, KIND_REMOVE_MODEL, KIND_INSTALL_ENGINE, KIND_AFTER_RUN, KIND_COMMIT, KIND_CHANGE,
         KIND_ADAPT)
# Kinds that run a CLI child and so carry a command.
CHILD_KINDS = frozenset(KINDS) - {KIND_STRINGS}
# The only script a queued child may run: the tool's own command line (scripts/translate.py). Build and publish
# are maintainer scripts, never jobs.
COMMAND_SCRIPTS = ("translate",)
# Longest argument list and argument: a record is data from a local client, so it is bounded.
MAX_ARGS = 200
MAX_ARG = 4096
# Who gave a job its go-ahead (Activity plan 5.7), and the owner surfaces each may come with.
CONSENT_CLICK = "click"
CONSENT_TERMINAL = "terminal"
CONSENT_SCHEDULE = "schedule"
CONSENT_AGENT = "agent"
CONSENT_SURFACES: dict[str, frozenset[str]] = {
    CONSENT_CLICK: frozenset({"dashboard", "extension"}),
    CONSENT_TERMINAL: frozenset({"cli"}),
    # A schedule the owner turned on queues from the helper (dashboard or extension record) or the CLI.
    CONSENT_SCHEDULE: frozenset({"cli", "dashboard", "extension"}),
    CONSENT_AGENT: frozenset({"mcp"}),
}
# Display text (a label): printable, bounded.
_LABEL = re.compile(r"^[^\x00-\x1f\x7f]{1,200}$")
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
# ``origin`` of a job the "Translate when the PC is idle" switch queued (idle_jobs.py). Such a job lives only
# while that switch's go-ahead holds, so it must be told apart from an idle-window run the person queued.
ORIGIN_IDLE_SWITCH = "idle_switch"
ORIGINS = (ORIGIN_IDLE_SWITCH,)
# Levels a job may queue (contract C12 and task 10): only strings that need a
# translation. ``blocked`` never enters a job; approved values are not redone.
QUEUEABLE_LEVELS = ("missing", "failed", "outdated")
# Stop after this many consecutive validation failures on one string (plan 8.2 ``max_attempts``).
DEFAULT_MAX_ATTEMPTS = 3
LIMIT_FIELDS = ("max_strings", "max_gpu_hours", "max_attempts")
# Agent jobs (D36, WS25): the one surface and the confirmation per access level.
AGENT = "agent"
AGENT_SURFACE = "mcp"
AGENT_CONFIRMED = {"client_prompt": frozenset({"user_directed", "unattended"}),
                   "setting": frozenset({"unattended"})}
# A client name is display text only; long or control characters are refused.
_CLIENT = re.compile(r"^[^\x00-\x1f\x7f]{1,100}$")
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
            expires_at: datetime | None = None, agent_level: str | None = None,
            origin: str | None = None) -> dict:
    """Build and check a job record; raises ``JobRefused`` with every problem.

    *origin* is set only for jobs a standing switch queued (``ORIGINS``).
    """
    merged = {"max_strings": None, "max_gpu_hours": None, "max_attempts": DEFAULT_MAX_ATTEMPTS}
    merged.update(dict(limits or {}))
    job = {"schema": SCHEMA, "job_id": new_job_id(), "created_at": clock.stamp(now),
           "owner": dict(owner),
           "scope": {"project": project, "locales": list(locales), "levels": list(levels),
                     "keys": list(keys)},
           "priority": priority, "window": window, "limits": merged,
           "expires_at": clock.stamp(expires_at) if expires_at else None}
    # Written only when set, so records of every other job keep their old shape.
    if origin is not None:
        job["origin"] = origin
    problems = check_job(job, agent_level=agent_level)
    if problems:
        raise JobRefused(problems)
    return job


def agent_record(confirmed_by: str, client: str, access: str, now: datetime, *,
                 agent_env: Iterable[str] = ()) -> dict:
    """The record of a job an agent queued through the MCP server (D36)."""
    if confirmed_by not in AGENT_CONFIRMED:
        raise ValueError(f"unknown agent confirmation {confirmed_by!r}")
    return {"actor": AGENT, "surface": AGENT_SURFACE, "confirmed_by": confirmed_by, "client": client,
            "access": access, "created_at": clock.stamp(now), "agent_env": sorted(agent_env)}


def consent_record(by: str, surface: str, now: datetime) -> dict:
    """The go-ahead of one job (Activity plan 5.7): who gave it, from where, and when."""
    if by not in CONSENT_SURFACES:
        raise ValueError(f"unknown consent {by!r}")
    return {"by": by, "surface": surface, "at": clock.stamp(now)}


def new_child_job(owner: Mapping, kind: str, command: Mapping, now: datetime, *, project: str | None = None,
                  locales: Iterable[str] = (), label: str | None = None, consent: Mapping | None = None,
                  chain: str | None = None, priority: int = 0, window: str = WINDOW_NOW,
                  agent_level: str | None = None) -> dict:
    """Build and check a ``job.v2`` record of a kind that runs a CLI child; raises ``JobRefused``.

    *window* is ``now`` by default: a job a person starts runs when the line reaches it, not when the PC is idle
    (admission applies to background jobs only, plan 5.3).
    """
    job = {"schema": SCHEMA_V2, "job_id": new_job_id(), "created_at": clock.stamp(now), "owner": dict(owner),
           "kind": kind, "label": label,
           "command": {"script": command.get("script"), "args": list(command.get("args") or [])},
           "consent": dict(consent) if consent else None,
           "scope": {"project": project, "locales": list(locales), "levels": [], "keys": []},
           "priority": priority, "window": window,
           "limits": {"max_strings": None, "max_gpu_hours": None, "max_attempts": DEFAULT_MAX_ATTEMPTS},
           "expires_at": None, "log": None, "result": None, "chain": chain}
    problems = check_job(job, agent_level=agent_level)
    if problems:
        raise JobRefused(problems)
    return job


def job_kind(job: Mapping) -> str:
    """The kind of a job record: a ``job.v1`` record (no kind) is ``strings`` (Activity plan 5.2)."""
    kind = job.get("kind")
    # Only a v2 record has a kind; a kind field on a v1 record would dodge the v2 command check, so it is ignored.
    return kind if job.get("schema") == SCHEMA_V2 and isinstance(kind, str) else KIND_STRINGS


def is_agent(owner: object) -> bool:
    """True for an agent record (D36), whatever its validity."""
    return isinstance(owner, Mapping) and owner.get("actor") == AGENT


def _check_agent(owner: Mapping, agent_level: str | None) -> list[str]:
    """Every reason an agent record is not valid now (D36)."""
    problems = []
    if owner.get("surface") != AGENT_SURFACE:
        problems.append(f"owner.surface: an agent job comes only from {AGENT_SURFACE!r}")
    confirmed = owner.get("confirmed_by")
    if confirmed not in AGENT_CONFIRMED:
        problems.append(f"owner.confirmed_by: must be one of {', '.join(AGENT_CONFIRMED)}")
    client = owner.get("client")
    if not isinstance(client, str) or not _CLIENT.match(client):
        problems.append("owner.client: must be the client's name (1 to 100 printable characters)")
    if not isinstance(owner.get("access"), str):
        problems.append("owner.access: must name the access level the job was queued under")
    if not clock.is_stamp(owner.get("created_at")):
        problems.append("owner.created_at: must be an ISO 8601 time with a zone")
    if not isinstance(owner.get("agent_env"), list):
        problems.append("owner.agent_env: must list the agent variables found")
    # The level in force now decides, not the one recorded: lowering it stops queued jobs.
    if agent_level is None:
        problems.append("owner: agent job, but the agent access level is not known (D36)")
    elif confirmed in AGENT_CONFIRMED and agent_level not in AGENT_CONFIRMED[confirmed]:
        problems.append(f"owner: agents.access is {agent_level}; this agent job needs "
                        f"{' or '.join(sorted(AGENT_CONFIRMED[confirmed]))} (D36)")
    return problems


def agent_refusal(names: Iterable[str], *, helper: bool = True) -> str:
    """The plain refusal of a job made in an AI agent session: what failed, why, and what to do instead.

    *helper*: the record was made by the background helper (a dashboard or extension click), so the helper's
    own environment carries the agent marker; otherwise the job was queued from a terminal that does. The
    extension twin is ``pageGate.ts`` (``agentRefusalText``); the two sentences must stay identical, and a test
    on each side pins the same text.

    Owner bug (job refusal shown as a banner): the sentence named an environment variable, ended in a period
    that the caller doubled, and told the person to "refresh status". It now names no variable (the card has
    nothing to do with one), ends in exactly one period, and its one step is a button the screen draws.
    *names* is kept so every caller and the log keep passing what was found; the names are not shown.
    """
    del names  # Not shown: a variable name means nothing to a person (style guide 7.15).
    if helper:
        return ("The background helper cannot run this job: it was started from an AI agent session, which may not run "
                "translation. Press Stop Background Helper in This PC > Background Helper, then start the job again.")
    return ("The job was not queued: it came from an AI agent session, which may not queue translation. "
            "Queue it from VS Code or from your own terminal instead.")


def check_owner(owner: object, *, agent_level: str | None = None) -> list[str]:
    """Every reason *owner* is not a valid owner record (empty when it is).

    *agent_level* is the ``agents.access`` level in force now for the job's
    project; it matters only for an agent record (D36), which is refused
    without it.
    """
    if not isinstance(owner, Mapping):
        return ["owner: missing; a job runs only with an owner record (D1)"]
    if is_agent(owner):
        return _check_agent(owner, agent_level)
    problems = []
    # Only a person is an owner; there is no hub or schedule actor (agents have their own record).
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
        # Fix (owner: "not useful errors"): the refusal named a field and a ruling; it now names the variable and
        # says what to do. The gate itself is unchanged: any agent variable refuses the job.
        problems.append(agent_refusal(agent_env, helper=surface in TOKEN_SURFACES))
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


def _child_scope_problems(scope: object) -> list[str]:
    """Problems of a child kind's scope: a project name or null, and zero or more locale tags."""
    if not isinstance(scope, Mapping):
        return ["scope: must be an object"]
    problems = []
    project = scope.get("project")
    # Null for tool-wide work (a download serves every project); else a registry name, never a path.
    if project is not None and (not isinstance(project, str) or not _NAME.match(project)):
        problems.append("scope.project: must be null or a registry project name")
    locales = scope.get("locales")
    if not isinstance(locales, list):
        problems.append("scope.locales: must be a list of locales (empty for none)")
    else:
        bad = [str(x) for x in locales if not isinstance(x, str) or not _LOCALE.match(x)]
        if bad:
            problems.append(f"scope.locales: not locale tags: {', '.join(bad)}")
    return problems


def _command_problems(command: object) -> list[str]:
    """Problems of a child job's command: the tool's script and a bounded list of plain arguments."""
    if not isinstance(command, Mapping):
        return ["command: must be {script, args} for this kind"]
    problems = []
    if command.get("script") not in COMMAND_SCRIPTS:
        problems.append(f"command.script: must be one of {', '.join(COMMAND_SCRIPTS)}")
    args = command.get("args")
    # Each argument is passed as one argv entry (never through a shell), so only control characters are refused.
    if not isinstance(args, list) or not args or len(args) > MAX_ARGS:
        problems.append(f"command.args: must list 1 to {MAX_ARGS} arguments")
    elif not all(isinstance(a, str) and len(a) <= MAX_ARG and not any(ord(c) < 32 for c in a) for a in args):
        problems.append("command.args: each argument must be text without control characters")
    return problems


def _consent_problems(consent: object, owner: object) -> list[str]:
    """Problems of a job's go-ahead: null (waits for the owner) or one that matches the owner record."""
    if consent is None:
        return []
    if not isinstance(consent, Mapping):
        return ["consent: must be null or {by, surface, at}"]
    problems = []
    by = consent.get("by")
    if by not in CONSENT_SURFACES:
        problems.append(f"consent.by: must be one of {', '.join(CONSENT_SURFACES)}")
    elif consent.get("surface") not in CONSENT_SURFACES[by]:
        problems.append(f"consent.surface: a {by} go-ahead comes from {', '.join(sorted(CONSENT_SURFACES[by]))}")
    # The go-ahead and the record that made the job must name the same surface: a click recorded on a job a
    # terminal queued would let the terminal claim a click (Activity plan 5.7).
    elif isinstance(owner, Mapping) and consent.get("surface") != owner.get("surface"):
        problems.append("consent.surface: must be the surface of the job's owner record")
    if not clock.is_stamp(consent.get("at")):
        problems.append("consent.at: must be an ISO 8601 time with a zone")
    return problems


def _v2_problems(job: Mapping) -> list[str]:
    """Problems of the fields ``job.v2`` adds; the caller checks the scope by kind."""
    problems = []
    kind = job.get("kind")
    if kind not in KINDS:
        problems.append(f"kind: must be one of {', '.join(KINDS)}")
    label = job.get("label")
    if label is not None and (not isinstance(label, str) or not _LABEL.match(label)):
        problems.append("label: must be null or 1 to 200 printable characters")
    if kind in CHILD_KINDS:
        problems.extend(_command_problems(job.get("command")))
    elif job.get("command") is not None:
        # The in-process worker runs no command; one on a strings job would never be used, so it is refused.
        problems.append("command: must be null for kind strings")
    problems.extend(_consent_problems(job.get("consent"), job.get("owner")))
    log = job.get("log")
    if log is not None and not (isinstance(log, str) and log):
        problems.append("log: must be null or the log's path")
    result = job.get("result")
    if result is not None and not isinstance(result, Mapping):
        problems.append("result: must be null or an object")
    chain = job.get("chain")
    if chain is not None and (not isinstance(chain, str) or not _JOB_ID.match(chain)):
        problems.append("chain: must be null or the id of the job it follows")
    return problems


def check_job(job: object, *, agent_level: str | None = None) -> list[str]:
    """Every problem of a ``job.v1`` or ``job.v2`` record (empty when valid); *agent_level* as in ``check_owner``."""
    if not isinstance(job, Mapping):
        return ["top: must be an object"]
    problems = []
    if job.get("schema") not in SCHEMAS:
        problems.append(f"schema: must be one of {', '.join(SCHEMAS)}")
    if not isinstance(job.get("job_id"), str) or not _JOB_ID.match(job["job_id"]):
        problems.append("job_id: must be 'j-' and 32 hex digits")
    if not clock.is_stamp(job.get("created_at")):
        problems.append("created_at: must be an ISO 8601 time with a zone")
    problems.extend(check_owner(job.get("owner"), agent_level=agent_level))
    if job.get("schema") == SCHEMA_V2:
        problems.extend(_v2_problems(job))
    # A child kind names its project and languages only; the strings worker needs levels to pick texts.
    if job_kind(job) in CHILD_KINDS:
        problems.extend(_child_scope_problems(job.get("scope")))
    else:
        problems.extend(_scope_problems(job.get("scope")))
    priority = job.get("priority")
    if not (whole(priority) and priority >= 0):
        problems.append("priority: must be a whole number of 0 or more (lower runs first)")
    if job.get("window") not in WINDOWS:
        problems.append(f"window: must be one of {', '.join(WINDOWS)}")
    # An unknown origin could dodge, or wrongly get, the rules of a switch-queued job.
    if "origin" in job and job["origin"] not in ORIGINS:
        problems.append(f"origin: must be absent or one of {', '.join(ORIGINS)}")
    problems.extend(_limit_problems(job.get("limits")))
    expires = job.get("expires_at")
    if expires is not None and not clock.is_stamp(expires):
        problems.append("expires_at: must be null or an ISO 8601 time with a zone")
    return problems


def is_expired(job: Mapping, now: datetime) -> bool:
    """True when the job carries an expiry that has passed (an expired job never starts)."""
    expires = job.get("expires_at")
    return bool(expires) and clock.parse(expires) <= now
