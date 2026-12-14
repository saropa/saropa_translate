"""The MCP server on stdio: JSON-RPC 2.0, tools, resources and prompts (WS25 task 1).

``translate.py mcp`` starts it; the agent client (Claude Code, Claude
desktop, VS Code, Codex, Cursor) owns the process and its pipes. Transport
is stdio only: no port is opened, so nothing is reachable off this PC (D27).
Messages are one JSON object per line (UTF-8), as the MCP stdio transport
writes them.

Protocol revisions. Clients in use on 2026-11-30 speak 2025-11-25 (and
older); the 2026-07-28 revision is stateless. The server answers both:

* ``initialize`` (the stateful handshake) is answered with the client's
  version when supported, otherwise with ``LATEST_STATEFUL``;
* ``server/discover`` (2026-07-28) lists the supported versions, the
  capabilities and the server info;
* a request whose ``params._meta`` names a protocol version this server
  does not speak gets error ``-32602`` with the supported list.

The 2026-07-28 field names (``server/discover`` and the ``_meta`` keys) are
taken from the WS25 plan's reading of the changelog; they are **unverified**
against a real 2026-07-28 client (LOCAL check in
``bugs/human/WS25_AGENT_CLIENTS.md``). The tool calls themselves are the
same in every revision.

Only the stable core is offered: tools, resources and prompts. No sampling,
roots, logging, elicitation or tasks. Batches (removed from the protocol in
2025-06-18) are refused.
"""
from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from typing import IO

from hub.l10n import t

from . import access, content, tools
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

