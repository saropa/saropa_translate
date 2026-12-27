"""Agent requests and proposals on disk (WS25 task 3, ruling D36).

The MCP server runs inside the agent's own process tree, where every model
gate refuses (contributor rule 1, ``hub.engines.gate``). It never starts a
model and never reads the daemon's session token. A translation job an
agent asks for travels as a file the daemon picks up:

``<hub>/agents/``
    ``inbox/<id>.json``      a job request, waiting for the daemon
    ``proposals/<id>.json``  an act the user must approve (level ``ask``)
    ``results/<id>.json``    what became of a request or a proposal
    ``log.jsonl``            one line per agent act or proposal decision

The daemon (``ingest``, every poll) reads the inbox, checks the access level
*again* for the job's project, makes an agent record (``daemon.schema``)
and queues the job, or refuses it with the reasons. A proposal is decided
only by a click on the dashboard or in the extension (``decide``); an
approved job proposal becomes an ordinary owner job with that click record.

Every file name is a fresh id (``a-`` and 32 hex digits), never text from
the agent, and records carry registry names and locale tags only, never a
path (C5).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path

SCHEMA = "agent-request.v1"
FOLDER = "agents"
INBOX = "inbox"
PROPOSALS = "proposals"
RESULTS = "results"
LOG = "log.jsonl"
# Request and proposal states.
WAITING = "waiting"      # in the inbox, the daemon has not read it yet
PENDING = "pending"      # a proposal waiting for Approve or Reject
QUEUED = "queued"        # the daemon queued the job
DONE = "done"            # an approved non-job proposal was carried out
REFUSED = "refused"      # the daemon or the hub refused it (problems say why)
REJECTED = "rejected"    # the user clicked Reject
STATES = (WAITING, PENDING, QUEUED, DONE, REFUSED, REJECTED)
# Tools a request or proposal may name (the act tools of hub.mcp.tools).
JOB_TOOL = "start_translation_job"
ACT_TOOLS = (JOB_TOOL, "set_value", "make_variants", "remove_keys")
_ID = re.compile(r"^a-[0-9a-f]{32}$")


class RequestError(ValueError):
    """A request or proposal that cannot be read or decided."""


def folder(root: Path) -> Path:
    """``<hub>/agents``."""
    return Path(root) / FOLDER


def new_id() -> str:
    """A fresh request id: unique without a counter file, safe as a file name."""
    return "a-" + uuid.uuid4().hex


def _stamp(moment: _dt.datetime | None = None) -> str:
    """ISO 8601 UTC with a ``Z`` suffix, seconds precision."""
    moment = moment or _dt.datetime.now(_dt.timezone.utc)
    return moment.astimezone(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _write(path: Path, data: Mapping) -> None:
    """Write one JSON file atomically, readable by the current user only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    # 0o600 on POSIX; on Windows the per-user app data folder limits access (LOCAL-VERIFY).
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, path)


