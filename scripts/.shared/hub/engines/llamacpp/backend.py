"""The run backend for ``@llama.cpp`` models: start the hub's llama-server, send prompts, stop it.

``prepare`` (once per model of a run) does, in order, and refuses with a
``LoadRefused`` subclass the moment one step fails, so the run's step-down
list and its stop reasons work as for Ollama:

1. the go-ahead (same ``GoAhead`` as the Ollama client: no agent session and
   no run without the owner's go-ahead ever starts a model);
2. the model is in the llama.cpp list (``catalog``);
3. ``llama-server`` is installed in the hub's folder and new enough for it
   (``build``);
4. the quant: the ``llamacpp_quant`` setting, else ``fit.default`` (one
   on disk first, then one that fits free memory now), and its files are
   all on disk;
5. free card memory is read now (unknown refuses, like Ollama loads), and
   the expert split is worked out from it (``fit.live_split``), unless the
   ``llamacpp_n_cpu_moe`` setting fixes the count;
6. system memory can hold the experts kept there: the quant must fit this
   PC's total memory, and at least ``MIN_FREE_RAM_GB`` must be free (unknown
   refuses; the refusal names the smaller quant that fits now and the apps to
   close). Less free memory than the experts need does not refuse: the model
   file is memory-mapped, so the system reads the rest from disk, which is
   slower (``memory_short`` keeps the numbers);
7. the server starts. When it runs out of memory while loading, four more
   layers' experts move to system memory and it starts again, up to
   ``OOM_RETRIES`` times (the guide's tuning advice, done by the hub).

``complete`` sends one OpenAI-style chat request with thinking off
(``chat_template_kwargs.enable_thinking: false``, which Qwen4's template
reads), the hub's temperature and seed, and the model's top_k/top_p
(plus min_p for the small quants, against loops). A request whose context
outgrows the server's restarts the server with the larger context.
``finish`` stops the server: one model in memory at a time (plan 5.6).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..base import REASON_SERVER_ERROR, RUNAWAY_DONE, ModelCall, ModelReply, Transient
from ..gate import GoAhead
from ..ollama import LoadRefused, ModelNotPulled, VramUnknown
from . import build, catalog, files, fit, launch
from .server import DEFAULT_PORT, PortBusy, Server, ServerError, ServerUnavailable, StartFailed

# The guide's advice when the card runs out of memory: move more expert layers to system memory.
OOM_STEP = 4
OOM_RETRIES = 3
# Translation prompts are short, and Qwen4 keeps a context cache on only 10 of its 40 layers, so a
# larger context than the run asks for costs little and spares a restart when one string needs more.
MIN_CONTEXT = 8192
LOG_NAME = "llama-server.log"
# Estimate: llama-server's own buffers in system memory (the experts there are read from the memory-mapped file).
# Under this much free memory a start is refused; above it, a shortfall only makes the model slower.
MIN_FREE_RAM_GB = 2.0
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


class NotInList(LoadRefused):
    """The model id ends with @llama.cpp but is not in the hub's llama.cpp list."""

    code = "llamacpp_unknown_model"

    def __init__(self, model: str) -> None:
        """The message and the id."""
        super().__init__(f"{model} is not in the hub's llama.cpp model list", model=model)


class ServerMissing(LoadRefused):
    """llama-server is not installed in the hub's folder, or older than the model needs."""

    code = "llamacpp_missing"

    def __init__(self, model: str, exe: Path, found: int | None, minimum: int) -> None:
        """Say which build was found (or none) and which is needed."""
        have = f"build {found}" if found is not None else "no llama-server"
        super().__init__(f"{model} needs llama.cpp build {minimum} or newer; {have} at {exe}", model=model)
        self.found, self.minimum, self.exe = found, minimum, str(exe)

    def facts(self) -> dict:
        """The build found and the one needed."""
        return {"found_build": self.found, "min_build": self.minimum, "exe": self.exe}


class NoQuantFits(LoadRefused):
    """No quant of the model fits this PC's card and memory (or memory could not be read)."""

    code = "llamacpp_no_fit"

    def __init__(self, model: str, reason: str) -> None:
        """*reason* is ``fit.choose``'s: no_card, ram_unknown, card_too_small or ram_too_small."""
        super().__init__(f"{model}: no quant fits this PC ({reason})", model=model)
        self.reason = reason

    def facts(self) -> dict:
        """Which side is short."""
        return {"reason": self.reason}


