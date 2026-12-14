"""WS10 follow-ups: batches, stall detection, step-down, project glossary, one agent list, daemon jobs.

Every model call goes to the scripted fake backend or a mocked transport;
``_hub_env`` blocks sockets. No test sets the owner go-ahead variable; the
Ollama client tests use an owner-queued job record (ruling D1).
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import engine_cases as ec  # noqa: E402
import write_project as wp  # noqa: E402
from daemon import clock as dclock  # noqa: E402
from daemon import schema, service, worker  # noqa: E402
from daemon import scheduler as sch  # noqa: E402
from daemon import settings as dcfg  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import status as st  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines import ollama  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend, pseudo_translate  # noqa: E402
from hub.engines.gate import GoAhead  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory import provenance as prov  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.prompts import builder, units  # noqa: E402
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.settings import store as settings_store  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate import jobs, loading, runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
MODEL, SMALL = "fake-model:9b", "fake-model:4b"
ENGLISH = {"a": "Open {0}", "b": "Save", "c": "Close the window", "d": "Delete {0} now"}


def encoded(text: str, profile: str = "vscode_l10n") -> en.Encoded:
    """The top unit of *text*, encoded in the default modes."""
    return en.encode(units.plan(parse(text, profile), "de").unit.items, md.ModeConfig())


class LoadingBackend(FakeBackend):
    """The fake with a load step: *refuse* lists models whose load is refused; unloads are counted."""

    def __init__(self, script=("ok",), refuse=(), num_ctx=None):
        """Scripted answers plus load behavior."""
        super().__init__(list(script))
        self.refuse = set(refuse)
        self.prepared: list[str] = []
        self.finished = 0
        self.num_ctx = num_ctx

    def prepare(self, model, num_ctx, keep_alive):
        """Refuse a listed model the way the Ollama backend does."""
        self.prepared.append(model)
        if model in self.refuse:
            raise ollama.LoadRefused(f"{model} is not fully on the GPU")
        return self.num_ctx or num_ctx

    def finish(self):
        """Count unloads."""
        self.finished += 1


class BatchPromptTests(unittest.TestCase):
    """The batch prompt keeps every contract point per string."""

    def test_messages_number_each_string_with_its_elements(self):
        """Each string is numbered, lists its own elements and asks for the items JSON."""
        inputs = [builder.PromptInput(encoded("Open {0}"), "de", {"where": "a button"}, "", builder.STRUCTURED),
                  builder.PromptInput(encoded("Save"), "de", {}, "", builder.STRUCTURED)]
        text = builder.batch_messages(inputs)[-1]["content"]
        self.assertIn("into German (de)", text)
        self.assertIn("String 1:", text)
        self.assertIn("String 2:", text)
        self.assertIn("Fixed elements: {0} (1 time, a placeholder)", text)
        self.assertIn("Where it appears: a button", text)
        self.assertIn('{"items": [{"id": 1', text)
        # The second string has no elements, so it gets no element line (T11).
        self.assertEqual(text.count("Fixed elements"), 1)
        self.assertNotIn("<gN>", text)

    def test_one_locale_only(self):
        """Strings of two locales never share a request."""
        with self.assertRaises(ValueError):
            builder.batch_messages([builder.PromptInput(encoded("Save"), "de", {}),
                                    builder.PromptInput(encoded("Save"), "fr", {})])

    def test_parse_batch(self):
        """Entries by id; bad, repeated or out-of-range ids are dropped, never guessed."""
        body = json.dumps({"items": [{"id": 2, "translation": "B"}, {"id": 1, "translation": "A"},
                                     {"id": 1, "translation": "again"}, {"id": 9, "translation": "X"},
                                     {"id": True, "translation": "Y"}]})
        self.assertEqual(builder.parse_batch(body, 3), ["A", "B", None])
        self.assertEqual(builder.parse_batch("{nope", 2), [None, None])
        self.assertEqual(builder.parse_batch('{"items": 3}', 1), [None])


class BatchLadderTests(unittest.TestCase):
    """``translate_many``: one call for batchable strings, the single ladder for the rest."""

    def reqs(self, *texts, profile="vscode_l10n"):
        """One request per text."""
        return [ec.request(t, profile) for t in texts]

    def test_one_call_for_the_batch(self):
        """Three clean answers from one request, each validated, in order."""
        backend = FakeBackend(["ok"])
        results = LadderEngine(backend).translate_many(self.reqs("Open {0}", "Save", "Close the window"))
        self.assertEqual([r.status for r in results], [eb.OK] * 3)
        self.assertEqual([r.value for r in results], ["Openë {0}", "Saveë", "Closeë theë windowë"])
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(len(backend.calls[0].batch), 3)
        self.assertTrue(backend.calls[0].structured)
        self.assertTrue(all(r.timings.get("batch") == 1 for r in results))

    def test_failed_answer_climbs_the_single_ladder(self):
        """String 2 drops its element in the batch: only it is sent again, alone."""
        def batch(call):
            items = [{"id": n, "translation": pseudo_translate(t, f)} for n, (t, f) in enumerate(call.batch, 1)]
            items[1]["translation"] = "Löschen jetzt"
            return json.dumps({"items": items})
        backend = FakeBackend([batch, "ok"])
        results = LadderEngine(backend).translate_many(self.reqs("Open {0}", "Delete {0} now"))
        self.assertEqual([r.status for r in results], [eb.OK, eb.OK])
        self.assertEqual(results[1].value, "Deleteë {0} nowë")
        self.assertEqual([len(c.batch) for c in backend.calls], [2, 0])

    def test_unreadable_batch_sends_each_alone(self):
        """A batch body that is not the items JSON: every string goes through the ladder."""
        backend = FakeBackend(["bad_json", "ok"])
        results = LadderEngine(backend).translate_many(self.reqs("Open {0}", "Save"))
        self.assertEqual([r.status for r in results], [eb.OK, eb.OK])
        self.assertEqual(len(backend.calls), 3)

    def test_transient_batch_marks_every_string_transient(self):
        """Server down during the batch: nothing is an attempt, every string waits."""
        results = LadderEngine(FakeBackend(["down"])).translate_many(self.reqs("Open {0}", "Save"))
        self.assertEqual([(r.status, r.reason, r.attempts) for r in results],
                         [(eb.TRANSIENT, "down", 0), (eb.TRANSIENT, "down", 0)])

    def test_icu_and_long_strings_are_not_batched(self):
        """ICU branches and strings over split_chars take the single ladder."""
        engine = LadderEngine(FakeBackend(["ok"]), split_chars=20)
        icu = ec.request(*ec.CASES["icu_plural"])
        self.assertFalse(engine.batchable(icu))
        self.assertFalse(engine.batchable(ec.request("This sentence is longer than twenty characters", "generic")))
        self.assertTrue(engine.batchable(ec.request("Save", "generic")))
        self.assertFalse(engine.batchable(ec.request("Save", "generic", adapter="index_translate")))


class StallTests(unittest.TestCase):
    """Plan 6.7: a stalled or cut-off answer parks at once."""

    def test_stalled_answer_parks(self):
        """``Stalled`` from the backend parks the string with reason stalled."""
        result = LadderEngine(FakeBackend(["stall"])).translate(ec.request("Save"))
        self.assertEqual((result.status, result.reason), (eb.PARKED, eb.REASON_STALLED))

    def test_cut_runaway_parks(self):
        """A reply the streaming backend cut at max_chars is a runaway."""
        class Cut(FakeBackend):
            def complete(self, call):
                self.calls.append(call)
                return eb.ModelReply("x" * 50, eb.RUNAWAY_DONE, {})
        backend = Cut()
        result = LadderEngine(backend).translate(ec.request("Save"))
        self.assertEqual((result.status, result.reason, result.attempts), (eb.PARKED, eb.REASON_RUNAWAY, 1))
        self.assertGreater(backend.calls[0].max_chars, 4 * len("Save"))


def owner_job() -> dict:
    """A job record whose owner clicked Run on the dashboard with a checked token (D1)."""
    return {"job_id": "j-test", "owner": schema.owner_record("dashboard", NOW, session_verified=True),
            "scope": {"project": "p", "locales": ["de"], "levels": ["missing"], "keys": []}}


class StreamTransport:
    """A mocked streaming transport: yields the given lines, then raises *after* if set."""

    def __init__(self, lines, after=None):
        """Lines as dicts (sent as NDJSON)."""
        self.lines = [json.dumps(x).encode() + b"\n" for x in lines]
        self.after = after
        self.bodies: list[dict] = []
        self.closed = False
        self.read = 0

    def __call__(self, url, body, first_timeout, idle_timeout):
        """One streamed exchange."""
        self.bodies.append(json.loads(body))
        self.url, self.idle = url, idle_timeout
        try:
            for line in self.lines:
                self.read += 1
                yield line
            if self.after is not None:
                raise self.after
        finally:
            self.closed = True


def stream_client(transport) -> ollama.OllamaClient:
    """A client on a mocked stream transport, behind an owner-job go-ahead with an empty environment."""
    return ollama.OllamaClient(GoAhead.owner_job(owner_job(), environ={}), transport=lambda *a: (200, b"{}"),
                               stream_transport=transport)


def chunk(text, done=False, **extra):
    """One streamed chat line."""
    return {"message": {"content": text}, "done": done, **extra}


class StreamClientTests(unittest.TestCase):
    """Streamed chat: assembly, stall, first-token timeout, runaway cut."""

    def call(self, max_chars=None):
        """A model call as the ladder sends it."""
        return eb.ModelCall(MODEL, ({"role": "user", "content": "x"},), {"num_ctx": 2048}, False, "10m",
                            max_chars=max_chars)

    def test_answer_assembled_from_chunks(self):
        """Pieces join into the answer; counters come from the done line; the body says stream."""
        t = StreamTransport([chunk("Hal"), chunk("lo"),
                             chunk("", True, done_reason="stop", prompt_eval_count=20, eval_count=2)])
        backend = ollama.OllamaBackend(stream_client(t), stream=True, stall_seconds=12)
        reply = backend.complete(self.call())
        self.assertEqual((reply.content, reply.done_reason, reply.timings["output_tokens"]), ("Hallo", "stop", 2))
        self.assertTrue(t.bodies[0]["stream"])
        self.assertEqual(t.bodies[0]["options"]["num_ctx"], 2048)
        self.assertEqual(t.idle, 12.0)
        self.assertTrue(t.url.startswith("http://127.0.0.1:"))

    def test_stall_after_first_token(self):
        """Tokens stop mid-answer: Stalled reaches the ladder."""
        t = StreamTransport([chunk("Hal")], after=eb.Stalled("no token for 30 s"))
        with self.assertRaises(eb.Stalled):
            ollama.OllamaBackend(stream_client(t), stream=True).complete(self.call())

    def test_no_first_token_is_transient(self):
        """Nothing within the timeout: transient, not an attempt."""
        t = StreamTransport([], after=ollama.OllamaUnavailable("nothing", timeout=True))
        with self.assertRaises(eb.Transient) as cm:
            ollama.OllamaBackend(stream_client(t), stream=True).complete(self.call())
        self.assertEqual(cm.exception.reason, "timeout")

    def test_runaway_cut_closes_the_stream(self):
        """Past max_chars the client stops reading and closes the stream."""
        t = StreamTransport([chunk("ab" * 10)] * 50)
        reply = ollama.OllamaBackend(stream_client(t), stream=True).complete(self.call(max_chars=30))
        self.assertEqual(reply.done_reason, eb.RUNAWAY_DONE)
        self.assertLess(t.read, 50)
        self.assertTrue(t.closed)

    def test_error_line_and_early_end(self):
        """An error line is a server error (transient); a stream with no done line is server down."""
        t = StreamTransport([{"error": "CUDA out of memory"}])
        with self.assertRaises(eb.Transient) as cm:
            ollama.OllamaBackend(stream_client(t), stream=True).complete(self.call())
        self.assertEqual(cm.exception.reason, "server_error")
        t2 = StreamTransport([chunk("Hal")])
        with self.assertRaises(eb.Transient) as cm2:
            ollama.OllamaBackend(stream_client(t2), stream=True).complete(self.call())
        self.assertEqual(cm2.exception.reason, "server_down")

    def test_stream_needs_num_ctx_and_go_ahead(self):
        """The plan 5.6 options rule and the go-ahead hold for streamed calls too."""
        t = StreamTransport([chunk("x", True)])
        c = stream_client(t)
        with self.assertRaises(ValueError):
            c.chat_stream({"model": MODEL, "messages": [], "keep_alive": "10m", "options": {}})
        c.go_ahead = GoAhead("owner_job", schema.owner_record("dashboard", NOW, session_verified=True),
                             {"CLAUDECODE": "1"})
        from hub.engines.gate import NoGoAhead  # noqa: PLC0415
        with self.assertRaises(NoGoAhead):
            c.chat_stream({"model": MODEL, "messages": [], "keep_alive": "10m", "options": {"num_ctx": 512}})
        self.assertEqual(t.bodies, [])

    def test_batch_call_sends_the_batch_schema(self):
        """A batch call asks Ollama for the items schema."""
        t = StreamTransport([chunk('{"items": []}', True)])
        call = eb.ModelCall(MODEL, (), {"num_ctx": 2048}, True, "10m", batch=(("Save", ()),))
        ollama.OllamaBackend(stream_client(t), stream=True).complete(call)
        self.assertEqual(t.bodies[0]["format"], builder.BATCH_SCHEMA)

    def test_real_stream_transport_refuses_other_hosts(self):
        """The real streaming transport only talks to 127.0.0.1."""
        with self.assertRaises(ValueError):
            next(ollama.http_stream("http://example.com:11434/api/chat", b"{}", 1.0, 1.0))


class SettingsTests(unittest.TestCase):
    """The new engine settings and their checks."""

    def test_defaults(self):
        """Batches off, streaming on, 30 s stall limit, no step-down."""
        s = es.resolve({})
        self.assertEqual((s.batch_size, s.stream, s.stall_seconds, s.step_down), (1, True, 30, {}))

    def test_checks(self):
        """Bad values are named."""
        problems = es.check({"batch_size": 0, "stream": "yes", "stall_seconds": -1,
                             "step_down": {MODEL: [MODEL]}})
        self.assertEqual(len(problems), 4)
        self.assertEqual(es.check({"batch_size": 5, "step_down": {MODEL: [SMALL]}}), [])
        self.assertTrue(es.check({"batch_size": es.MAX_BATCH + 1}))

    def test_step_down_chain(self):
        """The model first, then the owner's list without repeats."""
        s = es.resolve({"step_down": {MODEL: [SMALL, SMALL, "tiny:1b"]}})
        self.assertEqual(es.step_down_chain(s, MODEL), [MODEL, SMALL, "tiny:1b"])
        self.assertEqual(es.step_down_chain(s, SMALL), [SMALL])


