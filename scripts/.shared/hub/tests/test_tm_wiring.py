"""The hub wired to the translation memory (tm_hub_wiring plan, steps 1-4).

Why these tests: the memory must never change what a PC without it does
(nothing sent, nothing queued, the engine untouched), must never lose a
write while its service is down (the outbox, replayed in order), must
answer exact hits without the model and hold back values it marked bad,
and the daemon must start and stop its service without ever failing
because of it. Everything runs against the in-memory fake service; no
socket and no process is opened (``_hub_env``).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402

from _tmclient_fake import FakeTmService, fail  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from daemon import status as daemon_status  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.memory import tm_client as tc  # noqa: E402
from hub.memory import tm_process, tm_settings, tm_sync  # noqa: E402
from hub.memory._common import value_hash  # noqa: E402
from hub.memory.levels import LevelStore  # noqa: E402
from hub.memory.provenance import Provenance  # noqa: E402
from hub.translate import tm_reuse  # noqa: E402
from hub.validate import VALIDATOR_VERSION  # noqa: E402
from hub.write import commit  # noqa: E402
from hub.write.commit import commit_value, end_run  # noqa: E402


def engine_provenance() -> Provenance:
    """A machine write, as a run makes it."""
    return Provenance(tier="local_model", engine="ollama", model="demo-model", model_digest=None,
                      prompt_version="p4", validator_version=VALIDATOR_VERSION, actor="engine")


class _Memory(unittest.TestCase):
    """A hub folder with or without a memory manifest, and a fake service behind the client."""

    def setUp(self):
        """The test hub folder (from _isolation) starts without a manifest or outbox."""
        self.hub = tm_sync.hub_folder()
        self.hub.mkdir(parents=True, exist_ok=True)
        self.service = FakeTmService()
        self.client = tc.TmClient(self.service)
        self.addCleanup(self._clean)

    def _clean(self):
        """Remove what a test left in the shared test hub folder."""
        for name in (tm_settings.MANIFEST_FILE, tm_sync.OUTBOX_FILE):
            (self.hub / name).unlink(missing_ok=True)

    def use_memory(self):
        """Mark the memory in use, as the service's first start does."""
        (self.hub / tm_settings.MANIFEST_FILE).write_text(json.dumps(
            {"schema": tm_settings.MANIFEST_SCHEMA, "database": str(self.hub / "tm.sqlite"),
             "rows": {"source_strings": 0, "translations": 0}, "user_version": 2}), encoding="utf-8")

    def down(self):
        """``tm_client.connect`` as when the service is not running."""
        return mock.patch.object(tc, "connect", side_effect=tc.TmUnavailable("not running"))

    def up(self):
        """``tm_client.connect`` reaching the fake service."""
        return mock.patch.object(tc, "connect", return_value=self.client)

    def payload(self, value="Speichern", key="save"):
        """A put payload for one German write."""
        return tm_sync.put_payload("demo_app", "l10n/bundle.l10n.de.json", key, "de", "Save", value,
                                   engine_provenance(), "translated")


