"""Compare Models on ``@llama.cpp`` models: the bench client calls go to the hub's own llama-server.

The runner speaks Ollama's client interface (``models``, ``ps``, ``load``, ``chat``, ``unload``).
``RoutingClient`` keeps that interface: a model id ending in ``@llama.cpp`` (hub.engines.llamacpp.catalog)
goes to a ``LlamaCppBackend`` built on first use, every other model to the ``OllamaClient``.

* ``models`` lists a llama.cpp model only when its quant's files are all on disk and the installed
  ``llama-server`` is new enough; otherwise the runner skips it as "not pulled", like an Ollama model.
  Its size is left out, so the free-VRAM wait does not ask for the whole download on the card.
* ``check_fits`` runs every check of a start without starting (the runner's preflight).
* ``load`` starts the server (fit, split, out-of-memory retry: the backend's own steps); a refusal
  becomes ``OllamaError`` so the runner skips this model and goes on with the others.
* ``chat`` turns the adapter's Ollama body into the server's /v1/chat/completions body (the
  backend's, with the model's own sampling and thinking off) and the answer back into Ollama's shape.
* ``unload`` stops the server, so nothing stays in memory after the model's turn.

Built only after every gate of ``bench_run`` has passed (the backend checks the owner's go-ahead too).
"""
from __future__ import annotations

from typing import Callable

from bench.ollama_client import OllamaError, OllamaTimeout, OllamaUnavailable

# One nanosecond count per millisecond: the runner records Ollama's durations in nanoseconds.
NS_PER_MS = 1_000_000


def is_llamacpp(model: str) -> bool:
    """True for a model id the hub runs through its own llama-server."""
    from hub.engines.llamacpp import catalog  # noqa: PLC0415 - read only when a model is asked about
    return catalog.is_llamacpp(model)


