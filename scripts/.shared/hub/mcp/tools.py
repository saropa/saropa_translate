"""The MCP tools: read, preview and act, over the hub library (WS25 tasks 2 and 3).

Three tiers, marked with MCP annotations so every client shows the right
prompt:

* **read** (``readOnlyHint``): what a person sees on the dashboard.
* **preview** (``readOnlyHint``): computes a change and writes nothing
  (``audit_project`` writes only the audit JSON in the hub folder, as the
  CLI does).
* **act** (``destructiveHint``): runs or writes, governed by the agent
  access setting (``access``, ruling D36). Under ``ask`` an act becomes a
  proposal the user approves with a click; under ``read`` and ``off`` act
  tools are not listed and refused if called.

What an act may do, and what it never does:

* ``start_translation_job`` puts a request in the agent inbox
  (``requests``); the daemon queues it under an agent record and runs it
  like any other job (admission, daily cap, job limits, pause and cancel).
  This process never starts a model.
* ``set_value``, ``remove_keys`` write through ``commit_value`` (C6) with the
  agent's provenance (actor ``agent``, a machine value): approved,
  protected and blocked strings are refused, and no finding can be accepted.
  ``make_variants`` writes rule-made values (WS24, no model).
* Writes go only into registered projects whose migration the owner
  approved (D30). No tool writes a US English source file (C6).

Descriptions and messages are UI strings: they live in the hub catalog
``mcp.json`` (WS21), US English source.
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub import linkmark
from hub.l10n import t

from . import access, bridge, requests, schema_check

READ = "read"
PREVIEW = "preview"
ACT = "act"
TIERS = (READ, PREVIEW, ACT)
# Shared input pieces.
_NAME = {"type": "string", "minLength": 1, "maxLength": 100}
_LOCALE = {"type": "string", "minLength": 2, "maxLength": 35}
_TEXT = {"type": "string", "minLength": 1, "maxLength": 300}
_LOCALES = {"type": "array", "items": _LOCALE, "maxItems": 100}
_KEYS = {"type": "array", "items": _TEXT, "maxItems": 500}
_LEVELS = {"type": "array", "items": {"type": "string", "enum": ["missing", "failed", "outdated"]},
           "minItems": 1, "maxItems": 3}
# Every structured result is an object; the documents inside keep their own schemas (C5, C17, ...).
OBJECT = {"type": "object"}


def _input(props: Mapping | None = None, required: tuple[str, ...] = ()) -> dict:
    """An input schema: an object with these properties, nothing else."""
    out = {"type": "object", "properties": dict(props or {}), "additionalProperties": False}
    if required:
        out["required"] = list(required)
    return out


class ToolError(Exception):
    """A tool that ran but refused or failed; the agent sees the message as an error result."""

    def __init__(self, message: str, problems: list[str] | None = None):
        """Keep the reasons beside the message."""
        super().__init__(message)
        self.problems = list(problems or [])


@dataclass
class Context:
    """What one call knows about where it runs.

    Fields:
        root: the hub folder (``hub.settings.paths.hub_root``).
        client: the MCP client's name, as it sent it (shown, trusted for nothing).
        agent_env: agent variables of this process (recorded on requests).
        backup_root: where writes keep their backups (default ``<hub>/backups``).
    """

    root: Path
    client: str = "unknown client"
    agent_env: list[str] = field(default_factory=list)
    backup_root: Path | None = None

    @property
    def backups(self) -> Path:
        """The backup folder for agent writes: the same one the dashboard uses."""
        return self.backup_root or (self.root / "backups")


@dataclass(frozen=True)
class Tool:
    """One tool: name, tier, input schema and the function that answers it."""

    name: str
    tier: str
    input: dict
    handler: Callable[[Context, dict], dict]
    # The argument naming the project whose access level applies (None: the shared level).
    project_arg: str | None = "project"
    output: dict = field(default_factory=lambda: dict(OBJECT))

    @property
    def title(self) -> str:
        """Short title from the catalog."""
        return t(f"mcp.tool.{self.name}.title")

    def describe(self) -> dict:
        """The ``tools/list`` entry."""
        read_only = self.tier != ACT
        return {"name": self.name, "title": self.title, "description": t(f"mcp.tool.{self.name}.help"),
                "inputSchema": self.input, "outputSchema": self.output,
                "annotations": {"title": self.title, "readOnlyHint": read_only, "destructiveHint": not read_only,
                                "idempotentHint": read_only, "openWorldHint": False}}


# ----- helpers -------------------------------------------------------------


def _registry(ctx: Context):
    """Registered projects; a damaged registry is a tool error."""
    from hub.settings import registry  # noqa: PLC0415
    try:
        return registry.load(ctx.root)
    except registry.RegistryError as exc:
        raise ToolError(t("mcp.error.registry", detail=str(exc))) from exc


def _entry(ctx: Context, name: str):
    """The registered project *name*; agents name projects, never folders."""
    from hub.settings import registry  # noqa: PLC0415
    entry = registry.find(_registry(ctx), name)
    if entry is None:
        raise ToolError(t("mcp.error.no_project", project=name))
    return entry


def _approved(ctx: Context, name: str):
    """The registered project *name*, refused unless the owner approved its migration (D30)."""
    entry = _entry(ctx, name)
    if not entry.migration_approved:
        raise ToolError(t("mcp.error.not_approved", project=name))
    return entry


def _cli(ctx: Context, argv: list[str], *, json_out: bool = True) -> dict:
    """Run one CLI command; the parsed JSON (or text), the exit code and any error lines."""
    out = bridge.run(ctx.root, argv)
    result: dict = {"exit_code": out.code}
    if json_out:
        try:
            result["data"] = out.json()
        except ValueError:
            # A command that refused prints text, not JSON: show the text instead.
            result["data"] = None
            result["text"] = out.out.strip()
    else:
        result["text"] = out.out.strip()
    if out.err.strip():
        result["errors"] = out.err.strip().splitlines()
    return result


def _plain(args: Mapping, name: str) -> str:
    """One agent-supplied argument, checked so it cannot be read as an option."""
    try:
        return bridge.plain(args[name], name)
    except bridge.BadArgument as exc:
        raise ToolError(str(exc)) from exc


def _plains(values: list, what: str) -> list[str]:
    """Every value of a list, checked as ``_plain``."""
    try:
        return [bridge.plain(v, what) for v in values]
    except bridge.BadArgument as exc:
        raise ToolError(str(exc)) from exc


def _daemon_file(ctx: Context, name: str) -> dict | None:
    """``<hub>/daemon/<name>`` as JSON, or None (no daemon, or damaged)."""
    path = Path(ctx.root) / "daemon" / name
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def daemon_running(ctx: Context) -> bool:
    """True when a daemon wrote its session file (its token is never read here)."""
    return (Path(ctx.root) / "daemon" / "session.json").is_file()


# ----- read tools ----------------------------------------------------------


def hub_status(ctx: Context, args: dict) -> dict:
    """Projects, the last audit, the daemon state and the agent access level."""
    from hub import audit  # noqa: PLC0415
    from hub.settings import paths  # noqa: PLC0415
    projects = [{"name": e.name, "active": e.active, "editable": e.migration_approved,
                 "agents_access": access.for_project(ctx.root, e.name).level} for e in _registry(ctx)]
    latest = audit.latest_audit(paths.audits_folder(ctx.root))
    last = None
    if latest is not None:
        try:
            doc = json.loads(latest.read_text(encoding="utf-8"))
            last = {"file": latest.name, "generated_at": doc.get("generated_at"),
                    "projects": len(doc.get("projects") or [])}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            last = {"file": latest.name, "damaged": True}
    status = _daemon_file(ctx, "status.json")
    return {"projects": projects, "last_audit": last,
            "daemon": {"running": daemon_running(ctx), "state": (status or {}).get("daemon")},
            "agents": {"access": access.for_project(ctx.root).level, "levels": list(access.LEVELS)}}


def get_view(ctx: Context, args: dict) -> dict:
    """One dashboard view (``report-data.v1``), as the live dashboard shows it."""
    from daemon import api  # noqa: PLC0415
    from daemon import server as srv  # noqa: PLC0415
    from daemon.hub_backend import HubBackend  # noqa: PLC0415
    from daemon import clock  # noqa: PLC0415
    name = args["name"]
    if name not in api.VIEWS:
        raise ToolError(t("mcp.error.view", name=name, known=", ".join(api.VIEWS)))
    # No queue: building pages never touches it; the jobs view reads the daemon's status file.
    backend = HubBackend(ctx.root, None, lambda: _daemon_file(ctx, "status.json") or {}, clock=clock.SystemClock())
    # The page parameters: a project page is named by "name", a language page by "locale".
    params = {"locale": args["locale"]} if "locale" in args else {}
    if "project" in args:
        params["name"] = args["project"]
    return {"view": name, "data": srv.resolve_view(backend.bundle(), name, params)}


def list_findings(ctx: Context, args: dict) -> dict:
    """Findings of the newest audit, filtered."""
    argv = ["findings", "list", "--format", "json"]
    for arg, flag in (("project", "--project"), ("locale", "--locale"), ("check", "--check")):
        if arg in args:
            argv += [flag, _plain(args, arg)]
    if "severity" in args:
        argv += ["--severity", args["severity"]]
    return _cli(ctx, argv)


def explain_check(ctx: Context, args: dict) -> dict:
    """What a check id means and how a finding of it is fixed."""
    from hub.validate import findings as vf  # noqa: PLC0415
    check = args["check_id"]
    if check not in vf.CHECKS:
        raise ToolError(t("mcp.error.check", check=check))
    return {"check_id": check, "severity": vf.CHECKS[check], "blocks_write": vf.CHECKS[check] == vf.HARD,
            "since_validator": vf.HARD_CHECK_VERSIONS.get(check), "what": t(f"mcp.check.{check}.what"),
            # The answer is read in an MCP client, which draws Markdown: a place the fix names (Problems) is a link.
            "fix": linkmark.render(t(f"mcp.check.{check}.fix"), linkmark.MARKDOWN)}


def doctor(ctx: Context, args: dict) -> dict:
    """The configuration check of one project (WS06 rules)."""
    return _cli(ctx, ["doctor", "--config", _entry(ctx, _plain(args, "project")).name, "--json"])


def setup_check(ctx: Context, args: dict) -> dict:
    """This PC's setup items (C16) from the stored profile."""
    return _cli(ctx, ["setup", "check", "--json"])


