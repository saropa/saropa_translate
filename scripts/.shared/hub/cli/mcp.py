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

from hub.l10n import t

from . import _common

NAME = "mcp"
HELP = "mcp.cli.help"


def configure(parser) -> None:
    """Options of ``mcp``."""
    parser.add_argument("--list-tools", dest="list_tools", action="store_true", help=t("mcp.cli.opt.list_tools"))


def run(args) -> int:
    """Serve on stdio, or list the tools; returns the exit code."""
    from hub.mcp import server, tools  # noqa: PLC0415 - loaded only for this command
    root = _common.hub_root(args)
    ctx = tools.Context(root, agent_env=tools.agent_env())
    if args.list_tools:
        level = tools.widest(root)
        _common.print_json({"agents_access": level.level, "damaged": level.damaged,
                            "tools": [{"name": tool.name, "tier": tool.tier} for tool in tools.listed(level)]})
        return _common.OK
    return server.stdio(ctx)
