"""Ollama client and backend for the hub (WS10 task 5; hub plan 5.6, 6.7, ruling D9).

Rules, each with a test on a mocked transport (no socket opens; ``_hub_env``
blocks them):

* **127.0.0.1 only.** The host is a constant, never a parameter or an
  environment value, and urllib's proxy lookup is switched off, so the hub
  never talks to another machine (D9; the benchmark's hazard H4).
* **num_ctx on every request.** A chat or load body without
  ``options.num_ctx`` is refused before it is sent (plan 5.6: the server
  default may be a 256K window).
* **keep_alive on every request**, and an explicit unload (``keep_alive`` 0)
  when the run ends (plan 5.6: the hub sends it per request and unloads).
* **Full GPU residency.** After a load, ``/api/ps`` must show
  ``size_vram == size``; otherwise the model is unloaded and the load is
  refused (plan 5.6 "Offload", 6.7 "Partial residency").
* **Out-of-memory recovery** (plan 6.7): a failed load is retried once with
  ``num_ctx`` halved; a second failure refuses the load. Stepping down to a
  smaller model is the caller's (``hub.translate.loading``), and only to
  models the owner listed in the ``step_down`` setting.
* **Free VRAM measured again before every load** through the WS18 live
  readers (``hub.pc_profile.live``); an unknown reading refuses the load.
  A model already fully on the card is not measured: it needs no new room.
  The need is the model's measured loaded size for this ``num_ctx``
  (``hub.engines.loaded_sizes``), else its file size, plus ``VRAM_HEADROOM``.
* **Go-ahead.** The client refuses to exist without a ``GoAhead``
  (``hub.engines.gate``) and checks it again before every request, so an
  agent session or a run without the owner's go-ahead never loads, runs,
  pulls or removes a model.
* **Status reads** need no go-ahead (owner ruling: checks run by themselves).
  ``OllamaReader`` can send only ``GET /api/version``, ``/api/tags`` and ``/api/ps``.
* It never starts ``ollama serve``. ``pull`` exists only for the WS22 setup
  fix the owner clicked (ruling R30), and ``pull_stream`` and ``delete`` only
  for the Engines page's Download and Remove clicks (plans/history/2026.12/2026.12.13/engine_upgrade.md
  B5, B7); a translation run never pulls or deletes.

* **Stall detection** (plan 6.7). With ``stream`` on (the engine setting's
  default), chat answers are streamed: no first token within the timeout is
  ``Transient`` (the server is busy or loading), and no further token for
  ``stall_seconds`` once the answer began is ``Stalled`` (the string is
  parked). Reading also stops once the answer passes the call's runaway
  limit (``ModelCall.max_chars``), so a runaway does not hold the GPU until
  ``num_predict``.

A connection failure or timeout is ``Transient`` for the ladder (not an
attempt, plan 3.9); an HTTP 4xx (unknown model, bad option) is an error
that stops the run. A 5xx whose words are Ollama's runaway refusal
("token repeat limit reached", ``RUNAWAY_REFUSAL_MARKERS``) is one text's
runaway answer, returned as a reply with ``done_reason`` ``runaway`` so the
ladder parks that text and the run goes on (W2); any other 5xx is
``Transient("server_error")``, which the ladder sends again before it stops.
"""
from __future__ import annotations

import atexit
import http.client
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace

from .base import REASON_SERVER_ERROR, RUNAWAY_DONE, ModelCall, ModelReply, Stalled, Transient
from .gate import GoAhead
from .loaded_sizes import LoadedSizes, full_size

HOST = "127.0.0.1"
DEFAULT_PORT = 11434
DEFAULT_TIMEOUT = 300.0
# A pull downloads gigabytes; it gets its own, longer timeout.
PULL_TIMEOUT = 3600.0
# A streamed pull that sends no progress line for this long has stalled (B5).
PULL_IDLE_SECONDS = 300.0
UNLOAD_KEEP_ALIVE = 0
MIB = 1024 ** 2
GIB = 1024 ** 3
# Plan 5.2: keep at least this much VRAM spare beyond the model's size.
VRAM_HEADROOM = GIB // 2
# Plan 6.7: a streamed answer with no token for this long has stalled.
DEFAULT_STALL_SECONDS = 30.0
# W2: Ollama's words when it aborts one answer that keeps repeating itself (seen in the owner's run log as
# "prediction aborted, token repeat limit reached"). Matched in lower case. Only this message is known to be a
# per-text refusal; any other 500 stays a server error.
RUNAWAY_REFUSAL_MARKERS = ("token repeat limit reached",)

# transport(method, url, body bytes or None, timeout) -> (HTTP status, response bytes)
Transport = Callable[[str, str, "bytes | None", float], "tuple[int, bytes]"]
# stream_transport(url, body, first_timeout, idle_timeout) -> answer lines (NDJSON). It raises
# OllamaUnavailable (timeout=True) when no first line came, Stalled when lines stopped after one.
StreamTransport = Callable[[str, bytes, float, float], Iterator[bytes]]


class OllamaUnavailable(RuntimeError):
    """Ollama did not answer (refused connection or timeout); the hub never starts it."""

    def __init__(self, message: str, *, timeout: bool = False) -> None:
        """Keep whether it was a timeout, for the transient reason."""
        super().__init__(message)
        self.timeout = timeout


class OllamaError(RuntimeError):
    """Ollama answered with an HTTP error."""

    def __init__(self, status: int, message: str) -> None:
        """Keep the status so 4xx (stop) and 5xx (transient) can be told apart."""
        super().__init__(message)
        self.status = status