class LoadingTests(unittest.TestCase):
    """Step-down only to listed models; requests follow the model that loaded."""

    def test_first_model_loads(self):
        """No refusal: the asked model, no step-down."""
        loaded = loading.prepare(LoadingBackend(), MODEL, es.resolve({}))
        self.assertEqual((loaded.model, loaded.stepped_down, loaded.num_ctx), (MODEL, False, 2048))

    def test_step_down_in_order(self):
        """The first listed model that loads is used; the refusals are kept."""
        backend = LoadingBackend(refuse=[MODEL, SMALL])
        settings = es.resolve({"step_down": {MODEL: [SMALL, "tiny:1b"]}})
        loaded = loading.prepare(backend, MODEL, settings)
        self.assertEqual(backend.prepared, [MODEL, SMALL, "tiny:1b"])
        self.assertEqual(loaded.model, "tiny:1b")
        self.assertEqual([t for t, _ in loaded.tried], [MODEL, SMALL])

    def test_nothing_listed_nothing_tried(self):
        """Without a step-down entry the hub never picks a model itself."""
        backend = LoadingBackend(refuse=[MODEL])
        with self.assertRaises(loading.NoModelLoaded) as cm:
            loading.prepare(backend, MODEL, es.resolve({}))
        self.assertEqual(backend.prepared, [MODEL])
        self.assertIn("not fully on the GPU", str(cm.exception))

    def test_retarget_uses_the_smaller_models_plan(self):
        """The request moves to the loaded model, its own adapter and the loaded num_ctx."""
        settings = es.resolve({"per_model": {SMALL: {"adapter": "index_translate",
                                                     "modes": {"base": "native"}}}})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = wp.make_project(Path(tmp.name), ENGLISH, {"de": None})
        plan = runner.plan_run(project, locales=["de"], settings=settings, model_for=lambda _l: MODEL)
        item = plan.items[0]
        moved = loading.retarget(item, loading.Loaded(MODEL, SMALL, 1024), settings, None)
        self.assertEqual((moved.request.model, moved.request.adapter, moved.request.mode,
                          moved.request.options["num_ctx"]), (SMALL, "index_translate", "native", 1024))
        same = loading.retarget(item, loading.Loaded(MODEL, MODEL, 2048), settings, None)
        self.assertIs(same, item)