def key_scan(ctx: Context, args: dict) -> dict:
    """Keys used but missing, present but unused, and dynamic (C17)."""
    return _cli(ctx, ["keyscan", "scan", _entry(ctx, _plain(args, "project")).name, "--format", "json"])


def list_levels(ctx: Context, args: dict) -> dict:
    """The quality level of each string (C12), filtered."""
    argv = ["levels", "list", _entry(ctx, _plain(args, "project")).name, "--format", "json"]
    for arg, flag in (("locale", "--locale"), ("level", "--level"), ("key", "--key")):
        if arg in args:
            argv += [flag, _plain(args, arg)]
    return _cli(ctx, argv)


def jobs_status(ctx: Context, args: dict) -> dict:
    """The daemon's job status (``jobs.v1``) and whether it runs."""
    return {"running": daemon_running(ctx), "status": _daemon_file(ctx, "status.json")}


def read_catalog_entry(ctx: Context, args: dict) -> dict:
    """One key in US English and every language of a project."""
    from hub.lookup import index  # noqa: PLC0415
    entry = _entry(ctx, _plain(args, "project"))
    try:
        found = index.ProjectIndex(entry.path, ctx.root).lookup(args["key"])
    except index.UnknownKey as exc:
        raise ToolError(t("mcp.error.no_key", name=args["key"])) from exc
    except index.NoFiles as exc:
        raise ToolError(t("mcp.error.no_files", project=entry.name)) from exc
    return {"project": entry.name, "key": args["key"], "english": found.get("english"),
            "values": found.get("values")}


