"""Ollama client and backend (WS10 task 5), the go-ahead gate, engine choice and engine settings.

Every request goes to a mocked transport; ``_hub_env`` blocks sockets, so
a test that reached the network would fail. The real transport is never
called here. Tests never set the owner go-ahead variable (contributor rule
1.2): the owner-run path is tested only for its refusals, and the success
path uses an owner-queued job record (ruling D1).
"""
from __future__ import annotations

import json
import socket
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
from daemon import schema  # noqa: E402
from hub import engines  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines import ollama  # noqa: E402
from hub.engines.loaded_sizes import LoadedSizes  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.gate import GoAhead, NoGoAhead  # noqa: E402
from hub.keystore.optin import CloudEngineRefused  # noqa: E402
from hub.pc_profile.live import MIB, FakeResources  # noqa: E402
from hub.translate import loading  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
GIB = 1024 * MIB
MODEL = "fake-model:9b"


def owner_job() -> dict:
    """A job record whose owner clicked Run on the dashboard with a checked token (D1)."""
    return {"job_id": "j-test", "owner": schema.owner_record("dashboard", NOW, session_verified=True),
            "scope": {"project": "p", "locales": ["de"], "levels": ["missing"], "keys": []}}


class FakeTransport:
    """Records requests and answers from a table keyed by (method, path)."""

    def __init__(self, answers=None, ps=None, load_fail: int = 0):
        """Default answers: one pulled model, fully resident."""
        self.requests: list[tuple[str, str, dict | None]] = []
        self.answers = answers or {}
        self.ps = ps if ps is not None else [{"name": MODEL, "size": 5 * GIB, "size_vram": 5 * GIB}]
        self.load_fail = load_fail

    def __call__(self, method, url, body, timeout):
        """One mocked HTTP exchange."""
        data = json.loads(body) if body else None
        path = url.split("11434", 1)[1] if "11434" in url else url
        self.requests.append((method, url, data))
        if path == "/api/tags":
            return 200, json.dumps({"models": [{"name": MODEL, "size": 5 * GIB, "digest": "sha256:abc"}]}).encode()
        if path == "/api/ps":
            return 200, json.dumps({"models": self.ps}).encode()
        if path == "/api/generate" and data.get("prompt") == "" and self.load_fail:
            self.load_fail -= 1
            return 500, b'{"error":"CUDA out of memory"}'
        if path == "/api/chat" and (method, path) in self.answers:
            status, payload = self.answers[(method, path)]
            return status, json.dumps(payload).encode()
        if path == "/api/chat":
            return 200, json.dumps({"message": {"content": "Hallo"}, "done_reason": "stop",
                                    "prompt_eval_count": 20, "eval_count": 3, "total_duration": 5_000_000}).encode()
        return 200, b"{}"


def client(transport=None) -> ollama.OllamaClient:
    """A client behind a valid owner-job go-ahead, on a fake transport, with an empty environment."""
    return ollama.OllamaClient(GoAhead.owner_job(owner_job(), environ={}), transport=transport or FakeTransport())


class GateTests(unittest.TestCase):
    """No go-ahead, no client; agents are always refused."""

    def test_owner_run_refused_without_the_variable(self):
        """A terminal run without the owner's variable is refused."""
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_run(environ={})

    def test_agent_variables_refuse_everything(self):
        """An agent session is refused for a run and for a job, whatever else is set."""
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_run(environ={"CLAUDECODE": "1"})
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_job(owner_job(), environ={"CLAUDE_CODE_ENTRYPOINT": "cli"})

    def test_job_owner_record_must_be_valid(self):
        """A job created in an agent session, or without a checked token, is refused."""
        job = owner_job()
        job["owner"] = schema.owner_record("dashboard", NOW, session_verified=False)
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_job(job, environ={})
        job["owner"] = schema.owner_record("cli", NOW, agent_env=["CLAUDECODE"])
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_job(job, environ={})
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_job({"job_id": "x"}, environ={})

    def test_client_needs_a_go_ahead(self):
        """The client refuses anything but a GoAhead."""
        with self.assertRaises(TypeError):
            ollama.OllamaClient("run-it", transport=FakeTransport())  # type: ignore[arg-type]

    def test_go_ahead_rechecked_per_request(self):
        """An agent variable that appears mid-run stops the next request."""
        env: dict = {}
        transport = FakeTransport()
        c = ollama.OllamaClient(GoAhead.owner_job(owner_job(), environ=env), transport=transport)
        c.version()
        env["CLAUDECODE"] = "1"
        with self.assertRaises(NoGoAhead):
            c.version()
        self.assertEqual(len(transport.requests), 1)