class GlossaryTests(unittest.TestCase):
    """Plan 4.2: the project's glossary block over the shared one."""

    def test_project_wins_per_locale(self):
        """A project translation replaces the shared one for its locale only."""
        merged = runner.merged_glossary(
            [{"term": "audit", "translations": {"de": "Prüfung", "fr": "audit"}}],
            [{"term": "audit", "translations": {"de": "Audit"}}, {"term": "scan", "translations": {"de": "Scan"}}])
        by_term = {m["term"]: m["translations"] for m in merged}
        self.assertEqual(by_term["audit"], {"de": "Audit", "fr": "audit"})
        self.assertEqual(by_term["scan"], {"de": "Scan"})
        self.assertEqual(runner.glossary_for("Run the audit", "de", merged), "audit = Audit")

    def test_unknown_project_has_no_settings(self):
        """An unregistered project or a missing hub gives empty settings, never an error."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.assertEqual(runner.project_settings(Path(tmp.name), "nope"), {})


class AgentListTests(unittest.TestCase):
    """One agent-variable list: target_paths; bench, daemon and the gate read it."""

    def test_one_list(self):
        """bench.gates and the engine gate give the same answer as target_paths."""
        from bench import gates  # noqa: PLC0415
        from hub.engines import gate  # noqa: PLC0415
        target_paths = gate._target_paths()
        env = {"CLAUDECODE": "1", "CLAUDE_CODE_X": "1", "CLAUDE_CODE_TMPDIR": "C:/t", "PATH": "x", "AI_AGENT": ""}
        want = ["CLAUDECODE", "CLAUDE_CODE_X"]
        self.assertEqual(target_paths.agent_variables(env), want)
        self.assertEqual(gates.agent_variables(env), want)
        self.assertEqual(gate.agent_variables(env), want)
        self.assertIs(gates.AGENT_ENV_NAMES, target_paths.AGENT_ENV_NAMES)


class _ProjectCase(unittest.TestCase):
    """A temp project with de, registered with a temp hub whose engine model is the fake."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """Project, hub and backups in a temp dir."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": {"b": "Speichern"}})
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        self.backups = self.tmp / "backups"
        register.add(self.hub, self.project.root, self.project.name)
        self.setting("shared.engine.model", MODEL)

    def setting(self, path, value):
        """One C15 change on the temp hub."""
        result = settings_store.apply_change({"scope": "shared", "path": path, "value": value, "reason": "test"},
                                             self.hub)
        self.assertEqual(result.status, settings_store.APPLIED, result)

    def job(self, **kw) -> dict:
        """A job the owner queued on the dashboard for de."""
        owner = schema.owner_record("dashboard", NOW, session_verified=True)
        return schema.new_job(owner, self.project.name, ["de"], NOW, **kw)


