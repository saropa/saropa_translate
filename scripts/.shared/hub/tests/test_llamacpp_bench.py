"""Compare Models on the llama.cpp model: bench.llamacpp_client and the Q4 contestant.

Every process and request is a fake (``_hub_env`` blocks sockets and subprocesses); the
helpers come from test_llamacpp. Nothing starts llama-server or loads a model.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_llamacpp as tl  # noqa: E402
from bench import runner, testset  # noqa: E402
from bench.adapters import CANDIDATES, resolve  # noqa: E402
from bench.llamacpp_client import RoutingClient  # noqa: E402
from bench.ollama_client import OllamaError, OllamaTimeout  # noqa: E402
from hub.engines.llamacpp import backend as lb  # noqa: E402
from hub.engines.llamacpp import server  # noqa: E402
from hub.pc_profile.live import FakeResources  # noqa: E402

QWEN4 = tl.QWEN4
SET_PATH = _SHARED.parents[1] / "bench" / "sets" / "round1.jsonl"


class FakeOllama:
    """The Ollama side: one pulled model, nothing loaded, every call kept."""

    def __init__(self):
        """Nothing called yet."""
        self.calls: list[tuple] = []

    def version(self):
        """A version answer."""
        return {"version": "0.40.21"}

    def models(self):
        """One pulled model."""
        return [{"name": "qwen3.5:9b", "size": 6_600_000_000, "digest": "sha256:a"}]

    def ps(self):
        """Nothing loaded by anyone."""
        return []

    def load(self, model, num_ctx, keep_alive):
        """Kept."""
        self.calls.append(("load", model))
        return {}

    def chat(self, body):
        """Kept; a fixed answer."""
        self.calls.append(("chat", body["model"]))
        return {"message": {"content": "Hallo"}, "done_reason": "stop"}

    def unload(self, model):
        """Kept."""
        self.calls.append(("unload", model))
        return {}


class FakeSampler:
    """A GPU sampler that samples nothing."""

    def start(self):
        """Nothing to start."""

    def stop(self):
        """No samples."""
        return {}


class _Base(unittest.TestCase):
    """A llama.cpp folder and the routing client over fakes."""

    def setUp(self):
        """A llama.cpp folder with a new-enough server and the 4-bit quant on disk."""
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.exe = tl.put_exe(self.folder)
        tl.put_files(self.folder, "UD-IQ4_XS")

    def tearDown(self):
        """Remove it."""
        self.tmp.cleanup()

    def client(self, build_no=12977, http=None, resources=None, quant_override=None):
        """The routing client; the backend is built on first use, as in a real run."""
        self.ollama = FakeOllama()
        self.http = http or tl.FakeHttp(chat=[(200, {"choices": [{"message": {"content": "Hallo"}, "finish_reason": "stop"}],
                                                     "usage": {"prompt_tokens": 12, "completion_tokens": 3},
                                                     "timings": {"prompt_ms": 20.0, "predicted_ms": 30.0}})])
        self.popen = tl.FakePopen()

        def make():
            """A backend over fakes on the owner's PC class."""
            return lb.LlamaCppBackend(tl.go(), self.folder, resources or FakeResources(**tl.OWNER_PC),
                                      server=tl.make_server(self.http, self.popen),
                                      version_runner=tl.version_runner(build_no), log_folder=self.folder / "logs")
        return RoutingClient(self.ollama, make, quant_override=quant_override)


