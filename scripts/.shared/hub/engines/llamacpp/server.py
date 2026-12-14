"""Start, wait for and stop the hub's ``llama-server`` process, and talk to it on 127.0.0.1.

Rules, each tested with a fake process and a fake transport (``_hub_env``
blocks real sockets and processes):

* **127.0.0.1 only**, proxies off, like the Ollama client (ruling D9).
* **Never adopt a server the hub did not start.** If something already
  answers on the port, the start is refused (``PortBusy``): sending
  translations to an unknown program, or stopping it, is not the hub's call.
* **Ready means /health answers 200.** llama-server answers 503 while the
  model loads; a 30 GB model read from disk can take minutes, so the wait is
  long (``START_TIMEOUT``) but ends early when the process exits.
* **A failed start says why.** The server's output goes to a log file; when
  the process ends during the start, the end of that log is the error, and
  out-of-memory wording is recognized (``is_out_of_memory``) so the backend
  can move more experts to system memory and start again.
* **Stop always ends the process**: terminate, a wait, then kill. Ollama's
  model host outliving its daemon was a real bug here
  (bugs/infra_translation_engine_orphans_llama_server_processes.md).
"""
from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

from ..base import Stalled

HOST = "127.0.0.1"
# The hub's own port, away from Ollama's 11434 and the common 8080.
DEFAULT_PORT = 11480
# Reading a 20 GB backbone from disk and placing it can take minutes on a first load.
START_TIMEOUT = 900.0
POLL_SECONDS = 1.0
STOP_WAIT_SECONDS = 15.0
LOG_TAIL_CHARS = 2000
# Out-of-memory wording of llama.cpp and the CUDA runtime, matched in lower case.
OOM_MARKERS = ("out of memory", "cudamalloc failed", "failed to allocate", "unable to allocate",
               "cuda error 2", "not enough memory")

# transport(method, url, body bytes or None, timeout) -> (HTTP status, response bytes)
Transport = Callable[[str, str, "bytes | None", float], "tuple[int, bytes]"]
# stream_transport(url, body, first_timeout, idle_timeout) -> answer lines
StreamTransport = Callable[[str, bytes, float, float], Iterator[bytes]]
# popen(argv, log file path) -> a process with poll(), terminate(), kill(), wait(timeout)
Popen = Callable[[list[str], Path], object]


class ServerUnavailable(RuntimeError):
    """The server did not answer (not running, connection refused, timed out)."""

    def __init__(self, message: str, *, timeout: bool = False) -> None:
        """Keep whether it was a timeout (the ladder words the two differently)."""
        super().__init__(message)
        self.timeout = timeout


class ServerError(RuntimeError):
    """The server answered with an HTTP error."""

    def __init__(self, status: int, message: str) -> None:
        """Keep the status: a 5xx is transient for the ladder, a 4xx is a real error."""
        super().__init__(message)
        self.status = status


class StartFailed(RuntimeError):
    """The server did not become ready; ``log_tail`` holds the end of its output."""

    def __init__(self, message: str, log_tail: str = "", *, out_of_memory: bool = False) -> None:
        """Keep the log tail for the run's output and whether it ran out of memory."""
        super().__init__(message)
        self.log_tail = log_tail
        self.out_of_memory = out_of_memory


class PortBusy(StartFailed):
    """Another program already answers on the hub's port; the hub neither uses nor stops it."""


def is_out_of_memory(text: str) -> bool:
    """True when server output says a card or memory allocation failed."""
    lowered = (text or "").lower()
    return any(marker in lowered for marker in OOM_MARKERS)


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
        raise ServerUnavailable(f"llama-server timed out after {timeout} s", timeout=True) from exc
    except (urllib.error.URLError, ConnectionError, OSError) as exc:
        # URLError wraps a socket timeout as its reason on some Python versions.
        is_timeout = isinstance(getattr(exc, "reason", None), TimeoutError)
        raise ServerUnavailable(f"llama-server did not answer at {HOST} ({exc})", timeout=is_timeout) from exc


def http_stream(url: str, body: bytes, first_timeout: float, idle_timeout: float) -> Iterator[bytes]:
    """The real streaming transport (http.client, no proxy). Only reached on the owner's PC."""
    parts = urllib.parse.urlsplit(url)
    # Same rule as the client: only this PC.
    if parts.hostname != HOST:
        raise ValueError(f"streaming goes to {HOST} only")
    conn = http.client.HTTPConnection(HOST, parts.port or DEFAULT_PORT, timeout=first_timeout)
    try:
        try:
            conn.request("POST", parts.path, body, {"Content-Type": "application/json"})
            resp = conn.getresponse()
        except TimeoutError as exc:
            raise ServerUnavailable(f"llama-server sent nothing for {first_timeout} s", timeout=True) from exc
        except OSError as exc:
            raise ServerUnavailable(f"llama-server did not answer at {HOST} ({exc})") from exc
        if resp.status >= 400:
            raise ServerError(resp.status, f"POST {parts.path}: HTTP {resp.status}: "
                                            f"{resp.read().decode('utf-8', 'replace')[:500]}")
        began = False
        while True:
            try:
                line = resp.readline()
            except TimeoutError as exc:
                if not began:
                    raise ServerUnavailable(f"llama-server sent no token for {first_timeout} s",
                                            timeout=True) from exc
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