def agent_request_status(ctx: Context, args: dict) -> dict:
    """Where an agent request or proposal stands."""
    try:
        return requests.status(ctx.root, args["request_id"])
    except requests.RequestError as exc:
        raise ToolError(str(exc)) from exc


# ----- preview tools -------------------------------------------------------


def audit_project(ctx: Context, args: dict) -> dict:
    """Audit one project now (writes only the audit JSON in the hub folder)."""
    return _cli(ctx, ["audit", _entry(ctx, _plain(args, "project")).name], json_out=False)


def _string_target(project, key: str, locale: str, resource: str | None):
    """The one locale file of *project* that takes *key* in *locale*."""
    from hub.cli.set import _targets  # noqa: PLC0415 - the manual write's own resource choice (WS09)
    targets = _targets(project, key, locale)
    if resource:
        targets = [r for r in targets if r.path == resource.replace("\\", "/")]
    if not targets:
        raise ToolError(t("write.set.no_resource", string=key, locale=locale))
    if len(targets) > 1:
        raise ToolError(t("write.set.ambiguous", string=key, locale=locale,
                          paths=", ".join(r.path for r in targets)))
    return targets[0]


def _project_ref(ctx: Context, entry):
    """The write path's view of a registered project."""
    from hub.write import ProjectRef  # noqa: PLC0415
    from hub.settings import paths  # noqa: PLC0415
    return ProjectRef.load(entry.path, entry.name, ctx.backups, fallback=paths.hub_config_file(ctx.root, entry.name))