class ClientTests(_Base):
    """RoutingClient over a fake Ollama and a llama.cpp backend over fakes."""

    def test_models_lists_the_ready_llama_model(self):
        """Server and every part on disk: listed by id with a file digest and no size."""
        rows = {m["name"]: m for m in self.client().models()}
        self.assertIn("qwen3.5:9b", rows)
        self.assertIn(QWEN4, rows)
        self.assertIsNone(rows[QWEN4]["size"])
        self.assertTrue(rows[QWEN4]["digest"].startswith("gguf:Qwen4-35B-A3B-UD-IQ4_XS-00001"))

    def test_models_leaves_out_what_cannot_start(self):
        """An old server, or a missing part, is not listed (the runner skips it as not pulled)."""
        self.assertNotIn(QWEN4, self.client(build_no=12900).tags())
        (tl.files.repo_folder(self.folder, tl.REPO) / "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf").unlink()
        self.assertNotIn(QWEN4, self.client().tags())

    def test_load_chat_unload(self):
        """Load starts llama-server, ps shows it, chat answers in Ollama's shape, unload stops it."""
        c = self.client()
        c.load(QWEN4, 2048, "10m")
        self.assertEqual(len(self.popen.argvs), 1)
        self.assertEqual([m["name"] for m in c.ps()], [QWEN4])
        body = CANDIDATES["Q4"].adapter.build(QWEN4, CANDIDATES["Q4"].options, testset.load(SET_PATH)[0], "de",
                                              CANDIDATES["Q4"].adapter.default_mode, "plain").body
        answer = c.chat(body)
        self.assertEqual(answer["message"]["content"], "Hallo")
        self.assertEqual(answer["done_reason"], "stop")
        self.assertEqual((answer["prompt_eval_count"], answer["eval_count"]), (12, 3))
        self.assertEqual(answer["eval_duration"], 30_000_000)
        sent = self.http.requests[-1][2]
        # Thinking off, the model list's sampling, the contestant's temperature and the adapter's length cap.
        self.assertEqual(sent["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual((sent["top_k"], sent["temperature"]), (20, 0.1))
        self.assertEqual(sent["max_tokens"], body["options"]["num_predict"])
        c.unload(QWEN4)
        self.assertEqual(c.ps(), [])
        self.assertFalse(self.ollama.calls)

    def test_quant_override_picks_that_size_and_leaves_settings_alone(self):
        """--quant: the run starts the named size; the stored engine settings are the same after it (W1)."""
        import dataclasses  # noqa: PLC0415
        from hub.engines import settings as engine_settings  # noqa: PLC0415

        tl.put_files(self.folder, "UD-IQ1_S")
        hub_root = self.folder / "hub"
        hub_root.mkdir()
        before = engine_settings.load(hub_root)
        files_before = sorted((p.name, p.read_bytes()) for p in hub_root.rglob("*") if p.is_file())
        c = self.client(quant_override="UD-IQ1_S")
        rows = {m["name"]: m for m in c.models()}
        # The listed digest names the overridden size's file, not the automatic or stored quant's.
        self.assertIn("Qwen4-35B-A3B-UD-IQ1_S-00001", rows[QWEN4]["digest"])
        c.load(QWEN4, 2048, "10m")
        self.assertIn("UD-IQ1_S", " ".join(self.popen.argvs[0]))
        # The backend carries the override on the object only; its stored-choice field stays empty.
        self.assertEqual(c._llama().quant_override, "UD-IQ1_S")
        self.assertIsNone(c._llama().quant)
        # Settings read again after the run are equal and the hub folder holds the same files.
        self.assertEqual(dataclasses.asdict(engine_settings.load(hub_root)), dataclasses.asdict(before))
        self.assertIsNone(before.llamacpp_quant)
        self.assertEqual(sorted((p.name, p.read_bytes()) for p in hub_root.rglob("*") if p.is_file()), files_before)

    def test_no_quant_override_leaves_the_backend_on_the_stored_choice(self):
        """Without --quant the built backend is untouched: no override is set, so the stored or automatic size is used."""
        c = self.client()
        self.assertIsNone(c.quant_override)
        self.assertIsNone(c._llama().quant_override)

    def test_unknown_quant_override_refuses_the_start(self):
        """A size the list lacks is a refusal (the model is skipped), never a silent fall back to another size."""
        with self.assertRaises(OllamaError):
            self.client(quant_override="NOPE").load(QWEN4, 2048, "10m")

    def test_ollama_models_pass_through(self):
        """Every other model goes to Ollama unchanged."""
        c = self.client()
        c.load("qwen3.5:9b", 2048, "10m")
        c.chat({"model": "qwen3.5:9b", "messages": []})
        c.unload("qwen3.5:9b")
        self.assertEqual([x[0] for x in self.ollama.calls], ["load", "chat", "unload"])

    def test_structured_output_sends_the_adapters_schema(self):
        """An adapter's JSON schema goes as response_format."""
        sent = RoutingClient.server_body(self.client()._llama(), {"model": QWEN4, "messages": [],
                                                                  "options": {}, "format": {"type": "object"}})
        self.assertEqual(sent["response_format"]["json_schema"]["schema"], {"type": "object"})

    def test_refusals_become_client_errors(self):
        """A start that cannot happen skips the model; a timeout is counted like Ollama's."""
        with self.assertRaises(OllamaError):
            self.client(build_no=12900).load(QWEN4, 2048, "10m")
        c = self.client(http=tl.FakeHttp(chat=[server.ServerUnavailable("slow", timeout=True)]))
        c.load(QWEN4, 2048, "10m")
        with self.assertRaises(OllamaTimeout):
            c.chat({"model": QWEN4, "messages": [], "options": {}})


class ExecutorTests(_Base):
    """The Q4 contestant through the bench runner."""

    def test_q4_runs_split_and_records_it(self):
        """Not skipped for size_vram != size; loads.jsonl says split; the server is stopped at the end."""
        c = self.client(http=tl.FakeHttp())
        rows = [r for r in testset.load(SET_PATH) if r["category"] == "first_run"][:2]
        plan = runner.plan_run(resolve(["Q4"]), rows, ["de"], ["raw"], ["plain"], [1], phases=("full",))
        out = Path(tempfile.mkdtemp(prefix="bench_q4_", dir=self.tmp.name))
        runner.Executor(plan, c, out, FakeSampler, log=lambda *_a: None).run()
        load = json.loads((out / "loads.jsonl").read_text(encoding="utf-8"))
        self.assertTrue(load["split"])
        self.assertNotIn("skipped", load)
        self.assertTrue(load["unloaded"])
        results = (out / "results.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertGreaterEqual(len(results), len(rows))
        self.assertTrue(self.popen.processes == [] and len(self.popen.argvs) == 1)

    def test_q4_runs_with_little_free_memory_and_says_so(self):
        """The owner's PC with apps open (6 GB of 27 GB free): preflight passes, Q4 runs, the shortfall is recorded.

        Fix (owner: Compare Models refused Qwen4): the preflight refused it for free memory under the experts' size.
        """
        busy = FakeResources(vram={"Fake 8 GB": (int(7.3e9), 8 * 1024 ** 3)}, ram=(int(6e9), int(27e9)))
        c = self.client(http=tl.FakeHttp(), resources=busy)
        rows = [r for r in testset.load(SET_PATH) if r["category"] == "first_run"][:2]
        plan = runner.plan_run(resolve(["Q4"]), rows, ["de"], ["raw"], ["plain"], [1], phases=("full",))
        out = Path(tempfile.mkdtemp(prefix="bench_q4_", dir=self.tmp.name))
        lines: list[str] = []
        executor = runner.Executor(plan, c, out, FakeSampler, log=lambda *a: lines.append(" ".join(map(str, a))))
        self.assertEqual(executor.preflight(), [])
        executor.run()
        load = json.loads((out / "loads.jsonl").read_text(encoding="utf-8"))
        self.assertNotIn("skipped", load)
        self.assertEqual(load["memory_short"]["free_bytes"], int(6e9))
        self.assertTrue(any("runs, slower" in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
