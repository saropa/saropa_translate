"""The hub's llama.cpp runner for models split across card, memory and disk (Qwen4-35B-A3B on 8 GB cards).

Every process and request is a fake: ``_hub_env`` blocks sockets and
subprocesses, so nothing here starts llama-server or loads a model. The
go-ahead comes from an owner-queued job record (ruling D1); the owner-run
variable is never set (contributor rule 1.2).
"""
from __future__ import annotations

import json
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
from hub.engines import route  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.base import RUNAWAY_DONE, ModelCall, Transient  # noqa: E402
from hub.engines.gate import GoAhead, NoGoAhead  # noqa: E402
from hub.engines.llamacpp import backend as lb  # noqa: E402
from hub.engines.llamacpp import build, catalog, files, fit, launch, server  # noqa: E402
from hub.engines.ollama import LoadRefused, VramUnknown  # noqa: E402
from hub.pc_profile.live import FakeResources  # noqa: E402
from hub.translate import loading  # noqa: E402

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
MIB = 1024 * 1024
GIB = 1024 * MIB
QWEN4 = "qwen4-35b-a3b@llama.cpp"
MODEL = catalog.find(QWEN4)
REPO = MODEL.hf_repo


def owner_job() -> dict:
    """A job record whose owner clicked Run on the dashboard with a checked token (D1)."""
    return {"job_id": "j-test", "owner": schema.owner_record("dashboard", NOW, session_verified=True),
            "scope": {"project": "p", "locales": ["de"], "levels": ["missing"], "keys": []}}


def go() -> GoAhead:
    """The owner-job go-ahead with a clean environment."""
    return GoAhead.owner_job(owner_job(), environ={})


class FakeProcess:
    """A server process: alive until ended, or ending by itself after *exit_after* polls with *code*."""

    def __init__(self, exit_after: int | None = None, code: int = 1):
        """Count polls; remember terminate and kill."""
        self.polls = 0
        self.exit_after = exit_after
        self.code = code
        self.ended: int | None = None
        self.terminated = self.killed = False

    def poll(self):
        """None while alive."""
        self.polls += 1
        if self.ended is None and self.exit_after is not None and self.polls > self.exit_after:
            self.ended = self.code
        return self.ended

    def terminate(self):
        """End now."""
        self.terminated = True
        self.ended = 0

    def kill(self):
        """End now, harder."""
        self.killed = True
        self.ended = -9

    def wait(self, timeout=None):
        """Already ended."""
        return self.ended


class FakeHttp:
    """The server's HTTP side: /health answers in order, chat answers from a list, every request kept."""

    def __init__(self, health=(None, 503, 200), chat=None, stream=None):
        """*health* entries: None (nothing answers) or a status; the last repeats."""
        self.health = list(health)
        self.chat = list(chat or [])
        self.stream_lines = list(stream or [])
        self.requests: list[tuple[str, str, dict | None]] = []

    def __call__(self, method, url, body, timeout):
        """One request; only 127.0.0.1 is ever addressed."""
        assert url.startswith(f"http://{server.HOST}:"), url
        data = json.loads(body) if body else None
        self.requests.append((method, url, data))
        if url.endswith("/health"):
            status = self.health.pop(0) if len(self.health) > 1 else self.health[0]
            if status is None:
                raise server.ServerUnavailable("refused")
            return status, b"{}"
        answer = self.chat.pop(0) if self.chat else (200, {"choices": [{"message": {"content": "Hallo"},
                                                                        "finish_reason": "stop"}]})
        if isinstance(answer, Exception):
            raise answer
        status, payload = answer
        return status, json.dumps(payload).encode()

    def stream(self, url, body, first_timeout, idle_timeout):
        """Streamed lines of the next answer."""
        self.requests.append(("POST", url, json.loads(body)))
        yield from self.stream_lines


class FakePopen:
    """Hands out prepared processes in order and writes each start's log text."""

    def __init__(self, processes=None, logs=None):
        """*logs* entries are written to the log path at each start."""
        self.processes = list(processes or [])
        self.logs = list(logs or [])
        self.argvs: list[list[str]] = []

    def __call__(self, argv, log_path):
        """Start one fake process."""
        self.argvs.append(list(argv))
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(self.logs.pop(0) if self.logs else "", encoding="utf-8")
        return self.processes.pop(0) if self.processes else FakeProcess()