class LoadRefused(RuntimeError):
    """A model load was refused before or after it happened (VRAM, residency, out of memory).

    ``code`` and ``facts`` let a screen word the cause itself, with readable units and its fix,
    instead of quoting this English message.
    """

    code = "load_failed"

    def __init__(self, message: str, *, model: str = "", measured_dropped: bool = False) -> None:
        """Keep the model apart from the message, so a screen can name it once.

        *measured_dropped*: a measured size had admitted this load and is no longer used.
        """
        super().__init__(message + ("; its measured size is no longer used" if measured_dropped else ""))
        self.model = model
        self.measured_dropped = measured_dropped

    def facts(self) -> dict:
        """The numbers behind the refusal; for a plain load failure only the dropped measurement."""
        return {"measured_dropped": True} if self.measured_dropped else {}


class ModelNotPulled(LoadRefused):
    """The model is not on this PC. Carries the tag so a caller can say WHICH model is missing.

    Why a subclass: the trial loads two models (old, then new). The bare message named only the tag
    and read as if the model being tried was missing, when the missing one was the comparison
    baseline. Callers that know the roles (cli/engines.py _trial) catch this and word it by role;
    everything that catches LoadRefused keeps working unchanged.
    """

    code = "not_pulled"

    def __init__(self, model: str) -> None:
        """The message and the tag."""
        super().__init__(f"{model} is not pulled; the hub never pulls (run the pull yourself)", model=model)


class NotResident(LoadRefused):
    """The model loaded partly on the CPU and was unloaded again."""

    code = "not_resident"

    def __init__(self, model: str, *, measured_dropped: bool = False, need_bytes: int | None = None,
                 card_bytes: int | None = None) -> None:
        """The message and the tag.

        *need_bytes* is the loaded model's size and *card_bytes* the part the card had room for (/api/ps
        ``size`` and ``size_vram``); both or neither are kept, so a screen can say needed against free.
        """
        known = isinstance(need_bytes, int) and isinstance(card_bytes, int) and need_bytes > card_bytes
        numbers = (f": it needs {need_bytes / GIB:.2f} GB of graphics memory and the card had room for "
                   f"{card_bytes / GIB:.2f} GB") if known else " (size_vram < size)"
        super().__init__(f"{model} is not fully on the GPU{numbers}; unloaded", model=model,
                         measured_dropped=measured_dropped)
        self.need_bytes, self.free_bytes = (need_bytes, card_bytes) if known else (None, None)

    def facts(self) -> dict:
        """Needed and free bytes when known, plus the dropped measurement."""
        out = super().facts()
        if self.need_bytes is not None:
            out.update(need_bytes=self.need_bytes, free_bytes=self.free_bytes)
        return out


class VramUnknown(LoadRefused):
    """No graphics card reported its free memory, so nothing was loaded (fail closed)."""

    code = "vram_unknown"

    def __init__(self, model: str, detail: str) -> None:
        """*detail* is the readers' own error text, kept for the log."""
        super().__init__(f"{model} was not loaded: free graphics memory could not be read ({detail})", model=model)


class NotEnoughVram(LoadRefused):
    """Free VRAM is under the model's file size plus the headroom."""

    code = "vram"

    def __init__(self, model: str, need_bytes: int, free_bytes: int, card: str) -> None:
        """Worded in GB and MB: the earlier byte counts left the reader to subtract them."""
        short = need_bytes - free_bytes
        # Rounded up, so freeing the stated amount is always enough.
        super().__init__(f"{model} needs {need_bytes / GIB:.2f} GB of free graphics memory; "
                         f"{free_bytes / GIB:.2f} GB is free on {card} ({-(-short // MIB):,} MB short)", model=model)
        self.need_bytes, self.free_bytes, self.card = need_bytes, free_bytes, card
        # Which apps to close; empty when the per-app reading is not available.
        self.closing: dict = {}

    def name_apps(self, apps: list | None) -> None:
        """Keep the apps whose closing covers the shortfall; nothing when *apps* could not be read."""
        if apps is not None:
            from hub.pc_profile.gpu_apps import closing_plan  # noqa: PLC0415 - needed only when short
            self.closing = closing_plan(apps, self.need_bytes - self.free_bytes)

    def facts(self) -> dict:
        """Raw numbers; the reader formats them."""
        return {"need_bytes": self.need_bytes, "free_bytes": self.free_bytes, "card": self.card, **self.closing}


def urllib_transport(method: str, url: str, body: bytes | None, timeout: float) -> tuple[int, bytes]:
    """The real transport: urllib with proxies off. Only reached on the owner's PC."""
    # An empty ProxyHandler stops urllib from routing 127.0.0.1 through a system proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except TimeoutError as exc:
        raise OllamaUnavailable(f"Ollama timed out after {timeout} s ({exc})", timeout=True) from exc
    except (urllib.error.URLError, ConnectionError, OSError) as exc:
        # URLError wraps a socket timeout as its reason on some Python versions.
        is_timeout = isinstance(getattr(exc, "reason", None), TimeoutError)
        raise OllamaUnavailable(f"Ollama did not answer at {HOST} ({exc}); start Ollama yourself, the hub "
                                "never starts or pulls anything", timeout=is_timeout) from exc


