"""W2: one refused text no longer ends a run.

Ollama answers a runaway text with a 500 ("prediction aborted, token repeat
limit reached"). The backend now returns it as a runaway reply, the ladder
parks that text (``REASON_RUNAWAY``) and the run goes on. Any other 500 is a
server error the ladder sends again; only three in a row stop the run.

Every Ollama exchange goes to a mocked transport (``_hub_env`` blocks
sockets); no model runs and the owner go-ahead variable is never set (the
client uses an owner-queued job record, as in ``test_engine_ollama``).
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

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import engine_cases as ec  # noqa: E402
import write_project as wp  # noqa: E402
from daemon import schema  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines import ollama  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.engines.gate import GoAhead  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.translate.ladder import SERVER_ERROR_LIMIT, LadderEngine  # noqa: E402
from hub.translate.parking import ParkingLot  # noqa: E402

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
MODEL = "fake-model:9b"
# Ollama's words in the owner's 5:45 PM run log, the refusal this item is about.
REFUSAL = "prediction aborted, token repeat limit reached"
ENGLISH = {"a": "Open {0}", "b": "Save", "c": "Close the window", "d": "Delete {0} now"}


def owner_job() -> dict:
    """A job record whose owner clicked Run with a checked token: the go-ahead without the variable."""
    return {"job_id": "j-w2", "owner": schema.owner_record("dashboard", NOW, session_verified=True),
            "scope": {"project": "p", "locales": ["de"], "levels": ["missing"], "keys": []}}


class ChatTransport:
    """A mocked transport whose /api/chat answers with one fixed status and body; records each chat."""

    def __init__(self, status: int, payload: dict):
        """The status and JSON body every chat gets."""
        self.status, self.payload = status, payload
        self.chats = 0

    def __call__(self, method, url, body, timeout):
        """One mocked HTTP exchange; anything but a chat gets an empty JSON object."""
        if url.endswith("/api/chat"):
            self.chats += 1
            return self.status, json.dumps(self.payload).encode()
        return 200, b"{}"


class StreamTransport:
    """A mocked streaming transport that yields the given NDJSON lines."""

    def __init__(self, lines):
        """Lines as dicts."""
        self.lines = [json.dumps(x).encode() + b"\n" for x in lines]

    def __call__(self, url, body, first_timeout, idle_timeout):
        """One streamed exchange."""
        yield from self.lines


def backend(transport=None, stream_transport=None, stream=False) -> ollama.OllamaBackend:
    """An Ollama backend on mocked transports, behind an owner-job go-ahead with an empty environment."""
    client = ollama.OllamaClient(GoAhead.owner_job(owner_job(), environ={}),
                                 transport=transport or ChatTransport(200, {}),
                                 stream_transport=stream_transport or StreamTransport([]))
    return ollama.OllamaBackend(client, stream=stream)


def call() -> eb.ModelCall:
    """A model call as the ladder sends it."""
    return eb.ModelCall(MODEL, ({"role": "user", "content": "x"},), {"num_ctx": 2048}, False, "10m", "x")


def server_error(_call):
    """A scripted 500 that is not a refusal, as the Ollama backend raises it."""
    raise eb.Transient(eb.REASON_SERVER_ERROR)


class BackendRefusalTests(unittest.TestCase):
    """The Ollama backend tells the runaway refusal from a server error."""

    def test_refusal_is_a_runaway_reply(self):
        """A 500 carrying the refusal comes back as a runaway reply, not a Transient."""
        b = backend(ChatTransport(500, {"error": REFUSAL}))
        reply = b.complete(call())
        self.assertEqual((reply.content, reply.done_reason), ("", eb.RUNAWAY_DONE))
        # The refusal is one text's, so a later stop is not named after it.
        self.assertEqual(b.last_error, "")

    def test_streamed_refusal_is_a_runaway_reply(self):
        """The same words on a stream's error line: the same runaway reply."""
        b = backend(stream_transport=StreamTransport([{"error": REFUSAL}]), stream=True)
        self.assertEqual(b.complete(call()).done_reason, eb.RUNAWAY_DONE)

    def test_other_500_is_still_a_server_error(self):
        """Any other 500 stays Transient("server_error") and keeps the server's words."""
        b = backend(ChatTransport(500, {"error": "CUDA out of memory"}))
        with self.assertRaises(eb.Transient) as cm:
            b.complete(call())
        self.assertEqual(cm.exception.reason, eb.REASON_SERVER_ERROR)
        self.assertIn("out of memory", b.last_error)

    def test_answer_clears_the_last_server_error(self):
        """An answer after a 500 the ladder got past forgets the 500's words."""
        b = backend(ChatTransport(200, {"message": {"content": "Hallo"}, "done_reason": "stop"}))
        b.last_error = "POST /api/chat: HTTP 500: model requires more memory"
        b.complete(call())
        self.assertEqual(b.last_error, "")

    def test_marker_match_is_case_blind(self):
        """The marker matches whatever case Ollama uses; unrelated words do not."""
        self.assertTrue(ollama.is_runaway_refusal("POST /api/chat: Token Repeat Limit Reached"))
        self.assertFalse(ollama.is_runaway_refusal("POST /api/chat: HTTP 500: boom"))
        self.assertFalse(ollama.is_runaway_refusal(""))