def preview_set_value(ctx: Context, args: dict) -> dict:
    """Run the write path's checks on a value without writing it."""
    from hub.memory import levels as lv  # noqa: PLC0415
    from hub.memory._common import StringId  # noqa: PLC0415
    from hub.memory.known_bad import KnownBadStore  # noqa: PLC0415
    from hub.memory.protected import ProtectedStore  # noqa: PLC0415
    from hub.validate import HARD, validate  # noqa: PLC0415
    from hub.write import commit  # noqa: PLC0415 - its own resolve and context helpers, so the checks match
    entry = _entry(ctx, _plain(args, "project"))
    project = _project_ref(ctx, entry)
    key, locale, value = args["key"], _plain(args, "locale"), args["value"]
    ref = _string_target(project, key, locale, args.get("resource"))
    try:
        adapter, sources, res = commit._resolve(project, ref)
        found, _ = commit._entry(project, adapter, ref, sources, key)
    except commit.RefusedWrite as exc:
        raise ToolError(str(exc), list(exc.reasons)) from exc
    sid = StringId(ref.path, key, locale)
    ctx_ = commit.validate_context(project, res, found, locale,
                                   KnownBadStore.for_project(project.root).values_for(sid))
    results = validate(found.english, value, ctx_)
    level = lv.LevelStore.for_project(project.root).level(sid, "translated" if found.value is not None else "missing")
    reasons = [f.check_id for f in results if f.severity == HARD]
    # The English-copy rule of the write path (plan 3.9).
    if value.strip() and value.strip() == found.english.strip() and \
            not project.config.identical_ok(res.name, key, locale, found.english):
        reasons.append(commit.ENGLISH_COPY)
    # What an agent write (a machine write) would also meet.
    if level == "blocked":
        reasons.append(commit.BLOCKED)
    elif lv.is_approved(level):
        reasons.append(commit.APPROVED)
    elif ProtectedStore.for_project(project.root).protection(sid) is not None:
        reasons.append(commit.PROTECTED)
    return {"project": entry.name, "key": key, "locale": locale, "resource": ref.path,
            "english": found.english, "current": found.value, "level": level, "would_write": not reasons,
            "refusals": reasons, "findings": [{"check_id": f.check_id, "severity": f.severity, "detail": f.detail}
                                              for f in results]}


def preview_variants(ctx: Context, args: dict) -> dict:
    """What the English variant rules would write (WS24, no model)."""
    argv = ["variants", _entry(ctx, _plain(args, "project")).name, "--dry-run", "--json"]
    for tag in _plains(args.get("locales") or [], "locales"):
        argv += ["--locale", tag]
    return _cli(ctx, argv)


def estimate_run(ctx: Context, args: dict) -> dict:
    """The translation run estimate and every request it would send; contacts nothing."""
    argv = ["run", _entry(ctx, _plain(args, "project")).name, "--dry-run", "--json"]
    for tag in _plains(args.get("locales") or [], "locales"):
        argv += ["--locale", tag]
    for level in args.get("levels") or []:
        argv += ["--level", level]
    for key in _plains(args.get("keys") or [], "keys"):
        argv += ["--key", key]
    if "limit" in args:
        argv += ["--limit", str(args["limit"])]
    return _cli(ctx, argv)


def preview_setup_fix(ctx: Context, args: dict) -> dict:
    """The change one setup fix would make (C16); applying it stays a click (WS22)."""
    return _cli(ctx, ["setup", "fix", _plain(args, "item_id"), "--preview"], json_out=False)