def http_stream(url: str, body: bytes, first_timeout: float, idle_timeout: float) -> Iterator[bytes]:
    """The real streaming transport (http.client, no proxy). Only reached on the owner's PC."""
    parts = urllib.parse.urlsplit(url)
    # Same rule as the client: only the local machine.
    if parts.hostname != HOST:
        raise ValueError(f"streaming goes to {HOST} only")
    conn = http.client.HTTPConnection(HOST, parts.port or DEFAULT_PORT, timeout=first_timeout)
    try:
        try:
            conn.request("POST", parts.path, body, {"Content-Type": "application/json"})
            resp = conn.getresponse()
        except TimeoutError as exc:
            raise OllamaUnavailable(f"Ollama sent nothing for {first_timeout} s", timeout=True) from exc
        except OSError as exc:
            raise OllamaUnavailable(f"Ollama did not answer at {HOST} ({exc})") from exc
        if resp.status >= 400:
            raise OllamaError(resp.status, f"POST {parts.path}: HTTP {resp.status}: "
                                           f"{resp.read().decode('utf-8', 'replace')[:500]}")
        began = False
        while True:
            try:
                line = resp.readline()
            except TimeoutError as exc:
                if not began:
                    raise OllamaUnavailable(f"Ollama sent no token for {first_timeout} s", timeout=True) from exc
                raise Stalled(f"no token for {idle_timeout} s") from exc
            if not line:
                return
            if not began and conn.sock is not None:
                # After the first token the gap allowed between tokens is the stall limit.
                conn.sock.settimeout(idle_timeout)
                began = True
            yield line
    finally:
        conn.close()


def is_runaway_refusal(message: str) -> bool:
    """True when an Ollama error message is its refusal of one runaway answer (W2), not a server fault.

    The message arrives either as the HTTP body of a 500 or as the ``error`` line of a stream; both carry
    Ollama's own words, so a case-blind substring match covers both shapes.
    """
    lowered = (message or "").lower()
    return any(marker in lowered for marker in RUNAWAY_REFUSAL_MARKERS)


def fully_resident(loaded: list[dict], model: str) -> bool:
    """True when the ``/api/ps`` rows list *model* with ``size_vram == size`` (fully on the GPU)."""
    for entry in loaded:
        # Ollama lists the tag under "name" and "model"; either may match.
        if model in (entry.get("name"), entry.get("model")):
            size, vram = entry.get("size"), entry.get("size_vram")
            return isinstance(size, int) and size > 0 and size == vram
    return False


def reclaimable_vram(loaded: list[dict], model: str) -> int:
    """Bytes of graphics memory held by Ollama models other than *model* (``/api/ps`` rows).

    Ollama's scheduler unloads an idle model to make room for a new one, so what other resident models
    hold is not lost to the load. Free-memory readings alone counted it as taken, which refused a model
    that would have loaded (the check ignored resident models). Only ``size_vram`` counts: the part of a
    model in system memory frees no card memory.
    """
    total = 0
    for entry in loaded:
        # The model being checked holds its own memory; ``fully_resident`` handles that case.
        if model in (entry.get("name"), entry.get("model")):
            continue
        held = entry.get("size_vram")
        if isinstance(held, int) and not isinstance(held, bool) and held > 0:
            total += held
    return total


def with_reclaim(readings: list, reclaim: int) -> list:
    """*readings* with *reclaim* bytes added to each readable card's free memory, never past its total."""
    if reclaim <= 0:
        return readings
    out = []
    for r in readings:
        # An unread card stays unread: adding to a guess would admit a load on nothing.
        if not r.ok:
            out.append(r)
            continue
        # A card cannot have more free memory than it has; a reading without a total is left as read.
        out.append(replace(r, free=min(r.free + reclaim, r.total)) if r.total else r)
    return out


def vram_refusal(model: str, size: int, readings: list, measured: int | None = None,
                 reclaim: int = 0) -> "LoadRefused | None":
    """Why *model* may not load on *readings*, or None when a card has room.

    The need is *measured* (its size when last seen fully on the card) when known, else the file size
    *size*; ``VRAM_HEADROOM`` stays on top of either, since free memory moves and the card's own
    overhead is not in the loaded figure. One rule for the gate before a load and for the screen's
    earlier warning, so they cannot disagree. *reclaim* is what other resident models hold and a load
    frees (``reclaimable_vram``).
    """
    need = measured or size
    readings = with_reclaim(readings, reclaim)
    from hub.pc_profile.live import (
        has_room,  # noqa: PLC0415 - WS18 reader, loaded on use
    )
    # Fail closed: no readable GPU is not "enough" memory (plan 6.4, 6.7).
    if any(has_room(r, need, VRAM_HEADROOM) for r in readings):
        return None
    known = [r for r in readings if r.ok]
    # "Could not read" and "too little" have different fixes, so they are different refusals.
    if not known:
        return VramUnknown(model, "; ".join(str(r.error) for r in readings) or "no GPU reading")
    # The card with the most room is the one the shortfall is measured against.
    best = max(known, key=lambda r: r.free)
    return NotEnoughVram(model, need + VRAM_HEADROOM, best.free, best.target)


def read_gpu_apps(resources) -> list | None:
    """The closable apps holding graphics memory, or None when these readers cannot say."""
    reader = getattr(resources, "gpu_apps", None)
    return reader() if reader is not None else None


def _require_options(body: Mapping) -> None:
    """Refuse a body without num_ctx or keep_alive (plan 5.6)."""
    options = body.get("options")
    num_ctx = options.get("num_ctx") if isinstance(options, Mapping) else None
    if not isinstance(num_ctx, int) or isinstance(num_ctx, bool) or num_ctx <= 0:
        raise ValueError("every Ollama request sets options.num_ctx (plan 5.6)")
    if "keep_alive" not in body:
        raise ValueError("every Ollama request sets keep_alive (plan 5.6)")