NAME = "saropa-translate"
VERSION = "1"
LATEST = "2026-07-28"
LATEST_STATEFUL = "2025-11-25"
SUPPORTED: tuple[str, ...] = ("2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
# Where a stateless request may name its version and client (both spellings are read).
_META_VERSION = ("io.modelcontextprotocol/protocolVersion", "protocolVersion")
_META_CLIENT = ("io.modelcontextprotocol/clientInfo", "clientInfo")
# JSON-RPC error codes.
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class RpcError(Exception):
    """A JSON-RPC error answer."""

    def __init__(self, code: int, message: str, data: object = None):
        """Keep the code, message and optional data."""
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def capabilities() -> dict:
    """What this server offers: tools, resources and prompts, none of which change while it runs."""
    return {"tools": {"listChanged": False}, "resources": {"subscribe": False, "listChanged": False},
            "prompts": {"listChanged": False}}


def server_info() -> dict:
    """Name, title and version of this server."""
    return {"name": NAME, "title": t("mcp.server.title"), "version": VERSION}


class Server:
    """One MCP server over a hub folder; ``handle`` answers one message, ``serve`` runs the loop."""

    def __init__(self, ctx: tools.Context):
        """Bind the call context (hub folder, agent variables)."""
        self.ctx = ctx

    # ---- one message ----------------------------------------------------

    def handle(self, message: object) -> dict | None:
        """The answer to one decoded message, or None for a notification."""
        if isinstance(message, list):
            # Batches left the protocol in 2025-06-18.
            return _error(None, INVALID_REQUEST, "batches are not supported")
        if not isinstance(message, Mapping) or message.get("jsonrpc") != "2.0" or \
                not isinstance(message.get("method"), str):
            return _error(message.get("id") if isinstance(message, Mapping) else None, INVALID_REQUEST,
                          "not a JSON-RPC 2.0 request")
        has_id = "id" in message
        try:
            result = self._dispatch(message["method"], message.get("params") or {})
        except RpcError as exc:
            return _error(message.get("id"), exc.code, exc.message, exc.data) if has_id else None
        except Exception:  # noqa: BLE001 - the server must answer; details never leak to the agent
            return _error(message.get("id"), INTERNAL_ERROR, "internal error") if has_id else None
        # Notifications get no answer, whatever they asked.
        if not has_id:
            return None
        return {"jsonrpc": "2.0", "id": message["id"], "result": result}

    def _dispatch(self, method: str, params: object) -> dict:
        """Answer one method."""
        if not isinstance(params, Mapping):
            raise RpcError(INVALID_PARAMS, "params must be an object")
        self._meta(params)
        if method == "initialize":
            return self._initialize(params)
        if method == "server/discover":
            return {"supportedVersions": list(SUPPORTED), "capabilities": capabilities(),
                    "serverInfo": server_info(), "instructions": t("mcp.server.instructions")}
        if method == "ping" or method.startswith("notifications/"):
            return {}
        if method == "tools/list":
            return {"tools": [tool.describe() for tool in tools.listed(tools.widest(self.ctx.root))]}
        if method == "tools/call":
            return self._call(params)
        if method == "resources/list":
            return {"resources": content.resources(self.ctx) if self._reads() else []}
        if method == "resources/templates/list":
            return {"resourceTemplates": content.templates() if self._reads() else []}
        if method == "resources/read":
            return self._read(params)
        if method == "prompts/list":
            return {"prompts": content.prompts() if self._reads() else []}
        if method == "prompts/get":
            return self._prompt(params)
        raise RpcError(METHOD_NOT_FOUND, f"unknown method {method}")

    def _reads(self) -> bool:
        """True when the access setting lets an agent read anything (not ``off``)."""
        return tools.widest(self.ctx.root).lists_reads

    def _meta(self, params: Mapping) -> None:
        """Read a stateless request's version and client name from ``_meta``."""
        meta = params.get("_meta")
        if not isinstance(meta, Mapping):
            return
        version = next((meta[k] for k in _META_VERSION if k in meta), None)
        if version is not None and version not in SUPPORTED:
            raise RpcError(INVALID_PARAMS, "unsupported protocol version",
                           {"supported": list(SUPPORTED), "requested": version})
        client = next((meta[k] for k in _META_CLIENT if isinstance(meta.get(k), Mapping)), None)
        if client is not None:
            self._client(client)

    def _client(self, info: Mapping) -> None:
        """Remember the client's name (shown on jobs and proposals; trusted for nothing)."""
        name = info.get("title") or info.get("name")
        if isinstance(name, str) and name.strip():
            # Display text only: control characters dropped, length capped.
            self.ctx.client = "".join(ch for ch in name if ch.isprintable())[:100] or self.ctx.client

    def _initialize(self, params: Mapping) -> dict:
        """The stateful handshake (2025-11-25 and older)."""
        asked = params.get("protocolVersion")
        if isinstance(params.get("clientInfo"), Mapping):
            self._client(params["clientInfo"])
        version = asked if asked in SUPPORTED else LATEST_STATEFUL
        return {"protocolVersion": version, "capabilities": capabilities(), "serverInfo": server_info(),
                "instructions": t("mcp.server.instructions")}

    def _call(self, params: Mapping) -> dict:
        """``tools/call``: a refusal is a tool result with ``isError``; an unknown tool is a protocol error."""
        name = params.get("name")
        if not isinstance(name, str) or name not in tools.BY_NAME:
            raise RpcError(INVALID_PARAMS, f"unknown tool {name!r}")
        try:
            result = tools.call(self.ctx, name, params.get("arguments"))
        except tools.ToolError as exc:
            body = {"error": str(exc), "problems": exc.problems}
            return {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False)}],
                    "structuredContent": body, "isError": True}
        return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, default=str)}],
                "structuredContent": safe_read.loads(json.dumps(result, default=str), "server._call"), "isError": False}

    def _read(self, params: Mapping) -> dict:
        """``resources/read`` for one ``saropa://`` URI."""
        if not self._reads():
            raise RpcError(INVALID_PARAMS, f"agents.access is {access.OFF}")
        uri = params.get("uri")
        try:
            return {"contents": [content.read(self.ctx, uri)]}
        except (tools.ToolError, ValueError) as exc:
            raise RpcError(INVALID_PARAMS, str(exc)) from exc

    def _prompt(self, params: Mapping) -> dict:
        """``prompts/get``: one prompt with its arguments filled in."""
        if not self._reads():
            raise RpcError(INVALID_PARAMS, f"agents.access is {access.OFF}")
        try:
            return content.prompt(params.get("name"), params.get("arguments") or {})
        except ValueError as exc:
            raise RpcError(INVALID_PARAMS, str(exc)) from exc

    # ---- the loop -------------------------------------------------------

    def serve(self, reader: IO[str], writer: IO[str]) -> None:
        """Answer one line at a time until *reader* ends (the client closed the pipe)."""
        for line in reader:
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                answer = _error(None, PARSE_ERROR, "not JSON")
            else:
                answer = self.handle(message)
            if answer is not None:
                writer.write(json.dumps(answer, ensure_ascii=False) + "\n")
                writer.flush()


def _error(request_id: object, code: int, message: str, data: object = None) -> dict:
    """A JSON-RPC error answer."""
    error: dict = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def stdio(ctx: tools.Context) -> int:
    """Serve on this process's stdin and stdout (UTF-8, one message per line)."""
    reader = open(sys.stdin.fileno(), encoding="utf-8", closefd=False)  # noqa: SIM115 - the pipe outlives this call
    writer = open(sys.stdout.fileno(), "w", encoding="utf-8", newline="\n", closefd=False)  # noqa: SIM115
    # Stray prints from hub code would corrupt the protocol stream: they go to stderr while serving.
    saved = sys.stdout
    sys.stdout = sys.stderr
    try:
        Server(ctx).serve(reader, writer)
    finally:
        sys.stdout = saved
    return 0