def _read(path: Path) -> dict | None:
    """One JSON object, or None when missing or damaged."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def log(root: Path, record: Mapping) -> None:
    """Append one line to ``log.jsonl`` (who, what, outcome; never a catalog value)."""
    path = folder(root) / LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"time": _stamp(), **record}, ensure_ascii=False)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")


def make(tool: str, arguments: Mapping, *, client: str, access: str, agent_env: list[str],
         project: str | None) -> dict:
    """A new request or proposal record (not yet written)."""
    if tool not in ACT_TOOLS:
        raise RequestError(f"unknown act tool {tool!r}")
    return {"schema": SCHEMA, "request_id": new_id(), "created_at": _stamp(), "tool": tool,
            "project": project, "arguments": dict(arguments), "client": client, "access": access,
            "agent_env": sorted(agent_env)}


def submit(root: Path, record: Mapping) -> str:
    """Put a job request in the inbox for the daemon; returns its id."""
    _write(folder(root) / INBOX / f"{record['request_id']}.json", {**record, "state": WAITING})
    log(root, {"event": "request", "request_id": record["request_id"], "tool": record["tool"],
               "project": record.get("project"), "client": record["client"], "access": record["access"]})
    return record["request_id"]


def propose(root: Path, record: Mapping) -> str:
    """Store a proposal (level ``ask``); returns its id."""
    _write(folder(root) / PROPOSALS / f"{record['request_id']}.json", {**record, "state": PENDING})
    log(root, {"event": "proposal", "request_id": record["request_id"], "tool": record["tool"],
               "project": record.get("project"), "client": record["client"]})
    return record["request_id"]


def _check_id(request_id: object) -> str:
    """*request_id* when it is a well-formed id (it becomes a file name)."""
    if not isinstance(request_id, str) or not _ID.match(request_id):
        raise RequestError("request_id: must be 'a-' and 32 hex digits")
    return request_id


def status(root: Path, request_id: str) -> dict:
    """Where a request or proposal stands: its result, its proposal or its inbox file."""
    rid = _check_id(request_id)
    base = folder(root)
    for sub in (RESULTS, PROPOSALS, INBOX):
        data = _read(base / sub / f"{rid}.json")
        if data is not None:
            return _public(data)
    raise RequestError(f"no request {rid}")


def _public(record: Mapping) -> dict:
    """A record as tools and pages show it: the value an agent proposed is kept (the user reviews it)."""
    keep = ("request_id", "created_at", "tool", "project", "arguments", "client", "access", "state",
            "job_id", "problems", "decided_at", "result")
    return {k: record[k] for k in keep if k in record}


def pending(root: Path) -> list[dict]:
    """Every proposal waiting for a decision, oldest first."""
    base = folder(root) / PROPOSALS
    rows = [_read(p) for p in sorted(base.glob("a-*.json"))] if base.is_dir() else []
    rows = [r for r in rows if r is not None and r.get("state") == PENDING]
    return [_public(r) for r in sorted(rows, key=lambda r: r.get("created_at", ""))]


def _finish(root: Path, record: Mapping, source: Path, state: str, **extra: object) -> dict:
    """Write the result file, remove the inbox or proposal file and log the outcome."""
    done = {**record, "state": state, "decided_at": _stamp(), **extra}
    _write(folder(root) / RESULTS / f"{record['request_id']}.json", done)
    try:
        source.unlink()
    except FileNotFoundError:
        pass
    log(root, {"event": state, "request_id": record["request_id"], "tool": record.get("tool"),
               "project": record.get("project"), "job_id": extra.get("job_id"),
               "problems": list(extra.get("problems") or [])})
    return _public(done)


# What the daemon passes in: queue a job (job record, agent level) -> job id; and the access lookup.
QueueJob = Callable[[dict, "str | None"], str]


def settle(root: Path, request_id: str, state: str, **extra: object) -> None:
    """Record how a queued change ended on its result file, so the agent's status call can say so."""
    path = folder(root) / RESULTS / f"{_check_id(request_id)}.json"
    record = _read(path)
    # No result file: nothing asks about this request any more.
    if record is not None:
        _write(path, {**record, "state": state, "decided_at": _stamp(), **extra})


def settle_unfinished(root: Path, request_id: str, problem: str) -> None:
    """Refuse a change still marked queued: its job ended (removed, stopped or crashed) without saying how."""
    record = _read(folder(root) / RESULTS / f"{_check_id(request_id)}.json")
    # A command that ran has already recorded its own end; that record stands.
    if record is not None and record.get("state") == QUEUED:
        settle(root, request_id, REFUSED, problems=[problem])


def settle_gone(root: Path, ended: Mapping) -> set:
    """Settle requests still marked queued whose job ended (*ended*: job id to final state).

    A change job records its own end; a translation job records none, so its final state is the answer.
    Returns the job ids whose record could not be written.
    """
    from hub.l10n import t  # noqa: PLC0415 - loaded on use
    unwritten = set()
    for path in (folder(root) / RESULTS).glob("a-*.json"):
        record = _read(path)
        if record is None or record.get("state") != QUEUED or record.get("job_id") not in ended:
            continue
        try:
            if ended[record["job_id"]] == "done" and record.get("tool") == JOB_TOOL:
                _write(path, {**record, "state": DONE, "decided_at": _stamp()})
            else:
                _write(path, {**record, "state": REFUSED, "decided_at": _stamp(), "problems": [t("mcp.act.job_ended")]})
        except OSError:
            # One unwritable record must not stop the others or the helper.
            unwritten.add(record["job_id"])
    return unwritten