# --- The request log: one line per request this process sends (owner: "log everything") ---
# Opened at the first request, so a process that never talks to Ollama leaves no empty file.
_REQUEST_LOG = None
_REQUEST_LOG_LOCK = threading.Lock()


def request_log():
    """This process's Ollama request log (``<hub reports>/<day>/<stamp>_ollama_requests.log``); None if unwritable."""
    global _REQUEST_LOG
    with _REQUEST_LOG_LOCK:
        if _REQUEST_LOG is None:
            try:
                import log_layout  # noqa: PLC0415 - scripts/.shared is on sys.path wherever the hub runs

                _REQUEST_LOG = log_layout.open_log(log_layout.hub_reports(), "ollama_requests",
                                                   command=sys.argv, label="Ollama requests")
                # Closed with its footer when the process ends, so the list shows it done instead of "ended"
                # (and a test's temporary folder can be removed: an open file cannot be deleted on Windows).
                atexit.register(reset_request_log)
            except Exception as exc:  # noqa: BLE001 - a log that cannot be opened never stops the request it records
                # Logged to errors.log (was silent); that is a different file, so a bad reports folder does not hide this.
                from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

                crash.note("ollama request log could not be opened", exc)
                return None
        return _REQUEST_LOG


def request_log_path() -> str:
    """The request log's path for an error message, or "" when there is none."""
    log = request_log()
    # A log that could not be written is not named: the person would open an empty or missing file.
    return str(log.path) if log is not None and not log.broken else ""


def reset_request_log() -> None:
    """Close and forget the request log (tests; a new one opens at the next request)."""
    global _REQUEST_LOG
    with _REQUEST_LOG_LOCK:
        if _REQUEST_LOG is not None:
            _REQUEST_LOG.close(0)
        _REQUEST_LOG = None


def log_request(method: str, url: str, model: str | None, status: object, seconds: float, size: int,
                refused: str = "") -> None:
    """One line: method, URL, model, HTTP status (or "none"), duration, answer bytes and the refusal, if any."""
    log = request_log()
    if log is None:
        return
    # The URL is the fixed loopback host and an API path: it never carries a key. The line is redacted anyway.
    line = f"{method} {url} model={model or '-'} status={status} {seconds:.2f} s {size} bytes"
    log.line(line + (f" refused: {refused}" if refused else ""))


def _log_note() -> str:
    """The sentence naming the request log for an error message; empty when no log could be written."""
    path = request_log_path()
    return f" Request log: {path}." if path else ""


def explain_unavailable(exc: OllamaUnavailable, method: str, url: str, model: str | None, limit: float,
                        elapsed: float) -> OllamaUnavailable:
    """*exc* reworded: what was asked, the exact cause with numbers, what to do, and the request log.

    Fix: a failed request said only "timeout" or "server_down" on the job, so the owner had nothing to act on.
    The timeout flag and the cause chain stay, so ``hub.causes`` and ``blobs.probe_ollama`` read it as before.
    """
    from .blobs import _is_refusal  # noqa: PLC0415 - the one rule for "nothing listens on the port"

    asked = f"{method} {url}" + (f" (model {model})" if model else "")
    where = urllib.parse.urlsplit(url).netloc or HOST
    if exc.timeout:
        cause = f"no answer within the {limit:.0f} s limit (gave up after {elapsed:.1f} s)"
        todo = ("Ollama is running but did not answer in time, often because the model is still loading or does not "
                "fit in free graphics memory. Close programs that use the graphics card, or raise the engine timeout "
                "in Setup; the job tries again by itself")
    elif "closed the stream" in str(exc):
        # The server answered, then went away mid-answer: not a refused connection.
        cause = f"Ollama closed the answer stream before the answer was done, after {elapsed:.1f} s"
        todo = ("Ollama stopped mid-answer, often because it ran out of memory or was restarted. Close programs that "
                "use the graphics card; the job tries again by itself")
    elif _is_refusal(exc):
        cause = f"connection refused at {where} after {elapsed:.1f} s (nothing is listening on that port)"
        todo = ("Ollama is not running. Start Ollama from the Start menu (or Start Ollama on the Engines screen); "
                "the job tries again by itself")
    else:
        cause = f"no connection to {where} after {elapsed:.1f} s ({exc})"
        todo = "Check that Ollama is running and answering on that port; the job tries again by itself"
    return OllamaUnavailable(f"Ollama request failed: {asked}: {cause}. {todo}.{_log_note()}", timeout=exc.timeout)


class OllamaReader:
    """What a status check may ask a running Ollama: its version, what is installed and what is loaded.

    No go-ahead: all are GETs to 127.0.0.1 that start, load, run, pull and
    change nothing, and this class has no way to send anything else. A server
    that is not running stays that way (``OllamaUnavailable``).
    """

    def __init__(self, *, port: int = DEFAULT_PORT, timeout: float = 5.0, transport: Transport | None = None) -> None:
        """Nothing is sent until a method is called."""
        self.base = f"http://{HOST}:{int(port)}"
        self.timeout = float(timeout)
        # Looked up now, not as a default value, so a test's fake transport is used.
        self._transport = transport or urllib_transport

    def _get(self, path: str) -> dict:
        """One GET with no body; HTTP errors and non-JSON answers become OllamaError."""
        status, raw = self._transport("GET", self.base + path, None, self.timeout)
        if status >= 400:
            raise OllamaError(status, f"GET {path}: HTTP {status}")
        try:
            return json.loads(raw.decode("utf-8", "replace") or "{}")
        except ValueError as exc:
            raise OllamaError(status, f"GET {path}: answer is not JSON") from exc

    def version(self) -> dict:
        """GET /api/version."""
        return self._get("/api/version")

    def models(self) -> list[dict]:
        """Installed models with name, size and digest (GET /api/tags)."""
        return list(self._get("/api/tags").get("models") or [])

    def loaded(self) -> list[dict]:
        """Loaded models with size and size_vram (GET /api/ps); reading it loads nothing."""
        return list(self._get("/api/ps").get("models") or [])