class SyncTests(_Memory):
    """tm_sync: off without a manifest, sent when up, queued when down, replayed in order."""

    def test_off_without_a_manifest(self):
        """A PC that never ran the service: nothing is sent and nothing is queued."""
        with self.up() as connect:
            self.assertEqual(tm_sync.send(tm_sync.PUT, self.payload()), tm_sync.OFF)
        connect.assert_not_called()
        self.assertFalse(tm_sync.outbox_file().exists())

    def test_sent_when_the_service_answers(self):
        """The put reaches the service with the machine status validated and the level."""
        self.use_memory()
        with self.up():
            self.assertEqual(tm_sync.send(tm_sync.PUT, self.payload()), tm_sync.SENT)
        row = self.service.rows[0]
        self.assertEqual((row["value"], row["status"], row["level"], row["project"]),
                         ("Speichern", "validated", "translated", "demo_app"))

    def test_person_values_keep_their_status(self):
        """A manual or reviewed write stays protected in the memory too."""
        manual = Provenance(tier="manual", engine=None, model=None, model_digest=None, prompt_version=None,
                            validator_version=VALIDATOR_VERSION, actor="owner")
        payload = tm_sync.put_payload("p", "r", "k", "de", "Save", "Sichern", manual, None)
        self.assertEqual(payload["status"], "manual")

    def test_queued_when_down_then_replayed_in_order(self):
        """Down: both calls wait in the outbox; up: they arrive in order and the outbox goes."""
        self.use_memory()
        with self.down():
            self.assertEqual(tm_sync.send(tm_sync.PUT, self.payload("Speichern")), tm_sync.QUEUED)
            self.assertEqual(tm_sync.send(tm_sync.PUT, self.payload("Sichern")), tm_sync.QUEUED)
        self.assertEqual(len(tm_sync.read_outbox()), 2)
        with self.down():
            self.assertEqual(tm_sync.replay(), {"sent": 0, "refused": 0, "left": 2})
        self.assertEqual(tm_sync.replay(client=self.client), {"sent": 2, "refused": 0, "left": 0})
        self.assertEqual([r["value"] for r in self.service.rows], ["Speichern", "Sichern"])
        self.assertFalse(tm_sync.outbox_file().exists())

    def test_replay_stops_where_the_service_stops(self):
        """A refusal of the whole service mid-replay keeps the rest, in order."""
        self.use_memory()
        with self.down():
            for value in ("Eins", "Zwei", "Drei"):
                tm_sync.send(tm_sync.PUT, self.payload(value, key=value))
        calls = {"n": 0}
        real = self.service.handle

        def stop_after_one(name, payload):
            """The first put works, then writes stop."""
            calls["n"] += 1
            return real(name, payload) if calls["n"] == 1 else fail(423, "writes_stopped", "row count fell")
        self.service.handle = stop_after_one
        self.assertEqual(tm_sync.replay(client=self.client), {"sent": 1, "refused": 0, "left": 2})
        self.assertEqual([r["payload"]["value"] for r in tm_sync.read_outbox()], ["Zwei", "Drei"])

    def test_value_refusals_are_answers_not_retries(self):
        """protected and value_marked_bad are the memory's judgment: returned, not queued."""
        self.use_memory()
        self.service.override["put"] = fail(409, "protected", "row t1 is reviewed")
        with self.up():
            self.assertEqual(tm_sync.send(tm_sync.PUT, self.payload()), tm_sync.REFUSED)
        self.assertFalse(tm_sync.outbox_file().exists())
        self.service.override["put"] = fail(503, "database_refused", "quick_check failed")
        with self.up():
            self.assertEqual(tm_sync.send(tm_sync.PUT, self.payload()), tm_sync.QUEUED)

    def test_a_damaged_outbox_is_loud(self):
        """A broken line stops replay with its number and the file stays as it is."""
        self.use_memory()
        tm_sync.outbox_file().write_text('{"schema": "tm-outbox.v1"}\nnot json\n', encoding="utf-8")
        before = tm_sync.outbox_file().read_bytes()
        with self.assertRaises(tm_sync.OutboxError) as cm:
            tm_sync.replay(client=self.client)
        self.assertIn("line 1", str(cm.exception))
        self.assertEqual(tm_sync.outbox_file().read_bytes(), before)

    def test_the_http_transport_knows_level_event(self):
        """Fix: the fake bypasses HttpTransport, whose call list refused level_event against the real service."""
        self.assertIn(tm_sync.LEVEL_EVENT, tc.CALLS)
        self.assertIn(tm_sync.PUT, tc.CALLS)

    def test_level_records_name_the_registered_project(self):
        """A level record goes out with the project's registry name, else its folder name."""
        self.use_memory()
        with tempfile.TemporaryDirectory() as tmp:
            store = LevelStore.for_project(Path(tmp))
            with self.up():
                from hub.memory._common import StringId  # noqa: PLC0415
                rec = store.transition(StringId("a.json", "k", "de"), "write", "engine", "demo-model",
                                       value_after="Wert")
            self.assertEqual(self.service.level_events[rec["id"]]["project"], Path(tmp).resolve().name)
            self.assertEqual(self.service.level_events[rec["id"]]["level_to"], "translated")