def ingest(root: Path, queue_job: QueueJob, now: _dt.datetime) -> list[dict]:
    """Queue every request in the inbox (the daemon calls this each poll); returns the results.

    The access level is read again here, for the job's own project, so a
    request made just before the user lowered the level is refused.
    """
    from daemon import schema  # noqa: PLC0415 - the daemon's record rules
    from hub.mcp import access as acc  # noqa: PLC0415
    base = folder(root) / INBOX
    if not base.is_dir():
        return []
    results = []
    for path in sorted(base.glob("a-*.json")):
        record = _read(path)
        # A damaged or foreign file is set aside with a reason, never guessed at.
        if record is None or record.get("schema") != SCHEMA or record.get("tool") not in ACT_TOOLS:
            bad = {"request_id": path.stem, "tool": None, "project": None}
            results.append(_finish(root, bad, path, REFUSED, problems=["request file is damaged"]))
            continue
        args = record.get("arguments") or {}
        project = record.get("project")
        level = acc.for_project(root, project)
        refusal = level.act_refusal()
        if refusal is not None or level.level not in acc.ACTING:
            results.append(_finish(root, record, path, REFUSED,
                                   problems=[refusal or f"agents.access is {level.level}; use a proposal"]))
            continue
        confirmed = "setting" if level.level == acc.UNATTENDED else "client_prompt"
        owner = schema.agent_record(confirmed, str(record.get("client") or "unknown client"), level.level, now,
                                    agent_env=list(record.get("agent_env") or []))
        limits, window = job_limits(args, level)
        try:
            if record["tool"] == JOB_TOOL:
                job = schema.new_job(owner, str(project), list(args.get("locales") or []), now,
                                     levels=list(args.get("levels") or ["missing"]),
                                     keys=list(args.get("keys") or []), window=window, limits=limits,
                                     agent_level=level.effective)
            else:
                job = _change_job(root, record, owner, level.effective, now)
            job_id = queue_job(job, level.effective)
        except schema.JobRefused as exc:
            results.append(_finish(root, record, path, REFUSED, problems=list(exc.problems)))
            continue
        except ValueError as exc:
            results.append(_finish(root, record, path, REFUSED, problems=[str(exc)]))
            continue
        results.append(_finish(root, record, path, QUEUED, job_id=job_id))
    return results


def _change_job(root: Path, record: Mapping, owner: Mapping, agent_level: str, now: _dt.datetime) -> dict:
    """The job of an agent's write: ``mcp --carry-out`` with the agent's own consent.

    An agent consent gives the child neither the click confirmation nor the model go-ahead; the command checks
    the project's access level again when it runs.
    """
    from daemon import job_inputs, schema  # noqa: PLC0415
    from hub.mcp import tools  # noqa: PLC0415 - loaded on use
    project = str(record.get("project"))
    args = ["mcp", "--carry-out", job_inputs.write(root, dict(record)), "--settings-dir", str(root)]
    return schema.new_child_job(owner, schema.KIND_CHANGE, {"script": "translate", "args": args}, now,
                                project=project, label=tools.queued_label(record["tool"], project),
                                consent=schema.consent_record(schema.CONSENT_AGENT, schema.AGENT_SURFACE, now),
                                agent_level=agent_level)


def job_limits(args: Mapping, level) -> tuple[dict, str]:
    """``(limits, window)`` of an agent job: what it asked for, inside the project's caps when unattended."""
    from hub.mcp import access as acc  # noqa: PLC0415
    limits = {}
    wanted = args.get("max_strings")
    if wanted is not None:
        limits["max_strings"] = wanted
    window = args.get("window") or "now"
    # D36: an unattended job never exceeds the caps the user set for the project.
    if level.level == acc.UNATTENDED and level.caps is not None:
        caps = level.caps
        limits["max_strings"] = min(wanted, caps.max_strings) if isinstance(wanted, int) else caps.max_strings
        limits["max_gpu_hours"] = caps.max_gpu_hours
        window = caps.window
    return limits, window


def decide(root: Path, request_id: str, approve: bool, carry_out: Callable[[dict], dict]) -> dict:
    """Approve or reject one pending proposal after a click; returns the result record.

    *carry_out* runs an approved proposal (the daemon's backend: a job
    proposal becomes an owner job with the click record) and returns
    ``{"job_id": ...}`` or ``{"result": ...}``; it raises ValueError to refuse.
    """
    rid = _check_id(request_id)
    path = folder(root) / PROPOSALS / f"{rid}.json"
    record = _read(path)
    if record is None or record.get("state") != PENDING:
        raise RequestError(f"no pending proposal {rid}")
    if not approve:
        return _finish(root, record, path, REJECTED)
    try:
        outcome = carry_out(record)
    except ValueError as exc:
        problems = list(getattr(exc, "problems", None) or [str(exc)])
        return _finish(root, record, path, REFUSED, problems=problems)
    state = QUEUED if "job_id" in outcome else DONE
    return _finish(root, record, path, state, **outcome)
