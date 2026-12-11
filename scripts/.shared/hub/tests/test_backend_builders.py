"""Regression: every real-run backend builder constructs its resource readers.

Bug: ``SystemResources`` gained a required ``ctx`` argument, but the three
builders (``run._dispatch``, ``redo._backend``, ``jobs.ollama_backend``) still
called ``SystemResources()``; every real ``translate run`` died with a
TypeError right after planning. The earlier tests replaced the builders with
fake backends, so this path was never executed.

These tests run the real builders with only the Ollama client faked: no
socket, no model, no go-ahead variable, no real cache.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.cli import redo as redo_cli  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import route  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.ollama import OllamaBackend  # noqa: E402
from hub.pc_profile import live  # noqa: E402
from hub.translate import jobs  # noqa: E402


class FakeClient:
    """Stands in for OllamaClient: accepts the real constructor arguments, opens nothing."""

    def __init__(self, go_ahead, **kwargs):
        """Keep the arguments; the real client would check the go-ahead and stay idle."""
        self.go_ahead = go_ahead
        self.kwargs = kwargs


class BackendBuilderTests(unittest.TestCase):
    """The builders must produce an OllamaBackend whose resources carry a context."""

    def setUp(self):
        """Default engine settings and a faked client class (the only fake in the path)."""
        self.settings = es.resolve({})
        patcher = mock.patch("hub.engines.ollama.OllamaClient", FakeClient)
        patcher.start()
        self.addCleanup(patcher.stop)

    def assert_real_resources(self, backend):
        """The backend holds a SystemResources built with a context (the crashed call).

        Every builder now returns the routing backend (Ollama plus the hub's llama.cpp server for
        @llama.cpp models); its Ollama part is the backend this regression is about, and the
        llama.cpp part is built only when a llama.cpp model is asked for.
        """
        self.assertIsInstance(backend, route.RoutingBackend)
        self.assertIsNone(backend._llamacpp, "the llama.cpp backend was built without a llama.cpp model")
        backend = backend.ollama
        self.assertIsInstance(backend, OllamaBackend)
        resources = next((v for v in vars(backend).values() if isinstance(v, live.SystemResources)), None)
        self.assertIsNotNone(resources, "backend keeps no SystemResources")
        self.assertIsNotNone(resources._ctx)

    def test_real_resources_builds_with_context(self):
        """The shared builder passes a context, so construction no longer raises TypeError."""
        self.assertIsNotNone(live.real_resources()._ctx)

    def test_run_dispatch_builds_backend(self):
        """``translate run`` reaches run_models with a real backend instead of crashing."""
        seen = {}

        def fake_run_models(plan, settings, backend, run_id, should_pause=None, pause_at_language=None, keep=None):
            """Capture the backend; the run itself is not performed (both pause checks read --pause-file).

            *keep* is the preview's answer list (run --preview, UI plan 4.8); a real run passes None.
            """
            seen["backend"] = backend
            return 0

        with mock.patch.object(run_cli, "run_models", fake_run_models):
            # _dispatch reads plan.run_id (the id shared with texts recovered from the holding database); a stub
            # plan without one falls back to a new id, as a plan built outside a writing run does.
            plan = type("StubPlan", (), {"run_id": None})()
            code = run_cli._dispatch(plan, self.settings, object())
        self.assertEqual(code, 0)
        self.assert_real_resources(seen["backend"])

    def test_redo_backend_builds(self):
        """``redo run`` builds its backend the same way."""
        self.assert_real_resources(redo_cli._backend(object(), self.settings))

    def test_daemon_job_backend_builds(self):
        """The daemon job factory builds its backend the same way (go-ahead faked)."""
        with mock.patch.object(jobs.GoAhead, "owner_job", return_value=object()):
            backend = jobs.ollama_backend({}, self.settings)
        self.assert_real_resources(backend)


if __name__ == "__main__":
    unittest.main()
