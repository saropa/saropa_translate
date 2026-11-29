"""The only module in the harness that opens a socket: a small Ollama HTTP client.

Rules from the plan and hazards file:
* always ``127.0.0.1``, never ``localhost`` or a configurable host: the
  harness must not talk to another machine or follow a proxy, however the
  server or environment is configured (hazard H4);
* it never starts ``ollama serve`` and never pulls: a refused connection is
  reported and the run stops;
* nothing here runs at import time; the runner constructs a client only
  after every gate in ``gates`` has passed.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

HOST = "127.0.0.1"
DEFAULT_PORT = 11434


class OllamaUnavailable(RuntimeError):
    """Ollama did not answer; the harness never starts it, so the run stops."""


class OllamaError(RuntimeError):
    """Ollama answered with an HTTP error for one request."""


class OllamaClient:
    """Blocking JSON calls to the local Ollama API."""

    def __init__(self, port: int = DEFAULT_PORT, timeout: float = 300.0):
        """Fixed host, chosen port; timeout covers a cold load of a 6 GB model."""
        self.base = f"http://{HOST}:{int(port)}"
        self.timeout = timeout
        # An empty ProxyHandler stops urllib from routing 127.0.0.1 through
        # a system proxy taken from the environment.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        """One request; maps connection failures to OllamaUnavailable."""
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            # The server is up but refused this request (unknown model, bad option).
            detail = exc.read().decode("utf-8", "replace")[:500]
            raise OllamaError(f"{method} {path}: HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as exc:
            raise OllamaUnavailable(
                f"Ollama did not answer at {self.base} ({exc}). This harness never starts "
                "or pulls anything; start Ollama yourself, then rerun.") from exc

    def version(self) -> dict:
        """GET /api/version, recorded in run metadata."""
        return self._call("GET", "/api/version")

    def models(self) -> list[dict]:
        """Pulled models with name, size and digest (GET /api/tags)."""
        return self._call("GET", "/api/tags").get("models", [])

    def tags(self) -> list[str]:
        """Names of pulled models; used to refuse unpulled candidates."""
        return [m.get("name", "") for m in self.models()]

    def ps(self) -> list[dict]:
        """Loaded models with size and size_vram (GET /api/ps)."""
        return self._call("GET", "/api/ps").get("models", [])

    def load(self, model: str, num_ctx: int, keep_alive: str) -> dict:
        """Load *model* with an empty prompt (documented Ollama load) at the run's num_ctx."""
        return self._call("POST", "/api/generate", {
            "model": model, "prompt": "", "stream": False,
            "keep_alive": keep_alive, "options": {"num_ctx": num_ctx},
        })

    def chat(self, body: dict) -> dict:
        """POST /api/chat with a body built by an adapter."""
        return self._call("POST", "/api/chat", body)

    def unload(self, model: str) -> dict:
        """Unload with keep_alive 0 (plan 5.9), freeing VRAM at once."""
        return self._call("POST", "/api/generate", {"model": model, "keep_alive": 0, "stream": False})