def real_popen(argv: list[str], log_path: Path):
    """Start the server: no console window, output to the log file, its own process group."""
    import subprocess  # noqa: PLC0415 - tests inject a fake; _hub_env blocks subprocesses
    log_path.parent.mkdir(parents=True, exist_ok=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    log = open(log_path, "wb")  # noqa: SIM115 - the child writes to it for its whole life
    try:
        return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                creationflags=flags, cwd=str(Path(argv[0]).parent))
    finally:
        # The child holds its own handle; the hub's copy is not needed.
        log.close()


def read_tail(path: Path, chars: int = LOG_TAIL_CHARS) -> str:
    """The end of the server's log, empty when there is none."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")[-chars:]
    except OSError:
        return ""


class Server:
    """One llama-server process the hub started, and requests to it."""

    def __init__(self, port: int = DEFAULT_PORT, *, timeout: float = 300.0, transport: Transport = urllib_transport,
                 stream_transport: StreamTransport = http_stream, popen: Popen = real_popen,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> None:
        """Nothing starts until ``start``."""
        self.port = int(port)
        self.base = f"http://{HOST}:{self.port}"
        self.timeout = float(timeout)
        self._transport = transport
        self._stream = stream_transport
        self._popen = popen
        self._sleep = sleep
        self._clock = clock
        self.process = None
        self.argv: list[str] = []

    def health(self, timeout: float = 5.0) -> int | None:
        """The /health status, None when nothing answers."""
        try:
            status, _raw = self._transport("GET", self.base + "/health", None, timeout)
        except ServerUnavailable:
            return None
        return status

    def start(self, argv: list[str], log_path: Path, *, start_timeout: float = START_TIMEOUT) -> None:
        """Start the server and wait until it is ready; ``StartFailed`` (or ``PortBusy``) otherwise."""
        if self.process is not None:
            self.stop()
        # Never adopt or stop a program the hub did not start.
        if self.health() is not None:
            raise PortBusy(f"another program answers on {HOST}:{self.port}")
        self.argv = list(argv)
        self.process = self._popen(self.argv, log_path)
        began = self._clock()
        while True:
            code = self.process.poll()
            if code is not None:
                tail = read_tail(log_path)
                self.process = None
                # Plain words for the screen (UI guide 7.15); the log tail, kept with the error, has the cause.
                raise StartFailed("llama-server stopped while loading the model",
                                  tail, out_of_memory=is_out_of_memory(tail))
            if self.health() == 200:
                return
            if self._clock() - began > start_timeout:
                tail = read_tail(log_path)
                self.stop()
                raise StartFailed(f"llama-server was not ready after {int(start_timeout)} s", tail)
            self._sleep(POLL_SECONDS)

    def stop(self) -> None:
        """End the process: terminate, wait, kill; nothing happens when none runs."""
        proc, self.process = self.process, None
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=STOP_WAIT_SECONDS)
        except Exception:  # noqa: BLE001 - whatever the wait raised, the process must not outlive the run
            try:
                proc.kill()
                proc.wait(timeout=STOP_WAIT_SECONDS)
            except Exception as kill_exc:  # noqa: BLE001 - nothing more can be done; the log names the PID
                # Logged with context (was silent): a server process that survived its stop is on record.
                from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

                crash.note(f"llamacpp server stop: kill of pid {getattr(proc, 'pid', '?')} failed", kill_exc)

    @property
    def running(self) -> bool:
        """True while the process the hub started is alive."""
        return self.process is not None and self.process.poll() is None

    def post(self, path: str, body: dict) -> dict:
        """One JSON request; HTTP errors become ``ServerError``."""
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        status, raw = self._transport("POST", self.base + path, data, self.timeout)
        text = raw.decode("utf-8", "replace") if raw else ""
        if status >= 400:
            raise ServerError(status, f"POST {path}: HTTP {status}: {text[:500]}")
        try:
            return json.loads(text or "{}")
        except ValueError as exc:
            raise ServerError(status, f"POST {path}: answer is not JSON") from exc

    def post_stream(self, path: str, body: dict, *, stall_seconds: float) -> Iterator[dict]:
        """One streamed request; yields each server-sent event's JSON until ``[DONE]``."""
        data = json.dumps({**body, "stream": True}, ensure_ascii=False).encode("utf-8")
        lines = self._stream(self.base + path, data, self.timeout, float(stall_seconds))
        try:
            for raw in lines:
                line = raw.strip()
                # Server-sent events: "data: {...}" lines, blank separators, and a final "data: [DONE]".
                if not line.startswith(b"data:"):
                    continue
                payload = line[5:].strip()
                if payload == b"[DONE]":
                    return
                try:
                    event = json.loads(payload)
                except ValueError as exc:
                    raise ServerError(200, f"POST {path}: a streamed event is not JSON") from exc
                if isinstance(event, dict) and event.get("error"):
                    raise ServerError(500, f"POST {path}: {event['error']}")
                yield event
        finally:
            close = getattr(lines, "close", None)
            if close is not None:
                close()
