"""MCP resources and prompts (WS25 plan, design decision 6).

Resources are large read-only data an agent can attach to its context:

* ``saropa://project/<name>/audit``: that project's part of the newest audit (C5);
* ``saropa://project/<name>/report``: the project's dashboard page model;
* ``saropa://project/<name>/catalog/<locale>``: every key of the project in
  US English and that locale, read only (no tool ever writes through it).

Prompts are ready-made tasks a client can offer in its menu:
``triage_project``, ``explain_finding`` and ``prepare_release_check``.
Their text is in the hub catalog (``mcp.json``).
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping

from hub.l10n import t

from . import tools
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

SCHEME = "saropa://"
_URI = re.compile(r"^saropa://project/([^/]{1,100})/(audit|report|catalog/([A-Za-z0-9_-]{2,35}))$")
JSON_TYPE = "application/json"
PROMPTS = {
    "triage_project": ("project",),
    "explain_finding": ("check_id",),
    "prepare_release_check": ("project",),
}


def templates() -> list[dict]:
    """The three URI templates."""
    return [{"uriTemplate": f"{SCHEME}project/{{name}}/{kind}", "name": f"project-{kind.split('/')[0]}",
             "title": t(f"mcp.resource.{kind.split('/')[0]}.title"),
             "description": t(f"mcp.resource.{kind.split('/')[0]}.help"), "mimeType": JSON_TYPE}
            for kind in ("audit", "report", "catalog/{locale}")]


def resources(ctx: tools.Context) -> list[dict]:
    """The audit and report resource of every registered project."""
    out = []
    for entry in tools._registry(ctx):
        for kind in ("audit", "report"):
            out.append({"uri": f"{SCHEME}project/{entry.name}/{kind}", "name": f"{entry.name}-{kind}",
                        "title": t(f"mcp.resource.{kind}.title"), "mimeType": JSON_TYPE})
    return out


def _audit(ctx: tools.Context, name: str) -> object:
    """The project's block of the newest audit, or None without one."""
    from hub import audit  # noqa: PLC0415
    from hub.settings import paths  # noqa: PLC0415
    latest = audit.latest_audit(paths.audits_folder(ctx.root))
    if latest is None:
        return None
    doc = safe_read.read_json(latest, "content._audit", encoding="utf-8")
    return next((p for p in doc.get("projects") or [] if p.get("name") == name), None)


def _catalog(ctx: tools.Context, name: str, locale: str) -> list[dict]:
    """Every key of the project's resources in US English and *locale*."""
    from hub.adapters import get as get_adapter  # noqa: PLC0415
    entry = tools._entry(ctx, name)
    project = tools._project_ref(ctx, entry)
    rows = []
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        sources = [r for r in refs if r.is_source]
        for ref in refs:
            # Only that locale's files; the source itself is listed through "english".
            if ref.is_source or ref.locale != locale:
                continue
            for source in sources:
                for item in adapter.read(project.root, ref, source):
                    rows.append({"resource": ref.path, "key": item.key, "english": item.english,
                                 "value": item.value})
    return rows


def read(ctx: tools.Context, uri: object) -> dict:
    """One resource's contents; ValueError for an unknown URI."""
    match = _URI.match(uri) if isinstance(uri, str) else None
    if match is None:
        raise ValueError(f"unknown resource {uri!r}")
    name, kind, locale = match.group(1), match.group(2), match.group(3)
    # The project's own access level decides (a project set to off reads nothing).
    from . import access  # noqa: PLC0415
    if not access.for_project(ctx.root, name).lists_reads:
        raise ValueError(f"agents.access is off for {name}")
    tools._entry(ctx, name)
    if kind == "audit":
        data = _audit(ctx, name)
    elif kind == "report":
        data = tools.get_view(ctx, {"name": "project", "project": name})["data"]
    else:
        data = _catalog(ctx, name, locale)
    return {"uri": uri, "mimeType": JSON_TYPE, "text": json.dumps(data, ensure_ascii=False, default=str)}


def prompts() -> list[dict]:
    """The prompt list with their arguments."""
    return [{"name": name, "title": t(f"mcp.prompt.{name}.title"), "description": t(f"mcp.prompt.{name}.help"),
             "arguments": [{"name": a, "description": t(f"mcp.prompt.arg.{a}"), "required": True} for a in args]}
            for name, args in PROMPTS.items()]


def prompt(name: object, arguments: Mapping) -> dict:
    """One prompt's messages with its arguments filled in; ValueError for a bad name or a missing argument."""
    if name not in PROMPTS:
        raise ValueError(f"unknown prompt {name!r}")
    missing = [a for a in PROMPTS[name] if not isinstance(arguments.get(a), str) or not arguments[a].strip()]
    if missing:
        raise ValueError(f"missing argument(s): {', '.join(missing)}")
    params = {a: arguments[a].strip()[:100] for a in PROMPTS[name]}
    return {"description": t(f"mcp.prompt.{name}.help"),
            "messages": [{"role": "user", "content": {"type": "text", "text": t(f"mcp.prompt.{name}.text", **params)}}]}