class CommitWiringTests(_Memory):
    """commit_value sends what it wrote, and the level history, once the memory is in use."""

    def setUp(self):
        """A synthetic project in a temp folder."""
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.project = wp.make_project(Path(self._tmp.name), {"save": "Save", "open": "Open"}, {"de": {}})

    def tearDown(self):
        """Close runs a failed test left open."""
        for run_id in commit.open_runs():
            end_run(run_id)

    def test_write_reaches_the_memory(self):
        """The written value and its level record both arrive."""
        self.use_memory()
        with self.up():
            commit_value(self.project, wp.ref("de"), "save", "de", "Speichern", wp.engine(), run_id="tm1")
        end_run("tm1")
        self.assertEqual([(r["value"], r["level"], r["project"]) for r in self.service.rows],
                         [("Speichern", "translated", self.project.name)])
        self.assertEqual([e["action"] for e in self.service.level_events.values()], ["write"])

    def test_write_without_the_memory_sends_nothing(self):
        """No manifest: the write is exactly as before, and no outbox appears."""
        with self.up() as connect:
            commit_value(self.project, wp.ref("de"), "save", "de", "Speichern", wp.engine(), run_id="tm2")
        end_run("tm2")
        connect.assert_not_called()
        self.assertEqual(wp.locale_values(self.project, "de"), {"save": "Speichern"})
        self.assertFalse(tm_sync.outbox_file().exists())

    def test_write_while_down_is_queued_and_the_file_written(self):
        """The service down never blocks the catalog write; both calls wait in the outbox."""
        self.use_memory()
        with self.down():
            commit_value(self.project, wp.ref("de"), "save", "de", "Speichern", wp.engine(), run_id="tm3")
        end_run("tm3")
        self.assertEqual(wp.locale_values(self.project, "de"), {"save": "Speichern"})
        self.assertEqual(sorted(r["call"] for r in tm_sync.read_outbox()), ["level_event", "put"])


class _Engine:
    """A fake model engine that records what it was asked."""

    def __init__(self, value="Modellwert"):
        """Answer every request with *value*."""
        self.value = value
        self.asked: list[str] = []

    def translate(self, req):
        """One answer."""
        self.asked.append(req.english)
        return eb.TranslateResult(value=self.value, findings=[], attempts=1, status=eb.OK, reason=None, timings={})

    def translate_many(self, reqs):
        """Answers in order."""
        return [self.translate(r) for r in reqs]


def request(english="Save", locale="de"):
    """A minimal request: the wrapper reads only the English and the locale."""
    return mock.Mock(english=english, locale=locale)


class ReuseTests(_Memory):
    """tm_reuse: hits answer without the model; values marked bad are held back."""

    def put(self, value="Speichern", *, status="validated", project="other_app", english="Save"):
        """Store one value in the fake memory."""
        self.client.put(tc.PutRequest(source_text=english, context_key="default", locale="de", value=value,
                                      status=status, project=project, resource="r", key="k",
                                      validator_version="3", actor="pipeline", model="old-model"))

    def wrap(self, engine, settings=None):
        """The wrapper over *engine* with the fake client."""
        return tm_reuse.wrap(engine, "demo_app", settings, client=self.client)

    def test_unchanged_engine_without_the_memory(self):
        """No manifest and no client: the run's own engine, not a wrapper."""
        inner = _Engine()
        self.assertIs(tm_reuse.wrap(inner, "demo_app", {}), inner)

    def test_hit_answers_without_the_model(self):
        """A validated value from another project is reused (sharing exact hits, D21 default)."""
        self.put()
        inner = _Engine()
        engine = self.wrap(inner)
        result = engine.translate(request())
        self.assertEqual((result.value, result.status, result.attempts), ("Speichern", eb.OK, 0))
        self.assertEqual(result.meta["tm_model"], "old-model")
        self.assertEqual(inner.asked, [])
        self.assertEqual(engine.hits, 1)

    def test_sharing_off_asks_the_model(self):
        """The project's setting off for German: another project's value is not reused."""
        self.put()
        inner = _Engine()
        result = self.wrap(inner, {"tm": {"share": "exact", "locales": {"de": "off"}}}).translate(request())
        self.assertEqual(result.value, "Modellwert")
        self.assertEqual(inner.asked, ["Save"])

    def test_answer_marked_bad_is_held_back(self):
        """A model answer the memory marked bad is parked with the known_bad finding."""
        self.put("Modellwert", status="machine")
        self.client.mark_bad("t1", "wrong meaning", actor="reviewer")
        result = self.wrap(_Engine("Modellwert")).translate(request())
        self.assertEqual((result.status, result.reason, result.value), (eb.PARKED, eb.REASON_FINDINGS, None))
        self.assertEqual(result.findings[-1].check_id, "known_bad")
        self.assertEqual(result.meta["answer"], "Modellwert")

    def test_batches_mix_hits_and_model_answers_in_order(self):
        """Only the misses go to the model, in one batch; results keep request order."""
        self.put()
        inner = _Engine()
        engine = self.wrap(inner)
        results = engine.translate_many([request("Open"), request("Save"), request("Close")])
        self.assertEqual([r.value for r in results], ["Modellwert", "Speichern", "Modellwert"])
        self.assertEqual(inner.asked, ["Open", "Close"])

    def test_a_broken_memory_never_stops_the_model(self):
        """A lookup that fails sends the string to the model as before."""
        engine = self.wrap(_Engine())
        self.service.override["lookup"] = fail(503, "database_refused", "gone")
        self.assertEqual(engine.translate(request()).value, "Modellwert")

    def test_no_batching_when_the_engine_has_none(self):
        """translate_many exists only when the inner engine has it (runner.execute checks)."""

        class Single:
            def translate(self, req):
                """Not called here."""
        self.assertIsNone(getattr(self.wrap(Single()), "translate_many", None))

    def test_a_refused_database_is_not_wrapped(self):
        """health says refused: the run uses its engine alone."""
        inner = _Engine()
        self.service.override["health"] = (200, json.dumps({"ok": True, "result": {
            "api": 1, "service_version": "x", "schema_version": 2, "database_state": "refused",
            "writes_allowed": False}}).encode())
        self.assertIs(self.wrap(inner), inner)