class ClientTests(unittest.TestCase):
    """Host, num_ctx, keep_alive, residency, unload."""

    def test_host_is_loopback_only(self):
        """Every URL is http://127.0.0.1:<port>; there is no host parameter."""
        transport = FakeTransport()
        c = ollama.OllamaClient(GoAhead.owner_job(owner_job(), environ={}), port=11434, transport=transport)
        c.version()
        c.ps()
        self.assertTrue(all(url.startswith("http://127.0.0.1:11434/") for _m, url, _b in transport.requests))
        with self.assertRaises(TypeError):
            ollama.OllamaClient(GoAhead.owner_job(owner_job(), environ={}), host="0.0.0.0")  # type: ignore[call-arg]

    def test_num_ctx_and_keep_alive_required(self):
        """A chat body without num_ctx or keep_alive is refused before sending."""
        transport = FakeTransport()
        c = client(transport)
        with self.assertRaises(ValueError):
            c.chat({"model": MODEL, "messages": [], "keep_alive": "1m", "options": {}})
        with self.assertRaises(ValueError):
            c.chat({"model": MODEL, "messages": [], "options": {"num_ctx": 2048}})
        self.assertEqual(transport.requests, [])

    def test_resident_requires_size_vram_equal_size(self):
        """size_vram < size is not resident."""
        self.assertTrue(client().resident(MODEL))
        partial = FakeTransport(ps=[{"name": MODEL, "size": 5 * GIB, "size_vram": 4 * GIB}])
        self.assertFalse(client(partial).resident(MODEL))

    def test_unload_sends_keep_alive_zero(self):
        """Explicit unload is keep_alive 0."""
        transport = FakeTransport()
        client(transport).unload(MODEL)
        self.assertEqual(transport.requests[-1][2]["keep_alive"], 0)

    def test_pull_and_is_up(self):
        """pull sends /api/pull without streaming and checks the status; is_up is False when down."""
        transport = FakeTransport()
        c = client(transport)
        with self.assertRaises(ollama.OllamaError):
            c.pull(MODEL)
        self.assertEqual(transport.requests[-1][2], {"model": MODEL, "stream": False})
        self.assertTrue(c.is_up())

        def pulled(method, url, body, timeout):
            return 200, b'{"status": "success"}'
        click = GoAhead.owner_action(schema.owner_record("dashboard", NOW, session_verified=True), environ={})
        ollama.OllamaClient(click, transport=pulled).pull(MODEL)

        def down(method, url, body, timeout):
            raise ollama.OllamaUnavailable("refused")
        self.assertFalse(ollama.OllamaClient(click, transport=down).is_up())

    def test_no_socket_opens(self):
        """The hub test environment blocks sockets (the real transport would fail here)."""
        with self.assertRaises(Exception):
            socket.create_connection(("127.0.0.1", 11434))


