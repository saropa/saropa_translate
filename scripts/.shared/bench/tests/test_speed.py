"""bench_speed: requests at once by texts per request, driven by a fake client (no socket, no model)."""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from bench import blind, server_settings, speed, testset  # noqa: E402
from hub.engines.settings import EngineSettings  # noqa: E402

sys.path.insert(0, str(_bench_env.SHARED / "commands"))
import cmd_bench_speed as bench_speed  # noqa: E402

ROWS = testset.load(_bench_env.SET_PATH)
BY_ID = {r["id"]: r for r in ROWS}
FIT = [{"name": speed.MODEL, "size": 10, "size_vram": 10}]


def answer(body: dict) -> str:
    """Echo each source with a marker, as one text or as the batch JSON."""
    content = body["messages"][-1]["content"]
    # A batch prompt asks for the items list; each source follows its own label.
    if '"items"' in content:
        parts = re.findall(r"English source string:\n  (.*)", content)
        return json.dumps({"items": [{"id": i, "translation": "x " + p} for i, p in enumerate(parts, 1)]})
    return "x " + content.rsplit("\n", 1)[-1]


class Client:
    """Stands in for bench's OllamaClient; records bodies and the load order."""

    def __init__(self, fits: bool = True):
        """*fits* False loads the model partly on the CPU."""
        self.fits = fits
        self.bodies: list[dict] = []
        self.events: list[str] = []
        self.loaded = False

    def version(self):
        """A fixed version."""
        return {"version": "test"}

    def models(self):
        """The one model, pulled."""
        return [{"name": speed.MODEL, "size": 10, "digest": "d"}]

    def ps(self):
        """Nothing before the load, the model after it."""
        if not self.loaded:
            return []
        return FIT if self.fits else [{"name": speed.MODEL, "size": 10, "size_vram": 5}]

    def load(self, model, num_ctx, keep_alive):
        """Note the load."""
        self.loaded = True
        self.events.append("load")

    def chat(self, body):
        """Answer from the prompt."""
        self.bodies.append(body)
        return {"message": {"content": answer(body)}, "eval_count": 3}

    def unload(self, model):
        """Note the unload."""
        self.loaded = False
        self.events.append("unload")


def plan(slots=(1, 2), batches=(1, 4), repeats=1, size="small"):
    """A French plan with the default engine settings."""
    return speed.make_plan(ROWS, "fr", size, list(slots), list(batches), repeats, EngineSettings())


def run(client, p, loaded=4):
    """Execute *p* into a temporary folder; returns it."""
    out = Path(tempfile.mkdtemp(prefix="bench_speed_"))
    speed.execute(p, client, out, {"started": "2026-12-02T13:00:00"}, _bench_env.FakeSampler,
                  slot_reader=lambda: loaded, log=lambda *_a: None)
    return out


class PlanTests(unittest.TestCase):
    """What will be sent."""

    def test_small_sample_and_baseline(self):
        """40 texts by default; the one-and-one setting is added and comes first."""
        p = plan(slots=(4,), batches=(4,))
        self.assertEqual(len(p.rows), speed.SMALL_ROWS)
        self.assertEqual([c.name for c in p.settings], ["slots1-batch1", "slots4-batch4"])

    def test_values_outside_choices_refused(self):
        """Only 1, 2, 4 slots and 1, 4 texts."""
        for slots, batches in (([3], [1]), ([1], [8]), ([], [1])):
            with self.assertRaises(ValueError):
                speed.make_settings(slots, batches)

    def test_batching_lowers_the_count(self):
        """Four texts per request plans fewer requests than one."""
        found = speed.counts(plan(slots=(1,)))
        self.assertLess(found["slots1-batch4"], found["slots1-batch1"])


class RunTests(unittest.TestCase):
    """A whole test against the fake client."""

    @classmethod
    def setUpClass(cls):
        """One run shared by the assertions."""
        cls.client = Client()
        cls.out = run(cls.client, plan())
        cls.doc = speed.summary(cls.out)

    def test_every_setting_reported(self):
        """Four settings, one load and one unload."""
        self.assertEqual(len(self.doc["rows"]), 4)
        self.assertTrue(self.doc["complete"])
        self.assertEqual(self.client.events, ["load", "unload"])
        self.assertEqual(self.doc["loaded_slots"], 4)

    def test_batches_are_sent(self):
        """Texts are answered in a batch only with four per request."""
        by_name = {r["setting"]: r for r in self.doc["rows"]}
        self.assertEqual(by_name["slots1-batch1"]["batched"], 0)
        self.assertGreater(by_name["slots1-batch4"]["batched"], 0)
        self.assertEqual(by_name["slots1-batch1"]["speedup"] is None, by_name["slots1-batch1"]["strings_per_min"] is None)

    def test_bodies_keep_run_shape(self):
        """num_ctx is sent and thinking is off on every request."""
        self.assertTrue(all(b["options"]["num_ctx"] == 2048 and b["think"] is False for b in self.client.bodies))

    def test_blind_export_and_judgments(self):
        """The answers export for judging and the verdicts reach the report."""
        target = Path(tempfile.mkdtemp(prefix="bench_speed_blind_"))
        counts = blind.export(self.out, target, BY_ID, seed=1)
        self.assertEqual(counts["systems"], 4)
        sheet = target / "judgments.csv"
        lines = sheet.read_text(encoding="utf-8-sig").splitlines()
        self.assertGreater(len(lines), 1)
        key = json.loads((target / "blind_key.json").read_text(encoding="utf-8"))
        rows = "item_id,verdict\n" + "".join(f"{item},G\n" for item in key["items"])
        sheet.write_text(rows, encoding="utf-8-sig")
        doc, report_file = speed.write_report(self.out, sheet)
        self.assertTrue(all(r["wrong"] == 0 for r in doc["rows"]))
        self.assertIn("0 of", report_file.read_text(encoding="utf-8"))

    def test_second_run_same_folder_refused(self):
        """Timings of two tests are never mixed."""
        with self.assertRaises(speed.SpeedAborted):
            speed.execute(plan(), Client(), self.out, {}, _bench_env.FakeSampler, slot_reader=lambda: 4)