def make_server(http: FakeHttp, popen: FakePopen) -> server.Server:
    """A server wrapper over fakes, with a clock that moves one second per sleep."""
    clock = {"t": 0.0}

    def sleep(seconds):
        """Advance the fake clock."""
        clock["t"] += seconds

    return server.Server(11480, transport=http, stream_transport=http.stream, popen=popen,
                         sleep=sleep, clock=lambda: clock["t"])


def put_files(folder: Path, quant: str, parts: int = 2, skip: tuple[int, ...] = ()) -> None:
    """Write empty model parts for *quant* in the repository's folder."""
    root = files.repo_folder(folder, REPO)
    root.mkdir(parents=True, exist_ok=True)
    for i in range(1, parts + 1):
        if i not in skip:
            (root / f"Qwen4-35B-A3B-{quant}-{i:05d}-of-{parts:05d}.gguf").write_bytes(b"x" * i)


def put_exe(folder: Path) -> Path:
    """An empty server program file (its build is read through a fake runner)."""
    exe = files.server_exe(folder)
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"")
    return exe


def version_runner(build_no: int):
    """A ``--version`` runner that answers with *build_no*."""
    return lambda argv, timeout: (0, f"load_backend: loaded CUDA\nversion: {build_no} (1a2b3c4)\nbuilt with MSVC\n")


# The owner's PC class: an 8 GiB card with 7.5 GiB free, 32 GB installed of which 29 GB are visible.
OWNER_PC = dict(vram={"Fake 8 GB": (int(7.5 * GIB), 8 * GIB)}, ram=(int(24e9), int(29e9)))


class CatalogTests(unittest.TestCase):
    """The shipped model list."""

    def test_qwen4_is_listed_with_quants_best_first(self):
        """Qwen4 has an @llama.cpp id, a minimum build, and quants from largest to smallest backbone."""
        self.assertIsNotNone(MODEL)
        self.assertTrue(catalog.is_llamacpp(QWEN4))
        self.assertFalse(catalog.is_llamacpp("qwen4:35b-a3b"))
        self.assertGreaterEqual(MODEL.min_build, 12973)
        sizes = [q.backbone_gb for q in MODEL.quants]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertEqual(MODEL.quants[0].quant, "UD-IQ4_XS")
        self.assertEqual(MODEL.ngram_tensor, "per_layer_token_embd")

    def test_every_number_names_its_source(self):
        """Each quant states where its sizes came from (contributor rule 5.2)."""
        for q in MODEL.quants:
            self.assertTrue(q.source, q.quant)
            self.assertAlmostEqual(q.download_gb, q.backbone_gb + q.ngram_gb, delta=0.05, msg=q.quant)