def preview_key_removal(ctx: Context, args: dict) -> dict:
    """The diff that removing unused keys would make (WS23)."""
    entry = _entry(ctx, _plain(args, "project"))
    keys = _plains(args["keys"], "keys")
    return _cli(ctx, ["keyscan", "remove", entry.name, "--resource", _plain(args, "resource"), "--preview",
                      "--", *keys], json_out=False)


# ----- act tools -----------------------------------------------------------


def agent_provenance(client: str):
    """Provenance of a value an agent wrote: a machine value (actor ``agent``, tier ``llm_api``)."""
    from hub.memory.provenance import Provenance  # noqa: PLC0415
    from hub.validate import VALIDATOR_VERSION  # noqa: PLC0415
    return Provenance(tier="llm_api", engine="agent", model=client[:100], model_digest=None, prompt_version=None,
                      validator_version=VALIDATOR_VERSION, actor="agent")


def _run_id(prefix: str) -> str:
    """A run id for one agent write (a safe folder name)."""
    import datetime as _dt  # noqa: PLC0415
    import uuid  # noqa: PLC0415
    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:8]}"


def do_set_value(ctx: Context, args: Mapping) -> dict:
    """Write or remove one value through ``commit_value`` as the agent (a machine write)."""
    from hub.write import RefusedWrite, commit_value, end_run  # noqa: PLC0415
    from hub.write.backup import BackupError  # noqa: PLC0415
    entry = _approved(ctx, _plain(args, "project"))
    project = _project_ref(ctx, entry)
    key, locale = args["key"], _plain(args, "locale")
    ref = _string_target(project, key, locale, args.get("resource"))
    run_id = _run_id("agent-set")
    reason = args.get("reason")
    # A removal is a C12 clear, which needs a reason: say who removed it when the agent gave none.
    if args.get("value") is None and not reason:
        reason = f"removed at the user's direction by the agent {ctx.client[:60]}"
    try:
        result = commit_value(project, ref, key, locale, args.get("value"), agent_provenance(ctx.client),
                              run_id=run_id, reason=reason)
    except RefusedWrite as exc:
        end_run(run_id)
        raise ToolError(t("mcp.act.refused", detail=str(exc)), list(exc.reasons)
                        + [f.check_id for f in exc.findings]) from exc
    except BackupError as exc:
        end_run(run_id)
        raise ToolError(t("write.set.backup_error", error=str(exc))) from exc
    report = end_run(run_id)
    # The run-end check undid the write: say so, as the CLI does.
    if not report.ok:
        raise ToolError(t("mcp.act.undone"), list(report.restored))
    return {"project": entry.name, "key": key, "locale": locale, "resource": result.path,
            "changed": result.changed, "removed": result.value is None, "level": result.level_to,
            "soft_findings": [f.check_id for f in result.soft_findings]}


def do_make_variants(ctx: Context, args: Mapping) -> dict:
    """Make the English variant locales by the WS24 spelling rules (no model)."""
    entry = _approved(ctx, _plain(args, "project"))
    argv = ["variants", entry.name, "--backup-root", str(ctx.backups)]
    for tag in _plains(list(args.get("locales") or []), "locales"):
        argv += ["--locale", tag]
    return _cli(ctx, argv, json_out=False)


def do_remove_keys(ctx: Context, args: Mapping) -> dict:
    """Remove keys the key scan reports unused, through C6, as the agent."""
    from daemon import clock  # noqa: PLC0415
    from daemon.hub_backend import HubBackend  # noqa: PLC0415
    from daemon.server import ActionError  # noqa: PLC0415
    from hub.keyscan.remove import CONFIRM_AGENT  # noqa: PLC0415
    entry = _approved(ctx, _plain(args, "project"))
    backend = HubBackend(ctx.root, None, dict, clock=clock.SystemClock())
    try:
        return backend._keyscan({"project": entry.name, "keys": _plains(list(args["keys"]), "keys")}, True,
                                confirmed_by=CONFIRM_AGENT, provenance=agent_provenance(ctx.client),
                                label=f"agent removal of unused keys ({ctx.client[:60]})")
    except ActionError as exc:
        raise ToolError(t("mcp.act.refused", detail="; ".join(exc.problems)), exc.problems) from exc


def _job_arguments(args: Mapping) -> dict:
    """The job fields of a ``start_translation_job`` call, checked as the daemon will check them."""
    _plains(list(args["locales"]), "locales")
    _plains(list(args.get("keys") or []), "keys")
    return {k: args[k] for k in ("locales", "levels", "keys", "window", "max_strings") if k in args}