class RefusalTests(unittest.TestCase):
    """Loads that would give misleading numbers."""

    def test_fewer_loaded_slots(self):
        """A server that loaded one slot is refused with the fix, and the model is unloaded."""
        client = Client()
        with self.assertRaisesRegex(speed.SpeedAborted, "Quit Ollama"):
            run(client, plan(), loaded=1)
        self.assertEqual((client.events, client.bodies), (["load", "unload"], []))

    def test_not_on_the_card(self):
        """A model partly on the CPU is not timed."""
        with self.assertRaisesRegex(speed.SpeedAborted, "does not fit"):
            run(Client(fits=False), plan())

    def test_slot_line_from_log(self):
        """The newest n_slots line wins; no log means unconfirmed."""
        log = Path(tempfile.mkdtemp()) / "server.log"
        log.write_text("n_slots = 1, x\nother\nn_slots = 4, y\n", encoding="utf-8")
        self.assertEqual(server_settings.loaded_slots(log), 4)
        self.assertIsNone(server_settings.loaded_slots(log.parent / "missing.log"))


class CommandTests(unittest.TestCase):
    """The command line."""

    def test_dry_run_contacts_nothing(self):
        """Counts and the refusal a real run would give; sockets raise in this environment."""
        out = io.StringIO()
        # The owner's settings are never read from a test.
        with mock.patch.dict(os.environ, {"OLLAMA_NUM_PARALLEL": "1"}), contextlib.redirect_stdout(out),                 mock.patch.object(bench_speed.engine_settings, "load", return_value=EngineSettings()):
            self.assertEqual(bench_speed.main(["--dry-run"]), 0)
        self.assertRegex(out.getvalue(), r"total: \d+ requests")
        self.assertIn("WARNING: a real run would refuse", out.getvalue())

    def test_stops_send_a_cause(self):
        """A stopped server, a slow one, a server error and a missing model each name their cause."""
        from bench import ollama_client  # noqa: PLC0415
        from hub import causes  # noqa: PLC0415

        def fail(error):
            def version():
                raise error
            client = Client()
            client.version = version
            return client

        missing = Client()
        missing.models = lambda: []
        cases = [(fail(ollama_client.OllamaUnavailable("no answer")), "ollama_not_running"),
                 (fail(ollama_client.OllamaTimeout("slow")), "ollama_timeout"),
                 (fail(ollama_client.OllamaError("GET: HTTP 500: boom", 500)), "ollama_server_error"),
                 (missing, "not_pulled")]
        for client, code in cases:
            err = io.StringIO()
            with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}), \
                    mock.patch.object(causes, "ollama_installed", return_value=True), \
                    contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                out = Path(tempfile.mkdtemp(prefix="bench_speed_stop_"))
                result = bench_speed.execute(plan(), {}, out, client, lambda wait_s: contextlib.nullcontext(),
                                             _bench_env.FakeSampler, None, 0.0)
            self.assertEqual(result, 3)
            self.assertIn(f'"code":"{code}"', err.getvalue())

    def test_real_run_refused_without_gates(self):
        """No flag and no go-ahead: refused before anything."""
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()), \
                contextlib.redirect_stdout(io.StringIO()),                 mock.patch.object(bench_speed.engine_settings, "load", return_value=EngineSettings()):
            bench_speed.main(["--slots", "1"])

    def test_real_run_refused_for_the_missing_go_ahead_alone(self):
        """``bench_speed`` with --i-said-run-it: exit 2 naming the go-ahead, before any client exists."""
        err = io.StringIO()
        contacted = AssertionError("model client contacted")
        with _bench_env.only_go_ahead_missing(), contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(bench_speed.engine_settings, "load", return_value=EngineSettings()), \
                mock.patch("bench.ollama_client.OllamaClient", side_effect=contacted) as client, \
                mock.patch.object(bench_speed, "execute", side_effect=contacted) as execute, \
                self.assertRaises(SystemExit) as refused:
            bench_speed.main(["--slots", "1", "--i-said-run-it", "--out", tempfile.gettempdir()])
        client.assert_not_called()
        execute.assert_not_called()
        self.assertEqual(refused.exception.code, 2)
        self.assertIn("SAROPA_TRANSLATE_OWNER_GO", err.getvalue())
        self.assertIn("bench_speed", err.getvalue())


if __name__ == "__main__":
    unittest.main()