class BackendTests(unittest.TestCase):
    """prepare (VRAM, load, residency), complete, finish."""

    def backend(self, transport=None, resources=None):
        """A backend on a fake transport."""
        return ollama.OllamaBackend(client(transport), resources=resources)

    def test_prepare_loads_and_checks(self):
        """Load with num_ctx and keep_alive, then /api/ps."""
        transport = FakeTransport()
        b = self.backend(transport, FakeResources())
        self.assertEqual(b.prepare(MODEL, 2048, "10m"), 2048)
        load = next(d for m, u, d in transport.requests if u.endswith("/api/generate"))
        self.assertEqual((load["options"]["num_ctx"], load["keep_alive"]), (2048, "10m"))
        self.assertTrue(any(u.endswith("/api/ps") for _m, u, _d in transport.requests))

    def test_partial_residency_unloads_and_refuses(self):
        """A model partly on the CPU is unloaded and refused."""
        transport = FakeTransport(ps=[{"name": MODEL, "size": 5 * GIB, "size_vram": 3 * GIB}])
        b = self.backend(transport, FakeResources())
        with self.assertRaises(ollama.LoadRefused):
            b.prepare(MODEL, 2048, "10m")
        self.assertEqual(transport.requests[-1][2]["keep_alive"], 0)

    def test_free_vram_measured_before_load(self):
        """Too little or unknown free VRAM refuses the load before it is sent (WS18 live reader)."""
        small = FakeResources(vram={"Fake GPU": (2 * GIB, 8 * GIB)})
        # Nothing loaded yet: a model already on the card would not be measured at all.
        transport = FakeTransport(ps=[])
        with self.assertRaises(ollama.LoadRefused):
            self.backend(transport, small).prepare(MODEL, 2048, "10m")
        self.assertIn("vram", small.reads)
        unknown = FakeResources(fail={"vram"})
        with self.assertRaises(ollama.LoadRefused):
            self.backend(FakeTransport(ps=[]), unknown).prepare(MODEL, 2048, "10m")
        self.assertFalse(any(u.endswith("/api/generate") for _m, u, _d in transport.requests))

    def test_vram_refusal_is_readable_and_names_the_model_once(self):
        """Sizes in GB, the shortfall in MB, one mention of the model, and the raw facts for a screen."""
        short = FakeResources(vram={"Fake GPU": (5 * GIB, 8 * GIB)})
        with self.assertRaises(loading.NoModelLoaded) as caught:
            loading.prepare(self.backend(FakeTransport(ps=[]), short), MODEL, es.resolve({}))
        self.assertEqual(str(caught.exception),
                         f"{MODEL} needs 5.50 GB of free graphics memory; 5.00 GB is free on Fake GPU (512 MB short)")
        error = caught.exception.errors[0]
        self.assertEqual((error.code, error.facts()["need_bytes"], error.facts()["free_bytes"]),
                         ("vram", 5 * GIB + GIB // 2, 5 * GIB))

    def test_unreadable_vram_is_its_own_refusal(self):
        """No reading is not "too little": the fix differs, so the code does too."""
        with self.assertRaises(ollama.VramUnknown) as caught:
            self.backend(FakeTransport(ps=[]), FakeResources(fail={"vram"})).prepare(MODEL, 2048, "10m")
        self.assertEqual((caught.exception.code, caught.exception.facts()), ("vram_unknown", {}))

    def test_resident_model_skips_the_vram_check(self):
        """A copy already fully on the card is loaded without measuring free memory (owner ruling)."""
        full = FakeResources(vram={"Fake GPU": (GIB, 8 * GIB)})
        self.assertEqual(self.backend(FakeTransport(), full).prepare(MODEL, 2048, "10m"), 2048)
        self.assertNotIn("vram", full.reads)
        # Partly on the CPU is not "already loaded": the check still refuses.
        partly = FakeTransport(ps=[{"name": MODEL, "size": 5 * GIB, "size_vram": 3 * GIB}])
        with self.assertRaises(ollama.NotEnoughVram):
            self.backend(partly, full).prepare(MODEL, 2048, "10m")

    def test_status_memory_rows_only_read(self):
        """The screen's earlier warning: two GETs, the same rule as the gate, resident models left out."""
        from hub.cli import engines as engines_cli
        full = FakeResources(vram={"Fake GPU": (GIB, 8 * GIB)})
        transport = FakeTransport(ps=[])
        rows = engines_cli.load_memory(ollama.OllamaReader(transport=transport), full)
        self.assertEqual([(r["tag"], r["code"], r["need_bytes"], r["free_bytes"]) for r in rows],
                         [(MODEL, "vram", 5 * GIB + GIB // 2, GIB)])
        self.assertEqual({(m, u.rsplit("/", 1)[1]) for m, u, _d in transport.requests}, {("GET", "tags"), ("GET", "ps")})
        self.assertEqual(engines_cli.load_memory(ollama.OllamaReader(transport=FakeTransport()), full), [])
        self.assertEqual(engines_cli.load_memory(ollama.OllamaReader(transport=FakeTransport(ps=[])), FakeResources(
            vram={"Fake GPU": (8 * GIB, 8 * GIB)})), [])

    def test_refusal_and_status_name_the_apps_to_close(self):
        """Both readings carry the apps that cover the shortfall; an unreadable counter adds nothing."""
        from hub.cli import engines as engines_cli
        apps = [("Big", 600 * MIB), ("Small", 200 * MIB), ("Tiny", 20 * MIB)]
        short = FakeResources(vram={"Fake GPU": (5 * GIB, 8 * GIB)}, apps=apps)
        with self.assertRaises(ollama.NotEnoughVram) as caught:
            self.backend(FakeTransport(ps=[]), short).prepare(MODEL, 2048, "10m")
        facts = caught.exception.facts()
        self.assertEqual(([a["name"] for a in facts["apps"]], facts["apps_enough"]), (["Big", "Small"], True))
        row = engines_cli.load_memory(ollama.OllamaReader(transport=FakeTransport(ps=[])), short)[0]
        self.assertEqual(row["apps"], facts["apps"])
        unread = FakeResources(vram={"Fake GPU": (5 * GIB, 8 * GIB)})
        row = engines_cli.load_memory(ollama.OllamaReader(transport=FakeTransport(ps=[])), unread)[0]
        self.assertNotIn("apps", row)

    def measured_store(self):
        """A size store in its own temp folder (never the real hub folder)."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return LoadedSizes(folder.name)

    @staticmethod
    def entry(vram=3 * GIB, size=3 * GIB, digest="sha256:abc", ctx=2048):
        """One /api/ps row."""
        return {"name": MODEL, "size": size, "size_vram": vram, "digest": digest, "context_length": ctx}

    def test_sizes_are_kept_per_build_and_context_and_only_when_full(self):
        """Partial readings and other builds are never recorded; a re-pulled model starts unmeasured."""
        sizes = self.measured_store()
        sizes.record(MODEL, "sha256:abc", 2048, self.entry(vram=2 * GIB))
        sizes.record(MODEL, "sha256:new", 2048, self.entry())
        self.assertIsNone(sizes.get(MODEL, "sha256:abc", 2048))
        sizes.record(MODEL, "sha256:abc", 2048, self.entry())
        self.assertEqual(sizes.get(MODEL, "sha256:abc", 2048), 3 * GIB)
        self.assertIsNone(sizes.get(MODEL, "sha256:abc", 4096))
        self.assertIsNone(sizes.get(MODEL, "sha256:new", 2048))
        sizes.path.write_text("not json", encoding="utf-8")
        self.assertIsNone(sizes.get(MODEL, "sha256:abc", 2048))

    def test_measured_size_is_the_need_plus_the_headroom(self):
        """4 GiB free: refused by the 5 GiB file, admitted by a 3 GiB measurement; the margin stays."""
        sizes = self.measured_store()
        free = FakeResources(vram={"Fake GPU": (4 * GIB, 8 * GIB)})
        sizes.record(MODEL, "sha256:abc", 2048, self.entry())
        transport = FakeTransport(ps=[])
        backend = self.backend(transport, free)
        backend.sizes = sizes
        # Not on the card before the load, fully there after it.
        answers = iter([[], [self.entry()]])
        backend.client.ps = lambda: next(answers)
        self.assertEqual(backend.prepare(MODEL, 2048, "10m"), 2048)
        tight = ollama.vram_refusal(MODEL, 5 * GIB, FakeResources(vram={"g": (3 * GIB, 8 * GIB)}).free_vram(), 3 * GIB)
        self.assertEqual(tight.need_bytes, 3 * GIB + GIB // 2)

    def test_measured_load_that_spills_drops_the_size_and_says_so(self):
        """Partly on the CPU: refused, unloaded, the estimate again; twice and it is not re-measured."""
        sizes = self.measured_store()
        free = FakeResources(vram={"Fake GPU": (4 * GIB, 8 * GIB)})
        for _round in range(2):
            sizes.record(MODEL, "sha256:abc", 2048, self.entry())
            backend = self.backend(FakeTransport(ps=[self.entry(vram=2 * GIB)]), free)
            backend.sizes = sizes
            with self.assertRaises(ollama.NotResident) as caught:
                backend.prepare(MODEL, 2048, "10m")
            self.assertEqual(caught.exception.facts(), {"measured_dropped": True})
            self.assertIsNone(sizes.get(MODEL, "sha256:abc", 2048))
        sizes.record(MODEL, "sha256:abc", 2048, self.entry())
        self.assertIsNone(sizes.get(MODEL, "sha256:abc", 2048))

    def test_status_measures_a_loaded_model_and_uses_the_figure(self):
        """The read-only status records a fully loaded model; once unloaded, its figure is the need."""
        from hub.cli import engines as engines_cli
        sizes = self.measured_store()
        free = FakeResources(vram={"Fake GPU": (GIB, 8 * GIB)})
        engines_cli.load_memory(ollama.OllamaReader(transport=FakeTransport(ps=[self.entry()])), free, sizes, 2048)
        rows = engines_cli.load_memory(ollama.OllamaReader(transport=FakeTransport(ps=[])), free, sizes, 2048)
        self.assertEqual(rows[0]["need_bytes"], 3 * GIB + GIB // 2)

    def test_out_of_memory_retries_once_at_half_context(self):
        """Plan 6.7: one retry with num_ctx halved; a second failure refuses."""
        transport = FakeTransport(load_fail=1)
        self.assertEqual(self.backend(transport, FakeResources()).prepare(MODEL, 4096, "10m"), 2048)
        with self.assertRaises(ollama.LoadRefused):
            self.backend(FakeTransport(load_fail=2), FakeResources()).prepare(MODEL, 4096, "10m")

    def test_unpulled_model_refused(self):
        """The hub never pulls: a model not in /api/tags is refused."""
        with self.assertRaises(ollama.LoadRefused):
            self.backend(FakeTransport(), FakeResources()).prepare("other:1b", 2048, "10m")

    def test_unpulled_model_names_itself(self):
        """The refusal carries the tag, so a caller can say WHICH of two compared models is missing."""
        with self.assertRaises(ollama.ModelNotPulled) as caught:
            self.backend(FakeTransport(), FakeResources()).prepare("other:1b", 2048, "10m")
        self.assertEqual(caught.exception.model, "other:1b")
        # Still a LoadRefused, so every existing handler keeps working.
        self.assertIsInstance(caught.exception, ollama.LoadRefused)

    def test_trial_missing_model_messages_name_the_role_and_the_command(self):
        """The trial compares the default (old) with the new model; the message says which one is missing."""
        from hub.l10n import t
        old = t("engines.trial.missing_old", model="qwen3:8b", other="qwen3.5:9b", command="ollama pull qwen3:8b")
        self.assertIn("comparison model qwen3:8b", old)
        self.assertIn("current default", old)
        self.assertIn("ollama pull qwen3:8b", old)
        new = t("engines.trial.missing_new", model="qwen3.5:9b", other="qwen3:8b", command="ollama pull qwen3.5:9b")
        self.assertIn("model to try, qwen3.5:9b", new)
        self.assertIn("comparison model is qwen3:8b", new)

    def test_complete_body_and_reply(self):
        """The chat body carries num_ctx, keep_alive, think off and the schema for structured calls."""
        transport = FakeTransport()
        call = eb.ModelCall(MODEL, ({"role": "user", "content": "x"},), {"num_ctx": 2048}, True, "10m", "x")
        reply = self.backend(transport).complete(call)
        body = transport.requests[-1][2]
        self.assertEqual((body["options"]["num_ctx"], body["keep_alive"], body["think"]), (2048, "10m", False))
        self.assertIn("format", body)
        self.assertNotIn("unit_text", body)
        self.assertEqual((reply.content, reply.timings["model_ms"]), ("Hallo", 5))

    def test_connection_failure_and_5xx_are_transient(self):
        """Server down, timeout and 5xx are Transient; 4xx is an error."""
        def down(method, url, body, timeout):
            raise ollama.OllamaUnavailable("refused")

        def slow(method, url, body, timeout):
            raise ollama.OllamaUnavailable("timed out", timeout=True)

        call = eb.ModelCall(MODEL, (), {"num_ctx": 2048}, False, "10m")
        for transport, reason in ((down, "server_down"), (slow, "timeout"),
                                  (FakeTransport({("POST", "/api/chat"): (503, {})}), "server_error")):
            with self.subTest(reason=reason):
                with self.assertRaises(eb.Transient) as ctx:
                    self.backend(transport).complete(call)
                self.assertEqual(ctx.exception.reason, reason)
        with self.assertRaises(ollama.OllamaError):
            self.backend(FakeTransport({("POST", "/api/chat"): (404, {})})).complete(call)

    def test_digest_from_tags(self):
        """The model digest comes from /api/tags (provenance)."""
        self.assertEqual(self.backend().model_digest(MODEL), "sha256:abc")


class EngineChoiceTests(unittest.TestCase):
    """Allowed engines and the WS20 cloud opt-in."""

    def test_local_engine_allowed_by_default(self):
        """No engines list: the local engine only."""
        engines.require_allowed("ollama", "p", {}, None)

    def test_engine_not_in_project_list_refused(self):
        """Plan 3.9: never an engine the project did not allow."""
        with self.assertRaises(engines.EngineNotAllowed):
            engines.require_allowed("ollama", "p", {"engines": ["google"]}, None)
        with self.assertRaises(engines.EngineNotAllowed):
            engines.require_allowed("nope", "p", {}, None)

    def test_cloud_engine_needs_opt_in(self):
        """A cloud-API engine needs allow_cloud_engines set to true (WS20)."""
        engines.ENGINE_KINDS["fake_cloud"] = engines.CLOUD
        try:
            extra = {"engines": ["fake_cloud"]}
            with self.assertRaises(CloudEngineRefused):
                engines.require_allowed("fake_cloud", "p", extra, {"allow_cloud_engines": "true"})
            engines.require_allowed("fake_cloud", "p", extra, {"allow_cloud_engines": True})
        finally:
            del engines.ENGINE_KINDS["fake_cloud"]


class SettingsTests(unittest.TestCase):
    """D7 and D8 as settings."""

    def test_defaults_and_check(self):
        """Defaults pass; typos and bad values are named."""
        self.assertEqual(es.check(es.DEFAULTS), [])
        problems = es.check({"modle": "x", "num_ctx": 0, "modes": {"base": "tags"},
                             "per_model": {"m": {"adapter": "nope"}}})
        self.assertEqual(len(problems), 4)

    def test_model_plan_layers(self):
        """Defaults, then per model, then the project's block."""
        s = es.resolve({"per_model": {"m:1": {"modes": {"base": "sentinel"}, "structured": True}}})
        plan = s.plan_for("m:1", {"per_kind": {"url": "raw"}})
        self.assertEqual((plan.modes.base, plan.modes.mode_for("url"), plan.structured), ("sentinel", "raw", True))
        self.assertEqual(s.plan_for("other").modes.base, "tag")
        self.assertEqual(s.plan_for("hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M").adapter, "index_translate")
        self.assertEqual(s.plan_for("qwen3.5:9b").adapter, "default")

    def test_model_from_setting_or_model_table(self):
        """engine.model wins; otherwise the model table's choice; otherwise none."""
        import tempfile  # noqa: PLC0415

        from hub.models import model_settings  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "models"
            self.assertIsNone(es.model_for(es.resolve({}), "de", folder))
            model_settings.save_selection(folder, "qwen3.5-9b", "qwen3.5:9b", "Q4_K_M", "2026-11-29", "ok")
            self.assertEqual(es.model_for(es.resolve({}), "de", folder), "qwen3.5:9b")
            self.assertEqual(es.model_for(es.resolve({"model": "x:1"}), "de", folder), "x:1")

    def test_registered_as_c15_section(self):
        """The engine block is a C15 shared section validated by check()."""
        from hub.settings import fields  # noqa: PLC0415
        self.assertIn("engine", fields.SHARED)
        self.assertEqual(fields.SHARED["engine"][1]({"num_ctx": -1}, "engine"), ["engine.num_ctx: a positive whole number"])


if __name__ == "__main__":
    unittest.main()
