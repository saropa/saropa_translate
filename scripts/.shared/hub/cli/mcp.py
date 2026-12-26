"""``translate.py mcp``: the MCP server for LLM agents, on stdio (WS25, ruling D36).

The agent client starts this command and talks to it over its stdin and
stdout (Claude Code through the plugin's ``.mcp.json``, VS Code through the
extension's server definition, Claude desktop through its config). It stops
when the client closes the pipe. ``--list-tools`` prints the tools the
current ``agents.access`` level lists, as JSON, and exits (a check for a
person; no client needed).

What an agent may do is the user's setting ``agents.access`` (off, read,
ask, user_directed by default, unattended); see ``hub.mcp.access``. The
server opens no port and never starts a model.
"""
from __future__ import annotations

import json
from pathlib import Path

from hub.l10n import t

from . import _common

NAME = "mcp"
HELP = "mcp.cli.help"


def configure(parser) -> None:
    """Options of ``mcp``."""
    parser.add_argument("--list-tools", dest="list_tools", action="store_true", help=t("mcp.cli.opt.list_tools"))
    parser.add_argument("--carry-out", dest="carry_out", metavar="FILE", help=t("mcp.cli.opt.carry_out"))


def _carry_out(root: Path, source: str) -> int:
    """Run one queued agent change (the helper's job); 0 done, 1 refused.

    Allowed only as the gates were before it was queued: the owner clicked Approve (the job carries that click),
    or the project's access level lets the agent act without asking, read again now.
    """
    from hub.mcp import access, requests, tools  # noqa: PLC0415 - loaded only for this command
    try:
        record = json.loads(Path(source).read_text(encoding="utf-8"))
        project, request_id = str(record["project"]), str(record["request_id"])
    except (OSError, UnicodeDecodeError, ValueError, LookupError, TypeError) as exc:
        _common.err(t("mcp.cli.error.carry_out", detail=str(exc)))
        return _common.FAILED
    # Read first: it uses the click signal up, so nothing this command starts inherits it.
    if not _common.click_confirmed():
        level = access.for_project(root, project)
        refusal = level.act_refusal()
        if refusal is not None or level.proposes or level.level not in access.ACTING:
            problem = t("mcp.act.not_allowed", reason=refusal or level.level)
            _common.err(problem)
            requests.settle(root, request_id, requests.REFUSED, problems=[problem])
            return _common.FAILED
    try:
        outcome = tools.carry_out_proposal(root, record)
    except ValueError as exc:
        _common.err(str(exc))
        requests.settle(root, request_id, requests.REFUSED, problems=[str(exc)])
        return _common.FAILED
    result = outcome["result"]
    # A command the change ran (variants) reports a refusal by its exit code, not by raising.
    failed = bool(result.get("exit_code"))
    requests.settle(root, request_id, requests.REFUSED if failed else requests.DONE, result=result)
    _common.print_json(outcome)
    return _common.FAILED if failed else _common.OK


def run(args) -> int:
    """Serve on stdio, or list the tools; returns the exit code."""
    from hub.mcp import server, tools  # noqa: PLC0415 - loaded only for this command
    root = _common.hub_root(args)
    if args.carry_out:
        return _carry_out(root, args.carry_out)
    ctx = tools.Context(root, agent_env=tools.agent_env())
    if args.list_tools:
        level = tools.widest(root)
        _common.print_json({"agents_access": level.level, "damaged": level.damaged,
                            "tools": [{"name": tool.name, "tier": tool.tier} for tool in tools.listed(level)]})
        return _common.OK
    return server.stdio(ctx)