class FitTests(unittest.TestCase):
    """Quant by memory and the expert split."""

    def test_owner_class_pc_gets_the_4_bit_quant(self):
        """8 GiB card and 29 GB of visible memory: UD-IQ4_XS, most expert layers in memory."""
        choice = fit.choose(MODEL, int(29e9), 8 * GIB)
        self.assertEqual(choice.quant.quant, "UD-IQ4_XS")
        self.assertEqual(choice.split.n_cpu_moe, 33)
        self.assertLessEqual(choice.split.vram_gb, 8 * GIB / fit.GB - fit.DESKTOP_RESERVE_GB)

    def test_16_gb_laptop_gets_the_measured_2_bit_quant(self):
        """The published 8 GiB + 14 GiB laptop run: UD-IQ2_XXS fits, UD-Q2_K_XL does not."""
        choice = fit.choose(MODEL, 14 * GIB, 8 * GIB)
        self.assertEqual(choice.quant.quant, "UD-IQ2_XXS")
        q2 = dict((s.quant.quant, ok) for s, ok in choice.all)
        self.assertFalse(q2["UD-Q2_K_XL"])

    def test_rule_is_on_the_safe_side_of_the_published_measurement(self):
        """13 expert layers on the card measured 6.38 GB; the rule predicts no less and under 0.5 GB more."""
        s = fit.fixed_split(MODEL, MODEL.quant("UD-IQ2_XXS"), MODEL.expert_layers - 13)
        self.assertGreaterEqual(s.vram_gb, 6.38)
        self.assertLess(s.vram_gb - 6.38, 0.5)

    def test_refusals_name_the_short_side(self):
        """No card, unknown memory, a tiny card and too little memory each give their reason."""
        self.assertEqual(fit.choose(MODEL, 32 * GIB, None).reason, "no_card")
        self.assertEqual(fit.choose(MODEL, None, 8 * GIB).reason, "ram_unknown")
        self.assertEqual(fit.choose(MODEL, 32 * GIB, 4 * GIB).reason, "card_too_small")
        self.assertEqual(fit.choose(MODEL, 8 * GIB, 8 * GIB).reason, "ram_too_small")

    def test_default_keeps_the_size_on_disk(self):
        """27 GB PC, UD-IQ4_XS on disk: it fits the PC but not the free memory now (18.3 GB free needed). It stays
        the default however much is free, instead of a smaller size that would need a download (fix: Compare
        Models then offered a 20 GB download and refused Qwen4 as not downloaded)."""
        opts = fit.options(MODEL, int(27e9), 8 * GIB, int(6e9), int(7.3e9), {"UD-IQ4_XS"})
        by = {o.quant.quant: o for o in opts}
        self.assertTrue(by["UD-IQ4_XS"].fits)
        self.assertFalse(by["UD-IQ4_XS"].fits_now)
        self.assertAlmostEqual(by["UD-IQ4_XS"].need_now_bytes / fit.GB, 18.3, delta=0.1)
        self.assertTrue(by["UD-IQ4_XS"].downloaded)
        roomier = fit.options(MODEL, int(27e9), 8 * GIB, int(9.5e9), int(7.3e9), {"UD-IQ4_XS"})
        self.assertEqual(fit.default(roomier).quant.quant, "UD-IQ4_XS")
        self.assertEqual(fit.smaller_that_fits_now(roomier, "UD-IQ4_XS").quant.quant, "UD-IQ2_XXS")
        # Nothing on disk: the size that loads now is offered for download.
        self.assertEqual(fit.default(fit.options(MODEL, int(27e9), 8 * GIB, int(9.5e9), int(7.3e9))).quant.quant,
                         "UD-IQ2_XXS")
        # A size on disk that fits now wins over a better one that would need a download.
        both = fit.options(MODEL, int(27e9), 8 * GIB, int(9.5e9), int(7.3e9), {"UD-IQ1_S"})
        self.assertEqual(fit.default(both).quant.quant, "UD-IQ1_S")
        # Nothing fits now: the size on disk is used (its load then says what to free), else the best that fits.
        self.assertFalse(any(o.fits_now for o in opts))
        self.assertEqual(fit.default(opts).quant.quant, "UD-IQ4_XS")
        self.assertEqual(fit.default(fit.options(MODEL, int(27e9), 8 * GIB, int(1e9), None)).quant.quant, "UD-IQ4_XS")
        # Unknown free memory claims nothing.
        self.assertIsNone(fit.options(MODEL, int(27e9), 8 * GIB)[0].fits_now)

    def test_live_split_moves_experts_off_a_busier_card(self):
        """Less free card memory now puts more layers' experts in system memory."""
        quant = MODEL.quant("UD-IQ4_XS")
        roomy = fit.live_split(MODEL, quant, int(7.5 * GIB))
        busy = fit.live_split(MODEL, quant, int(5.5 * GIB))
        self.assertGreater(busy.n_cpu_moe, roomy.n_cpu_moe)
        self.assertEqual(roomy.n_cpu_moe + roomy.gpu_layers, MODEL.expert_layers)


