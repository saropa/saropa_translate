"""The daemon's loopback API: routes, action kinds and the answer envelope (WS11 task 1).

Consumers: the live dashboard (WS08 ``dashboard/js/data.js``
``browserTransport``) and the VS Code extension (WS13). The routes confirm
WS08's proposal in ``dashboard/README.md``; the job-control actions are
added here. The server itself is task 8 (``server.py``); this module is the
contract both sides test against.

Routes (``http://127.0.0.1:<port>`` only, D27)::

    GET  /api/status                 the jobs.v2 status document (status.py)
    GET  /api/view/<name>?<params>   one report-data.v1 view (hub.report)
    GET  /api/strings?locale=<tag>   the page catalog
    POST /api/action                 one action (below), JSON body
    POST /api/open_code              a one-time code for /open (``translate.py daemon open``)

Every ``/api/`` request carries the per-session token in the
``X-Saropa-Session`` header, never in a URL (plan 10.3). A request without
the right token is answered 403 and changes nothing.

Answer envelope for an action::

    {"ok": true,  "kind": "<kind>", "result": {...}}
    {"ok": false, "kind": "<kind>", "error": {"code": "<code>", "problems": ["..."]}}
"""
from __future__ import annotations

from collections.abc import Mapping

from . import clock, schema

TOKEN_HEADER = "X-Saropa-Session"
ROUTES = (
    ("GET", "/api/status"),
    ("GET", "/api/view/<name>"),
    ("GET", "/api/strings"),
    ("POST", "/api/action"),
    ("POST", "/api/open_code"),
)
# The Logs views (owner: logs surfaced in the web views): the listing, and one log's text by its listing id
# (``?id=<id>&offset=<bytes>``). Answered from the log folders (``logs_view``), not from the report bundle.
VIEW_LOGS = "logs"
VIEW_LOG = "log"
# Views the pages load (dashboard/README.md "Views").
VIEWS = ("meta", "overview", "project", "language", "findings", "levels", "models", "config", "jobs",
         "pc", "setup", "keyscan", "logs", "log")

# Action kinds and their required fields. WS08's kinds are answered with the
# existing C12, C13, C15, C16 and WS23 calls; the jobs.* kinds are the plan
# 6.9 controls, answered by queue.py.
ACTIONS: dict[str, tuple[str, ...]] = {
    "levels.preview": ("action", "filters"),
    "levels.apply": ("action", "filters", "reason"),
    "settings.change": ("request",),
    "keys.set": ("engine", "value"),
    "keys.delete": ("engine",),
    "setup.apply": ("item_id", "confirmed_by"),
    "keyscan.preview_remove": ("project", "keys"),
    "keyscan.remove": ("project", "keys"),
    # Job controls (plan 6.9). jobs.queue carries the job fields without an
    # owner record: the server makes the record after it checked the token.
    "jobs.queue": ("project", "locales", "levels", "window"),
    # Idle runs (UI plan 9.2): one waiting job per opted-in project, decided by the helper (idle_jobs.py).
    # No fields: the helper reads the registry itself. Its own kind, so an older helper refuses it as unknown.
    "jobs.queue_idle": (),
    # The idle switch turned off: cancel the jobs it queued (idle_jobs.py). No fields.
    "jobs.cancel_idle": (),
    "jobs.run_now": ("job_id",),
    "jobs.pause": ("job_id",),
    "jobs.resume": ("job_id",),
    "jobs.cancel": ("job_id",),
    # Force Stop: end a running job's process tree at once; the job waits paused (resumable). Its own kind, so an
    # older helper refuses it as unknown instead of treating it as a graceful pause.
    "jobs.kill": ("job_id",),
    # Cancel only while the helper still finds that the job cannot start (waits.cannot_start). Its own
    # kind, so an older helper refuses it as unknown instead of canceling without the condition.
    "jobs.cancel_stuck": ("job_id",),
    "jobs.priority": ("job_id", "priority"),
    "jobs.reorder": ("job_id", "position"),
    # Activity plan Step 3: queue a job of a kind that runs a CLI child (job.v2). The click that sent it is its
    # go-ahead, recorded on the job (plan 5.7). Its own kind, so an older helper refuses it as unknown.
    "jobs.queue_job": ("job_kind", "command"),
    # Activity plan 5.5: release the line held after the helper stopped under a running job. No fields.
    "jobs.resume_line": (),
    # Agent proposals (WS25, level "ask" of D36): listed, then approved or
    # rejected by a click. An approved job proposal is queued with the
    # click's owner record, like jobs.queue.
    "proposals.list": (),
    "proposals.approve": ("request_id",),
    "proposals.reject": ("request_id",),
}
# Optional fields of jobs.queue (the rest of the job.v1 record).
QUEUE_OPTIONAL = ("keys", "priority", "limits", "expires_at")
# Optional fields of jobs.queue_job (the rest of the job.v2 record a client may set).
QUEUE_JOB_OPTIONAL = ("project", "locales", "label", "chain", "priority")
# The go-aheads a jobs.queue_job may record: the click that sent it (the default), the owner's own switch for a
# step that runs by itself (schedule), which sets no owner go-ahead for the child, or a terminal whose shell had the
# owner's go-ahead at submission (Step 9, daemon/cli_queue.py), recorded with the cli surface (plan 5.7).
QUEUE_JOB_CONSENTS = (schema.CONSENT_CLICK, schema.CONSENT_SCHEDULE, schema.CONSENT_TERMINAL)
# Error codes in the envelope.
ERR_TOKEN = "token"            # missing or wrong session token (HTTP 403)
ERR_INVALID = "invalid"        # the action is malformed
ERR_REFUSED = "refused"        # well-formed, but the hub refused it (problems say why)
ERR_NOT_FOUND = "not_found"    # unknown job id
ERR_UNAVAILABLE = "unavailable"  # the provider is not built yet (for example a C12 action before WS09)
ERRORS = (ERR_TOKEN, ERR_INVALID, ERR_REFUSED, ERR_NOT_FOUND, ERR_UNAVAILABLE)
# Fields an answer must never carry back (C13: a key is never echoed).
NEVER_ECHOED = ("value",)