class RoutingClient:
    """The bench client: ``@llama.cpp`` ids to llama-server, the rest to Ollama (module doc)."""

    def __init__(self, ollama, make_llamacpp: Callable[[], object], quant_override: str | None = None) -> None:
        """*make_llamacpp* builds the ``LlamaCppBackend`` the first time a llama.cpp model is used.

        *quant_override* is the quant this run uses for its llama.cpp model (``bench_run --quant``). It is
        set on the backend object only: the engine settings are never written, so the stored choice is
        the same after the run.
        """
        self.ollama = ollama
        self._make = make_llamacpp
        self._backend = None
        self.quant_override = quant_override

    def _llama(self):
        """The llama.cpp backend, built once."""
        if self._backend is None:
            self._backend = self._make()
            # Applied to the built object, not to the settings the maker read, so nothing is persisted.
            if self.quant_override:
                self._backend.quant_override = self.quant_override
        return self._backend

    # --- the runner's client interface ------------------------------------------------------------------

    def version(self) -> dict:
        """Ollama's version, for the run's metadata."""
        return self.ollama.version()

    def models(self) -> list[dict]:
        """Ollama's pulled models plus every llama.cpp model that is ready to start."""
        return list(self.ollama.models()) + self._llama_rows()

    def tags(self) -> list[str]:
        """The names of every listed model."""
        return [m.get("name", "") for m in self.models()]

    def ps(self) -> list[dict]:
        """Ollama's loaded models plus the running llama.cpp model."""
        rows = list(self.ollama.ps())
        loaded = getattr(self._backend, "loaded", None) if self._backend is not None else None
        # A split model has no single size on the card; the runner records the split instead.
        if loaded:
            rows.append({"name": loaded, "model": loaded, "size": None, "size_vram": None})
        return rows

    def memory_short(self) -> tuple[int, int] | None:
        """(needed, free) bytes when the llama.cpp model was last checked short of free system memory, else None.

        It still starts then (the file is memory-mapped), only slower; the runner says so in its log and record.
        """
        return getattr(self._backend, "memory_short", None) if self._backend is not None else None

    def check_fits(self, model: str) -> None:
        """Raise the hub's ``LoadRefused`` when a llama.cpp *model* could not start now; starts nothing.

        The runner's preflight calls it, so a missing program, missing files or too little free memory
        is said before the comparison instead of the model being skipped in it. Ollama models pass.
        """
        if is_llamacpp(model):
            self._llama().check_fits(model)

    def load(self, model: str, num_ctx: int, keep_alive: str) -> dict:
        """Start llama-server for a llama.cpp model; Ollama loads the rest."""
        if not is_llamacpp(model):
            return self.ollama.load(model, num_ctx, keep_alive)
        from hub.engines.ollama import LoadRefused  # noqa: PLC0415 - the backend's refusals share this base
        from hub.engines.llamacpp.server import ServerError, ServerUnavailable  # noqa: PLC0415
        try:
            self._llama().prepare(model, num_ctx, keep_alive)
        except (LoadRefused, ServerError, ServerUnavailable) as exc:
            # One model that will not start must not take the other contestants with it.
            raise OllamaError(f"llama.cpp did not start {model}: {exc}") from exc
        return {"load_duration": None}

    def chat(self, body: dict) -> dict:
        """One request; a llama.cpp answer is returned in Ollama's shape."""
        if not is_llamacpp(str(body.get("model") or "")):
            return self.ollama.chat(body)
        backend = self._llama()
        sent = self.server_body(backend, body)
        from hub.engines.llamacpp.server import ServerError, ServerUnavailable  # noqa: PLC0415
        try:
            resp = backend.server.post("/v1/chat/completions", sent)
        except ServerUnavailable as exc:
            # The runner counts timeouts and stops on a server that went away, as for Ollama.
            if exc.timeout:
                raise OllamaTimeout(f"llama-server: {exc}") from exc
            raise OllamaUnavailable(f"llama-server did not answer ({exc})") from exc
        except ServerError as exc:
            raise OllamaError(f"llama-server: {exc}", exc.status) from exc
        return self.ollama_answer(resp)

    def unload(self, model: str) -> dict:
        """Stop llama-server for a llama.cpp model; Ollama unloads the rest."""
        if not is_llamacpp(model):
            return self.ollama.unload(model)
        if self._backend is not None:
            self._backend.finish()
        return {}

    # --- helpers ----------------------------------------------------------------------------------------

    def _llama_rows(self) -> list[dict]:
        """One models() row per llama.cpp model whose server and files are ready."""
        from hub.engines.llamacpp import build, catalog  # noqa: PLC0415
        from hub.engines.ollama import LoadRefused  # noqa: PLC0415
        backend = self._llama()
        exe = backend.server_exe()
        runner = backend.version_runner or build.subprocess_runner
        rows = []
        for entry in backend.listed or catalog.models():
            # No llama-server, or one too old for the model: not ready, so not listed.
            if not build.new_enough(build.installed_build(exe, runner), entry.min_build):
                continue
            try:
                quant = backend._quant(entry)  # noqa: SLF001 - the same quant the start will choose
            except LoadRefused:
                continue
            got = backend.model_files(entry, quant)
            # Only a quant with every part on disk can start; a partial download is "not pulled".
            if got.complete:
                rows.append({"name": entry.id, "model": entry.id, "size": None,
                             "digest": f"gguf:{got.first.name}:{got.size_bytes}"})
        return rows

    @staticmethod
    def server_body(backend, body: dict) -> dict:
        """The /v1/chat/completions body for an adapter's Ollama body."""
        from hub.engines.base import ModelCall  # noqa: PLC0415
        call = ModelCall(model=str(body["model"]), messages=tuple(body.get("messages") or ()),
                         options=dict(body.get("options") or {}), structured=False,
                         keep_alive=str(body.get("keep_alive") or ""))
        sent = backend.body(call)
        # The adapter's own JSON schema (structured output), in the server's form.
        if isinstance(body.get("format"), dict):
            sent["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": body["format"]}}
        return sent

    @staticmethod
    def ollama_answer(resp: dict) -> dict:
        """A /v1/chat/completions answer in Ollama's /api/chat shape (content, done_reason, counts)."""
        choice = (resp.get("choices") or [{}])[0]
        usage = resp.get("usage") or {}
        timings = resp.get("timings") or {}
        prompt_ms = float(timings.get("prompt_ms") or 0)
        predicted_ms = float(timings.get("predicted_ms") or 0)
        return {
            "message": {"role": "assistant", "content": str((choice.get("message") or {}).get("content") or "")},
            # The server says "length" for a cut answer, as Ollama does; the runner reads it.
            "done_reason": choice.get("finish_reason"),
            "done": True,
            "prompt_eval_count": usage.get("prompt_tokens"),
            "eval_count": usage.get("completion_tokens"),
            "prompt_eval_duration": int(prompt_ms * NS_PER_MS) if timings else None,
            "eval_duration": int(predicted_ms * NS_PER_MS) if timings else None,
            "total_duration": int((prompt_ms + predicted_ms) * NS_PER_MS) if timings else None,
            "load_duration": None,
        }