class BuildTests(unittest.TestCase):
    """Reading the installed build."""

    def test_version_line_and_release_names(self):
        """``version: N (hash)`` and ``llama-bN-bin-...`` give N; other text gives None."""
        self.assertEqual(build.parse_version("ggml_cuda_init: found 1 CUDA devices\nversion: 12977 (deadbee)\n"), 12977)
        self.assertIsNone(build.parse_version("usage: llama-server"))
        self.assertEqual(build.from_release_name("llama-b12973-bin-win-cuda-12.4-x64"), 12973)
        self.assertFalse(build.new_enough(None, 12973))
        self.assertFalse(build.new_enough(12969, 12973))
        self.assertTrue(build.new_enough(12973, 12973))

    def test_installed_build_reads_the_program(self):
        """A missing program is None; a present one answers through the runner."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertIsNone(build.installed_build(files.server_exe(folder), version_runner(1)))
            exe = put_exe(folder)
            self.assertEqual(build.installed_build(exe, version_runner(12980)), 12980)


class FilesTests(unittest.TestCase):
    """Finding a quant's parts."""

    def test_complete_and_missing_parts(self):
        """Both parts present is complete; a missing part is named."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            put_files(folder, "UD-IQ4_XS")
            got = files.find(folder, REPO, "UD-IQ4_XS")
            self.assertTrue(got.complete)
            self.assertTrue(got.first.name.endswith("-00001-of-00002.gguf"))
            put_files(folder, "UD-Q3_K_XL", skip=(2,))
            half = files.find(folder, REPO, "UD-Q3_K_XL")
            self.assertFalse(half.complete)
            self.assertEqual(half.missing, ("Qwen4-35B-A3B-UD-Q3_K_XL-00002-of-00002.gguf",))

    def test_similar_quant_names_do_not_match(self):
        """UD-IQ2_XS never picks up UD-IQ2_XXS files, and nothing found is not complete."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            put_files(folder, "UD-IQ2_XXS")
            self.assertFalse(files.find(folder, REPO, "UD-IQ2_XS").complete)
            self.assertTrue(files.find(folder, REPO, "UD-IQ2_XXS").complete)


class LaunchTests(unittest.TestCase):
    """The command line."""

    def test_flags(self):
        """Local host, n-gram table off the card, the expert split, 8-bit cache; the cache flag only when set."""
        split = fit.fixed_split(MODEL, MODEL.quants[0], 33)
        args = launch.argv(Path("bin/llama-server"), MODEL, Path("m-00001-of-00002.gguf"), split, port=11480,
                           num_ctx=8192)
        line = " ".join(args)
        for part in ("--host 127.0.0.1", "--port 11480", "-ot per_layer_token_embd=CPU", "--n-cpu-moe 33",
                     "-ngl 999", "-ctk q8_0", "-ctv q8_0", "-fa on", "-c 8192", "--cache-ram 0", "--jinja", f"--alias {QWEN4}"):
            self.assertIn(part, line)
        self.assertNotIn("--moe-cache-mib", line)
        self.assertNotIn("--spec-type", line)
        cached = launch.argv(Path("x"), MODEL, Path("m.gguf"), split, port=1, num_ctx=1, moe_cache_mib=2048)
        self.assertEqual(cached[-2:], ["--moe-cache-mib", "2048"])


