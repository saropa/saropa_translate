"""The live dashboard server on ``127.0.0.1`` with a per-session token (WS11 task 8, D27, plan 10.3).

Serves the WS08 pages (``dashboard/``) and the API of ``api.py`` to the
browser and the VS Code extension. Everything a request can do goes through
``App.handle``, a pure function from a ``Request`` to a ``Response``, so
the tests drive it without a socket; ``LiveServer`` is the thin HTTP shell.

Security (D27: owner only, loopback only, per-session token):

* **Loopback by construction.** ``LiveServer`` takes a port and nothing
  else; the address is the constant ``LOOPBACK``. ``server_bind`` checks the
  bound address again and closes the socket if it is not loopback.
* **Host check.** A request whose ``Host`` is not ``127.0.0.1:<port>`` or
  ``localhost:<port>`` is refused (421), which defeats DNS rebinding: a web
  page on another name cannot reach the API through the browser.
* **Session token.** ``secrets.token_urlsafe(32)``, made at start. Every
  ``/api/`` request needs it in the ``X-Saropa-Session`` header, compared in
  constant time. A page from another site cannot read it or set the header
  without a CORS preflight, which this server never answers.
* **How the browser gets it.** The daemon (or ``translate.py daemon open``)
  makes a one-time code and opens ``/open?code=...``. The code works once,
  within ``OPEN_CODE_SECONDS``; the answer sets an ``HttpOnly``,
  ``SameSite=Strict`` cookie and redirects to ``/``. ``/`` (the page) is
  served only with that cookie, with the token written into the page in a
  script carrying a fresh CSP nonce. The token never appears in a URL. The
  extension reads the token from the session file (``session_file``),
  which only the logged-on user can read.
* **Hardening.** Bodies over ``MAX_BODY`` are refused, whether sized by
  ``Content-Length`` or sent chunked; malformed chunking is refused; only GET
  and POST exist; static files come from an allowlist of extensions inside the
  dashboard folder; every answer carries ``nosniff`` and a CSP that allows
  only this origin and no framing.
"""
from __future__ import annotations

import hmac
import html
import json
import logging
import re
import secrets
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from typing import BinaryIO, Protocol
from urllib.parse import parse_qs, urlsplit

from . import api
from . import clock as _clock

LOOPBACK = "127.0.0.1"
DEFAULT_PORT = 0   # 0: the OS picks a free port; the session file says which
DASHBOARD = Path(__file__).resolve().parents[3] / "dashboard"
COOKIE = "saropa_session"
OPEN_CODE_SECONDS = 120
MAX_BODY = 1024 * 1024
# Chunked framing bounds: the longest size or trailer line, and how many trailer lines are read.
MAX_CHUNK_LINE = 1024
MAX_TRAILERS = 32
_HEX = re.compile(rb"[0-9A-Fa-f]+")
# Static files the pages need; anything else is 404.
STATIC_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}
JSON_TYPE = "application/json; charset=utf-8"
HTML_TYPE = "text/html; charset=utf-8"
# Where the page script goes: just before the first script tag (data.js reads the token at boot).
_SCRIPT_ANCHOR = '<script src="js/i18n.js"'
# Unexpected failures go here when the service gave no recorder (stderr, kept in the helper log).
_log = logging.getLogger("saropa.daemon.server")


class ActionError(Exception):
    """A refused or failed action; ``code`` is an ``api.ERRORS`` code."""

    def __init__(self, code: str, problems: list[str] | None = None):
        """Keep the API code and the problems for the error answer."""
        super().__init__(code)
        self.code = code
        self.problems = list(problems or [])


# HTTP status per API error code.
HTTP_FOR = {api.ERR_TOKEN: 403, api.ERR_INVALID: 400, api.ERR_REFUSED: 409, api.ERR_NOT_FOUND: 404,
            api.ERR_UNAVAILABLE: 503}


class Backend(Protocol):
    """What the server needs from the daemon and the hub (``hub_backend.HubBackend`` in production)."""

    def bundle(self) -> Mapping:
        """A live ``report-data.v1`` bundle (``hub.report.bundle.build(mode="live")``)."""

    def strings(self, locale: str) -> Mapping:
        """The page catalog for *locale* (English fallback)."""

    def status(self) -> Mapping:
        """The daemon's ``jobs.v1`` status document."""

    def act(self, action: Mapping) -> Mapping:
        """Answer one checked action; raises ``ActionError`` when refused."""