class RunBatchAndStepDownTests(_ProjectCase):
    """``execute`` with batches and the CLI's per-model loop with step-down."""

    def test_execute_batches_consecutive_strings(self):
        """batch_size 3: the three de strings go in one request and are written."""
        plan = runner.plan_run(self.project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: MODEL)
        backend = FakeBackend(["ok"])
        report = runner.execute(plan, LadderEngine(backend), run_id="run-batch-1", batch_size=3)
        self.assertEqual(report.counts(), {runner.WRITTEN: 3})
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(wp.locale_values(self.project, "de")["c"], "Closeë theë windowë")

    def test_cli_steps_down_and_records_the_smaller_model(self):
        """The asked model is refused, the listed smaller one answers; provenance names it."""
        settings = es.resolve({"step_down": {MODEL: [SMALL]}})
        plan = runner.plan_run(self.project, locales=["de"], settings=settings, model_for=lambda _l: MODEL,
                               keys=["a"])
        backend = LoadingBackend(refuse=[MODEL])
        with contextlib.redirect_stdout(io.StringIO()):
            code = run_cli.run_models(plan, settings, backend, "run-step-1")
        self.assertEqual(code, run_cli.EXIT_OK)
        self.assertEqual(backend.prepared, [MODEL, SMALL])
        self.assertEqual(backend.finished, 1)
        records = prov.history(self.project.root, StringId(wp.ref("de").path, "a", "de"))
        self.assertEqual(records[-1]["model"], SMALL)

    def test_cli_stops_a_model_when_nothing_loads(self):
        """No step-down entry: that model's strings are not sent, the run says it stopped."""
        settings = es.resolve({})
        plan = runner.plan_run(self.project, locales=["de"], settings=settings, model_for=lambda _l: MODEL)
        backend = LoadingBackend(refuse=[MODEL])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = run_cli.run_models(plan, settings, backend, "run-step-2")
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertEqual(backend.calls, [])