class ServerTests(unittest.TestCase):
    """Process start, readiness and stop."""

    def setUp(self):
        """A temporary log folder."""
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "server.log"

    def tearDown(self):
        """Remove it."""
        self.tmp.cleanup()

    def test_ready_after_loading(self):
        """503 while loading, then 200: started; stop terminates the process."""
        proc = FakeProcess()
        srv = make_server(FakeHttp(health=(None, 503, 503, 200)), FakePopen([proc]))
        srv.start(["llama-server"], self.log)
        self.assertTrue(srv.running)
        srv.stop()
        self.assertTrue(proc.terminated)
        self.assertFalse(srv.running)

    def test_never_adopts_a_running_server(self):
        """Something already answering on the port refuses the start and starts nothing."""
        popen = FakePopen()
        srv = make_server(FakeHttp(health=(200,)), popen)
        with self.assertRaises(server.PortBusy):
            srv.start(["llama-server"], self.log)
        self.assertEqual(popen.argvs, [])

    def test_exit_while_loading_reports_out_of_memory(self):
        """A process that ends during the load gives its log tail and the out-of-memory flag."""
        srv = make_server(FakeHttp(health=(None,)), FakePopen([FakeProcess(exit_after=2)],
                                                             ["ggml_backend_cuda_buffer_type_alloc_buffer: "
                                                              "allocating 2048 MiB on device 0: cudaMalloc failed: "
                                                              "out of memory\n"]))
        with self.assertRaises(server.StartFailed) as caught:
            srv.start(["llama-server"], self.log)
        self.assertTrue(caught.exception.out_of_memory)
        self.assertIn("cudaMalloc failed", caught.exception.log_tail)

    def test_timeout_stops_the_process(self):
        """Never ready within the limit: stopped and refused."""
        proc = FakeProcess()
        srv = make_server(FakeHttp(health=(None, 503)), FakePopen([proc]))
        with self.assertRaises(server.StartFailed):
            srv.start(["llama-server"], self.log, start_timeout=5)
        self.assertTrue(proc.terminated)

    def test_stream_reads_server_sent_events(self):
        """``data:`` lines until ``[DONE]``; an error event raises."""
        http = FakeHttp(stream=[b'data: {"choices":[{"delta":{"content":"Ha"}}]}\n', b"\n",
                                b'data: {"choices":[{"delta":{"content":"llo"},"finish_reason":"stop"}]}\n',
                                b"data: [DONE]\n", b'data: {"never": "read"}\n'])
        events = list(make_server(http, FakePopen()).post_stream("/v1/chat/completions", {}, stall_seconds=5))
        self.assertEqual(len(events), 2)
        bad = FakeHttp(stream=[b'data: {"error": {"message": "boom"}}\n'])
        with self.assertRaises(server.ServerError):
            list(make_server(bad, FakePopen()).post_stream("/x", {}, stall_seconds=5))


