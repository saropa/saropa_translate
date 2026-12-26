"""Tests for the live dashboard server and its hub backend (WS11 tasks 8 and 10).

Why: D27 says run controls are owner only, loopback only, with a
per-session token. The task 8 acceptance is that binding anything but
loopback is impossible by construction. These tests drive ``App.handle``
without a socket (``_hub_env`` blocks sockets): the token on every API
route, the one-time open code and cookie, the Host check, static file
confinement, and that each dashboard action reaches the hub call that
answers it, with the answer shape ``dashboard/js/pages.js`` reads. Task 10:
a level ``queue`` action makes one job per locale and blocked strings never
enter a job.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import inspect  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import unittest  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from datetime import timedelta  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from unittest import mock  # noqa: E402

from daemon import api, levels_jobs, schema, server  # noqa: E402
from daemon import hub_backend as hb  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import status as st  # noqa: E402

PORT = 47123
HOST = f"127.0.0.1:{PORT}"


class FakeBackend:
    """Records actions; answers views from a tiny live bundle."""

    def __init__(self):
        self.actions = []
        self.fail_with = None

    def bundle(self):
        return {"schema": "report-data.v1", "mode": "live", "generated_at": None,
                "audit": {"state": "empty", "error": None},
                "views": {"overview": {"n": 1}, "projects": {"demo": {"name": "demo"}}, "languages": {},
                          "jobs": {"available": True}}}

    def strings(self, locale):
        return {"locale": locale}

    def status(self):
        return {"schema": "jobs.v1"}

    def act(self, action):
        self.actions.append(action)
        if self.fail_with:
            raise server.ActionError(self.fail_with, ["no"])
        return {"affected": 2, "value": "never echoed"}


class AppTests(unittest.TestCase):
    """Routing, token, cookie and confinement."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.session = server.Session(self.clock, token="tok-123")
        self.backend = FakeBackend()
        self.app = server.App(self.backend, self.session, PORT)

    def req(self, method, target, *, token=True, body=None, headers=None):
        h = {"host": HOST}
        if token:
            h[api.TOKEN_HEADER.lower()] = self.session.token
        if body is not None:
            h["content-type"] = "application/json"
        h.update(headers or {})
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        return self.app.handle(server.Request(method, target, h, raw))

    def test_api_needs_the_token_on_every_route(self):
        for method, target in (("GET", "/api/status"), ("GET", "/api/view/overview"), ("GET", "/api/strings"),
                               ("POST", "/api/action")):
            with self.subTest(target=target):
                self.assertEqual(self.req(method, target, token=False).status, 403)
                wrong = self.req(method, target, token=False, headers={api.TOKEN_HEADER.lower(): "tok-12"})
                self.assertEqual(wrong.status, 403)
        self.assertEqual(self.backend.actions, [])

    def test_views_match_data_js_resolution(self):
        meta = json.loads(self.req("GET", "/api/view/meta").body)
        self.assertEqual((meta["mode"], meta["projects"]), ("live", ["demo"]))
        self.assertEqual(json.loads(self.req("GET", "/api/view/project?name=demo").body), {"name": "demo"})
        self.assertIsNone(json.loads(self.req("GET", "/api/view/project?name=x").body))
        self.assertEqual(self.req("GET", "/api/view/secrets").status, 404)
        self.assertEqual(json.loads(self.req("GET", "/api/strings?locale=fr").body), {"locale": "fr"})

    def test_action_answers_the_result_itself(self):
        resp = self.req("POST", "/api/action", body={"kind": "jobs.pause", "job_id": "j"})
        self.assertEqual(resp.status, 200)
        self.assertEqual(json.loads(resp.body), {"affected": 2})   # value dropped (C13)
        self.assertEqual(resp.headers["Cache-Control"], "no-store")

    def test_bad_actions(self):
        self.assertEqual(self.req("POST", "/api/action", body={"kind": "nope"}).status, 400)
        no_json = self.app.handle(server.Request("POST", "/api/action",
                                                 {"host": HOST, "content-type": "text/plain",
                                                  api.TOKEN_HEADER.lower(): "tok-123"}, b"{}"))
        self.assertEqual(no_json.status, 415)
        self.backend.fail_with = api.ERR_NOT_FOUND
        resp = self.req("POST", "/api/action", body={"kind": "jobs.pause", "job_id": "j"})
        self.assertEqual((resp.status, json.loads(resp.body)["error"]["code"]), (404, "not_found"))
        big = self.req("POST", "/api/action", body={"kind": "jobs.pause", "job_id": "x" * server.MAX_BODY})
        self.assertEqual(big.status, 413)

    def test_unreadable_action_names_the_request_and_is_logged(self):
        """The old answer was the bare "body is not JSON"; it now names the request and size, and is logged."""
        headers = {"host": HOST, "content-type": "application/json", api.TOKEN_HEADER.lower(): "tok-123"}
        with self.assertLogs("saropa.daemon.server", "WARNING") as logged:
            resp = self.app.handle(server.Request("POST", "/api/action", headers, b""))
        problem = json.loads(resp.body)["error"]["problems"][0]
        self.assertEqual(resp.status, 400)
        self.assertIn("POST /api/action", problem)
        self.assertIn("(0 bytes) is not valid JSON", problem)
        self.assertIn(problem, logged.output[0])
        self.assertEqual(self.backend.actions, [])

    def test_host_check_blocks_rebinding(self):
        for host in ("evil.example:47123", "127.0.0.1:1", "", None):
            with self.subTest(host=host):
                resp = self.app.handle(server.Request("GET", "/api/status", {"host": host,
                                                                            api.TOKEN_HEADER.lower(): "tok-123"}))
                self.assertEqual(resp.status, 421)
        ok = self.app.handle(server.Request("GET", "/api/status", {"host": f"localhost:{PORT}",
                                                                   api.TOKEN_HEADER.lower(): "tok-123"}))
        self.assertEqual(ok.status, 200)

    def test_open_code_cookie_and_page(self):
        self.assertEqual(self.req("GET", "/", token=False).status, 403)
        code = self.session.new_code()
        resp = self.req("GET", f"/open?code={code}", token=False)
        self.assertEqual((resp.status, resp.headers["Location"]), (303, "/"))
        cookie = resp.headers["Set-Cookie"]
        for part in ("HttpOnly", "SameSite=Strict", "saropa_session=tok-123"):
            self.assertIn(part, cookie)
        # The code works once.
        self.assertEqual(self.req("GET", f"/open?code={code}", token=False).status, 403)
        page = self.req("GET", "/", token=False, headers={"cookie": "other=1; saropa_session=tok-123"})
        text = page.body.decode("utf-8")
        self.assertEqual(page.status, 200)
        self.assertLess(text.index("window.saropaSessionToken"), text.index('src="js/data.js"'))
        nonce = text.split('nonce="')[1].split('"')[0]
        self.assertIn(f"'nonce-{nonce}'", page.headers["Content-Security-Policy"])
        self.assertNotIn("tok-123", page.headers["Content-Security-Policy"])

    def test_open_code_expires(self):
        code = self.session.new_code()
        self.clock.advance(server.OPEN_CODE_SECONDS)
        self.assertEqual(self.req("GET", f"/open?code={code}", token=False).status, 403)

    def test_static_files_are_confined(self):
        self.assertEqual(self.req("GET", "/js/data.js", token=False).status, 200)
        self.assertEqual(self.req("GET", "/strings.en.json", token=False).status, 200)
        for bad in ("/../README.md", "/js/../../scripts/translate.py", "/README.md", "/%2e%2e/LICENSE",
                    "/nope.js"):
            with self.subTest(path=bad):
                self.assertEqual(self.req("GET", bad, token=False).status, 404)

    def test_methods_and_headers(self):
        self.assertEqual(self.req("PUT", "/api/status").status, 405)
        self.assertEqual(self.req("POST", "/", token=False, body={}).status, 405)
        resp = self.req("GET", "/api/status")
        self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", resp.headers["Content-Security-Policy"])

    def test_internal_error_has_no_details(self):
        self.backend.status = mock.Mock(side_effect=RuntimeError("C:/secret/path"))
        resp = self.req("GET", "/api/status")
        self.assertEqual(resp.status, 500)
        self.assertNotIn(b"secret", resp.body)