class RunPauseTests(_ProjectCase):
    """``run --pause-file``: a clean pause that keeps the finished texts, and a resume that finishes the rest."""

    def setUp(self):
        """The base project, and how many de texts a fresh run plans."""
        super().setUp()
        self.total = len(self.plan().items)
        # The pause tests need at least two texts to pause between.
        self.assertGreaterEqual(self.total, 2)

    def plan(self):
        """Every de string with the fake model."""
        return runner.plan_run(self.project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: MODEL)

    def test_pause_after_the_first_text_keeps_it_and_sends_nothing_more(self):
        """Paused after one answer: that text is written, the rest are not sent, the cause is run_paused."""
        pause = self.tmp / "pause.flag"
        backend = LoadingBackend()
        out, err = io.StringIO(), io.StringIO()

        def first_then_pause():
            """Ask for the pause once the first text is in, as the Pause button would."""
            if len(backend.calls) >= 1:
                pause.touch()
            return pause.exists()

        # Cause lines are written only for a screen (the progress variable), as the run bar sets it.
        with mock_env(run_cli._common.PROGRESS_ENV, run_cli._common.PROGRESS_MODE), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_cli.run_models(self.plan(), es.resolve({}), backend, "run-pause-1", first_then_pause)
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertEqual(len(backend.calls), 1)
        first = self.plan().items
        # Only the first planned text was sent; it is written and so no longer planned.
        self.assertEqual(len(first), self.total - 1)
        # The model is still unloaded at a pause, so graphics memory is given back.
        self.assertEqual(backend.finished, 1)
        self.assertIn('"code":"run_paused"', err.getvalue().replace(" ", ""))
        # The stop line is not printed for a pause: the paused line says it once.
        self.assertNotIn("stopped early", out.getvalue())

    def test_resume_translates_only_what_is_left(self):
        """A second run with the same choices plans only the texts the paused run did not reach."""
        backend = LoadingBackend()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            run_cli.run_models(self.plan(), es.resolve({}), backend, "run-pause-2", lambda: len(backend.calls) >= 1)
        left = self.plan()
        self.assertEqual(len(left.items), self.total - 1)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = run_cli.run_models(left, es.resolve({}), LoadingBackend(), "run-pause-3", lambda: False)
        self.assertEqual(code, run_cli.EXIT_OK)
        self.assertEqual(len(self.plan().items), 0)

    def test_paused_before_the_first_model_loads_nothing(self):
        """A pause asked before any model loads leaves every text to do and loads no model."""
        backend = LoadingBackend()
        err = io.StringIO()
        with mock_env(run_cli._common.PROGRESS_ENV, run_cli._common.PROGRESS_MODE), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run_cli.run_models(self.plan(), es.resolve({}), backend, "run-pause-4", lambda: True)
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertEqual(backend.prepared, [])
        self.assertIn(f'"left":{self.total}', err.getvalue().replace(" ", ""))

    def test_a_failed_model_is_not_reported_as_a_pause(self):
        """A model that would not load, then a pause before the next model: the failure is reported, not run_paused.

        Fix (review): the run used to end as run_paused, so the screen said
        "Paused" and hid the failed model's cause and its fix.
        """
        project = wp.make_project(self.tmp / "two", ENGLISH, {"de": {}, "fr": {}})
        plan = runner.plan_run(project, locales=["de", "fr"], settings=es.resolve({}),
                               model_for=lambda locale: MODEL if locale == "de" else SMALL)
        # Sorted model order: the 4b model (fr) loads first and is refused; the pause comes before the 9b one.
        backend = LoadingBackend(refuse=[SMALL])
        err = io.StringIO()
        with mock_env(run_cli._common.PROGRESS_ENV, run_cli._common.PROGRESS_MODE), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run_cli.run_models(plan, es.resolve({}), backend, "run-pause-5", lambda: bool(backend.prepared))
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertEqual(backend.prepared, [SMALL])
        self.assertNotIn('"code":"run_paused"', err.getvalue().replace(" ", ""))

    def test_restored_values_of_a_paused_model_are_reported(self):
        """A pause in a model whose run-end check put values back: values_restored is reported, not run_paused.

        Fix (review): the paused model skipped the stop report, so the restore
        was never said and the screen showed only "Paused".
        """
        err = io.StringIO()
        restored = SimpleNamespace(restored=("de a: restored",))
        with mock.patch.object(runner, "end_run", return_value=restored), \
                mock_env(run_cli._common.PROGRESS_ENV, run_cli._common.PROGRESS_MODE), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            backend = LoadingBackend()
            code = run_cli.run_models(self.plan(), es.resolve({}), backend, "run-pause-6", lambda: len(backend.calls) >= 1)
        # end_run was mocked above, so close the run for real: an open run leaks into later test files.
        runner.end_run("run-pause-6")
        said = err.getvalue().replace(" ", "")
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertIn('"code":"values_restored"', said)
        self.assertNotIn('"code":"run_paused"', said)

    def test_restored_values_before_a_pause_are_not_hidden(self):
        """A model that finished with values put back, then a pause before the next model: the restore wins.

        Fix (review): only a transient stop counted as the run's own failure,
        so the pause ended the run as run_paused and hid values_restored.
        """
        project = wp.make_project(self.tmp / "two", ENGLISH, {"de": {}, "fr": {}})
        plan = runner.plan_run(project, locales=["de", "fr"], settings=es.resolve({}),
                               model_for=lambda locale: MODEL if locale == "de" else SMALL)
        backend = LoadingBackend()
        err = io.StringIO()
        # The first model (4b, fr) ends with a restored value; the pause comes before the 9b one loads.
        with mock.patch.object(runner, "end_run", return_value=SimpleNamespace(restored=("fr a: restored",))), \
                mock_env(run_cli._common.PROGRESS_ENV, run_cli._common.PROGRESS_MODE), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run_cli.run_models(plan, es.resolve({}), backend, "run-pause-7", lambda: backend.finished >= 1)
        # end_run was mocked above, so close the run for real: an open run leaks into later test files.
        runner.end_run("run-pause-7")
        said = err.getvalue().replace(" ", "")
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertEqual(backend.prepared, [SMALL])
        self.assertIn('"code":"values_restored"', said)
        self.assertNotIn('"code":"run_paused"', said)

    def test_server_down_then_pause_is_not_reported_as_a_pause(self):
        """The server failing to load a model ends the run as that failure even when a pause was asked meanwhile."""
        backend = LoadingBackend()
        asked = []

        def down(model, num_ctx, keep_alive):
            """The server stops answering while the model loads; the pause is pressed at the same time."""
            asked.append(model)
            raise ollama.OllamaUnavailable("connection refused")

        backend.prepare = down
        err = io.StringIO()
        with mock_env(run_cli._common.PROGRESS_ENV, run_cli._common.PROGRESS_MODE), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run_cli.run_models(self.plan(), es.resolve({}), backend, "run-pause-8", lambda: bool(asked))
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertNotIn('"code":"run_paused"', err.getvalue().replace(" ", ""))

    def test_pause_check_reads_the_file(self):
        """pause_requested: None without a file; else true only once the file exists."""
        self.assertIsNone(run_cli.pause_requested(None))
        flag = self.tmp / "later.flag"
        check = run_cli.pause_requested(flag)
        self.assertFalse(check())
        flag.touch()
        self.assertTrue(check())

    def test_pause_file_content_picks_the_pause(self):
        """pause_mode: no file, a plain pause (empty, "pause", anything else) or after-language (the exact word)."""
        flag = self.tmp / "mode.flag"
        self.assertIsNone(run_cli.pause_mode(flag))
        now = run_cli.pause_requested(flag)
        at_language = run_cli.pause_requested(flag, run_cli.PAUSE_LANGUAGE)
        for content, mode in (("", run_cli.PAUSE_NOW), ("pause\n", run_cli.PAUSE_NOW), ("later\n", run_cli.PAUSE_NOW),
                              ("after-language\n", run_cli.PAUSE_LANGUAGE), ("  After-Language  \n", run_cli.PAUSE_LANGUAGE)):
            with self.subTest(content=content):
                flag.write_text(content, encoding="utf-8")
                self.assertEqual(run_cli.pause_mode(flag), mode)
                # The check after each answer stops only for the plain pause; a language's end stops for both.
                self.assertEqual(now(), mode == run_cli.PAUSE_NOW)
                self.assertTrue(at_language())

    def test_pause_file_in_any_windows_encoding(self):
        """Fix: PowerShell 5.1 echo writes UTF-16 with a byte-order mark; the word must still read as after-language."""
        flag = self.tmp / "encoded.flag"
        word = "after-language\r\n"
        for label, raw in (("utf-16-le bom", b"\xff\xfe" + word.encode("utf-16-le")),
                           ("utf-16-be bom", b"\xfe\xff" + word.encode("utf-16-be")),
                           ("utf-8 bom", b"\xef\xbb\xbf" + word.encode("utf-8")),
                           ("utf-16-le no bom", word.encode("utf-16-le"))):
            with self.subTest(encoding=label):
                flag.write_bytes(raw)
                self.assertEqual(run_cli.pause_mode(flag), run_cli.PAUSE_LANGUAGE)
        # The plain pause in UTF-16 stays the plain pause.
        flag.write_bytes(b"\xff\xfe" + "pause\r\n".encode("utf-16-le"))
        self.assertEqual(run_cli.pause_mode(flag), run_cli.PAUSE_NOW)

    def test_pause_file_gone_before_the_read_is_no_pause(self):
        """Fix: Keep Going removing the file between exists() and the read paused the run at once."""
        flag = self.tmp / "gone.flag"
        flag.write_text("after-language\n", encoding="utf-8")
        with mock.patch.object(Path, "read_bytes", side_effect=FileNotFoundError(flag)):
            self.assertIsNone(run_cli.pause_mode(flag))
        # Any other read error is still the plain pause: the file is there, so the request is.
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(flag)):
            self.assertEqual(run_cli.pause_mode(flag), run_cli.PAUSE_NOW)

    def test_progress_lines_carry_the_english_words(self):
        """Each progress line counts the English words finished so far, for words per minute."""
        err = io.StringIO()
        expected = sum(run_cli.word_count(i.request.english) for i in self.plan().items)
        with mock_env(run_cli._common.PROGRESS_ENV, run_cli._common.PROGRESS_MODE), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            run_cli.run_models(self.plan(), es.resolve({}), LoadingBackend(), "run-words", None)
        lines = [json.loads(line.split(": ", 1)[1]) for line in err.getvalue().splitlines()
                 if line.startswith("saropa-progress: ")]
        # The clean-up after the run (safe fixes, hand-over file) sends progress lines of its own, without words.
        words = [line["words"] for line in lines if "words" in line]
        # Starts at 0 before the first answer, ends with every planned text's English words.
        self.assertEqual(words[0], 0)
        self.assertEqual(words[-1], expected)
        self.assertGreater(expected, 0)