@dataclass
class Request:
    """One HTTP request, already read.

    Fields:
        method: GET or POST.
        target: the request target (path and query).
        headers: header names in lowercase.
        body: the raw body (POST only).
    """

    method: str
    target: str
    headers: dict = field(default_factory=dict)
    body: bytes = b""


@dataclass
class Response:
    """One HTTP answer."""

    status: int
    body: bytes = b""
    content_type: str = JSON_TYPE
    headers: dict = field(default_factory=dict)


def _json(status: int, data: object) -> Response:
    """A JSON answer that is never cached (live data)."""
    return Response(status, (json.dumps(data, ensure_ascii=False) + "\n").encode("utf-8"),
                    headers={"Cache-Control": "no-store"})


def _error(status: int, kind: str, code: str, problems: list[str] | None = None,
           cause: dict | None = None) -> Response:
    """An error answer with the ``api`` envelope (*cause* only for an unexpected failure)."""
    return _json(status, api.error(kind, code, problems, cause))


class Session:
    """The session token and the one-time open codes."""

    def __init__(self, clock: _clock.Clock, token: str | None = None):
        """Make a fresh token unless a test passes one."""
        self.clock = clock
        self.token = token or secrets.token_urlsafe(32)
        self._codes: dict[str, datetime] = {}

    def check(self, value: str | None) -> bool:
        """Constant-time comparison with the token."""
        return bool(value) and hmac.compare_digest(value.encode("utf-8"), self.token.encode("utf-8"))

    def new_code(self) -> str:
        """A one-time code for ``/open``, valid for ``OPEN_CODE_SECONDS``."""
        code = secrets.token_urlsafe(24)
        self._codes[code] = self.clock.now() + timedelta(seconds=OPEN_CODE_SECONDS)
        return code

    def use_code(self, code: str | None) -> bool:
        """True once for a live code; the code is gone afterwards, used or expired."""
        expires = self._codes.pop(code or "", None)
        return expires is not None and self.clock.now() < expires