class BackendTests(unittest.TestCase):
    """The run backend over fakes."""

    def setUp(self):
        """A temporary llama.cpp folder with a new-enough server and the 4-bit quant."""
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        put_exe(self.folder)
        put_files(self.folder, "UD-IQ4_XS")

    def tearDown(self):
        """Remove it."""
        self.tmp.cleanup()

    def backend(self, http=None, popen=None, resources=None, build_no=12977, **extra) -> lb.LlamaCppBackend:
        """A backend over fakes; the owner's PC class unless *resources* is given."""
        self.http = http or FakeHttp()
        self.popen = popen or FakePopen()
        return lb.LlamaCppBackend(go(), self.folder, resources or FakeResources(**OWNER_PC),
                                  server=make_server(self.http, self.popen), version_runner=version_runner(build_no),
                                  log_folder=self.folder / "logs", **extra)

    def call(self, **options) -> ModelCall:
        """One chat call to Qwen4."""
        opts = {"num_ctx": 2048, "temperature": 0.1, "seed": 42, "num_predict": 100, **options}
        return ModelCall(QWEN4, ({"role": "user", "content": "Translate: Hello"},), opts, False, "10m")

    def test_needs_the_go_ahead(self):
        """No go-ahead object, no backend; an agent environment refuses."""
        with self.assertRaises(TypeError):
            lb.LlamaCppBackend(None, self.folder, FakeResources())  # type: ignore[arg-type]
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_job(owner_job(), environ={"CLAUDE_CODE_ENTRYPOINT": "cli"})

    def test_prepare_starts_the_server_with_the_live_split(self):
        """The owner's PC class: UD-IQ4_XS, first part, live split, 8K context at least."""
        b = self.backend()
        self.assertEqual(b.prepare(QWEN4, 2048, "10m"), 2048)
        args = " ".join(self.popen.argvs[0])
        self.assertIn("UD-IQ4_XS-00001-of-00002.gguf", args)
        self.assertIn("--n-cpu-moe", args)
        self.assertIn(f"-c {lb.MIN_CONTEXT}", args)
        self.assertEqual(b.loaded, QWEN4)
        self.assertTrue(b.model_digest(QWEN4).startswith("gguf:Qwen4-35B-A3B-UD-IQ4_XS-00001"))
        # A second prepare of the running model starts nothing new.
        b.prepare(QWEN4, 2048, "10m")
        self.assertEqual(len(self.popen.argvs), 1)
        b.finish()
        self.assertIsNone(b.loaded)

    def test_refusals_are_load_refusals(self):
        """Unknown id, missing or old server, missing files, unread card, short memory: each a LoadRefused."""
        with self.assertRaises(lb.NotInList):
            self.backend().prepare("other@llama.cpp", 2048, "10m")
        with self.assertRaises(lb.ServerMissing) as old:
            self.backend(build_no=12969).prepare(QWEN4, 2048, "10m")
        self.assertEqual(old.exception.facts()["found_build"], 12969)
        with self.assertRaises(lb.NotDownloaded):
            self.backend(quant="UD-Q3_K_XL").prepare(QWEN4, 2048, "10m")
        with self.assertRaises(VramUnknown):
            self.backend(resources=FakeResources(**OWNER_PC, fail={"vram"})).prepare(QWEN4, 2048, "10m")
        short = FakeResources(vram=OWNER_PC["vram"], ram=(int(1e9), int(29e9)))
        with self.assertRaises(lb.NotEnoughRam):
            self.backend(resources=short).prepare(QWEN4, 2048, "10m")
        with self.assertRaises(lb.NoQuantFits):
            self.backend(resources=FakeResources(vram={}, ram=(int(24e9), int(29e9)))).prepare(QWEN4, 2048, "10m")
        self.assertTrue(issubclass(lb.StartRefused, LoadRefused))

    def test_short_free_memory_starts_the_size_on_disk(self):
        """The owner's PC (27 GB visible, 6 GB free, UD-IQ4_XS on disk): the check passes and the server starts.

        Fix (owner: Compare Models refused Qwen4): free memory under the experts' size refused every start. The file
        is memory-mapped, so the rest is read from disk; the shortfall is kept, not refused.
        """
        pc = FakeResources(vram={"Fake 8 GB": (int(7.3e9), 8 * GIB)}, ram=(int(6e9), int(27e9)))
        b = self.backend(resources=pc)
        b.check_fits(QWEN4)
        need, free = b.memory_short
        self.assertEqual(free, int(6e9))
        self.assertAlmostEqual(need / fit.GB, 18.3, delta=0.1)
        # The shortfall is in the engine events log (the test isolation points it at a temporary folder).
        from hub.engines import eventlog  # noqa: PLC0415
        logged = "".join(f.read_text(encoding="utf-8") for f in eventlog.log_dir().rglob("*engine_events*"))
        self.assertIn("llamacpp.memory_short", logged)
        b.prepare(QWEN4, 2048, "10m")
        self.assertIn("UD-IQ4_XS-00001-of-00002.gguf", " ".join(self.popen.argvs[0]))
        b.finish()
        # Enough free memory: nothing is short.
        roomy = self.backend(resources=FakeResources(vram={"Fake 8 GB": (int(7.3e9), 8 * GIB)}, ram=(int(20e9), int(27e9))))
        roomy.check_fits(QWEN4)
        self.assertIsNone(roomy.memory_short)

    def test_memory_refusal_names_the_smaller_size_and_the_apps(self):
        """A size too big for this PC's memory: needed vs free, the quant, the smaller size that fits now and the apps."""
        short = FakeResources(vram={"Fake 8 GB": (int(7.3e9), 8 * GIB)}, ram=(int(9.5e9), int(20e9)),
                              memory_apps=[("Google Chrome", int(6e9)), ("Slack", int(4e9)), ("Notes", int(1e9))])
        b = self.backend(resources=short, quant="UD-IQ4_XS")
        with self.assertRaises(lb.NotEnoughRam) as caught:
            b.check_fits(QWEN4)
        facts = caught.exception.facts()
        self.assertEqual((facts["quant"], facts["smaller"], facts["smaller_downloaded"]), ("UD-IQ4_XS", "UD-IQ2_XXS", False))
        self.assertGreater(facts["need_bytes"], facts["free_bytes"])
        self.assertEqual([a["name"] for a in facts["apps"]], ["Google Chrome", "Slack"])
        self.assertIn("UD-IQ2_XXS", str(caught.exception))
        # check_fits starts nothing.
        self.assertEqual(self.popen.argvs, [])
        from hub import causes  # noqa: PLC0415
        self.assertEqual(causes.classify(caught.exception).code, "ram")

    def test_without_a_chosen_size_a_size_on_disk_that_fits_now_is_used(self):
        """Both UD-IQ4_XS (too big for the free memory now) and UD-IQ2_XXS are on disk: UD-IQ2_XXS starts."""
        put_files(self.folder, "UD-IQ2_XXS")
        b = self.backend(resources=FakeResources(vram={"Fake 8 GB": (int(7.3e9), 8 * GIB)}, ram=(int(9.5e9), int(27e9))))
        b.check_fits(QWEN4)
        b.prepare(QWEN4, 2048, "10m")
        self.assertIn("UD-IQ2_XXS-00001-of-00002.gguf", " ".join(self.popen.argvs[0]))
        b.finish()

    def test_out_of_memory_moves_more_experts_to_memory(self):
        """An out-of-memory start retries with four more layers in system memory."""
        oom = "cudaMalloc failed: out of memory"
        popen = FakePopen([FakeProcess(exit_after=1), FakeProcess()], [oom, ""])
        b = self.backend(http=FakeHttp(health=(None, None, None, None, 200)), popen=popen, n_cpu_moe=30)
        b.prepare(QWEN4, 2048, "10m")
        counts = [a[a.index("--n-cpu-moe") + 1] for a in popen.argvs]
        self.assertEqual(counts, ["30", "34"])

    def test_start_failure_without_memory_words_stops(self):
        """Another failure is refused at once with the log tail."""
        popen = FakePopen([FakeProcess(exit_after=1)], ["error: unknown model architecture: 'qwen4'"])
        with self.assertRaises(lb.StartRefused) as caught:
            self.backend(http=FakeHttp(health=(None,)), popen=popen).prepare(QWEN4, 2048, "10m")
        self.assertIn("unknown model architecture", caught.exception.facts()["log_tail"])
        self.assertEqual(len(popen.argvs), 1)

    def test_request_body_turns_thinking_off_and_keeps_hub_sampling(self):
        """Thinking off, the hub's temperature and seed, max_tokens, no presence penalty; min_p only for small quants."""
        b = self.backend()
        b.prepare(QWEN4, 2048, "10m")
        reply = b.complete(self.call())
        self.assertEqual(reply.content, "Hallo")
        body = self.http.requests[-1][2]
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual((body["temperature"], body["seed"], body["max_tokens"]), (0.1, 42, 100))
        self.assertNotIn("presence_penalty", body)
        self.assertNotIn("min_p", body)
        self.assertNotIn("reasoning_effort", body)
        b.finish()
        put_files(self.folder, "UD-IQ2_XXS")
        small = self.backend(quant="UD-IQ2_XXS")
        small.prepare(QWEN4, 2048, "10m")
        small.complete(self.call())
        self.assertEqual(self.http.requests[-1][2]["min_p"], 0.01)

    def test_structured_calls_send_the_schema(self):
        """A structured call asks for the hub's JSON schema."""
        b = self.backend()
        b.prepare(QWEN4, 2048, "10m")
        call = ModelCall(QWEN4, ({"role": "user", "content": "x"},), {"num_ctx": 2048}, True, "10m")
        b.complete(call)
        self.assertEqual(self.http.requests[-1][2]["response_format"]["type"], "json_schema")

    def test_server_errors_are_transient(self):
        """A 5xx and a refused connection are Transient; a 4xx is a real error."""
        http = FakeHttp(chat=[(500, {"error": "boom"}), server.ServerUnavailable("gone"), (400, {"error": "bad"})])
        b = self.backend(http=http)
        b.prepare(QWEN4, 2048, "10m")
        with self.assertRaises(Transient) as first:
            b.complete(self.call())
        self.assertEqual(first.exception.reason, "server_error")
        self.assertIn("boom", b.last_error)
        with self.assertRaises(Transient) as second:
            b.complete(self.call())
        self.assertEqual(second.exception.reason, "server_down")
        with self.assertRaises(server.ServerError):
            b.complete(self.call())

    def test_streamed_runaway_stops_early(self):
        """Past max_chars the stream is left and the reply is a runaway."""
        line = b'data: {"choices":[{"delta":{"content":"' + b"la " * 20 + b'"}}]}\n'
        b = self.backend(http=FakeHttp(stream=[line] * 10), stream=True)
        b.prepare(QWEN4, 2048, "10m")
        call = ModelCall(QWEN4, ({"role": "user", "content": "x"},), {"num_ctx": 2048}, False, "10m", max_chars=100)
        self.assertEqual(b.complete(call).done_reason, RUNAWAY_DONE)

    def test_a_larger_context_restarts_the_server(self):
        """A prompt over the started context starts the server again with room for it."""
        # The port is free again once the first server stopped.
        b = self.backend(http=FakeHttp(health=(None, 200, None, 200)))
        b.prepare(QWEN4, 2048, "10m")
        b.complete(self.call(num_ctx=16384))
        self.assertEqual(len(self.popen.argvs), 2)
        self.assertIn("16384", self.popen.argvs[1])


