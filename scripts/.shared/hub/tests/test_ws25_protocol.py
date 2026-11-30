"""The MCP protocol core on stdio (WS25 task 1).

Why: every agent client reaches the hub through this one server. These
tests send canned JSON-RPC messages for both protocol revisions the plan
names (the 2025-11-25 ``initialize`` handshake and the 2026-07-28
``server/discover`` with ``_meta``) and check the answers, the error codes,
notifications, batches and that serving opens no socket (``_hub_env``
blocks sockets for the whole process, so a socket would fail the test).
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("ws25")))
import ws25_hub as wh  # noqa: E402

import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.l10n import configure  # noqa: E402
from hub.mcp import server, tools  # noqa: E402


def rpc(method: str, params: dict | None = None, request_id: int | None = 1) -> dict:
    """One JSON-RPC request (a notification when *request_id* is None)."""
    msg = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        msg["params"] = params
    if request_id is not None:
        msg["id"] = request_id
    return msg


class ProtocolTests(unittest.TestCase):
    """Round trips through ``Server.handle`` and ``Server.serve``."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A temp hub and a server over it."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_ws25_rpc_")
        self.root, _ = wh.make_hub(Path(self._tmp.name))
        self.server = server.Server(tools.Context(self.root))

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_initialize_echoes_a_supported_version(self):
        """2025-11-25 handshake: same version back, tools, resources and prompts, client name kept."""
        answer = self.server.handle(rpc("initialize", {"protocolVersion": "2025-11-25",
                                                       "clientInfo": {"name": "Claude Code"}}))
        result = answer["result"]
        self.assertEqual(result["protocolVersion"], "2025-11-25")
        self.assertEqual(set(result["capabilities"]), {"tools", "resources", "prompts"})
        self.assertEqual(result["serverInfo"]["name"], "saropa-translate")
        self.assertIn("US English", result["instructions"])
        self.assertEqual(self.server.ctx.client, "Claude Code")

    def test_initialize_with_unknown_version(self):
        """An unknown version gets the newest stateful one; the client decides whether to go on."""
        answer = self.server.handle(rpc("initialize", {"protocolVersion": "1999-01-01"}))
        self.assertEqual(answer["result"]["protocolVersion"], server.LATEST_STATEFUL)

    def test_discover_and_meta_version(self):
        """2026-07-28: server/discover lists versions; a bad _meta version is -32602 with the list."""
        found = self.server.handle(rpc("server/discover", {}))["result"]
        self.assertIn("2026-07-28", found["supportedVersions"])
        self.assertIn("2025-11-25", found["supportedVersions"])
        bad = self.server.handle(rpc("tools/list", {"_meta": {"io.modelcontextprotocol/protocolVersion": "2099-01-01"}}))
        self.assertEqual(bad["error"]["code"], server.INVALID_PARAMS)
        self.assertIn("supported", bad["error"]["data"])
        ok = self.server.handle(rpc("tools/list", {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
                                                            "io.modelcontextprotocol/clientInfo": {"name": "Codex"}}}))
        self.assertIn("tools", ok["result"])
        self.assertEqual(self.server.ctx.client, "Codex")

    def test_tools_list_and_call(self):
        """tools/list then tools/call; the result has text and structured content."""
        listed = self.server.handle(rpc("tools/list"))["result"]["tools"]
        self.assertEqual({t["name"] for t in listed}, set(tools.BY_NAME))
        for tool in listed:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertTrue(tool["description"])
        answer = self.server.handle(rpc("tools/call", {"name": "explain_check",
                                                       "arguments": {"check_id": "parity.count"}}))["result"]
        self.assertFalse(answer["isError"])
        self.assertEqual(answer["structuredContent"]["severity"], "hard")
        self.assertEqual(json.loads(answer["content"][0]["text"]), answer["structuredContent"])

    def test_unknown_tool_and_method(self):
        """Unknown tool: -32602. Unknown method: -32601."""
        self.assertEqual(self.server.handle(rpc("tools/call", {"name": "rm_rf"}))["error"]["code"],
                         server.INVALID_PARAMS)
        self.assertEqual(self.server.handle(rpc("sampling/createMessage"))["error"]["code"],
                         server.METHOD_NOT_FOUND)

    def test_bad_arguments_are_a_tool_error(self):
        """Arguments that break the schema: an error result listing the problems, not a crash."""
        answer = self.server.handle(rpc("tools/call", {"name": "explain_check", "arguments": {"check": 1}}))
        result = answer["result"]
        self.assertTrue(result["isError"])
        self.assertTrue(any("check_id" in p for p in result["structuredContent"]["problems"]))

    def test_notifications_and_batches(self):
        """A notification gets no answer; a batch is refused."""
        self.assertIsNone(self.server.handle(rpc("notifications/initialized", request_id=None)))
        self.assertIsNone(self.server.handle(rpc("tools/call", {"name": "nope"}, request_id=None)))
        self.assertEqual(self.server.handle([rpc("ping")])["error"]["code"], server.INVALID_REQUEST)
        self.assertEqual(self.server.handle({"id": 3, "method": "ping"})["error"]["code"], server.INVALID_REQUEST)

    def test_serve_loop(self):
        """Line in, line out; a non-JSON line is a parse error; blank lines are skipped."""
        lines = "\n".join([json.dumps(rpc("ping", request_id=7)), "", "{oops",
                           json.dumps(rpc("notifications/initialized", request_id=None))]) + "\n"
        out = io.StringIO()
        self.server.serve(io.StringIO(lines), out)
        answers = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(answers[0], {"jsonrpc": "2.0", "id": 7, "result": {}})
        self.assertEqual(answers[1]["error"]["code"], server.PARSE_ERROR)
        self.assertEqual(len(answers), 2)

    def test_resources_and_prompts(self):
        """Resources per project, the three templates, the three prompts filled in."""
        res = self.server.handle(rpc("resources/list"))["result"]["resources"]
        self.assertEqual({r["uri"] for r in res}, {"saropa://project/app/audit", "saropa://project/app/report"})
        templates = self.server.handle(rpc("resources/templates/list"))["result"]["resourceTemplates"]
        self.assertEqual(len(templates), 3)
        catalog = self.server.handle(rpc("resources/read", {"uri": "saropa://project/app/catalog/de"}))
        rows = json.loads(catalog["result"]["contents"][0]["text"])
        self.assertIn({"resource": "l10n/bundle.l10n.de.json", "key": "b", "english": "Save", "value": "Speichern"},
                      rows)
        bad = self.server.handle(rpc("resources/read", {"uri": "file:///etc/passwd"}))
        self.assertEqual(bad["error"]["code"], server.INVALID_PARAMS)
        names = {p["name"] for p in self.server.handle(rpc("prompts/list"))["result"]["prompts"]}
        self.assertEqual(names, {"triage_project", "explain_finding", "prepare_release_check"})
        got = self.server.handle(rpc("prompts/get", {"name": "triage_project", "arguments": {"project": "app"}}))
        self.assertIn("app", got["result"]["messages"][0]["content"]["text"])
        missing = self.server.handle(rpc("prompts/get", {"name": "triage_project"}))
        self.assertEqual(missing["error"]["code"], server.INVALID_PARAMS)

    def test_off_lists_nothing(self):
        """agents.access off: no tools, resources or prompts, and calls are refused."""
        wh.set_access(self.root, "off")
        self.assertEqual(self.server.handle(rpc("tools/list"))["result"]["tools"], [])
        self.assertEqual(self.server.handle(rpc("resources/list"))["result"]["resources"], [])
        self.assertEqual(self.server.handle(rpc("prompts/list"))["result"]["prompts"], [])
        call = self.server.handle(rpc("tools/call", {"name": "hub_status", "arguments": {}}))["result"]
        self.assertTrue(call["isError"])


if __name__ == "__main__":
    unittest.main()