class OllamaClient:
    """Blocking JSON calls to the local Ollama API, behind the go-ahead."""

    def __init__(self, go_ahead: GoAhead, *, port: int = DEFAULT_PORT, timeout: float = DEFAULT_TIMEOUT,
                 transport: Transport = urllib_transport, stream_transport: StreamTransport = http_stream) -> None:
        """Check the go-ahead now; nothing is sent until a method is called."""
        if not isinstance(go_ahead, GoAhead):
            raise TypeError("OllamaClient needs a hub.engines.gate.GoAhead")
        go_ahead.check()
        self.go_ahead = go_ahead
        # Fixed host; only the port is configurable (a local server on another port).
        self.base = f"http://{HOST}:{int(port)}"
        self.timeout = float(timeout)
        self._transport = transport
        self._stream = stream_transport

    def _call(self, method: str, path: str, body: Mapping | None = None, timeout: float | None = None) -> dict:
        """One request: go-ahead again, then the transport; HTTP errors become OllamaError."""
        # Rechecked per request: an agent variable that appears mid-run stops the next call.
        self.go_ahead.check()
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        url, limit = self.base + path, timeout or self.timeout
        model = body.get("model") if isinstance(body, Mapping) else None
        started = time.monotonic()
        try:
            status, raw = self._transport(method, url, data, limit)
        except OllamaUnavailable as exc:
            elapsed = time.monotonic() - started
            # Logged with the transport's own words, then raised with what was asked, the numbers and the fix.
            log_request(method, url, model, "none", elapsed, 0, str(exc))
            raise explain_unavailable(exc, method, url, model, limit, elapsed) from exc
        text = raw.decode("utf-8", "replace") if raw else ""
        log_request(method, url, model, status, time.monotonic() - started, len(raw or b""),
                    text[:300] if status >= 400 else "")
        if status >= 400:
            # Ollama's own error body stays first (hub.causes and the runaway check read it); the model and the
            # request log follow so the message says what was asked and where the record is.
            raise OllamaError(status, f"{method} {path}: HTTP {status}: {text[:500]}"
                                      f"{f' (model {model})' if model else ''}.{_log_note()}")
        try:
            return json.loads(text or "{}")
        except ValueError as exc:
            raise OllamaError(status, f"{method} {path}: answer is not JSON") from exc

    def version(self) -> dict:
        """GET /api/version (recorded with a run)."""
        return self._call("GET", "/api/version")

    def is_up(self) -> bool:
        """True when the server answers /api/version; False when it does not (never raises for that).

        Still behind the go-ahead: the hub sends nothing to Ollama without one.
        """
        try:
            self.version()
        except OllamaUnavailable:
            return False
        return True

    def pull(self, tag: str) -> None:
        """Download *tag* (POST /api/pull, no streaming); raises OllamaError or OllamaUnavailable on failure.

        Only for a consented setup fix (WS22, owner ruling R30): the owner's
        click is the go-ahead, passed in as ``GoAhead.owner_action``. A run
        never pulls (``OllamaBackend.prepare`` refuses an unpulled model).
        """
        if not isinstance(tag, str) or not tag.strip():
            raise ValueError("pull needs a model tag")
        answer = self._call("POST", "/api/pull", {"model": tag, "stream": False}, PULL_TIMEOUT)
        # Ollama answers {"status": "success"}; anything else is a failed pull.
        if answer.get("status") != "success":
            raise OllamaError(200, f"pull {tag}: {answer.get('status') or answer.get('error') or 'no status'}")

    def pull_stream(self, tag: str, *, idle_seconds: float = PULL_IDLE_SECONDS) -> Iterator[dict]:
        """Download *tag* with progress (POST /api/pull, streamed); yields each status line as a dict.

        For the Engines page's Download button (plans/history/2026.12/2026.12.13/engine_upgrade.md B5): the
        owner's click is the go-ahead, checked here and again before the
        request. Lines carry ``status`` and, while a layer downloads,
        ``digest``, ``total`` and ``completed``. A line with ``error`` raises
        ``OllamaError``; a stop of more than *idle_seconds* raises ``Stalled``.
        Ollama keeps a stopped download's parts, so a later pull resumes.
        """
        if not isinstance(tag, str) or not tag.strip():
            raise ValueError("pull needs a model tag")
        self.go_ahead.check()
        data = json.dumps({"model": tag, "stream": True}).encode("utf-8")
        lines = self._stream(self.base + "/api/pull", data, self.timeout, float(idle_seconds))
        try:
            for raw in lines:
                # Keep-alive blank lines carry nothing.
                if not raw.strip():
                    continue
                try:
                    event = json.loads(raw)
                except ValueError as exc:
                    raise OllamaError(200, "POST /api/pull: a streamed line is not JSON") from exc
                # Ollama reports a failed pull inside the stream, not as an HTTP status.
                if event.get("error"):
                    raise OllamaError(500, f"pull {tag}: {event['error']}")
                yield event
        finally:
            close = getattr(lines, "close", None)
            if close is not None:
                close()

    def delete(self, tag: str) -> None:
        """Remove *tag* from this PC (DELETE /api/delete); the Engines page's Remove button (B7).

        Behind the go-ahead like every request; a 404 (not installed) raises
        ``OllamaError`` so the page says it was not there.
        """
        if not isinstance(tag, str) or not tag.strip():
            raise ValueError("delete needs a model tag")
        self._call("DELETE", "/api/delete", {"model": tag})

    def models(self) -> list[dict]:
        """Pulled models with name, size and digest (GET /api/tags)."""
        return list(self._call("GET", "/api/tags").get("models") or [])

    def ps(self) -> list[dict]:
        """Loaded models with size and size_vram (GET /api/ps)."""
        return list(self._call("GET", "/api/ps").get("models") or [])

    def load(self, model: str, num_ctx: int, keep_alive: str) -> dict:
        """Load *model* with an empty prompt at *num_ctx* (the documented Ollama load)."""
        body = {"model": model, "prompt": "", "stream": False, "keep_alive": keep_alive,
                "options": {"num_ctx": num_ctx}}
        _require_options(body)
        return self._call("POST", "/api/generate", body)

    def chat(self, body: Mapping) -> dict:
        """POST /api/chat; the body must set num_ctx and keep_alive."""
        _require_options(body)
        return self._call("POST", "/api/chat", body)

    def chat_stream(self, body: Mapping, *, stall_seconds: float = DEFAULT_STALL_SECONDS,
                    max_chars: int | None = None) -> dict:
        """POST /api/chat streamed; returns the answer in the non-streamed shape.

        Raises ``Stalled`` when tokens stop mid-answer, ``OllamaUnavailable``
        when none came within the timeout. Past *max_chars* the stream is
        closed and the answer comes back with ``done_reason`` ``runaway``.
        """
        _require_options(body)
        self.go_ahead.check()
        data = json.dumps({**dict(body), "stream": True}, ensure_ascii=False).encode("utf-8")
        url, model, started = self.base + "/api/chat", body.get("model"), time.monotonic()
        try:
            return self._chat_stream(url, data, model, float(stall_seconds), max_chars, started)
        except OllamaUnavailable as exc:
            elapsed = time.monotonic() - started
            log_request("POST", url, model, "none", elapsed, 0, str(exc))
            # Same wording as a plain request: what was asked, the numbers, the fix and the log.
            raise explain_unavailable(exc, "POST", url, model, self.timeout, elapsed) from exc
        except OllamaError as exc:
            log_request("POST", url, model, exc.status, time.monotonic() - started, 0, str(exc)[:300])
            raise
        except Stalled as exc:
            # A stall parks one text; logged so a run of stalls is visible in the request log.
            log_request("POST", url, model, 200, time.monotonic() - started, 0, f"stalled: {exc}")
            raise

    def _chat_stream(self, url: str, data: bytes, model: str | None, stall_seconds: float,
                     max_chars: int | None, started: float) -> dict:
        """The body of ``chat_stream``: read the streamed answer; a finished answer is logged here."""
        content: list[str] = []
        size = 0
        lines = self._stream(url, data, self.timeout, stall_seconds)
        try:
            for raw in lines:
                if not raw.strip():
                    continue
                try:
                    chunk = json.loads(raw)
                except ValueError as exc:
                    raise OllamaError(200, "POST /api/chat: a streamed line is not JSON") from exc
                if chunk.get("error"):
                    raise OllamaError(500, f"POST /api/chat: {chunk['error']}")
                piece = str((chunk.get("message") or {}).get("content") or "")
                content.append(piece)
                size += len(piece)
                if chunk.get("done"):
                    log_request("POST", url, model, 200, time.monotonic() - started, size)
                    return {**chunk, "message": {"role": "assistant", "content": "".join(content)}}
                if max_chars is not None and size > max_chars:
                    # Plan 6.7: stop a runaway now instead of at num_predict.
                    log_request("POST", url, model, 200, time.monotonic() - started, size, "runaway answer cut")
                    return {"message": {"role": "assistant", "content": "".join(content)},
                            "done_reason": RUNAWAY_DONE}
        finally:
            close = getattr(lines, "close", None)
            if close is not None:
                close()
        # The stream ended without a done line: the server went away mid-answer.
        raise OllamaUnavailable("Ollama closed the stream before the answer was done")

    def unload(self, model: str) -> dict:
        """Unload now with keep_alive 0 (plan 5.6: explicit unload)."""
        return self._call("POST", "/api/generate", {"model": model, "keep_alive": UNLOAD_KEEP_ALIVE,
                                                   "stream": False})

    def resident(self, model: str) -> bool:
        """True when /api/ps lists *model* with ``size_vram == size`` (fully on the GPU)."""
        return fully_resident(self.ps(), model)