@contextlib.contextmanager
def mock_env(name: str, value: str):
    """Set one environment variable for the block, then put back what was there."""
    import os  # noqa: PLC0415 - only this helper needs it
    before = os.environ.get(name)
    os.environ[name] = value
    try:
        yield
    finally:
        # Put back exactly what was there, so no other test sees the change.
        if before is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = before


class RunPauseAfterLanguageTests(_ProjectCase):
    """Pause After This Language: the language under way is finished, the next one is not started."""

    def setUp(self):
        """A second project with German and French, registered with the same temp hub."""
        super().setUp()
        self.multi = wp.make_project(self.tmp, ENGLISH, {"de": {"b": "Speichern"}, "fr": {}}, name="multi")
        register.add(self.hub, self.multi.root, self.multi.name)

    def plan(self, models=None):
        """Every de and fr string; *models* maps a language to its model (default: one model for both)."""
        return runner.plan_run(self.multi, locales=["de", "fr"], settings=es.resolve({}),
                               model_for=lambda loc: (models or {}).get(loc, MODEL))

    def left(self, models=None) -> dict[str, int]:
        """Texts still planned per language."""
        out: dict[str, int] = {}
        for item in self.plan(models).items:
            out[item.locale] = out.get(item.locale, 0) + 1
        return out

    def run_paused(self, plan, backend, run_id, pause_at_language, should_pause=None):
        """run_models with screens' output on (progress and causes); returns (code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with mock_env(run_cli._common.PROGRESS_ENV, run_cli._common.PROGRESS_MODE), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_cli.run_models(plan, es.resolve({}), backend, run_id, should_pause,
                                      pause_at_language=pause_at_language)
        return code, out.getvalue(), err.getvalue()

    def test_finishes_the_language_under_way_then_pauses(self):
        """Asked after the first answer: every German text is done, no French text is sent, run_paused."""
        before = self.left()
        self.assertEqual(sorted(before), ["de", "fr"])
        plan = self.plan()
        first = plan.items[0].locale
        backend = LoadingBackend()
        # The request arrives once the first text is in, as the run bar's button would.
        code, _out, err = self.run_paused(plan, backend, "run-lang-1", lambda: len(backend.calls) >= 1)
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertIn('"code":"run_paused"', err.replace(" ", ""))
        self.assertEqual(len(backend.calls), before[first], "only the language under way was sent")
        # Resume plans the other language only; the finished one has nothing left.
        self.assertEqual(self.left(), {loc: n for loc, n in before.items() if loc != first})
        self.assertEqual(backend.finished, 1)

    def test_a_pause_before_the_next_model_loads_none(self):
        """Two languages on two models: the second model is never loaded once the first language is done."""
        models = {"de": MODEL, "fr": SMALL}
        before = self.left(models)
        backend = LoadingBackend()
        code, _out, err = self.run_paused(self.plan(models), backend, "run-lang-2", lambda: True)
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        # Models go in sorted order; asked from the start, the first model's language still runs whole.
        first_model = sorted(set(models.values()))[0]
        done = [loc for loc, model in models.items() if model == first_model]
        self.assertEqual(backend.prepared, [first_model])
        self.assertEqual(self.left(models), {loc: n for loc, n in before.items() if loc not in done})
        self.assertIn(f'"left":{sum(n for loc, n in before.items() if loc not in done)}', err.replace(" ", ""))

    def test_on_the_last_language_the_run_simply_finishes(self):
        """With no next language there is no language end to stop at: the run ends as finished."""
        plan = runner.plan_run(self.multi, locales=["fr"], settings=es.resolve({}), model_for=lambda _l: MODEL)
        code, _out, err = self.run_paused(plan, LoadingBackend(), "run-lang-3", lambda: True)
        self.assertEqual(code, run_cli.EXIT_OK)
        self.assertNotIn("run_paused", err)
        self.assertEqual(self.left().get("fr", 0), 0)

    def test_a_plain_pause_still_stops_inside_a_language(self):
        """Pause pressed after Pause After This Language stops at once, mid-language."""
        backend = LoadingBackend()
        code, _out, _err = self.run_paused(self.plan(), backend, "run-lang-4", lambda: False,
                                    should_pause=lambda: len(backend.calls) >= 1)
        self.assertEqual((code, len(backend.calls)), (run_cli.EXIT_STOPPED, 1))

    def test_progress_says_how_many_languages_are_left(self):
        """The languages field counts the languages not finished, the one under way included."""
        _code, _out, err = self.run_paused(self.plan(), LoadingBackend(), "run-lang-5", None)
        counts = [json.loads(line.split(": ", 1)[1]).get("languages") for line in err.splitlines()
                  if line.startswith("saropa-progress: ") and '"step":"translate"' in line.replace(" ", "")]
        self.assertEqual(counts[0], 2)
        self.assertIn(1, counts)
        self.assertEqual(counts[-1], 0)

    def languages_counts(self, err: str) -> list:
        """The languages field of each translate progress line, in order."""
        return [json.loads(line.split(": ", 1)[1]).get("languages") for line in err.splitlines()
                if line.startswith("saropa-progress: ") and '"step":"translate"' in line.replace(" ", "")]

    def test_a_model_that_fails_to_load_leaves_the_languages_count(self):
        """Fix: the failed model's language stayed counted; the count drops to the languages still to translate."""
        # Models load in sorted order, so SMALL (German) is tried first and refused.
        models = {"de": SMALL, "fr": MODEL}
        _code, _out, err = self.run_paused(self.plan(models), LoadingBackend(refuse=[SMALL]), "run-lang-6", None)
        counts = self.languages_counts(err)
        self.assertEqual(counts[:2], [2, 1], "the refused model's language leaves the count at once")
        self.assertTrue(all(n <= 1 for n in counts[1:]))
        self.assertEqual(counts[-1], 0)

    def test_after_a_failed_first_model_the_pause_stops_before_the_next(self):
        """Fix: with the first model refused, the language-end check before the second model was skipped.

        The run still stops before the second model; it ends as the refused load (a failure of its own,
        failed_stop), not as run_paused, because a failure is reported over a pause.
        """
        models = {"de": SMALL, "fr": MODEL}
        backend = LoadingBackend(refuse=[SMALL])
        code, _out, err = self.run_paused(self.plan(models), backend, "run-lang-7", lambda: True)
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        # The load failure is the reported reason; the pause it met never hides it.
        self.assertIn('"code":"load_failed"', err.replace(" ", ""))
        self.assertNotIn('"code":"run_paused"', err.replace(" ", ""))
        self.assertNotIn(MODEL, backend.prepared, "the second model is never loaded")
        self.assertEqual(backend.calls, [])

    def test_a_model_that_stops_early_leaves_the_languages_count(self):
        """Fix: a model stopped by a transient reason left its languages counted; the count ends at 0."""
        models = {"de": SMALL, "fr": MODEL}
        # The first request (German, SMALL loads first) meets a server that is down; French then works.
        _code, _out, err = self.run_paused(self.plan(models), LoadingBackend(script=("down", "ok")), "run-lang-8", None)
        counts = self.languages_counts(err)
        self.assertEqual(counts[0], 2)
        self.assertEqual(counts[-1], 0, "the stopped model's language left the count")

    def test_released_held_texts_join_the_languages_count(self):
        """Merge with held texts: a run with no planned texts counts the languages of released held texts at once."""
        err = io.StringIO()
        with mock_env(run_cli._common.PROGRESS_ENV, run_cli._common.PROGRESS_MODE), contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            # A run whose every text was held: no planned texts, so no languages yet (but still a count).
            report = run_cli._item_reporter(0, {})
            report(None)
            # Two German texts and one French text released after the model loaded.
            report.grow(3, ["de", "de", "fr"])
        counts = self.languages_counts(err.getvalue())
        self.assertEqual(counts[0], 0, "an empty plan still sends a languages count")
        self.assertEqual(counts[-1], 2, "the released texts' languages count at once, before any text ends")
        self.assertIn('"total":3', err.getvalue().replace(" ", ""))

    def test_language_order_keeps_each_language_together(self):
        """Texts spread over files come out one language at a time, in first-seen order, plan order kept within."""

        class Item:
            """A work item stand-in: only the language and a label."""

            def __init__(self, locale, label):
                self.locale, self.label = locale, label

        items = [Item("de", 1), Item("fr", 2), Item("de", 3), Item("ar", 4), Item("fr", 5)]
        self.assertEqual([i.label for i in run_cli.language_order(items)], [1, 3, 2, 5, 4])