class RequestBodyTests(unittest.TestCase):
    """The HTTP shell reading raw bytes: chunked bodies (extension builds up to 0.6.6) and Content-Length.

    The handler is fed from memory, because ``_hub_env`` blocks sockets.
    """

    # Byte for byte what Node 25 sends for write() + end() with no Content-Length (the 0.6.6 client).
    NODE_BODY = '{"kind":"jobs.pause","job_id":"j-é"}'.encode("utf-8")
    NODE_CHUNKS = b"25\r\n" + NODE_BODY + b"\r\n0\r\n\r\n"

    def setUp(self):
        """A real app behind the handler, with a recording backend."""
        self.backend = FakeBackend()
        self.app = server.App(self.backend, server.Session(env.fake_clock(), token="tok-123"), PORT)

    def send(self, payload, *, token="tok-123", framing=("Transfer-Encoding: chunked",)):
        """Run one raw POST /api/action through the handler; returns (status, answer document)."""
        head = ["POST /api/action HTTP/1.1", f"X-Saropa-Session: {token}", f"Host: {HOST}",
                "Content-Type: application/json", "Connection: keep-alive", *framing]
        handler = object.__new__(server._Handler)   # no socket: the streams are set by hand
        handler.rfile = io.BytesIO("\r\n".join(head).encode("ascii") + b"\r\n\r\n" + payload)
        handler.wfile = io.BytesIO()
        handler.server = SimpleNamespace(app=self.app)
        handler.client_address = ("127.0.0.1", 0)
        handler.handle_one_request()
        answer_head, _, answer = handler.wfile.getvalue().partition(b"\r\n\r\n")
        return int(answer_head.split()[1]), json.loads(answer)

    def test_node_chunked_request_reaches_the_backend(self):
        status, answer = self.send(self.NODE_CHUNKS)
        self.assertEqual((status, answer), (200, {"affected": 2}))
        self.assertEqual(self.backend.actions, [{"kind": "jobs.pause", "job_id": "j-é"}])

    def test_several_chunks_with_extensions_and_trailers_are_joined(self):
        body = self.NODE_BODY
        payload = (b"A;name=value\r\n" + body[:10] + b"\r\n" + b"%X\r\n" % (len(body) - 10) + body[10:]
                   + b"\r\n0\r\nX-Trailer: 1\r\n\r\n")
        self.assertEqual(self.send(payload)[0], 200)
        self.assertEqual(self.backend.actions, [json.loads(body)])

    def test_content_length_request_still_works(self):
        length = (f"Content-Length: {len(self.NODE_BODY)}",)
        self.assertEqual(self.send(self.NODE_BODY, framing=length)[0], 200)

    def test_chunked_needs_the_token_too(self):
        self.assertEqual(self.send(self.NODE_CHUNKS, token="wrong")[0], 403)
        self.assertEqual(self.backend.actions, [])

    def test_malformed_chunking_is_refused_with_its_reason_and_logged(self):
        for payload, word in ((b"zz\r\n{}\r\n0\r\n\r\n", "hexadecimal"),
                              (b"-1\r\n{}\r\n0\r\n\r\n", "hexadecimal"),
                              (b"0x2\r\n{}\r\n0\r\n\r\n", "hexadecimal"),
                              (b"9\r\n{}", "ended inside a chunk"),
                              (b"1\r\n{}\r\n0\r\n\r\n", "not followed by CRLF"),
                              (b"2\n{}\n0\n\n", "does not end with CRLF"),
                              (b"2\r\n{}\r\n", "does not end with CRLF"),       # no last chunk
                              (b"0\r\n", "does not end with CRLF"),             # no final empty line
                              (b"1;" + b"x" * server.MAX_CHUNK_LINE + b"\r\n", "too long"),
                              (b"0\r\n" + b"X: 1\r\n" * (server.MAX_TRAILERS + 1) + b"\r\n", "too many trailer")):
            with self.subTest(payload=payload[:20]), self.assertLogs("saropa.daemon.server", "WARNING") as logged:
                status, answer = self.send(payload)
                self.assertEqual(status, 400)
                self.assertIn(word, answer["error"]["problems"][0])
                self.assertIn(word, logged.output[0])
        self.assertEqual(self.backend.actions, [])

    def test_chunked_has_the_same_size_limit(self):
        half = server.MAX_BODY // 2 + 1
        chunk = b"%x\r\n" % half + b"x" * half + b"\r\n"
        # One oversized announcement, and two chunks that only exceed the limit together.
        for payload in (b"%x\r\n" % (server.MAX_BODY + 1), b"f" * 100 + b"\r\n", chunk + chunk + b"0\r\n\r\n"):
            with self.subTest(size=len(payload)), self.assertLogs("saropa.daemon.server", "WARNING"):
                self.assertEqual(self.send(payload)[0], 413)
        with self.assertLogs("saropa.daemon.server", "WARNING"):
            self.assertEqual(self.send(b"", framing=(f"Content-Length: {server.MAX_BODY + 1}",))[0], 413)
        self.assertEqual(self.backend.actions, [])

    def test_other_framings_are_refused(self):
        for framing, status in ((("Transfer-Encoding: gzip, chunked",), 501),
                                (("Transfer-Encoding: chunked", "Content-Length: 2"), 400)):
            with self.subTest(framing=framing), self.assertLogs("saropa.daemon.server", "WARNING"):
                self.assertEqual(self.send(self.NODE_CHUNKS, framing=framing)[0], status)
        self.assertEqual(self.backend.actions, [])