def chat_body(call: ModelCall, think_off: bool) -> dict:
    """The /api/chat body of one call: the one shape runs and the speed test (``bench.speed``) send."""
    body: dict = {"model": call.model, "messages": list(call.messages), "stream": False,
                  "keep_alive": call.keep_alive, "options": dict(call.options)}
    # Hybrid thinkers answer with reasoning unless told not to. A model without a thinking mode (its profile
    # says so) is not sent the field at all: the benchmark never sent it, and the rating holds for that request.
    if think_off and call.send_think:
        body["think"] = False
    if call.structured:
        from hub.prompts.builder import (  # noqa: PLC0415 - one schema definition
            BATCH_SCHEMA,
            STRUCTURED_SCHEMA,
        )
        # A batch answers with a list, one string with a single field.
        body["format"] = BATCH_SCHEMA if call.batch else STRUCTURED_SCHEMA
    return body


@dataclass
class OllamaBackend:
    """The ``Backend`` over ``OllamaClient``: prepare (load and check), complete, finish (unload).

    Fields:
        client: the client (already past the go-ahead).
        resources: WS18 live readers; None skips the free-VRAM check (tests
            of other parts only; the CLI and daemon always pass one).
        think_off: send ``"think": false`` (Qwen3.5 hybrid thinkers; the
            benchmark ran with it).
        offload_ok: models allowed to run partly on the CPU (plan 6.7), from settings.
        stream: stream chat answers for stall and runaway detection (the
            engine setting defaults to on; off here so a test opts in).
        stall_seconds: the stall limit between streamed tokens (plan 6.7).
        sizes: the measured loaded sizes; None checks by file size and records nothing. It also answers
            whether a model's partly-on-CPU speed was measured (``offload_usable``).
        measuring: True for the install checks' own backend: the model is loaded even when it does not
            fit, because the load is what measures its speed (the gate for ``offload_ok`` opens only
            after that measurement).
    """

    client: OllamaClient
    resources: object | None = None
    think_off: bool = True
    offload_ok: tuple[str, ...] = ()
    stream: bool = False
    stall_seconds: float = DEFAULT_STALL_SECONDS
    sizes: LoadedSizes | None = None
    measuring: bool = False

    def __post_init__(self) -> None:
        """No model loaded yet; digests are read once per model."""
        self.loaded: str | None = None
        # The server's words for the last 5xx answer; a stopped run reads them to name a full memory.
        self.last_error = ""
        # Models whose measured size was dropped by a load that still succeeded; the run says so.
        self.dropped: list[str] = []
        self._digests: dict[str, str | None] = {}
        # The loaded-model rows of the last residency read, for the memory check that follows it.
        self._loaded_rows: list[dict] = []
        # Bytes of graphics memory each prepared model needs, for the memory numbers in a failure's message.
        self._needs: dict[str, int] = {}

    def model_digest(self, model: str) -> str | None:
        """The model's digest from /api/tags, cached for the run."""
        if model not in self._digests:
            self._digests[model] = next((m.get("digest") for m in self.client.models()
                                         if model in (m.get("name"), m.get("model"))), None)
        return self._digests[model]

    def _size(self, model: str) -> int | None:
        """The model's file size from /api/tags (a lower bound of its VRAM need)."""
        return next((m.get("size") for m in self.client.models() if model in (m.get("name"), m.get("model"))), None)

    def prepare(self, model: str, num_ctx: int, keep_alive: str) -> int:
        """Load *model* and check it is fully resident; returns the ``num_ctx`` that loaded.

        Raises ``LoadRefused`` for a model that is not pulled, too little or
        unknown free VRAM, a second load failure, or partial residency.
        """
        size = self._size(model)
        # The hub never pulls: an unpulled model stops here.
        if size is None:
            raise ModelNotPulled(model)
        digest = self.model_digest(model) if self.sizes is not None else None
        measured = self.sizes.get(model, digest, num_ctx) if self.sizes is not None else None
        asked_ctx, admitted_by_measure = num_ctx, False
        # Kept for a later failure's message: the same need the VRAM gate below uses.
        self._needs[model] = (measured or size) + VRAM_HEADROOM
        # A copy already fully on the card holds the memory itself: measuring free VRAM then
        # refused a model that needed no new room.
        if self.resources is not None and not self._already_loaded(model) \
                and not self._offload_bypass(model, digest):
            self._check_vram(model, size, measured)
            admitted_by_measure = measured is not None
        try:
            self.client.load(model, num_ctx, keep_alive)
        except OllamaError as first:
            # Plan 6.7: one retry with num_ctx halved, then stop for this model.
            num_ctx = max(512, num_ctx // 2)
            try:
                self.client.load(model, num_ctx, keep_alive)
            except OllamaError as second:
                self._forget(model, digest, asked_ctx, admitted_by_measure)
                raise LoadRefused(f"{model} did not load ({first}); retry at num_ctx {num_ctx}: {second}",
                                  model=model, measured_dropped=admitted_by_measure) from second
            # The measured size admitted a load that failed at that context size.
            if self._forget(model, digest, asked_ctx, admitted_by_measure):
                self.dropped.append(model)
            admitted_by_measure = False
        self.loaded = model
        entry = next((e for e in self.client.ps() if model in (e.get("name"), e.get("model"))), None)
        if entry is not None and full_size(entry) is not None:
            if self.sizes is not None:
                self.sizes.record(model, digest, num_ctx, entry)
            return num_ctx
        dropped = self._forget(model, digest, asked_ctx, admitted_by_measure)
        # The install checks (measuring) accept a partly offloaded load: its split and speed are the result.
        if model not in self.offload_ok and not self.measuring:
            # Plan 5.6: size_vram must equal size, or the model spills to the CPU.
            self.finish()
            raise NotResident(model, measured_dropped=dropped)
        if dropped:
            self.dropped.append(model)
        return num_ctx

    def _forget(self, model: str, digest: str | None, num_ctx: int, admitted_by_measure: bool) -> bool:
        """Drop the measured size when it admitted a load that went wrong; True when it did."""
        if not admitted_by_measure or self.sizes is None:
            return False
        self.sizes.failed(model, digest, num_ctx)
        return True

    def _offload_bypass(self, model: str, digest: str | None) -> bool:
        """True when the pre-load graphics memory check is skipped for *model* (owner ruling).

        A model listed in ``offload_models`` may load partly on the CPU, but only once its speed there
        was measured and found usable (the install checks measure it); before that the check still
        refuses it, because a model that fits nowhere may be too slow to be worth loading. The install
        checks' own backend (``measuring``) skips the check, since loading is how the speed is measured.
        """
        if self.measuring:
            return True
        if model not in self.offload_ok or self.sizes is None or not digest:
            return False
        return self.sizes.offload_usable(model, digest)

    def _already_loaded(self, model: str) -> bool:
        """True when *model* is fully on the card now; an unanswered question means no, so VRAM is measured."""
        try:
            # One /api/ps read answers both questions: is this model fully on the card, and what do the others hold.
            self._loaded_rows = self.client.ps()
            return fully_resident(self._loaded_rows, model)
        except (OllamaUnavailable, OllamaError):
            self._loaded_rows = []
            return False

    def _check_vram(self, model: str, size: int, measured: int | None = None) -> None:
        """Measure free VRAM now (WS18 live reader); refuse when unknown or too small."""
        # What other resident models hold is freed by the load (Ollama unloads idle ones). The rows come from the
        # read ``_already_loaded`` just made; an unanswered question left none, so nothing is counted and the
        # check never admits a load on a guess.
        reclaim = reclaimable_vram(self._loaded_rows, model)
        refused = vram_refusal(model, size, self.resources.free_vram(), measured, reclaim)
        if isinstance(refused, NotEnoughVram):
            refused.name_apps(read_gpu_apps(self.resources))
        if refused is not None:
            raise refused

    def _memory_note(self, model: str) -> str:
        """The memory numbers behind a failed request: free graphics memory, the model's need, the apps holding it.

        Read from the live readers this backend already has (no request to Ollama: it just failed). Empty when
        there are no readers (tests of other parts) or nothing could be read; a reading never raises from here.
        """
        if self.resources is None:
            return ""
        parts: list[str] = []
        try:
            known = [r for r in self.resources.free_vram() if r.ok]
            if known:
                parts.append("free graphics memory now: " + ", ".join(
                    f"{r.free / GIB:.1f} GB on {r.target}" for r in known))
        except Exception as exc:  # noqa: BLE001 - a failed reading leaves the note shorter, never hides the real error
            # Logged with context (was silent) while the real error still wins the message.
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note("ollama memory note: free graphics memory reading", exc)
        # The need worked out when the model was loaded (measured size, else file size, plus the headroom).
        need = self._needs.get(model)
        if need:
            parts.append(f"{model} needs about {need / GIB:.1f} GB")
        try:
            apps = read_gpu_apps(self.resources)
            if apps:
                top = sorted(apps, key=lambda a: -int(a[1] or 0))[:3]
                parts.append("graphics memory held by " + ", ".join(f"{name} ({size / GIB:.1f} GB)"
                                                                    for name, size in top))
        except Exception as exc:  # noqa: BLE001 - same rule as above
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note("ollama memory note: graphics memory holders reading", exc)
        return f" Memory: {'; '.join(parts)}." if parts else ""

    def complete(self, call: ModelCall) -> ModelReply:
        """One chat request; connection failures and timeouts are ``Transient``."""
        body = chat_body(call, self.think_off)
        try:
            if self.stream:
                resp = self.client.chat_stream(body, stall_seconds=self.stall_seconds, max_chars=call.max_chars)
            else:
                resp = self.client.chat(body)
        except OllamaUnavailable as exc:
            # The code stays for the ladder; the detail (the client's full sentence and the memory now) is what the
            # job and its log show. Fix: only the bare code reached the owner.
            raise Transient("timeout" if exc.timeout else "server_down",
                            f"{exc}{self._memory_note(call.model)}") from exc
        except OllamaError as exc:
            # Fix (W2): Ollama answers a runaway text with a 500 ("prediction aborted, token repeat limit
            # reached"). Read as a server fault it stopped the whole run (a Redo of 7,219 texts ended at
            # 1,076). It is that one text's answer running away, so it comes back as a runaway reply: the
            # ladder parks the text as a runaway (REASON_RUNAWAY) and the run goes on. last_error is left
            # alone, so a later stop is not named after this text.
            if exc.status >= 500 and is_runaway_refusal(str(exc)):
                return ModelReply("", RUNAWAY_DONE, {})
            # Any other server error mid-run (often memory) is transient; a 4xx is a real error.
            if exc.status >= 500:
                self.last_error = str(exc)
                raise Transient(REASON_SERVER_ERROR, f"Ollama answered with a server error: {exc}"
                                                     f"{self._memory_note(call.model)}") from exc
            raise
        # An answer came: the server's words for an earlier 5xx that the ladder sent again and got past no
        # longer describe the server, so a later stop (timeout, server down) is not named after them.
        self.last_error = ""
        message = resp.get("message") or {}
        timings = {
            "prompt_tokens": int(resp.get("prompt_eval_count") or 0),
            "output_tokens": int(resp.get("eval_count") or 0),
            "model_ms": int((resp.get("total_duration") or 0) // 1_000_000),
            # The generation time alone (no load, no prompt reading): the speed check divides tokens by this.
            "eval_ms": int((resp.get("eval_duration") or 0) // 1_000_000),
        }
        return ModelReply(str(message.get("content") or ""), resp.get("done_reason"), timings)

    def finish(self) -> None:
        """Unload the loaded model (plan 5.6: explicit unload at run end)."""
        if self.loaded is not None:
            model, self.loaded = self.loaded, None
            try:
                self.client.unload(model)
            except (OllamaUnavailable, OllamaError):
                # The server is gone or refused: nothing is loaded to free.
                pass
