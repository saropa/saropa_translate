"""One run backend over Ollama and the hub's llama.cpp server, chosen per model id.

Why: a run, the model table and the step-down list name models by id. Ollama
tags (``qwen3.5:9b``) go to Ollama; ids ending ``@llama.cpp``
(``qwen4-35b-a3b@llama.cpp``) go to the hub's own llama-server
(``hub.engines.llamacpp``). Every place that built an ``OllamaBackend`` for a
run wraps it here, so a step-down from a llama.cpp model to an Ollama model
(or back) works without the caller knowing there are two servers.

* The llama.cpp backend is built only when a llama.cpp model is first asked
  for, so a run of Ollama models never reads llama.cpp settings or files.
* One model in memory at a time (plan 5.6): loading on one server first
  finishes the other.
* Attributes the run reads after a load (``last_error``, ``dropped``,
  ``client`` for the Ollama trial) come from the backend that served last,
  else from Ollama.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from .base import ModelCall, ModelReply
from .llamacpp.catalog import is_llamacpp


class RoutingBackend:
    """Sends each model to its own backend (see the module doc)."""

    def __init__(self, ollama, make_llamacpp: Callable[[], object] | None = None) -> None:
        """*ollama* is built already (as before); *make_llamacpp* builds the other on first use."""
        self.ollama = ollama
        self._make_llamacpp = make_llamacpp
        self._llamacpp = None
        self.current = None

    @property
    def llamacpp(self):
        """The llama.cpp backend, built on first use; ``LookupError`` when this run has none."""
        if self._llamacpp is None:
            if self._make_llamacpp is None:
                raise LookupError("this run has no llama.cpp backend")
            self._llamacpp = self._make_llamacpp()
        return self._llamacpp

    def _for(self, model: str):
        """The backend that serves *model*."""
        return self.llamacpp if is_llamacpp(model) else self.ollama

    def prepare(self, model: str, num_ctx: int, keep_alive: str) -> int:
        """Load *model* on its server, after the other server lets go of its model."""
        target = self._for(model)
        # One model in memory at a time: a model on the other server is unloaded first.
        for other in (self.ollama, self._llamacpp):
            if other is not None and other is not target and getattr(other, "loaded", None):
                other.finish()
        self.current = target
        return target.prepare(model, num_ctx, keep_alive)

    def complete(self, call: ModelCall) -> ModelReply:
        """One prompt on the server of the call's model."""
        target = self._for(call.model)
        self.current = target
        return target.complete(call)

    def model_digest(self, model: str) -> str | None:
        """The digest from the model's own server."""
        return self._for(model).model_digest(model)

    def finish(self) -> None:
        """Finish every backend that was built."""
        self.ollama.finish()
        if self._llamacpp is not None:
            self._llamacpp.finish()

    def __getattr__(self, name: str):
        """Other attributes (``last_error``, ``dropped``, ``client``, ...) from the backend that served last."""
        # __getattr__ runs only for names the instance lacks; guard the fields set in __init__ against recursion.
        if name in ("ollama", "current", "_llamacpp", "_make_llamacpp"):
            raise AttributeError(name)
        return getattr(self.current if self.current is not None else self.ollama, name)


def llamacpp_maker(settings, go, resources, hub_root: Path) -> Callable[[], object]:
    """The builder of the run's llama.cpp backend from the engine settings (owner's PC only)."""
    def make():
        from .llamacpp import files  # noqa: PLC0415 - built only when a llama.cpp model is asked for
        from .llamacpp.backend import LlamaCppBackend  # noqa: PLC0415
        folder = Path(settings.llamacpp_folder) if settings.llamacpp_folder else files.default_folder(hub_root)
        return LlamaCppBackend(go, folder, resources, port=int(settings.llamacpp_port),
                               timeout=float(settings.timeout_seconds), stream=bool(settings.stream),
                               stall_seconds=float(settings.stall_seconds), quant=settings.llamacpp_quant,
                               n_cpu_moe=settings.llamacpp_n_cpu_moe, moe_cache_mib=settings.llamacpp_moe_cache_mib,
                               log_folder=hub_root / "logs")
    return make


def wrap(ollama_backend, settings, go, resources, hub_root: Path) -> RoutingBackend:
    """The run backend: *ollama_backend* plus a llama.cpp backend built on demand."""
    return RoutingBackend(ollama_backend, llamacpp_maker(settings, go, resources, hub_root))