def _act(name: str, carry_out: Callable[[Context, Mapping], dict]) -> Callable[[Context, dict], dict]:
    """An act handler: refuse, propose (``ask``) or carry out, by the project's access level."""

    def handler(ctx: Context, args: dict) -> dict:
        project = _plain(args, "project")
        level = access.for_project(ctx.root, project)
        refusal = level.act_refusal()
        if refusal is not None:
            raise ToolError(t("mcp.act.not_allowed", reason=refusal))
        _entry(ctx, project)
        arguments = _job_arguments(args) if name == requests.JOB_TOOL else dict(args)
        record = requests.make(name, arguments, client=ctx.client, access=level.level, agent_env=ctx.agent_env,
                               project=project)
        # ask: nothing happens until the user clicks Approve.
        if level.proposes:
            rid = requests.propose(ctx.root, record)
            return {"status": requests.PENDING, "request_id": rid, "message": t("mcp.act.proposed")}
        # A job always goes through the daemon: this process never starts a model.
        if name == requests.JOB_TOOL:
            rid = requests.submit(ctx.root, record)
            running = daemon_running(ctx)
            return {"status": requests.WAITING, "request_id": rid, "daemon_running": running,
                    "message": t("mcp.act.job_waiting" if running else "mcp.act.job_no_daemon")}
        result = carry_out(ctx, args)
        requests.log(ctx.root, {"event": "act", "request_id": record["request_id"], "tool": name,
                                "project": project, "client": ctx.client, "access": level.level})
        return {"status": requests.DONE, "request_id": record["request_id"], "result": result}

    return handler


# The functions an approved proposal runs (the daemon's backend calls carry_out_proposal).
CARRY_OUT: dict[str, Callable[[Context, Mapping], dict]] = {
    "set_value": do_set_value, "make_variants": do_make_variants, "remove_keys": do_remove_keys,
}


def carry_out_proposal(root: Path, record: Mapping) -> dict:
    """Carry out an approved non-job proposal; raises ValueError (``ToolError`` text) to refuse."""
    func = CARRY_OUT.get(record.get("tool"))
    if func is None:
        raise ValueError(f"unknown proposal tool {record.get('tool')!r}")
    ctx = Context(Path(root), str(record.get("client") or "unknown client"))
    args = {**dict(record.get("arguments") or {}), "project": record.get("project")}
    try:
        return {"result": func(ctx, args)}
    except ToolError as exc:
        raise ValueError("; ".join([str(exc), *exc.problems])) from exc


def _start_job_noop(ctx: Context, args: Mapping) -> dict:
    """Never called: a job is always handed to the daemon by ``_act``."""
    raise ToolError("internal: a job is handed to the daemon")


# ----- the table -----------------------------------------------------------

_PROJECT = _input({"project": _NAME}, ("project",))