class DaemonJobTests(_ProjectCase):
    """Queued jobs run through the engine: run parts, batches, unload at job end."""

    def parts(self, backend):
        """Run parts on *backend*."""
        return jobs.make_run_parts(self.hub, backend_factory=lambda j, s: backend, backup_root=self.backups)

    def test_batch_results_served_without_new_calls(self):
        """batch_size 3: the first string's call carries the next two; their turns send nothing."""
        self.setting("shared.engine.batch_size", 3)
        backend = LoadingBackend()
        parts, runner_ = self.parts(backend)
        job = self.job()
        items = parts.items(job)
        outcomes = [parts.translate(job, i) for i in items]
        self.assertEqual([o.kind for o in outcomes], [worker.OUT_OK] * 3)
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(backend.prepared, [MODEL])
        self.assertEqual(parts.commit(job, "de", {i.key: o.value for i, o in zip(items, outcomes)}), {})
        parts.end(job["job_id"])
        self.assertEqual(backend.finished, 1)
        self.assertEqual(runner_._jobs, {})

    def test_step_down_in_a_job(self):
        """A daemon job uses the owner's step-down list and records the model that answered."""
        self.setting("shared.engine.step_down", {MODEL: [SMALL]})
        backend = LoadingBackend(refuse=[MODEL])
        parts, _ = self.parts(backend)
        job = self.job(keys=["a"])
        item = parts.items(job)[0]
        outcome = parts.translate(job, item)
        parts.commit(job, "de", {item.key: outcome.value})
        records = prov.history(self.project.root, StringId(wp.ref("de").path, "a", "de"))
        self.assertEqual(records[-1]["model"], SMALL)

    def test_answers_stored_before_a_stop_are_saved_when_the_job_is_counted_again(self):
        """Staged translation: answers a job translated but never committed are written by the next count, with no model."""
        # Recovery writes the project, so the project must allow changes (as for any job's writes).
        register.set_approval(self.hub, self.project.name, True)
        backend = LoadingBackend()
        parts, _ = self.parts(backend)
        job = self.job(keys=["a", "c"])
        for item in parts.items(job):
            parts.translate(job, item)
        # The process stops here: nothing was committed, so the files hold no new text yet.
        self.assertNotIn("a", wp.locale_values(self.project, "de"))
        calls_before = len(backend.calls)
        again, _ = self.parts(backend)
        remaining = again.items(job)
        values = wp.locale_values(self.project, "de")
        self.assertEqual((values["a"], values["c"]), ("Openë {0}", "Closeë theë windowë"))
        # What was saved is no longer to do, and counting it sent nothing to a model.
        self.assertEqual(remaining, [])
        self.assertEqual(len(backend.calls), calls_before)

    def test_queued_job_runs_to_done_in_the_daemon(self):
        """The daemon admits a queued job, the engine translates, C6 writes, and the model is unloaded."""
        clock = dclock.FakeClock(NOW + timedelta(minutes=1))
        signals = sg.FakeSignals(clock)
        backend = LoadingBackend()
        parts, _ = self.parts(backend)

        class Gpu:
            last = "acquired"

            def acquire(self, timeout_ms=0):
                return True

            def release(self):
                pass

        nightly = self.tmp / "nightly"
        nightly.mkdir()
        svc = service.Service(self.hub, clock=clock, signals=signals, parts=parts,
                              settings_loader=lambda: dcfg.resolve({}), keep_awake=sch.FakeKeepAwake(),
                              gpu_lock=Gpu(), nightly=nightly)
        job = schema.new_job(schema.owner_record("dashboard", clock.now(), session_verified=True),
                             self.project.name, ["de"], clock.now(), window="now")
        job_id = svc.queue.add(job).job_id
        # Quiet readings for the timed admission rules.
        end = clock.now() + timedelta(minutes=6)
        while clock.now() < end:
            svc.history.add(signals.read())
            clock.advance(2)
        svc.tick()
        self.assertEqual(svc.queue.get(job_id).state, st.DONE)
        values = wp.locale_values(self.project, "de")
        self.assertEqual((values["a"], values["c"]), ("Openë {0}", "Closeë theë windowë"))
        self.assertEqual(backend.finished, 1)