def _cookie_value(header: str | None) -> str | None:
    """The session cookie from a ``Cookie`` header, or None."""
    for part in (header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            return value
    return None


class App:
    """The request handler, independent of sockets."""

    def __init__(self, backend: Backend, session: Session, port: int, *, dashboard: Path = DASHBOARD,
                 on_error: Callable[[str, str, str, BaseException], None] | None = None):
        """*port* is the bound port, used by the Host check.

        *on_error(method, path, reference, exc)* records an unexpected failure (the service writes it to the
        daemon log and stderr); without it the failure still goes to Python logging.
        """
        self.backend = backend
        self.session = session
        self.port = port
        self.dashboard = Path(dashboard)
        self.on_error = on_error

    # ---- entry ---------------------------------------------------------

    def handle(self, req: Request) -> Response:
        """Answer *req*; never raises (an unexpected error is a 500 whose details are in the helper log)."""
        try:
            resp = self._route(req)
        except Exception as exc:  # noqa: BLE001 - the server must answer; details go to the helper log
            # Fix: the failure was swallowed with no log at all. It is recorded with the method, the path (no query:
            # /open carries a one-time code) and a short reference the answer repeats, never the token or the body.
            reference = secrets.token_hex(4)
            log = self._record_error(req, reference, exc)
            # The envelope carries a plain cause (what/why/todo, no traceback) so a screen can word it; the
            # traceback itself stays in the logs and is found by the reference.
            resp = _error(500, "", api.ERR_UNAVAILABLE,
                          [f"internal error (reference {reference}); the details are in the background helper's log"],
                          cause={"code": "helper_request_failed", "reference": reference, "log": log,
                                 "what": "The background helper could not finish this request.",
                                 "why": f"It hit an unexpected error ({type(exc).__name__}).",
                                 "todo": "Open the helper's log and look for the reference, then report it if it repeats."})
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Content-Security-Policy",
                                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        return resp

    def _record_error(self, req: Request, reference: str, exc: BaseException) -> str | None:
        """Write one unexpected failure to the helper's logs; the hub errors log path, or None when it could not be written.

        A failing logger never breaks the answer.
        """
        path = urlsplit(req.target).path
        # The shared errors log gets the traceback too, with the reference, so one place lists every crash.
        from hub import crash  # noqa: PLC0415 - loaded on use

        log = crash.append_log(f"helper request {req.method} {path} (reference {reference})", exc)
        try:
            if self.on_error is not None:
                self.on_error(req.method, path, reference, exc)
            else:
                from hub.keystore.redaction import format_exception  # noqa: PLC0415 - WS20 redaction
                _log.error("request %s %s failed (reference %s):\n%s", req.method, path, reference,
                           format_exception(exc))
        except Exception:  # noqa: BLE001 - the answer is still sent when the log cannot be written
            # Last resort: the helper's own logger failed, so the reference and error type go to stderr, which the
            # extension keeps as the helper's output (before, this was a bare pass and the failure left no trace).
            try:
                sys.stderr.write(f"helper request {req.method} {path} failed (reference {reference}): "
                                 f"{type(exc).__name__}; the helper log could not be written\n")
            except (OSError, ValueError):
                # No stderr either: nothing more can be done; the errors log above may still hold it.
                pass
        return log

    def _host_ok(self, host: str | None) -> bool:
        """True for this server's own loopback names (DNS rebinding defense)."""
        return host in (f"{LOOPBACK}:{self.port}", f"localhost:{self.port}")

    def _route(self, req: Request) -> Response:
        """Dispatch by method and path."""
        if not self._host_ok(req.headers.get("host")):
            return _error(421, "", api.ERR_TOKEN, ["wrong host"])
        if req.method not in ("GET", "POST"):
            return _error(405, "", api.ERR_INVALID, ["method not allowed"])
        parts = urlsplit(req.target)
        path, query = parts.path, parse_qs(parts.query)
        if path.startswith("/api/"):
            return self._api(req, path, query)
        if req.method != "GET":
            return _error(405, "", api.ERR_INVALID, ["method not allowed"])
        if path == "/open":
            return self._open(query)
        if path in ("/", "/index.html"):
            return self._page(req)
        return self._static(path)

    # ---- page and static files ----------------------------------------

    def _open(self, query: Mapping) -> Response:
        """Trade a one-time code for the session cookie, then go to the page."""
        if not self.session.use_code((query.get("code") or [None])[0]):
            return Response(403, self._message_page("expired"), HTML_TYPE, {"Cache-Control": "no-store"})
        cookie = f"{COOKIE}={self.session.token}; HttpOnly; SameSite=Strict; Path=/"
        return Response(303, b"", HTML_TYPE, {"Location": "/", "Set-Cookie": cookie, "Cache-Control": "no-store"})

    def _page(self, req: Request) -> Response:
        """The dashboard shell with the token, for a browser that holds the cookie."""
        if not self.session.check(_cookie_value(req.headers.get("cookie"))):
            return Response(403, self._message_page("expired"), HTML_TYPE, {"Cache-Control": "no-store"})
        text = (self.dashboard / "index.html").read_text(encoding="utf-8")
        nonce = secrets.token_urlsafe(16)
        script = (f'<script nonce="{nonce}">window.saropaSessionToken = '
                  f"{json.dumps(self.session.token)};</script>\n")
        # The token script runs before data.js so browserTransport sees it at boot.
        text = text.replace(_SCRIPT_ANCHOR, script + _SCRIPT_ANCHOR, 1)
        csp = (f"default-src 'self'; script-src 'self' 'nonce-{nonce}'; frame-ancestors 'none'; "
               "base-uri 'none'; form-action 'none'")
        return Response(200, text.encode("utf-8"), HTML_TYPE,
                        {"Cache-Control": "no-store", "Content-Security-Policy": csp})

    def _message_page(self, which: str) -> bytes:
        """A minimal page for an expired or missing session; text from the daemon catalog."""
        from hub.l10n import t  # noqa: PLC0415 - loaded only for this rare page
        title = html.escape(t(f"daemon.server.{which}.title"))
        body = html.escape(t(f"daemon.server.{which}.body"))
        return (f"<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>{title}</title></head>"
                f"<body><h1>{title}</h1><p>{body}</p></body></html>").encode("utf-8")

    def _static(self, path: str) -> Response:
        """A file from the dashboard folder, by allowlisted extension, never outside it."""
        rel = path.lstrip("/")
        target = (self.dashboard / rel).resolve()
        root = self.dashboard.resolve()
        kind = STATIC_TYPES.get(target.suffix.lower())
        # Outside the folder (.. or an absolute path), an unknown type or a missing file: 404.
        if kind is None or root not in target.parents or not target.is_file():
            return _error(404, "", api.ERR_NOT_FOUND, ["not found"])
        return Response(200, target.read_bytes(), kind, {"Cache-Control": "no-cache"})

    # ---- API -----------------------------------------------------------

    def _api(self, req: Request, path: str, query: Mapping) -> Response:
        """The ``/api/`` routes; every one needs the token."""
        if not self.session.check(req.headers.get(api.TOKEN_HEADER.lower())):
            return _error(403, "", api.ERR_TOKEN, ["missing or wrong session token"])
        if req.method == "GET" and path == "/api/status":
            return _json(200, self.backend.status())
        if req.method == "GET" and path == "/api/strings":
            return _json(200, self.backend.strings((query.get("locale") or [""])[0]))
        if req.method == "GET" and path.startswith("/api/view/"):
            return self._view(path[len("/api/view/"):], query)
        if req.method == "POST" and path == "/api/action":
            return self._action(req)
        # The CLI (holding the token from the session file) asks for a browser link.
        if req.method == "POST" and path == "/api/open_code":
            return _json(200, {"url": f"http://{LOOPBACK}:{self.port}/open?code={self.session.new_code()}"})
        return _error(404, "", api.ERR_NOT_FOUND, ["no such route"])

    def _view(self, name: str, query: Mapping) -> Response:
        """One view, resolved from the live bundle the same way ``data.js`` resolves the static one."""
        if name not in api.VIEWS:
            return _error(404, "", api.ERR_NOT_FOUND, [f"unknown view {name!r}"])
        params = {k: v[0] for k, v in query.items() if v}
        # The Logs views come from the log folders, not from the report bundle.
        if name in (api.VIEW_LOGS, api.VIEW_LOG):
            return self._logs_view(name, params)
        return _json(200, resolve_view(self.backend.bundle(), name, params))

    def _logs_view(self, name: str, params: Mapping) -> Response:
        """``logs`` (the listing) or ``log`` (one log's text by listing id, from a byte offset)."""
        reader = getattr(self.backend, "logs" if name == api.VIEW_LOGS else "log", None)
        # A backend without logs (an older or test backend) says so instead of failing.
        if reader is None:
            return _error(404, "", api.ERR_UNAVAILABLE, ["this helper does not list logs"])
        if name == api.VIEW_LOGS:
            return _json(200, reader())
        wanted = str(params.get("id") or "")
        try:
            offset = max(0, int(params.get("offset") or 0))
        except ValueError:
            return _error(400, "", api.ERR_INVALID, ["offset must be a whole number"])
        found = reader(wanted, offset)
        # An id the listing does not hold now (a path, a stale id, a guess) is never read.
        if found is None:
            return _error(404, "", api.ERR_NOT_FOUND, ["no log with that id; open the Logs page again"])
        return _json(200, found)

    def _unreadable(self, status: int, why: str) -> Response:
        """Refuse a request that could not be read, and say so in the helper log the screens point at.

        Fix: such a refusal was only answered, never logged, so the log held nothing about it.
        """
        _log.warning("request rejected: %s", why)
        return _error(status, "", api.ERR_INVALID, [why])

    def _action(self, req: Request) -> Response:
        """Check and dispatch one action; the answer body is the result itself (as data.js expects)."""
        # A JSON body only: a form post from another site cannot be JSON without a preflight.
        if not (req.headers.get("content-type") or "").startswith("application/json"):
            return _error(415, "", api.ERR_INVALID, ["content type must be application/json"])
        if len(req.body) > MAX_BODY:
            return _error(413, "", api.ERR_INVALID, ["body too large"])
        # The body arrives decoded whatever its framing (read_body), so there is nothing to check about it here.
        try:
            action = json.loads(req.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            # The size tells an empty request from a damaged one; the content itself is never repeated.
            return self._unreadable(400, f"the content of POST /api/action ({len(req.body)} bytes) is not valid JSON")
        kind = action.get("kind", "") if isinstance(action, Mapping) else ""
        problems = api.check_action(action)
        if problems:
            return _error(400, str(kind), api.ERR_INVALID, problems)
        try:
            result = self.backend.act(action)
        except ActionError as exc:
            return _error(HTTP_FOR.get(exc.code, 409), kind, exc.code, exc.problems)
        return _json(200, api.ok(kind, result)["result"])


def resolve_view(bundle: Mapping, name: str, params: Mapping) -> object:
    """Python twin of ``resolveView`` in ``dashboard/js/data.js`` (one shape for every transport)."""
    views = bundle.get("views") or {}
    # meta: what every page needs to choose its state.
    if name == "meta":
        return {"mode": bundle.get("mode"), "generated_at": bundle.get("generated_at"),
                "audit": bundle.get("audit"), "projects": list((views.get("projects") or {}).keys()),
                "languages": list((views.get("languages") or {}).keys())}
    if name == "project":
        return (views.get("projects") or {}).get(params.get("name"))
    if name == "language":
        return (views.get("languages") or {}).get(params.get("locale"))
    return views.get(name)


class BodyError(Exception):
    """A request body that cannot be read: the HTTP status to answer and the reason to show and log."""

    def __init__(self, status: int, why: str):
        """Keep the status and the reason; the reason never repeats the body."""
        super().__init__(why)
        self.status = status
        self.why = why


def _chunk_line(stream: BinaryIO) -> bytes:
    """One CRLF-ended line of the chunk framing, without the CRLF."""
    # The limit stops a sender that never ends a line from filling memory.
    line = stream.readline(MAX_CHUNK_LINE + 1)
    if len(line) > MAX_CHUNK_LINE:
        raise BodyError(400, "bad chunked body: a framing line is too long")
    # No CRLF at the end means the connection ended mid-line, or the sender used a bare newline.
    if not line.endswith(b"\r\n"):
        raise BodyError(400, "bad chunked body: a framing line does not end with CRLF")
    return line[:-2]


def read_chunked(stream: BinaryIO) -> bytes:
    """Decode a ``Transfer-Encoding: chunked`` body (RFC 9112 section 7.1), at most ``MAX_BODY`` bytes.

    Why: extension builds up to 0.6.6 send every POST this way (Node does when no Content-Length is set), and
    ``http.server`` does not decode it.
    """
    body = bytearray()
    while True:
        # A chunk starts with its size in hex; anything after ";" is an extension, which is ignored.
        size_text = _chunk_line(stream).split(b";", 1)[0].strip(b" \t")
        # int(x, 16) alone would also take "-1", "+1", "0x1" and "1_0".
        if not _HEX.fullmatch(size_text):
            raise BodyError(400, "bad chunked body: a chunk size is not a hexadecimal number")
        size = int(size_text, 16)
        # Size 0 is the last chunk.
        if size == 0:
            break
        # Same limit as Content-Length, checked before the chunk is read into memory.
        if len(body) + size > MAX_BODY:
            raise BodyError(413, "body too large")
        data = stream.read(size)
        # A short read means the sender stopped early; a partial action must not run.
        if len(data) != size:
            raise BodyError(400, "bad chunked body: it ended inside a chunk")
        # The CRLF after the data proves the announced size was right.
        if stream.read(2) != b"\r\n":
            raise BodyError(400, "bad chunked body: a chunk is not followed by CRLF")
        body += data
    # Optional trailer headers end with an empty line; they are read and dropped, and their number is bounded.
    for _ in range(MAX_TRAILERS + 1):
        if not _chunk_line(stream):
            return bytes(body)
    raise BodyError(400, "bad chunked body: too many trailer lines")


def read_body(headers: Mapping, stream: BinaryIO) -> bytes:
    """The request body by its framing: chunked, or ``Content-Length`` bytes, or none.

    *headers* is looked up by the names ``Content-Length`` and ``Transfer-Encoding`` (the handler's own
    headers object ignores case).
    """
    coding = (headers.get("Transfer-Encoding") or "").strip().lower()
    # No Transfer-Encoding: the length header says how much to read.
    if not coding:
        length = int(headers.get("Content-Length") or 0)
        # A negative length would reach stream.read(-1), which reads until the peer closes: refused as malformed.
        if length < 0:
            raise BodyError(400, "Content-Length must not be negative")
        # Refuse before reading: a huge body is never pulled into memory.
        if length > MAX_BODY:
            raise BodyError(413, "body too large")
        return stream.read(length) if length else b""
    # Only plain chunked is decoded; a compressed coding would reach the JSON reader as garbage.
    if coding != "chunked":
        raise BodyError(501, "the only transfer encoding this helper reads is chunked")
    # Two framings that can disagree are the classic request smuggling input, so the request is refused.
    if headers.get("Content-Length") is not None:
        raise BodyError(400, "a request must not have both Content-Length and Transfer-Encoding")
    return read_chunked(stream)


class _Handler(BaseHTTPRequestHandler):
    """Reads one request, hands it to ``App.handle``, writes the answer."""

    server_version = "saropa-translate"
    sys_version = ""

    def _serve(self) -> None:
        """Common path for GET and POST."""
        # Fix ("body is not JSON"): only Content-Length bytes were read, so a chunked body arrived empty.
        # Host and token are still checked by App.handle, the same for both framings.
        try:
            body = read_body(self.headers, self.rfile)
        except BodyError as exc:
            # An unreadable body never reaches the app; the reason goes to the caller and the helper log.
            _log.warning("request rejected: %s", exc.why)
            resp = _error(exc.status, "", api.ERR_INVALID, [exc.why])
        except ValueError:
            # A Content-Length that is not a number (or a chunk size that is not hex) raised outside BodyError and
            # left the connection with no answer at all; it is a malformed request, so it is answered and logged.
            _log.warning("request rejected: unreadable Content-Length or chunk size")
            resp = _error(400, "", api.ERR_INVALID, ["the request's length header is not a number"])
        else:
            req = Request(self.command, self.path, {k.lower(): v for k, v in self.headers.items()}, body)
            resp = self.server.app.handle(req)
        # Fix: a dashboard tab closed or reloaded mid-response aborts the socket (WinError 10053 on Windows), and the
        # write in end_headers/wfile.write raised out of the handler thread, so socketserver printed a full
        # traceback to the helper log for a harmless event. The peer is gone, so there is nobody to answer: the
        # response is dropped with one short debug line and the server thread carries on.
        try:
            self.send_response(resp.status)
            self.send_header("Content-Type", resp.content_type)
            self.send_header("Content-Length", str(len(resp.body)))
            for name, value in resp.headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(resp.body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError) as exc:
            _log.debug("client disconnected before the response was written (%s %s): %s", self.command, self.path, exc)

    do_GET = _serve
    do_POST = _serve

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - stdlib signature
        """Silence the stdlib access log; the daemon logs through logs.py (task 7)."""
        return


class LiveServer(ThreadingHTTPServer):
    """The HTTP shell. Loopback only: the constructor takes no address."""

    daemon_threads = True

    def __init__(self, make_app: Callable[[int], App], port: int = DEFAULT_PORT):
        """Bind ``LOOPBACK:port`` and build the app once the real port is known."""
        super().__init__((LOOPBACK, port), _Handler)
        self.app = make_app(self.server_address[1])

    def server_bind(self) -> None:
        """Bind, then refuse anything that is not a loopback address."""
        super().server_bind()
        host = self.socket.getsockname()[0]
        # Defense in depth: even a patched constant cannot expose the server.
        if not ip_address(host).is_loopback:
            self.socket.close()
            raise OSError(f"refusing to serve on non-loopback address {host}")


def session_file_data(port: int, session: Session, now: datetime) -> dict:
    """What the session file holds for the extension: where to connect and the token."""
    return {"schema": "daemon-session.v1", "url": f"http://{LOOPBACK}:{port}", "port": port,
            "token": session.token, "started_at": _clock.stamp(now)}