def check_action(action: object) -> list[str]:
    """Every problem of one action body (empty when it can be dispatched)."""
    if not isinstance(action, Mapping):
        return ["action: must be an object"]
    kind = action.get("kind")
    if kind not in ACTIONS:
        return [f"kind: unknown action {kind!r}"]
    missing = [f for f in ACTIONS[kind] if f not in action]
    problems = [f"{kind}: missing field {f}" for f in missing]
    # An owner record in the body would let a page claim to be the owner;
    # only the server makes one, after the token check.
    if "owner" in action:
        problems.append(f"{kind}: owner is set by the daemon, not by the request")
    if kind == "jobs.priority" and "priority" in action and not (
            schema.whole(action["priority"]) and action["priority"] >= 0):
        problems.append("jobs.priority: priority must be a whole number of 0 or more")
    if kind == "jobs.reorder" and "position" in action and not (
            schema.whole(action["position"]) and action["position"] >= 0):
        problems.append("jobs.reorder: position must be a whole number of 0 or more")
    if kind == "jobs.queue_job" and action.get("job_kind") not in schema.CHILD_KINDS:
        problems.append(f"jobs.queue_job: job_kind must be one of {', '.join(sorted(schema.CHILD_KINDS))}")
    # Step 8: a step the owner set to run by itself (after-run steps) is queued with the schedule's go-ahead, which
    # gives its child no owner go-ahead. Step 9: the terminal's own go-ahead. Never an agent's.
    if kind == "jobs.queue_job" and action.get("consent", schema.CONSENT_CLICK) not in QUEUE_JOB_CONSENTS:
        problems.append(f"jobs.queue_job: consent must be one of {', '.join(QUEUE_JOB_CONSENTS)}")
    # Pause After {language} is the one variant of Pause; anything but a boolean is a malformed request.
    if kind == "jobs.pause" and not isinstance(action.get("after_language", False), bool):
        problems.append("jobs.pause: after_language must be true or false")
    if kind == "setup.apply" and action.get("confirmed_by") != "click":
        problems.append("setup.apply: confirmed_by must be 'click' (WS22: fix only after a preview)")
    return problems


def ok(kind: str, result: Mapping | None = None) -> dict:
    """A success envelope; fields in ``NEVER_ECHOED`` are dropped from the result."""
    clean = {k: v for k, v in dict(result or {}).items() if k not in NEVER_ECHOED}
    return {"ok": True, "kind": kind, "result": clean}


def error(kind: str, code: str, problems: list[str] | None = None, cause: Mapping | None = None) -> dict:
    """A failure envelope with one of ``ERRORS``.

    *cause* (optional) is the plain what/why/todo record of an unexpected failure plus its ``reference`` and
    ``log`` path, so a screen words the failure without parsing ``problems``.
    """
    if code not in ERRORS:
        raise ValueError(f"unknown error code {code!r}")
    body = {"code": code, "problems": list(problems or [])}
    # Only an unexpected failure carries a cause; every other refusal keeps the exact shape it always had.
    if cause:
        body["cause"] = dict(cause)
    return {"ok": False, "kind": kind, "error": body}


def job_from_queue_action(action: Mapping, owner: Mapping, now) -> dict:
    """The job.v1 record for a ``jobs.queue`` action; raises ``schema.JobRefused``.

    *owner* is the record the server made after checking the token
    (``schema.owner_record(surface, now, session_verified=True)``).
    """
    extra = {k: action[k] for k in QUEUE_OPTIONAL if k in action and k != "expires_at"}
    expires = action.get("expires_at")
    return schema.new_job(owner, action["project"], action["locales"], now, levels=action["levels"],
                          window=action["window"],
                          expires_at=clock.parse(expires) if expires else None, **extra)


def job_from_queue_job_action(action: Mapping, owner: Mapping, now) -> dict:
    """The job.v2 record for a ``jobs.queue_job`` action; raises ``schema.JobRefused``.

    The click that sent the action is the job's go-ahead (Activity plan 5.7): ``consent.by`` is ``click`` on the
    surface of the *owner* record the server made after checking the token. A step the owner set to run by itself
    asks for ``schedule`` instead (Step 8: the steps after translation), which gives its child no go-ahead.
    """
    extra = {k: action[k] for k in QUEUE_JOB_OPTIONAL if k in action}
    by = action.get("consent", schema.CONSENT_CLICK)
    consent = schema.consent_record(by if by in QUEUE_JOB_CONSENTS else schema.CONSENT_CLICK, owner.get("surface"), now)
    command = action["command"] if isinstance(action["command"], Mapping) else {}
    return schema.new_child_job(owner, action["job_kind"], command, now, consent=consent, **extra)