class NotDownloaded(ModelNotPulled):
    """The quant's files are not (all) in the hub's model folder."""

    code = "not_pulled"

    def __init__(self, model: str, quant: str, missing: tuple[str, ...]) -> None:
        """Name the quant and the missing parts; the hub downloads only on a click."""
        LoadRefused.__init__(self, f"{model} ({quant}) is not downloaded"
                             + (f"; missing {', '.join(missing)}" if missing else ""), model=model)
        self.quant, self.missing = quant, missing


class NotEnoughRam(LoadRefused):
    """Free system memory is under what the experts kept there need.

    Fix (owner: "again not useful errors"): the refusal named two numbers only. It now also names the
    quant, the smaller quant that fits the free memory now (the fix that needs no app closed) and, when
    they can be read, the apps whose closing covers the shortfall.
    """

    code = "ram"

    def __init__(self, model: str, need_bytes: int, free_bytes: int, quant: str = "",
                 smaller: "fit.Option | None" = None) -> None:
        """Worded in GB like the card memory refusal; the smaller option is said when there is one."""
        text = (f"{model}{f' ({quant})' if quant else ''} needs {need_bytes / fit.GB:.1f} GB of free system memory; "
                f"{free_bytes / fit.GB:.1f} GB is free")
        # The fix in the same sentence, so even the console line says what to do.
        if smaller is not None:
            text += (f"; the smaller {smaller.quant.quant} needs {smaller.need_now_bytes / fit.GB:.1f} GB"
                     + ("" if smaller.downloaded else f" ({smaller.quant.download_gb:.1f} GB download)"))
        super().__init__(text, model=model)
        self.need_bytes, self.free_bytes, self.quant, self.smaller = need_bytes, free_bytes, quant, smaller
        # Which apps to close; empty when the per-app reading is not available (filled by name_apps).
        self.closing: dict = {}

    def name_apps(self, apps: list | None) -> None:
        """Keep the apps whose closing covers the shortfall; nothing when *apps* could not be read."""
        if apps is not None:
            from hub.pc_profile.gpu_apps import closing_plan  # noqa: PLC0415 - needed only when short
            self.closing = closing_plan(apps, self.need_bytes - self.free_bytes)

    def facts(self) -> dict:
        """Raw numbers; the reader formats them."""
        out: dict = {"need_bytes": self.need_bytes, "free_bytes": self.free_bytes, **self.closing}
        if self.quant:
            out["quant"] = self.quant
        # The smaller option as plain facts: its name, the memory it needs now and its download size.
        if self.smaller is not None:
            out.update({"smaller": self.smaller.quant.quant, "smaller_need_bytes": self.smaller.need_now_bytes,
                        "smaller_download_gb": self.smaller.quant.download_gb,
                        "smaller_downloaded": self.smaller.downloaded})
        return out


class StartRefused(LoadRefused):
    """The server did not start; the end of its log is kept for the run's output."""

    code = "llamacpp_start_failed"

    def __init__(self, model: str, detail: str, log_tail: str = "") -> None:
        """The reason and the log tail."""
        super().__init__(f"{model} did not start: {detail}", model=model)
        self.log_tail = log_tail

    def facts(self) -> dict:
        """The end of the server's log."""
        return {"log_tail": self.log_tail} if self.log_tail else {}


@dataclass
class Started:
    """What the running server holds: model, quant, split and context."""

    model: catalog.Model
    files: files.QuantFiles
    split: fit.Split
    num_ctx: int


