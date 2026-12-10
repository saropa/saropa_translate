"""The Ollama request log and the wording of a failed request (owner: "not useful errors and no logging").

Every request goes to a fake transport (``_hub_env`` blocks sockets); the
request log goes to the temporary folder ``_isolation`` sets in
``SAROPA_TRANSLATE_LOG_DIR``. Nothing contacts Ollama.
"""
from __future__ import annotations

import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
from daemon import schema  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines import ollama  # noqa: E402
from hub.engines.gate import GoAhead  # noqa: E402
from hub.pc_profile.live import MIB, FakeResources  # noqa: E402

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
MODEL = "fake-model:9b"
GIB = 1024 * MIB


def _client(transport) -> ollama.OllamaClient:
    """A client behind a valid owner-job go-ahead (D1) on *transport*, with an empty environment."""
    job = {"job_id": "j-test", "owner": schema.owner_record("dashboard", NOW, session_verified=True),
           "scope": {"project": "p", "locales": ["de"], "levels": ["missing"], "keys": []}}
    return ollama.OllamaClient(GoAhead.owner_job(job, environ={}), transport=transport, timeout=30)


def _refused(method, url, body, timeout):
    """A transport whose connection is refused, wrapped as the real transport wraps it."""
    try:
        raise ConnectionRefusedError(10061, "refused")
    except ConnectionRefusedError as inner:
        raise ollama.OllamaUnavailable("Ollama did not answer at 127.0.0.1 (refused)") from inner


def _timeout(method, url, body, timeout):
    """A transport that times out."""
    raise ollama.OllamaUnavailable(f"Ollama timed out after {timeout} s", timeout=True)


class RequestLogTests(unittest.TestCase):
    """One line per request, in the dated hub reports folder."""

    def setUp(self) -> None:
        """A fresh request log per test."""
        ollama.reset_request_log()
        self.addCleanup(ollama.reset_request_log)

    def _lines(self) -> list[str]:
        """The request log's body lines (header and footer left out)."""
        text = Path(ollama.request_log_path()).read_text(encoding="utf-8")
        return [line for line in text.splitlines() if " http://" in line]

    def test_success_is_one_line_with_status_and_model(self) -> None:
        """A chat request logs method, URL, model, status and bytes."""
        def ok(method, url, body, timeout):
            return 200, json.dumps({"message": {"content": "Hallo"}}).encode()
        body = {"model": MODEL, "messages": [], "keep_alive": "5m", "options": {"num_ctx": 2048}}
        _client(ok).chat(body)
        path = Path(ollama.request_log_path())
        # The dated layout: <reports>/<day>/<stamp>_ollama_requests.log.
        self.assertRegex(path.name, r"^\d{8}_\d{6}_ollama_requests(_\d+)?\.log$")
        self.assertRegex(path.parent.name, r"^\d{8}$")
        line = self._lines()[-1]
        self.assertIn("POST http://127.0.0.1:11434/api/chat", line)
        self.assertIn(f"model={MODEL}", line)
        self.assertIn("status=200", line)
        self.assertIn("bytes", line)

    def test_refused_connection_says_where_and_what_to_do(self) -> None:
        """A refused connection names the host and port, the model, the fix and the log; the flag stays."""
        body = {"model": MODEL, "messages": [], "keep_alive": "5m", "options": {"num_ctx": 2048}}
        with self.assertRaises(ollama.OllamaUnavailable) as caught:
            _client(_refused).chat(body)
        text = str(caught.exception)
        self.assertIn("connection refused at 127.0.0.1:11434", text)
        self.assertIn(f"model {MODEL}", text)
        self.assertIn("Start Ollama", text)
        self.assertIn(ollama.request_log_path(), text)
        self.assertFalse(caught.exception.timeout)
        # The cause chain still reaches the refused socket, so "not running" is still recognized.
        from hub.engines.blobs import _is_refusal
        self.assertTrue(_is_refusal(caught.exception))
        self.assertIn("refused:", self._lines()[-1])
        self.assertIn("status=none", self._lines()[-1])

    def test_timeout_gives_the_limit_and_the_time_waited(self) -> None:
        """A timeout says the limit in seconds and how long it waited."""
        with self.assertRaises(ollama.OllamaUnavailable) as caught:
            _client(_timeout).version()
        text = str(caught.exception)
        self.assertIn("within the 30 s limit", text)
        self.assertIn("gave up after", text)
        self.assertTrue(caught.exception.timeout)

    def test_http_error_keeps_ollamas_words(self) -> None:
        """An HTTP error keeps Ollama's own body first, then the model and the log."""
        def missing(method, url, body, timeout):
            return 404, b'{"error":"model not found"}'
        body = {"model": MODEL, "messages": [], "keep_alive": "5m", "options": {"num_ctx": 2048}}
        with self.assertRaises(ollama.OllamaError) as caught:
            _client(missing).chat(body)
        text = str(caught.exception)
        self.assertTrue(text.startswith("POST /api/chat: HTTP 404: "))
        self.assertIn("model not found", text)
        self.assertIn("status=404", self._lines()[-1])


class TransientDetailTests(unittest.TestCase):
    """A failed chat reaches the ladder with its code and the full sentence, with memory numbers."""

    def setUp(self) -> None:
        """A fresh request log per test."""
        ollama.reset_request_log()
        self.addCleanup(ollama.reset_request_log)

    def test_detail_carries_the_sentence_and_memory(self) -> None:
        """The Transient keeps the code for the ladder and adds the sentence, free memory and the apps."""
        resources = FakeResources(vram={"Fake GPU": (2 * GIB, 8 * GIB)}, apps=[("game.exe", 3 * GIB)])
        backend = ollama.OllamaBackend(_client(_timeout), resources=resources)
        backend._needs[MODEL] = 5 * GIB
        call = eb.ModelCall(MODEL, ({"role": "user", "content": "x"},), {"num_ctx": 2048}, False, "5m")
        with self.assertRaises(eb.Transient) as caught:
            backend.complete(call)
        self.assertEqual(caught.exception.reason, "timeout")
        detail = caught.exception.detail
        self.assertIn("within the 30 s limit", detail)
        self.assertIn("2.0 GB on Fake GPU", detail)
        self.assertIn(f"{MODEL} needs about 5.0 GB", detail)
        self.assertIn("game.exe (3.0 GB)", detail)


if __name__ == "__main__":
    unittest.main()
