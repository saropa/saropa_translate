"""Test environment for the bench tests. Import AFTER ``_isolation`` and before ``bench``.

Why each step:
* ``_isolation`` (the repo rule for every translation test) must load first:
  it points the MT cache at a temporary folder and removes the owner
  go-ahead and target variables. This module refuses to load without it.
* Sockets are replaced with a class that raises, so any test that reached
  the network (Ollama included) fails loudly instead of contacting it. That
  is the proof the dry run and the fake-engine runs open no socket.
* ``subprocess.Popen`` raises too, so no test can spawn nvidia-smi or ollama.
* ``scripts/.shared`` goes on sys.path so ``import bench`` works.
"""
from __future__ import annotations

import contextlib
import os
import socket
import subprocess
import sys
from pathlib import Path
from unittest import mock

if "_isolation" not in sys.modules:
    raise RuntimeError("import _isolation before _bench_env (repo test isolation rule)")

SHARED = Path(__file__).resolve().parents[2]
REPO = SHARED.parents[1]
SET_PATH = REPO / "bench" / "sets" / "round1.jsonl"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))


class _NoSocket(socket.socket):
    """Every construction fails: tests must never open a socket."""

    def __init__(self, *args, **kwargs):
        """Refuse; the message names the rule."""
        raise RuntimeError("bench tests must not open sockets")


def _no_connection(*args, **kwargs):
    """socket.create_connection replacement that refuses."""
    raise RuntimeError("bench tests must not open sockets")


class _NoPopen:
    """subprocess.Popen replacement that refuses (no nvidia-smi, no ollama)."""

    def __init__(self, *args, **kwargs):
        """Refuse with the rule."""
        raise RuntimeError("bench tests must not start processes")


socket.socket = _NoSocket
socket.create_connection = _no_connection
subprocess.Popen = _NoPopen


@contextlib.contextmanager
def only_go_ahead_missing():
    """A shell where the owner's go-ahead is the one thing missing, with every way out watched.

    Agent variables are taken away for the block: with them a command is refused for being run by an agent, which
    proves nothing about the go-ahead. The go-ahead is removed, never set. Sockets and processes already raise in
    bench tests, but a command could swallow that error, so they are also checked for having been tried at all.
    """
    from bench import gates  # noqa: PLC0415 - its gate module import also puts the i18n folder on the path

    target_paths = gates._target_paths()  # noqa: SLF001

    drop = {*target_paths.agent_variables(dict(os.environ)), target_paths.OWNER_GO_ENV}
    env = {name: value for name, value in os.environ.items() if name not in drop}
    tried = RuntimeError("contacted without the owner's go-ahead")
    with mock.patch.dict(os.environ, env, clear=True), \
            mock.patch.object(socket, "socket", side_effect=tried) as sockets, \
            mock.patch.object(socket, "create_connection", side_effect=tried) as connections, \
            mock.patch.object(subprocess, "Popen", side_effect=tried) as processes:
        yield
    for watched in (sockets, connections, processes):
        watched.assert_not_called()


def source_text(body: dict) -> str:
    """The text the model was asked to translate, recovered from an adapter's prompt."""
    content = body["messages"][-1]["content"]
    if "English source string:\n" in content:
        return content.split("English source string:\n", 1)[1]
    if "【源文】\n" in content:
        rest = content.split("【源文】\n", 1)[1]
        for marker in ("\n【约束要求】", "\n只输出译文"):
            if marker in rest:
                return rest.split(marker, 1)[0]
        return rest
    # TranslateGemma: two blank lines before the source (its required format).
    if "\n\n\n" in content:
        return content.split("\n\n\n", 1)[1]
    # Index-Translate and Hy-MT2 prompts: instructions, blank line, source.
    return content.split("\n\n", 1)[1]


class FakeClient:
    """Stands in for OllamaClient: no I/O, records every call, answers via *responder*."""

    def __init__(self, responder=None, pulled=None, ps_entries=None, fits=True):
        """*responder(body) -> content*; default echoes the source (passes hard checks)."""
        self.responder = responder or (lambda body: source_text(body))
        self.pulled = set(pulled or [])
        self.loaded: dict[str, dict] = {}
        self.preloaded = list(ps_entries or [])
        self.fits = fits
        self.calls: list[tuple[str, object]] = []

    def version(self):
        """Fixed version string."""
        return {"version": "fake"}

    def models(self):
        """Pulled models with a fake digest and size, as /api/tags lists them."""
        self.calls.append(("tags", None))
        return [{"name": m, "digest": f"fake-digest-{m}", "size": 5_000_000_000} for m in sorted(self.pulled)]

    def tags(self):
        """Pulled model names."""
        return [m["name"] for m in self.models()]

    def ps(self):
        """Models another client loaded, plus ours."""
        self.calls.append(("ps", None))
        return self.preloaded + list(self.loaded.values())

    def load(self, model, num_ctx, keep_alive):
        """Mark loaded; size_vram below size when *fits* is False."""
        self.calls.append(("load", (model, num_ctx, keep_alive)))
        size = 5_500_000_000
        self.loaded[model] = {"name": model, "size": size, "size_vram": size if self.fits else size - 1,
                              "context_length": num_ctx}
        return {"load_duration": 1_000_000}

    def chat(self, body):
        """Answer through the responder with Ollama-like timing fields."""
        self.calls.append(("chat", body))
        return {"message": {"role": "assistant", "content": self.responder(body)}, "done_reason": "stop",
                "total_duration": 2_000_000_000, "load_duration": 0, "prompt_eval_count": 100,
                "prompt_eval_duration": 100_000_000, "eval_count": 20, "eval_duration": 500_000_000}

    def unload(self, model):
        """Mark unloaded; keep_alive 0 is what the real client sends."""
        self.calls.append(("unload", model))
        self.loaded.pop(model, None)
        return {}


class FakeSampler:
    """GpuSampler stand-in: fixed numbers, no nvidia-smi."""

    def start(self):
        """Nothing to start."""

    def stop(self):
        """Fixed summary with 1.5 GiB spare."""
        return {"samples": 3, "peak_used_mib": 6656, "total_mib": 8192, "spare_at_peak_mib": 1536}