@dataclass
class LlamaCppBackend:
    """The ``Backend`` for ``@llama.cpp`` models (see the module doc).

    Fields:
        go_ahead: the owner's go-ahead, checked before every start and request.
        folder: the hub's llama.cpp folder (``files``): where new model files go.
        resources: WS18 live readers (free card and system memory, totals).
        port: the server's port on 127.0.0.1.
        timeout: seconds a request may take.
        stream: stream answers for stall and runaway detection.
        stall_seconds: the stall limit between streamed tokens.
        quant: a quant name the owner fixed, None for ``fit.choose``.
        n_cpu_moe: an expert-layer count the owner fixed, None for ``fit.live_split``.
        moe_cache_mib: ``--moe-cache-mib`` when set.
        log_folder: where the server's log goes (the hub's logs folder).
        server: the process wrapper (tests pass one over fakes).
        version_runner: runs ``llama-server --version`` (tests pass a fake).
        listed: the model list (tests pass their own).
        places: the program folder and the folders searched for model files
            (``places``); None keeps everything in ``folder``.
        quant_override: a quant name for this backend object's run only (Compare Models, ``bench_run
            --quant``). It wins over ``quant`` and is never written to the engine settings, so the
            owner's stored choice is the same after the run.
    """

    go_ahead: GoAhead
    folder: Path
    resources: object
    port: int = DEFAULT_PORT
    timeout: float = 300.0
    stream: bool = False
    stall_seconds: float = 30.0
    quant: str | None = None
    n_cpu_moe: int | None = None
    moe_cache_mib: int | None = None
    log_folder: Path | None = None
    server: Server | None = None
    version_runner: object = None
    listed: tuple = field(default_factory=tuple)
    places: object = None
    quant_override: str | None = None

    def __post_init__(self) -> None:
        """Nothing runs yet."""
        if not isinstance(self.go_ahead, GoAhead):
            raise TypeError("LlamaCppBackend needs a hub.engines.gate.GoAhead")
        self.go_ahead.check()
        if self.server is None:
            self.server = Server(self.port, timeout=self.timeout)
        self.started: Started | None = None
        self.loaded: str | None = None
        # (needed, free) bytes of system memory when the last check started the model short of free memory; None otherwise.
        self.memory_short: tuple[int, int] | None = None
        # The server's words for the last 5xx answer (the run's stop reason reads it, as for Ollama).
        self.last_error = ""
        # Kept for the run summary's interface; a llama.cpp load records no measured sizes.
        self.dropped: list[str] = []

    # --- lookups -------------------------------------------------------------------------------------------

    def _model(self, model: str) -> catalog.Model:
        """The list entry of *model*; ``NotInList`` when it has none."""
        entry = catalog.find(model, self.listed or None)
        if entry is None:
            raise NotInList(model)
        return entry

    def quant_options(self, entry: catalog.Model) -> list[fit.Option]:
        """Every quant with its fit for this PC and for free memory now, and whether it is on disk.

        Raises ``VramUnknown`` when no card could be read (not "no card"), like an Ollama load does.
        """
        ram, best = self._memory(entry)
        on_disk = {q.quant for q in entry.quants if self.model_files(entry, q).complete}
        return fit.options(entry, ram.total, best.total if best else None, ram.free if ram.ok else None,
                           best.free if best is not None and best.ok else None, on_disk)

    def _memory(self, entry: catalog.Model):
        """(system memory reading, the largest card's reading or None); ``VramUnknown`` when no card was read."""
        ram = self.resources.free_ram()
        readings = self.resources.free_vram()
        cards = [r for r in readings if r.total]
        # A card that could not be read is not "no card": refuse as unknown, like an Ollama load does.
        if not cards and any(r.error for r in readings):
            raise VramUnknown(entry.id, "; ".join(r.error for r in readings if r.error))
        return ram, max(cards, key=lambda r: r.total, default=None)

    def _quant(self, entry: catalog.Model) -> catalog.Quant:
        """The owner's quant, else ``fit.default``: one that loads now, on disk first.

        Fix: the quant was picked from total memory (UD-IQ4_XS on a 27 GB PC) and then refused against
        free memory (18.3 GB needed, 6 GB free), so the model could never start. The default now comes
        from the same rule the Engine page shows, so what it offers is what loads.
        """
        # The per-run override first: a comparison of one specific size must not depend on, or change, the setting.
        wanted = self.quant_override or self.quant
        if wanted:
            chosen = entry.quant(wanted)
            if chosen is None:
                raise NoQuantFits(entry.id, f"unknown quant {wanted}")
            return chosen
        opts = self.quant_options(entry)
        picked = fit.default(opts)
        if picked is None:
            # The reason names the short side of the smallest quant (or the unknown total), as before.
            ram, best = self._memory(entry)
            raise NoQuantFits(entry.id, fit.choose(entry, ram.total, best.total if best else None).reason or "unknown")
        return picked.quant

    def server_exe(self) -> Path:
        """The server program: in the program folder when the folders are resolved, else in ``folder``."""
        return files.server_exe(self.places.program if self.places is not None else self.folder)

    def model_files(self, entry: catalog.Model, quant: catalog.Quant) -> files.QuantFiles:
        """The quant's files wherever they are on disk (an earlier folder included)."""
        folder = self.folder
        if self.places is not None:
            folder = self.places.holding(entry.hf_repo, quant.quant, quant.download_bytes, self.resources)
        return files.find(folder, entry.hf_repo, quant.quant)

    def model_digest(self, model: str) -> str | None:
        """Provenance: the quant's first file name and size, when that model is running."""
        if self.started is None or self.started.model.id != model or self.started.files.first is None:
            return None
        return f"gguf:{self.started.files.first.name}:{self.started.files.size_bytes}"

    # --- load ----------------------------------------------------------------------------------------------

    def prepare(self, model: str, num_ctx: int, keep_alive: str) -> int:
        """Start the server for *model* (module doc steps 1-7); returns ``num_ctx``."""
        del keep_alive  # The server lives for the run; finish() ends it, so no idle timer applies.
        self.go_ahead.check()
        entry = self._model(model)
        ctx = max(int(num_ctx), MIN_CONTEXT)
        # The same model already running with room for this context needs no new start.
        if self.started is not None and self.started.model.id == model and self.started.num_ctx >= ctx \
                and self.server.running:
            return num_ctx
        self.finish()
        exe = self.server_exe()
        found = build.installed_build(exe, self.version_runner or build.subprocess_runner)
        if not build.new_enough(found, entry.min_build):
            raise ServerMissing(model, exe, found, entry.min_build)
        quant = self._quant(entry)
        got = self.model_files(entry, quant)
        if not got.complete:
            raise NotDownloaded(model, quant.quant, got.missing)
        split = self._split(entry, quant)
        self._check_ram(model, split, entry)
        self._start(entry, got, split, ctx)
        return num_ctx

    def check_fits(self, model: str) -> None:
        """Every check ``prepare`` makes before starting the server, and nothing started.

        Raises the same ``LoadRefused`` a load would. Compare Models calls it before its first request,
        so a model that cannot load is said before the run instead of skipped during it.
        """
        self.go_ahead.check()
        entry = self._model(model)
        exe = self.server_exe()
        found = build.installed_build(exe, self.version_runner or build.subprocess_runner)
        if not build.new_enough(found, entry.min_build):
            raise ServerMissing(model, exe, found, entry.min_build)
        quant = self._quant(entry)
        got = self.model_files(entry, quant)
        if not got.complete:
            raise NotDownloaded(model, quant.quant, got.missing)
        self._check_ram(model, self._split(entry, quant), entry)

    def _split(self, entry: catalog.Model, quant: catalog.Quant) -> fit.Split:
        """The expert split from free card memory now, or the owner's fixed count."""
        readings = self.resources.free_vram()
        usable = [r for r in readings if r.ok]
        if not usable:
            detail = "; ".join(r.error or "no reading" for r in readings) or "no graphics card reported"
            raise VramUnknown(entry.id, detail)
        # The owner's fixed count wins over the live split; the memory need follows from it.
        if self.n_cpu_moe is not None:
            return fit.fixed_split(entry, quant, int(self.n_cpu_moe))
        return fit.live_split(entry, quant, max(r.free for r in usable))

    def _check_ram(self, model: str, split: fit.Split, entry: catalog.Model | None = None) -> None:
        """System memory must be able to hold the experts kept there; the reserve is other programs' and is in use.

        Fix (owner: "the extension is refusing to use it in the compare models tab"): a start was refused whenever
        free memory was under the experts' size, so on a 32 GB PC with an editor and a browser open (6-10 GB free)
        Qwen4 never ran. The model file is memory-mapped: experts that do not fit the free memory are read from
        disk as they are used, which is slower but works. A start is refused only when the quant does not fit this
        PC's total memory, or less than ``MIN_FREE_RAM_GB`` is free; a shortfall otherwise is kept in
        ``memory_short`` (need, free).

        A refusal names the smaller quant that fits now and the apps to close, when known (NotEnoughRam doc).
        """
        reading = self.resources.free_ram()
        need = fit.free_ram_need_bytes(split)
        self.memory_short = None
        if reading.ok and reading.free >= need:
            return
        fits_pc = reading.ok and bool(reading.total) and split.ram_need_gb * fit.GB <= reading.total
        if fits_pc and reading.free >= MIN_FREE_RAM_GB * fit.GB:
            self.memory_short = (need, reading.free)
            # Said in the engine events log, so a slow run can be traced to the memory of that moment.
            from .. import eventlog  # noqa: PLC0415 - written only when memory is short
            eventlog.write("llamacpp.memory_short", {"model": model, "quant": split.quant.quant, "need_bytes": need,
                                                     "free_bytes": reading.free, "total_bytes": reading.total})
            return
        free = reading.free if reading.ok else 0
        smaller = None
        # The smaller option is worked out only when refusing; a reading failure there must not hide the refusal.
        if entry is not None:
            try:
                smaller = fit.smaller_that_fits_now(self.quant_options(entry), split.quant.quant)
            except LoadRefused:
                smaller = None
        refused = NotEnoughRam(model, need, free, split.quant.quant, smaller)
        reader = getattr(self.resources, "ram_apps", None)
        # Apps are named only when this PC can say which hold memory; otherwise the general sentence stands.
        if reading.ok and reader is not None:
            refused.name_apps(reader())
        raise refused

    def _log_path(self, entry: catalog.Model) -> Path:
        """The server's log file: a new dated hub log per start (``log_layout``), or one per model in a given folder.

        Fix (owner: "log everything to reports dated folder and files"): each start overwrote one file in the
        llama.cpp folder, so an earlier failed start was lost and the Logs views never listed it. A folder passed in
        (tests, a caller's own place) keeps the old one-file-per-model name.
        """
        if self.log_folder is None:
            try:
                import log_layout  # noqa: PLC0415 - scripts/.shared, on sys.path wherever the hub runs

                return log_layout.log_path(log_layout.hub_reports(), f"llama_server_{entry.id}")
            except OSError:
                # No dated folder can be made: the old place below still records the start.
                pass
        folder = self.log_folder or (self.folder / "logs")
        return folder / f"{_SAFE.sub('_', entry.id)}-{LOG_NAME}"

    def _start(self, entry: catalog.Model, got: files.QuantFiles, split: fit.Split, ctx: int) -> None:
        """Start the server; on out of memory move ``OOM_STEP`` more layers to system memory and retry."""
        exe = self.server_exe()
        tries = 0
        while True:
            args = launch.argv(exe, entry, got.first, split, port=self.port, num_ctx=ctx,
                               moe_cache_mib=self.moe_cache_mib)
            try:
                self.server.start(args, self._log_path(entry))
            except PortBusy as exc:
                raise StartRefused(entry.id, str(exc)) from exc
            except StartFailed as exc:
                more = min(entry.expert_layers, split.n_cpu_moe + OOM_STEP)
                # Out of memory with layers still on the card: give the card less and try again.
                if exc.out_of_memory and tries < OOM_RETRIES and more > split.n_cpu_moe:
                    tries += 1
                    split = fit.fixed_split(entry, split.quant, more)
                    continue
                raise StartRefused(entry.id, str(exc), exc.log_tail) from exc
            self.started = Started(entry, got, split, ctx)
            self.loaded = entry.id
            return

    # --- requests ------------------------------------------------------------------------------------------

    def body(self, call: ModelCall) -> dict:
        """The /v1/chat/completions body of one call."""
        entry = self.started.model if self.started else self._model(call.model)
        opts = dict(call.options)
        sampling = entry.sampling
        body: dict = {"model": entry.id, "messages": list(call.messages),
                      # Qwen4's template turns thinking off with this; no effort level is sent with it
                      # (the server refuses both together, atomic.chat guide).
                      "chat_template_kwargs": {"enable_thinking": bool(sampling.get("think", False))},
                      "temperature": float(opts.get("temperature", 0.0)),
                      "top_k": int(sampling.get("top_k", 20)), "top_p": float(sampling.get("top_p", 0.8))}
        if "seed" in opts:
            body["seed"] = int(opts["seed"])
        if opts.get("num_predict"):
            body["max_tokens"] = int(opts["num_predict"])
        quant = self.started.split.quant if self.started else None
        # The guide's loop guard for 1-2 bit quants; presence_penalty is not sent (see the model list).
        if quant is not None and quant.small and sampling.get("small_quant_min_p") is not None:
            body["min_p"] = float(sampling["small_quant_min_p"])
        if call.structured:
            from hub.prompts.builder import BATCH_SCHEMA, STRUCTURED_SCHEMA  # noqa: PLC0415 - one schema definition
            schema = BATCH_SCHEMA if call.batch else STRUCTURED_SCHEMA
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
        return body

    def complete(self, call: ModelCall) -> ModelReply:
        """One chat request; connection failures and timeouts are ``Transient``."""
        self.go_ahead.check()
        want = int(call.options.get("num_ctx") or 0)
        # A prompt that outgrew the server's context: start it again with room (rare; contexts start at 8K).
        if self.started is not None and want > self.started.num_ctx:
            started = self.started
            self.finish()
            self._start(started.model, started.files, started.split, want)
        body = self.body(call)
        try:
            if self.stream:
                reply = self._stream(body, call.max_chars)
            else:
                reply = self._reply(self.server.post("/v1/chat/completions", body))
        except ServerUnavailable as exc:
            raise Transient("timeout" if exc.timeout else "server_down") from exc
        except ServerError as exc:
            if exc.status >= 500:
                self.last_error = str(exc)
                raise Transient(REASON_SERVER_ERROR) from exc
            raise
        self.last_error = ""
        return reply

    @staticmethod
    def _reply(resp: dict) -> ModelReply:
        """A non-streamed answer as a ``ModelReply``."""
        choice = (resp.get("choices") or [{}])[0]
        usage = resp.get("usage") or {}
        timings = resp.get("timings") or {}
        return ModelReply(str((choice.get("message") or {}).get("content") or ""), choice.get("finish_reason"),
                          {"prompt_tokens": int(usage.get("prompt_tokens") or 0),
                           "output_tokens": int(usage.get("completion_tokens") or 0),
                           "model_ms": int((timings.get("prompt_ms") or 0) + (timings.get("predicted_ms") or 0)),
                           # Generation time alone: the install checks' speed figure divides tokens by it.
                           "eval_ms": int(timings.get("predicted_ms") or 0)})

    def _stream(self, body: dict, max_chars: int | None) -> ModelReply:
        """A streamed answer; past *max_chars* reading stops and the reply is a runaway."""
        pieces: list[str] = []
        size = 0
        finish = None
        usage: dict = {}
        timings: dict = {}
        for event in self.server.post_stream("/v1/chat/completions", body, stall_seconds=self.stall_seconds):
            choice = (event.get("choices") or [{}])[0]
            piece = str((choice.get("delta") or {}).get("content") or "")
            pieces.append(piece)
            size += len(piece)
            finish = choice.get("finish_reason") or finish
            usage = event.get("usage") or usage
            timings = event.get("timings") or timings
            if max_chars is not None and size > max_chars:
                # Plan 6.7: stop a runaway now instead of at max_tokens.
                return ModelReply("".join(pieces), RUNAWAY_DONE, {})
        if finish is None:
            # The stream ended without a finish reason: the server went away mid-answer.
            raise ServerUnavailable("llama-server closed the stream before the answer was done")
        return ModelReply("".join(pieces), finish,
                          {"prompt_tokens": int(usage.get("prompt_tokens") or 0),
                           "output_tokens": int(usage.get("completion_tokens") or 0),
                           "model_ms": int((timings.get("prompt_ms") or 0) + (timings.get("predicted_ms") or 0)),
                           # Generation time alone: the install checks' speed figure divides tokens by it.
                           "eval_ms": int(timings.get("predicted_ms") or 0)})

    def finish(self) -> None:
        """Stop the server (plan 5.6: nothing stays in memory after a run)."""
        self.server.stop()
        self.started = None
        self.loaded = None