class RouteTests(unittest.TestCase):
    """One run backend over both servers."""

    class Fake:
        """A backend that records what it was asked."""

        def __init__(self, name):
            """Nothing loaded."""
            self.name, self.loaded, self.calls, self.last_error = name, None, [], name + "-err"

        def prepare(self, model, num_ctx, keep_alive):
            """Load."""
            self.loaded = model
            self.calls.append(("prepare", model))
            return num_ctx

        def complete(self, call):
            """Answer."""
            self.calls.append(("complete", call.model))
            return self.name

        def model_digest(self, model):
            """Digest."""
            return self.name

        def finish(self):
            """Unload."""
            self.calls.append(("finish", self.loaded))
            self.loaded = None

    def test_models_go_to_their_server_and_one_is_loaded_at_a_time(self):
        """Ollama tags to Ollama, @llama.cpp ids to llama.cpp; switching unloads the other first."""
        ollama, llama, made = self.Fake("ollama"), self.Fake("llama"), []
        r = route.RoutingBackend(ollama, lambda: made.append(1) or llama)
        r.prepare("qwen3.5:9b", 2048, "10m")
        self.assertEqual(made, [])
        self.assertEqual(r.last_error, "ollama-err")
        r.prepare(QWEN4, 2048, "10m")
        self.assertIn(("finish", "qwen3.5:9b"), ollama.calls)
        self.assertEqual(r.complete(ModelCall(QWEN4, (), {"num_ctx": 1}, False, "1m")), "llama")
        self.assertEqual(r.last_error, "llama-err")
        self.assertEqual(r.model_digest("qwen3.5:9b"), "ollama")
        r.finish()
        self.assertEqual(llama.calls[-1], ("finish", QWEN4))

    def test_step_down_crosses_servers(self):
        """A refused llama.cpp load steps down to an Ollama model the owner listed."""
        ollama = self.Fake("ollama")

        class Refusing(self.Fake):
            def prepare(self, model, num_ctx, keep_alive):
                raise lb.NotDownloaded(model, "UD-IQ4_XS", ())

        r = route.RoutingBackend(ollama, lambda: Refusing("llama"))
        settings = es.resolve({"step_down": {QWEN4: ["qwen3.5:9b"]}})
        loaded = loading.prepare(r, QWEN4, settings)
        self.assertEqual(loaded.model, "qwen3.5:9b")
        self.assertTrue(loaded.stepped_down)

    def test_no_llamacpp_backend_is_an_error_only_when_asked(self):
        """Without a maker, an @llama.cpp model raises LookupError."""
        r = route.RoutingBackend(self.Fake("ollama"))
        with self.assertRaises(LookupError):
            r.prepare(QWEN4, 2048, "10m")


class SettingsTests(unittest.TestCase):
    """The llama.cpp engine settings."""

    def test_defaults_valid_and_bad_values_named(self):
        """Defaults pass; a bad port, layer count, cache size and quant are each named."""
        self.assertEqual(es.check(es.DEFAULTS), [])
        bad = es.check({"llamacpp_port": 70000, "llamacpp_n_cpu_moe": -1, "llamacpp_moe_cache_mib": 0,
                        "llamacpp_quant": " "})
        self.assertEqual(len(bad), 4)
        self.assertEqual(es.check({"llamacpp_quant": "UD-IQ4_XS", "llamacpp_n_cpu_moe": 33}), [])
        self.assertEqual(es.resolve({}).llamacpp_port, server.DEFAULT_PORT)


if __name__ == "__main__":
    unittest.main()