TOOLS: tuple[Tool, ...] = (
    # Read.
    Tool("hub_status", READ, _input(), hub_status, None),
    Tool("get_view", READ, _input({"name": {"type": "string", "enum": [
        "meta", "overview", "project", "language", "findings", "levels", "models", "config", "jobs", "pc",
        "setup", "keyscan"]}, "project": _NAME, "locale": _LOCALE}, ("name",)), get_view, None),
    Tool("list_findings", READ, _input({"project": _NAME, "locale": _LOCALE, "check": _TEXT,
                                        "severity": {"type": "string", "enum": ["hard", "soft"]}}),
         list_findings, None),
    Tool("explain_check", READ, _input({"check_id": _TEXT}, ("check_id",)), explain_check, None),
    Tool("doctor", READ, _PROJECT, doctor),
    Tool("setup_check", READ, _input(), setup_check, None),
    Tool("key_scan", READ, _PROJECT, key_scan),
    Tool("list_levels", READ, _input({"project": _NAME, "locale": _LOCALE, "key": _TEXT, "level": {
        "type": "string", "enum": ["missing", "failed", "translated", "blind_approved", "native_approved",
                                   "blocked", "outdated"]}}, ("project",)), list_levels),
    Tool("jobs_status", READ, _input(), jobs_status, None),
    Tool("read_catalog_entry", READ, _input({"project": _NAME, "key": _TEXT}, ("project", "key")),
         read_catalog_entry),
    Tool("agent_request_status", READ, _input({"request_id": {"type": "string", "maxLength": 40}},
                                              ("request_id",)), agent_request_status, None),
    # Preview.
    Tool("audit_project", PREVIEW, _PROJECT, audit_project),
    Tool("preview_set_value", PREVIEW, _input({"project": _NAME, "key": _TEXT, "locale": _LOCALE,
                                               "value": {"type": "string", "maxLength": 20000},
                                               "resource": _TEXT}, ("project", "key", "locale", "value")),
         preview_set_value),
    Tool("preview_variants", PREVIEW, _input({"project": _NAME, "locales": _LOCALES}, ("project",)),
         preview_variants),
    Tool("estimate_run", PREVIEW, _input({"project": _NAME, "locales": _LOCALES, "levels": _LEVELS, "keys": _KEYS,
                                          "limit": {"type": "integer", "minimum": 1}}, ("project",)), estimate_run),
    Tool("preview_setup_fix", PREVIEW, _input({"item_id": _TEXT}, ("item_id",)), preview_setup_fix, None),
    Tool("preview_key_removal", PREVIEW, _input({"project": _NAME, "resource": _TEXT,
                                                 "keys": {**_KEYS, "minItems": 1}}, ("project", "resource", "keys")),
         preview_key_removal),
    # Act (D36).
    Tool("start_translation_job", ACT, _input({
        "project": _NAME, "locales": {**_LOCALES, "minItems": 1}, "levels": _LEVELS, "keys": _KEYS,
        "window": {"type": "string", "enum": ["now", "idle", "overnight"]},
        "max_strings": {"type": "integer", "minimum": 1}}, ("project", "locales")),
         _act(requests.JOB_TOOL, _start_job_noop)),
    Tool("set_value", ACT, _input({"project": _NAME, "key": _TEXT, "locale": _LOCALE,
                                   "value": {"type": ["string", "null"], "maxLength": 20000},
                                   "resource": _TEXT, "reason": {"type": "string", "maxLength": 500}},
                                  ("project", "key", "locale", "value")), _act("set_value", do_set_value)),
    Tool("make_variants", ACT, _input({"project": _NAME, "locales": _LOCALES}, ("project",)),
         _act("make_variants", do_make_variants)),
    Tool("remove_keys", ACT, _input({"project": _NAME, "keys": {**_KEYS, "minItems": 1}}, ("project", "keys")),
         _act("remove_keys", do_remove_keys)),
)
BY_NAME = {tool.name: tool for tool in TOOLS}


def listed(level: access.Access) -> list[Tool]:
    """The tools *level* lists: none under ``off``; reads under ``read``; everything above."""
    if not level.lists_reads:
        return []
    return [tool for tool in TOOLS if tool.tier != ACT or level.lists_acts]


def widest(root: Path) -> access.Access:
    """The widest level of the hub and its projects: what ``tools/list`` shows.

    Each call is checked again against its own project's level, so a
    project override can only narrow what that project allows.
    """
    from hub.settings import registry  # noqa: PLC0415
    levels = [access.for_project(root)]
    try:
        levels += [access.for_project(root, e.name) for e in registry.load(root)]
    except registry.RegistryError:
        pass
    return max(levels, key=lambda a: access.LEVELS.index(a.level))


def call(ctx: Context, name: str, args: object) -> dict:
    """Run tool *name*; returns its structured result or raises ``ToolError`` (refusals, bad input)."""
    tool = BY_NAME.get(name)
    if tool is None:
        raise KeyError(name)
    args = {} if args is None else args
    problems = schema_check.problems(args, tool.input)
    if problems:
        raise ToolError(t("mcp.error.arguments"), problems)
    # The level of the project the call names (or the hub's) decides, every call.
    project = args.get(tool.project_arg) if tool.project_arg else None
    level = access.for_project(ctx.root, project if isinstance(project, str) else None)
    if not level.lists_reads or (tool.tier == ACT and not level.lists_acts):
        raise ToolError(t("mcp.act.not_allowed", reason=f"agents.access is {level.level}"))
    return tool.handler(ctx, dict(args))


def agent_env() -> list[str]:
    """Agent variables of this process (recorded on requests, never used to allow anything)."""
    from hub.engines.gate import agent_variables  # noqa: PLC0415
    return agent_variables(os.environ)