def _ints(sample: str) -> set[int]:
    """Integers of a CLDR sample list without open ranges ("0, 5~7" -> {0, 5, 6, 7})."""
    out: set[int] = set()
    for part in sample.split(","):
        lo, _, hi = part.strip().partition("~")
        out |= set(range(int(lo), int(hi or lo) + 1))
    return out


class PluralExampleTests(unittest.TestCase):
    """Plan 3.7 item 3: an added plural form says which numbers use it."""

    def test_examples_match_the_category_tables(self):
        """Every example names a category the locale has; finite covers equal their examples."""
        from hub.validate import cldr_plurals as cp  # noqa: PLC0415
        for ordinal, examples, cover in ((False, cp.CARDINAL_EXAMPLES, cp.CARDINAL_COVER),
                                         (True, cp.ORDINAL_EXAMPLES, cp.ORDINAL_COVER)):
            for locale, table in examples.items():
                cats = cp.categories(locale, ordinal)
                for category in table:
                    with self.subTest(locale=locale, category=category, ordinal=ordinal):
                        self.assertIn(category, cats)
            for locale, table in cover.items():
                for category, ints in table.items():
                    with self.subTest(locale=locale, category=category, ordinal=ordinal):
                        self.assertEqual(_ints(examples[locale][category]), set(ints))

    def test_every_addable_cardinal_form_has_examples(self):
        """A form that can be added (not other, not optional) always gets numbers."""
        from hub.validate import cldr_plurals as cp  # noqa: PLC0415
        for locale, cats in cp.CARDINAL.items():
            for category in cats - {"other"} - (cp.OPTIONAL_CARDINAL.get(locale) or frozenset()):
                with self.subTest(locale=locale, category=category):
                    self.assertTrue(cp.examples(locale, category))

    def test_added_branch_hint_names_numbers(self):
        """Russian "few", added from English "other", says 2-4, 22-24; English's own forms say none."""
        level = units.plan(parse(*ec.CASES["icu_plural"]), "ru")
        hints = {u.path[-1]: u.hint for u in level.units() if u.path}
        self.assertIn("In Russian this form is used for numbers such as 2-4, 22-24, 32-34.", hints["count:few"])
        self.assertNotIn("numbers such as", hints["count:one"])
        self.assertEqual(cp_examples("pl", "other"), None)


def cp_examples(locale, category, ordinal=False):
    """Shorthand for the examples lookup."""
    from hub.validate import cldr_plurals as cp  # noqa: PLC0415
    return cp.examples(locale, category, ordinal)


if __name__ == "__main__":
    unittest.main()