class ContentLengthTests(unittest.TestCase):
    """read_body refuses a framing it cannot honor."""

    def test_negative_content_length_is_a_400(self):
        """A negative length would make read(-1) wait for the peer to close; it is refused as malformed."""
        with self.assertRaises(server.BodyError) as caught:
            server.read_body({"Content-Length": "-5"}, io.BytesIO(b"abc"))
        self.assertEqual(caught.exception.status, 400)

    def test_plain_length_still_reads(self):
        """A normal length reads exactly that many bytes."""
        self.assertEqual(server.read_body({"Content-Length": "3"}, io.BytesIO(b"abcdef")), b"abc")


class LoopbackTests(unittest.TestCase):
    """Task 8 acceptance: binding anything but loopback is impossible by construction."""

    def test_constructor_takes_no_address(self):
        params = list(inspect.signature(server.LiveServer.__init__).parameters)
        self.assertEqual(params, ["self", "make_app", "port"])
        self.assertEqual(server.LOOPBACK, "127.0.0.1")

    def test_binds_the_loopback_constant(self):
        seen = {}

        def fake_init(self, address, handler):
            seen["address"] = address
            self.server_address = (address[0], 5555)

        with mock.patch.object(server.ThreadingHTTPServer, "__init__", fake_init):
            live = server.LiveServer(lambda port: ("app", port), 0)
        self.assertEqual(seen["address"], ("127.0.0.1", 0))
        self.assertEqual(live.app, ("app", 5555))

    def test_non_loopback_socket_is_closed(self):
        for host, refused in (("0.0.0.0", True), ("192.168.1.5", True), ("127.0.0.1", False)):
            with self.subTest(host=host):
                live = server.LiveServer.__new__(server.LiveServer)
                live.socket = mock.Mock()
                live.socket.getsockname.return_value = (host, 80)
                with mock.patch.object(server.ThreadingHTTPServer, "server_bind", lambda self: None):
                    if refused:
                        with self.assertRaises(OSError):
                            live.server_bind()
                        live.socket.close.assert_called_once()
                    else:
                        live.server_bind()
                        live.socket.close.assert_not_called()