class _Process:
    """A fake service process."""

    def __init__(self, ends_with=None):
        """*ends_with*: the exit code it has already ended with, or None (running)."""
        self.returncode = ends_with
        self.terminated = False

    def poll(self):
        """None while running."""
        return self.returncode

    def terminate(self):
        """Stop."""
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout=None):
        """Already stopped."""
        return self.returncode


class LauncherTests(_Memory):
    """tm_process: which program, start, replay, failure, stop; never raises."""

    def launcher(self, *, argv=("saropa_tm", "serve"), process=None, service_up_after=0):
        """A launcher with a fake process and the fake service answering after *service_up_after* polls."""
        state = {"polls": 0}
        hub = self.hub

        def connect(root):
            """Down until the service file exists."""
            if not tc.service_file(hub).is_file():
                raise tc.TmUnavailable("not running")
            return self.client

        def sleep(_seconds):
            """Each wait brings the service one poll closer to answering."""
            state["polls"] += 1
            if state["polls"] >= service_up_after:
                tc.service_file(hub).write_text("{}", encoding="utf-8")
        self.addCleanup(lambda: tc.service_file(hub).unlink(missing_ok=True))
        self.process = process or _Process()
        popen = mock.Mock(return_value=self.process)
        launcher = tm_process.TmLauncher(hub, popen=popen, connect=connect,
                                         command_for=lambda root, db: list(argv) if argv else None,
                                         sleep=sleep, start_seconds=5)
        return launcher, popen

    def test_no_program_is_unavailable(self):
        """No service program: said in the block, nothing started."""
        launcher, popen = self.launcher(argv=None)
        self.assertEqual(launcher.start()["state"], tm_process.UNAVAILABLE)
        popen.assert_not_called()

    def test_start_waits_then_replays(self):
        """Started, answered on the second poll, the outbox replayed."""
        self.use_memory()
        with self.down():
            tm_sync.send(tm_sync.PUT, self.payload())
        launcher, popen = self.launcher(service_up_after=2)
        with self.up():
            block = launcher.start()
        self.assertEqual(block["state"], tm_process.READY)
        self.assertEqual(block["replayed"], {"sent": 1, "refused": 0, "left": 0})
        self.assertEqual(block["queued"], 0)
        popen.assert_called_once()
        self.assertEqual(launcher.stop()["state"], tm_process.STOPPED)
        self.assertTrue(self.process.terminated)

    def test_a_running_service_is_used_not_started(self):
        """A service another process started answers: no second process."""
        tc.service_file(self.hub).write_text("{}", encoding="utf-8")
        launcher, popen = self.launcher()
        self.assertEqual(launcher.start()["state"], tm_process.READY)
        popen.assert_not_called()
        # Stopping leaves the other process's service alone.
        launcher.stop()
        self.assertFalse(self.process.terminated)

    def test_a_service_that_ends_is_failed(self):
        """The process ended before answering: failed with its exit code."""
        launcher, _popen = self.launcher(process=_Process(ends_with=3), service_up_after=99)
        block = launcher.start()
        self.assertEqual(block["state"], tm_process.FAILED)
        self.assertIn("exit code 3", block["reason"])

    def test_writes_stopped_is_reported_and_not_replayed(self):
        """A service with writes stopped: the block says so and the outbox waits."""
        self.use_memory()
        with self.down():
            tm_sync.send(tm_sync.PUT, self.payload())
        self.service.override["health"] = (200, json.dumps({"ok": True, "result": {
            "api": 1, "service_version": "x", "schema_version": 2, "database_state": "writes_stopped",
            "writes_allowed": False}}).encode())
        tc.service_file(self.hub).write_text("{}", encoding="utf-8")
        launcher, _popen = self.launcher()
        block = launcher.start()
        self.assertEqual((block["state"], block["queued"]), (tm_process.WRITES_STOPPED, 1))

    def test_command_order(self):
        """An explicit program wins; a missing explicit one is not replaced; then dart in a checkout."""
        hub, db = Path("/hub"), Path("/hub/tm.sqlite")
        with tempfile.NamedTemporaryFile() as exe:
            argv = tm_process.command(hub, db, environ={tm_process.EXE_ENV: exe.name}, which=lambda n: None)
            self.assertEqual(argv[0], exe.name)
            self.assertEqual(argv[1:3], ["serve", "--hub"])
        self.assertIsNone(tm_process.command(hub, db, environ={tm_process.EXE_ENV: "/no/such/exe"},
                                             which=lambda n: "/usr/bin/dart"))
        with mock.patch.object(tm_process, "COMPILED", Path("/no/such/build")):
            argv = tm_process.command(hub, db, environ={}, which=lambda n: "/usr/bin/dart")
            self.assertEqual(argv[:3], ["/usr/bin/dart", "run", str(tm_process.ENTRY)])
            self.assertIsNone(tm_process.command(hub, db, environ={}, which=lambda n: None))

    def test_compiled_program_is_the_dart_build_bundle_and_gets_its_run_bit(self):
        """The program dart build cli writes is used before dart run, and a lost run bit is put back."""
        # The place build.py package ships it and the place a checkout's "dart build cli -o build" writes it.
        self.assertEqual(tm_process.COMPILED.parent.relative_to(tm_process.TM_FOLDER).as_posix(), "build/bundle/bin")
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp) / "saropa_tm"
            program.write_bytes(b"")
            program.chmod(0o644)
            with mock.patch.object(tm_process, "COMPILED", program):
                argv = tm_process.command(Path("/hub"), Path("/hub/tm.sqlite"), environ={}, which=lambda n: "/usr/bin/dart")
            self.assertEqual(argv[:2], [str(program), "serve"])
            # Windows has no run bit; elsewhere an unpacked .vsix may have lost it.
            if sys.platform != "win32":
                self.assertTrue(os.access(program, os.X_OK))


class StatusTests(unittest.TestCase):
    """The daemon status document carries the memory block when the daemon manages the service."""

    def test_memory_block_is_checked(self):
        """A valid block passes; a broken one is named; a document without one is unchanged."""
        from datetime import datetime, timezone  # noqa: PLC0415
        now = datetime(2026, 12, 13, tzinfo=timezone.utc)
        block = daemon_status.daemon_block()
        doc = daemon_status.build(now, block, [], memory={"state": "ready", "reason": None, "queued": 0,
                                                          "replayed": None})
        self.assertEqual(daemon_status.check_status(doc), [])
        self.assertNotIn("memory", daemon_status.build(now, block, []))
        doc["memory"] = {"queued": -1}
        self.assertTrue(any(p.startswith("memory") for p in daemon_status.check_status(doc)))


if __name__ == "__main__":
    unittest.main()