class LadderServerErrorTests(unittest.TestCase):
    """The ladder sends a call again after a server error; three in a row end the request."""

    def translate(self, script):
        """(result, fake) of one request through a ladder that does not pause between sends."""
        fake = FakeBackend(list(script))
        result = LadderEngine(fake, server_error_pause=0).translate(ec.request("Save"))
        return result, fake

    def test_server_error_then_answer_passes(self):
        """Two server errors, then an answer: the text passes and the errors are not attempts."""
        result, fake = self.translate([server_error, server_error, "ok"])
        self.assertEqual((result.status, result.attempts, len(fake.calls)), (eb.OK, 1, 3))

    def test_three_server_errors_in_a_row_are_transient(self):
        """The limit reached: transient with the server-error reason, and no fourth send."""
        result, fake = self.translate([server_error] * SERVER_ERROR_LIMIT + ["ok"])
        self.assertEqual((result.status, result.reason), (eb.TRANSIENT, eb.REASON_SERVER_ERROR))
        self.assertEqual(len(fake.calls), SERVER_ERROR_LIMIT)

    def test_timeout_is_not_sent_again(self):
        """Other transient reasons stop at once, as before."""
        result, fake = self.translate(["timeout", "ok"])
        self.assertEqual((result.status, result.reason, len(fake.calls)), (eb.TRANSIENT, "timeout", 1))

    def test_refused_text_parks_as_runaway(self):
        """The refusal through the real backend: the ladder parks the text as a runaway at once."""
        engine = LadderEngine(backend(ChatTransport(500, {"error": REFUSAL})), server_error_pause=0)
        result = engine.translate(ec.request("Save"))
        self.assertEqual((result.status, result.reason), (eb.PARKED, eb.REASON_RUNAWAY))


class RefusingBackend:
    """The fake backend for every text but one, whose calls go to an Ollama backend that refuses them.

    The refusal therefore passes through the real conversion in ``OllamaBackend.complete``.
    """

    def __init__(self, refused_word: str):
        """Texts (or batches) containing *refused_word* are refused."""
        self.word = refused_word
        self.fake = FakeBackend(["ok"])
        self.ollama = backend(ChatTransport(500, {"error": REFUSAL}))

    def complete(self, model_call: eb.ModelCall) -> eb.ModelReply:
        """The refusing Ollama backend for the refused text, the fake for the rest."""
        texts = [model_call.unit_text, *(text for text, _forms in model_call.batch)]
        # A batch that carries the refused text is refused whole, as Ollama would.
        if any(self.word in text for text in texts):
            return self.ollama.complete(model_call)
        return self.fake.complete(model_call)

    def model_digest(self, model: str) -> str | None:
        """The fake's digest, for provenance."""
        return self.fake.model_digest(model)


class RunGoesOnTests(unittest.TestCase):
    """A real run on a temp project: the refused text is parked and the others are written."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def test_refused_text_parks_and_the_run_goes_on(self):
        """Before W2 the refusal stopped the run with the rest not sent; now only that text is held.

        Run one text per request and in batches: a refused batch falls back to single requests, so the
        refusal still lands on its own text only.
        """
        for batch_size in (1, 3):
            with self.subTest(batch_size=batch_size), tempfile.TemporaryDirectory() as tmp:
                # A fresh project per size, so the second run does not see the first one's writes and parks.
                project = wp.make_project(Path(tmp), ENGLISH, {"de": {"b": "Speichern"}})
                plan = runner.plan_run(project, locales=["de"], settings=es.resolve({}),
                                       model_for=lambda _l: MODEL)
                engine = LadderEngine(RefusingBackend("Close"), server_error_pause=0)
                report = runner.execute(plan, engine, run_id=f"run-w2-{batch_size}", batch_size=batch_size)
                self.assertIsNone(report.stopped)
                self.assertEqual(report.counts(), {runner.WRITTEN: 2, runner.PARKED: 1})
                parks = ParkingLot.for_project(project.root).open_parks()
                self.assertEqual([(p["key"], p["reason"]) for p in parks], [("c", eb.REASON_RUNAWAY)])
                self.assertEqual(sorted(wp.locale_values(project, "de")), ["a", "b", "d"])


if __name__ == "__main__":
    unittest.main()