@dataclass(frozen=True)
class Row:
    """Stand-in for hub.audit.levels.Row (the fields the daemon reads)."""

    resource: str
    key: str
    locale: str
    level: str
    english: str = "English"
    source_hash: str = "h"


@dataclass(frozen=True)
class Entry:
    """Stand-in for a registered project."""

    name: str
    path: Path
    migration_approved: bool = True


class BackendTests(unittest.TestCase):
    """HubBackend dispatch to the hub calls."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.root = env.temp_dir(self)
        self.queue = q.JobQueue.open(self.root / "journal.jsonl", self.clock)
        from hub.keystore.protector import FakeProtector
        from hub.keystore.store import KeyStore
        self.keys = KeyStore(self.root / "keys.json", FakeProtector())
        self.backend = hb.HubBackend(self.root, self.queue, lambda: st.build(self.clock.now(), st.daemon_block(),
                                                                             self.queue.status_rows()),
                                     clock=self.clock, key_store=self.keys, agent_env=lambda: [])

    def test_jobs_controls(self):
        made = self.backend.act({"kind": "jobs.queue", "project": "demo", "locales": ["fr"], "levels": ["missing"],
                                 "window": "now"})
        job_id = made["job_id"]
        entry = self.queue.get(job_id)
        self.assertEqual(entry.job["owner"]["surface"], "dashboard")
        self.assertEqual(schema.check_owner(entry.job["owner"]), [])
        self.assertEqual(self.backend.act({"kind": "jobs.pause", "job_id": job_id})["state"], st.JOB_PAUSED)
        self.assertEqual(self.backend.act({"kind": "jobs.run_now", "job_id": job_id})["state"], st.QUEUED)
        self.backend.act({"kind": "jobs.priority", "job_id": job_id, "priority": 3})
        self.backend.act({"kind": "jobs.reorder", "job_id": job_id, "position": 0})
        self.backend.act({"kind": "jobs.cancel", "job_id": job_id})
        with self.assertRaises(server.ActionError) as ctx:
            self.backend.act({"kind": "jobs.resume", "job_id": job_id})
        self.assertEqual(ctx.exception.code, api.ERR_REFUSED)
        with self.assertRaises(server.ActionError) as ctx:
            self.backend.act({"kind": "jobs.pause", "job_id": "j-none"})
        self.assertEqual(ctx.exception.code, api.ERR_NOT_FOUND)

    def test_daemon_started_by_an_agent_cannot_queue(self):
        self.backend.agent_env = lambda: ["CLAUDECODE"]
        with self.assertRaises(server.ActionError) as ctx:
            self.backend.act({"kind": "jobs.queue", "project": "demo", "locales": ["fr"], "levels": ["missing"],
                              "window": "now"})
        self.assertIn("agent", " ".join(ctx.exception.problems))

    def test_keys_set_and_delete_never_echo(self):
        fake = "sk-" + "f" * 30
        res = self.backend.act({"kind": "keys.set", "engine": "deepl", "value": fake})
        self.assertNotIn(fake, json.dumps(res))
        self.assertEqual(self.keys.get("deepl"), fake)
        self.assertEqual(self.backend.act({"kind": "keys.delete", "engine": "deepl"})["status"], "absent")

    def test_settings_change(self):
        res = self.backend.act({"kind": "settings.change", "request": {"scope": "shared", "path": "nope.x",
                                                                       "value": 1, "reason": ""}})
        self.assertIn(res["status"], ("invalid", "refused"))
        self.assertTrue(res["problems"])

    def _levels_world(self, approved=True):
        rows = [Row("a.json", "k1", "fr", "missing"), Row("a.json", "k2", "fr", "blocked"),
                Row("a.json", "k1", "de", "failed"), Row("a.json", "k3", "de", "translated")]
        entry = Entry("demo", self.root, approved)
        self.backend._projects = lambda: [entry]
        self.backend._rows = lambda e: (mock.Mock(name="config"), rows)
        return rows

    def test_levels_preview(self):
        self._levels_world()
        res = self.backend.act({"kind": "levels.preview", "action": "queue", "filters": {"project": "demo"}})
        self.assertEqual((res["matched"], res["affected"], res["skipped_blocked"]), (4, 2, 1))

    def test_levels_queue_makes_jobs_per_locale(self):
        rows = self._levels_world()
        done = [rows[0], rows[2]]
        with mock.patch("hub.audit.levels.apply") as apply, \
                mock.patch("hub.audit.levels.plan", return_value=mock.Mock(changes=done)):
            res = self.backend.act({"kind": "levels.apply", "action": "queue", "filters": {}, "reason": ""})
        # The click writes nothing itself: the change is the first job in the line, its translations follow.
        apply.assert_not_called()
        self.assertEqual(res["affected"], 2)
        change, *jobs = [self.queue.get(j).job for j in res["jobs"]]
        self.assertEqual((change["kind"], change["command"]["args"][:3]), ("change", ["levels", "queue", "demo"]))
        self.assertEqual([(j["scope"]["locales"], j["scope"]["keys"], j["scope"]["levels"]) for j in jobs],
                         [(["de"], ["k1"], ["failed"]), (["fr"], ["k1"], ["missing"])])

    def test_levels_apply_refused_without_approval(self):
        rows = self._levels_world(approved=False)
        with mock.patch("hub.audit.levels.plan", return_value=mock.Mock(changes=rows[:1])), \
                mock.patch("hub.audit.levels.apply") as apply:
            res = self.backend.act({"kind": "levels.apply", "action": "queue", "filters": {}, "reason": ""})
        apply.assert_not_called()
        self.assertEqual(res["affected"], 0)
        self.assertIn("migration not approved", res["refused"][0])

    def test_setup_without_profile_is_unavailable(self):
        self.backend._profile = lambda: None
        with self.assertRaises(server.ActionError) as ctx:
            self.backend.act({"kind": "setup.apply", "item_id": "x", "confirmed_by": "click"})
        self.assertEqual(ctx.exception.code, api.ERR_UNAVAILABLE)

    def test_setup_apply_passes_click(self):
        self.backend._profile = lambda: {"p": 1}
        self.backend._setup_settings = lambda: {}
        result = mock.Mock(applied=True, reason="setup.fix.applied", params={"item_id": "x"})
        with mock.patch("hub.setup.fixes.apply", return_value=result) as apply, \
                mock.patch("hub.cli.setup.default_context"):
            res = self.backend.act({"kind": "setup.apply", "item_id": "x", "confirmed_by": "click"})
        self.assertEqual(apply.call_args.args[:2], ("x", "click"))
        self.assertTrue(res["applied"])
        self.assertNotIn("setup.fix", res["text"])

    def test_live_bundle_with_no_audit(self):
        self.backend._profile = lambda: None
        bundle = self.backend.bundle()
        self.assertEqual((bundle["mode"], bundle["audit"]["state"]), ("live", "empty"))
        self.assertTrue(bundle["views"]["jobs"]["available"])
        self.assertEqual(server.resolve_view(bundle, "meta", {})["mode"], "live")
        self.assertIn("nav.overview", self.backend.strings("fr"))

    def test_keyscan_unknown_project(self):
        self.backend._projects = lambda: []
        with self.assertRaises(server.ActionError) as ctx:
            self.backend.act({"kind": "keyscan.preview_remove", "project": "x", "keys": ["a"]})
        self.assertEqual(ctx.exception.code, api.ERR_NOT_FOUND)


class LevelJobsTests(unittest.TestCase):
    """Task 10: scopes, and blocked strings never enter a job."""

    def test_items_follow_scope_and_skip_blocked(self):
        now = env.START
        rows = [Row("a", "k1", "fr", "missing"), Row("a", "k2", "fr", "blocked"), Row("a", "k3", "fr", "outdated"),
                Row("a", "k4", "fr", "translated"), Row("a", "k1", "de", "missing")]
        job = env.job(now, locales=["fr"], levels=["missing", "outdated"])
        self.assertEqual([i.key for i in levels_jobs.items_for(job, rows)], ["k1", "k3"])
        keyed = env.job(now, locales=["fr"], levels=["missing", "outdated"], keys=["k3"])
        self.assertEqual([i.key for i in levels_jobs.items_for(keyed, rows)], ["k3"])
        # Queued while missing, blocked since: the fresh rows keep it out.
        later = [Row("a", "k1", "fr", "blocked")]
        self.assertEqual(levels_jobs.items_for(job, later), [])

    def test_jobs_for_drops_unqueueable_rows(self):
        rows = [Row("a", "k1", "fr", "blocked"), Row("a", "k2", "fr", "native_approved")]
        self.assertEqual(levels_jobs.jobs_for("demo", rows, env.owner(), env.START), [])
        jobs = levels_jobs.jobs_for("demo", [Row("a", "k", "fr", "outdated")], env.owner(), env.START,
                                    window="overnight")
        self.assertEqual(jobs[0]["window"], "overnight")
        self.assertEqual(schema.check_job(jobs[0]), [])

    def test_every_scope_is_a_filter(self):
        filt = hb._audit_filter({"resource": "a.json", "key": "status.*", "locale": ["fr"], "level": "missing"},
                                "demo")
        self.assertEqual((filt.resources, filt.keys, filt.locales, filt.levels),
                         (frozenset({"a.json"}), ("status.*",), frozenset({"fr"}), frozenset({"missing"})))
        sel = hb._audit_filter({"selection": [{"project": "demo", "resource": "a", "key": "k", "locale": "fr"},
                                              {"project": "other", "resource": "a", "key": "k", "locale": "fr"}]},
                               "demo")
        self.assertEqual(sel.selection, frozenset({("a", "k", "fr")}))
        self.assertTrue(hb._project_in({}, "demo"))
        self.assertFalse(hb._project_in({"project": "other"}, "demo"))
        self.assertEqual(hb._page_filters([{"project": "demo"}]), {"selection": [{"project": "demo"}]})


class SessionFileTests(unittest.TestCase):
    """What the extension reads, and the service's status file."""

    def test_service_tick_and_status_file(self):
        from daemon import service
        root = env.temp_dir(self)
        svc = service.Service(root, clock=env.fake_clock())
        self.assertEqual(svc.tick()["state"], st.IDLE)
        svc.queue.add(env.job())
        self.assertEqual(svc.tick()["reason"], "engine")
        doc = json.loads((root / "daemon" / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(st.check_status(doc), [])
        self.assertEqual(doc["daemon"]["state"], st.WAITING)
        self.assertIsNone(service.read_session(root))
        service.write_private(root / "daemon" / "session.json",
                              json.dumps(server.session_file_data(1, svc.session, env.START)))
        self.assertEqual(service.read_session(root)["port"], 1)
        if sys.platform != "win32":
            self.assertEqual((root / "daemon" / "session.json").stat().st_mode & 0o777, 0o600)
        # Reopening the service finds the same queue (the journal).
        again = service.Service(root, clock=env.fake_clock())
        self.assertEqual(len(again.queue.entries), 1)

    def test_session_file_data(self):
        sess = server.Session(env.fake_clock(), token="t")
        data = server.session_file_data(5000, sess, env.START + timedelta(0))
        self.assertEqual((data["url"], data["token"]), ("http://127.0.0.1:5000", "t"))


if __name__ == "__main__":
    unittest.main()
