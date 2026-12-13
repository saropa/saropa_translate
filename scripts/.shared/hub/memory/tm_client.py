"""Python client of the translation memory service ``saropa_tm`` (WS12 task 1, hub plan 7.2).

API version 1, frozen by task 1; the proposal the Dart service implements
is ``tm/API.md``. Five calls from the plan, plus ``health``:

* ``lookup(source_sha256, context_key, locale, project=..., share=...)``:
  the reusable exact hit (plan 7.4 rule 1) and the value hashes marked
  ``bad`` for that source and locale (rule 5);
* ``put(PutRequest)``: one validated value; the Python validators run
  before this call (plan 7.2), the service re-checks status and the
  placeholder signature;
* ``mark_bad(id, reason, actor=...)``: plan 7.5; returns how many usages
  hold that value, which the fix propagation turns into change sets;
* ``usages(source_id)``: every project, file and key using a source string;
* ``export(out_dir)``: JSONL per locale into the export repository (D20).

Transport (proposal, plan 7.2 option A): JSON over HTTP on ``127.0.0.1``,
one ``POST /v1/<call>`` per call, with a per-start token in the
``X-Saropa-TM-Token`` header. The service writes its port and token to
``tm.service.json`` in the hub folder; ``connect`` reads it. Every call
goes through the ``Transport`` protocol, so a named pipe, or a direct
SQLite writer if the owner decides D19 differently, replaces only the
transport, never the callers.

Failures are loud (invariant 3): no service, a refused call or a malformed
answer raises a ``TmError`` subclass. There is no silent fallback to "no
hit", because that would re-translate strings that have a reviewed value.

Read-only readers (plan 7.2 B-ro): ``open_readonly`` opens the database
file with ``mode=ro`` and refuses a ``PRAGMA user_version`` the reader was
not built for. Audits, reports and the dashboard read this way.
"""
from __future__ import annotations

import http.client
import json
import re
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol

from hub.project_config._io import JsonFileError, read_object

from . import tm_settings
from ._common import value_hash

API_VERSION = 1
SERVICE_FILE = "tm.service.json"
SERVICE_SCHEMA = "tm-service.v1"
TOKEN_HEADER = "X-Saropa-TM-Token"
LOOPBACK = "127.0.0.1"
# level_event was added 2026-12-13 (tm/API.md, additive to version 1); HttpTransport refuses any other name.
CALLS = ("health", "lookup", "put", "mark_bad", "usages", "export", "level_event")
# Statuses of plan 7.3. ``bad`` is set only by mark_bad and ``parked`` only by
# the service's corruption handling, so put accepts the other four.
STATUSES = ("machine", "validated", "reviewed", "manual", "bad", "parked")
PUT_STATUSES = ("machine", "validated", "reviewed", "manual")
# Exact hits reuse only these (plan 7.4 rule 1); a hit with another status is a protocol error.
REUSABLE = ("validated", "reviewed", "manual")
# Schema versions (``PRAGMA user_version``) this reader understands. Task 2
# (Dart, Drift, ``tm/lib/src/schema.dart``) created version 1; task 7 added
# version 2 (``translations.level`` and the C12 history columns on
# ``events``), which only adds columns, so a reader of version 1 columns
# reads version 2 unchanged. A later migration adds its number here together
# with the reader change it needs.
READER_SCHEMA_VERSIONS = (1, 2)
DEFAULT_TIMEOUT = 10.0
# Largest answer read (usages of one common string across every project fit far below this).
MAX_RESPONSE = 32 * 1024 * 1024
_HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MIN_TOKEN = 32


class TmError(RuntimeError):
    """Base of every translation memory failure."""


class TmUnavailable(TmError):
    """The service is not running, cannot be reached, or speaks another API version."""


class TmRefused(TmError):
    """The service answered and refused the call; ``code`` says why (see ``tm/API.md``)."""

    def __init__(self, code: str, message: str):
        """Keep the machine-readable code next to the message."""
        super().__init__(f"{code}: {message}")
        self.code = code


class TmProtocolError(TmError):
    """The answer does not follow API version 1."""


class TmSchemaMismatch(TmError):
    """A read-only reader found a schema version it was not built for."""


class TmBadRequest(TmError, ValueError):
    """The caller passed a value the API refuses; raised before anything is sent."""


# ----- records ------------------------------------------------------------


@dataclass(frozen=True)
class TmEntry:
    """One translation row as the API returns it (plan 7.3 ``translations``, main columns)."""

    id: str
    source_id: str
    context_key: str
    locale: str
    value: str
    value_sha256: str
    status: str
    project: str
    engine: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    validator_version: str | None = None
    level: str | None = None


@dataclass(frozen=True)
class Lookup:
    """Answer to ``lookup``: the reusable hit (or None) and the hashes of values marked bad."""

    hit: TmEntry | None
    bad_value_hashes: tuple[str, ...] = ()

    def is_bad(self, value: str) -> bool:
        """True when *value* equals a value marked bad for this source and locale (plan 7.4 rule 5)."""
        return value_hash(value) in self.bad_value_hashes


@dataclass(frozen=True)
class PutRequest:
    """One value to store. The Python validators have passed it before this call (plan 7.2)."""

    source_text: str
    context_key: str
    locale: str
    value: str
    status: str
    project: str
    resource: str
    key: str
    validator_version: str
    actor: str
    engine: str | None = None
    model: str | None = None
    model_digest: str | None = None
    prompt_version: str | None = None
    placeholder_mode: str | None = None
    level: str | None = None


@dataclass(frozen=True)
class PutResult:
    """Answer to ``put``: the row id, whether a row was created, and the row it replaced."""

    id: str
    created: bool
    supersedes_id: str | None = None


@dataclass(frozen=True)
class MarkBadResult:
    """Answer to ``mark_bad``: the row and how many usages hold its value now (plan 7.5)."""

    id: str
    affected_usages: int


@dataclass(frozen=True)
class Usage:
    """One project, file and key that uses a source string (plan 7.3 ``usages``)."""

    project: str
    resource: str
    key: str
    context_key: str
    active: bool
    locale_values: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ExportResult:
    """Answer to ``export``: files written (relative to the folder) and rows exported."""

    files: tuple[str, ...]
    rows: int


@dataclass(frozen=True)
class LevelEventResult:
    """Answer to ``level_event``: the record id, and whether it was new to the memory."""

    id: str
    created: bool


@dataclass(frozen=True)
class Health:
    """Answer to ``health``: versions and the state of the database file."""

    api: int
    service_version: str
    schema_version: int
    database_state: str
    writes_allowed: bool


# ----- transport ------------------------------------------------------------


class Transport(Protocol):
    """One request and its answer: ``call("lookup", {...})`` returns the ``result`` object."""

    def call(self, name: str, payload: dict) -> dict:
        """Send one call; raise TmError subclasses on failure."""


def unwrap(status: int, body: bytes) -> dict:
    """The ``result`` of an API version 1 envelope, or the matching TmError.

    Envelope: ``{"ok": true, "result": {...}}`` or
    ``{"ok": false, "error": {"code": "...", "message": "..."}}``.
    Shared by every transport so they cannot disagree on errors.
    """
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TmProtocolError(f"answer is not JSON (HTTP {status})") from exc
    if not isinstance(data, dict) or not isinstance(data.get("ok"), bool):
        raise TmProtocolError(f"answer has no ok flag (HTTP {status})")
    if data["ok"]:
        result = data.get("result")
        # A success with an error status or no result object breaks the envelope.
        if status != 200 or not isinstance(result, dict):
            raise TmProtocolError(f"success answer needs HTTP 200 and a result object (HTTP {status})")
        return result
    error = data.get("error")
    if not isinstance(error, dict) or not isinstance(error.get("code"), str):
        raise TmProtocolError(f"error answer has no error code (HTTP {status})")
    raise TmRefused(error["code"], str(error.get("message", "")))


ConnectionFactory = Callable[..., http.client.HTTPConnection]


class HttpTransport:
    """Loopback HTTP: ``POST http://127.0.0.1:<port>/v1/<call>`` with the token header.

    *connection_factory* is ``http.client.HTTPConnection`` in use and a fake
    in tests (hub tests block sockets). The token never appears in an error.
    """

    def __init__(self, port: int, token: str, *, timeout: float = DEFAULT_TIMEOUT,
                 connection_factory: ConnectionFactory | None = None):
        """Check the port and token once, so every call can trust them."""
        if isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536:
            raise TmBadRequest("port must be a whole number from 1 to 65535")
        if not isinstance(token, str) or len(token) < MIN_TOKEN:
            raise TmBadRequest(f"token must be text of at least {MIN_TOKEN} characters")
        self.port = port
        self._token = token
        self.timeout = timeout
        self._factory = connection_factory or http.client.HTTPConnection

    def __repr__(self) -> str:
        """Without the token, so a logged transport leaks nothing."""
        return f"HttpTransport(port={self.port})"

    def call(self, name: str, payload: dict) -> dict:
        """One POST; connection failures become TmUnavailable."""
        if name not in CALLS:
            raise TmBadRequest(f"unknown call {name!r}; known: {', '.join(CALLS)}")
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        # Host names the loopback address and port, which the service checks (DNS rebinding).
        headers = {"Content-Type": "application/json; charset=utf-8", "Host": f"{LOOPBACK}:{self.port}",
                   "Accept": "application/json", TOKEN_HEADER: self._token}
        conn = self._factory(LOOPBACK, self.port, timeout=self.timeout)
        try:
            conn.request("POST", f"/v{API_VERSION}/{name}", body=body, headers=headers)
            response = conn.getresponse()
            data = response.read(MAX_RESPONSE + 1)
            status = response.status
        except (OSError, http.client.HTTPException) as exc:
            # Not running or crashed mid-call: say so; the token is not in exc.
            raise TmUnavailable(f"translation memory service on {LOOPBACK}:{self.port} cannot be reached: "
                                f"{type(exc).__name__}") from exc
        finally:
            conn.close()
        if len(data) > MAX_RESPONSE:
            raise TmProtocolError(f"answer is larger than {MAX_RESPONSE} bytes")
        return unwrap(status, data)


def service_file(root: Path) -> Path:
    """``<hub folder>/tm.service.json``, written by the service at start, removed at stop."""
    return Path(root) / SERVICE_FILE


def connect(root: Path | None = None, *, timeout: float = DEFAULT_TIMEOUT,
            connection_factory: ConnectionFactory | None = None) -> TmClient:
    """A client for the service recorded in the hub folder *root* (default: ``hub.settings.hub_root()``)."""
    from hub.settings import paths as _paths  # noqa: PLC0415  (hub.settings imports this package lazily)
    base = _paths.hub_root(root)
    try:
        data = read_object(service_file(base), label=SERVICE_FILE)
    except JsonFileError as exc:
        raise TmUnavailable(str(exc)) from exc
    # No file: the service is not running (it writes the file once it listens).
    if data is None:
        raise TmUnavailable("the translation memory service is not running (no tm.service.json); "
                            "start it with: saropa_tm serve")
    if data.get("schema") != SERVICE_SCHEMA:
        raise TmUnavailable(f"{SERVICE_FILE}: schema must be {SERVICE_SCHEMA!r}")
    if data.get("api") != API_VERSION:
        raise TmUnavailable(f"{SERVICE_FILE}: service speaks API {data.get('api')!r}, this client "
                            f"speaks {API_VERSION}")
    try:
        transport = HttpTransport(data.get("port"), data.get("token"), timeout=timeout,
                                  connection_factory=connection_factory)
    except TmBadRequest as exc:
        raise TmUnavailable(f"{SERVICE_FILE}: {exc}") from exc
    return TmClient(transport)


# ----- answer parsing ------------------------------------------------------


def _text(data: Mapping, name: str, *, optional: bool = False) -> str | None:
    """A text field of an answer."""
    value = data.get(name)
    if value is None and optional:
        return None
    if not isinstance(value, str):
        raise TmProtocolError(f"{name}: expected text")
    return value


def _entry(data: object) -> TmEntry:
    """A translation row from an answer, with its status and hash checked."""
    if not isinstance(data, dict):
        raise TmProtocolError("entry: expected an object")
    entry = TmEntry(
        id=_text(data, "id"), source_id=_text(data, "source_id"), context_key=_text(data, "context_key"),
        locale=_text(data, "locale"), value=_text(data, "value"), value_sha256=_text(data, "value_sha256"),
        status=_text(data, "status"), project=_text(data, "project"),
        engine=_text(data, "engine", optional=True), model=_text(data, "model", optional=True),
        prompt_version=_text(data, "prompt_version", optional=True),
        validator_version=_text(data, "validator_version", optional=True),
        level=_text(data, "level", optional=True))
    if entry.status not in STATUSES:
        raise TmProtocolError(f"entry {entry.id}: unknown status {entry.status!r}")
    # The hash travels with the value so a transport that alters text is caught here.
    if value_hash(entry.value) != entry.value_sha256:
        raise TmProtocolError(f"entry {entry.id}: value does not match value_sha256")
    return entry


def _count(data: Mapping, name: str) -> int:
    """A non-negative whole number of an answer."""
    value = data.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise TmProtocolError(f"{name}: expected a whole number of at least 0")
    return value


# ----- the client ------------------------------------------------------------


def source_hash(text: str) -> str:
    """The ``source_sha256`` of a US English source string: ``sha256:<hex>`` of its exact UTF-8 bytes."""
    return value_hash(text)


def _check_hash(value: object, name: str) -> None:
    """Refuse anything but ``sha256:<64 lowercase hex>``."""
    if not isinstance(value, str) or not _HASH.match(value):
        raise TmBadRequest(f"{name}: must be sha256:<64 lowercase hex digits>")


def _check_id(value: object, name: str) -> None:
    """Row ids are short opaque tokens."""
    if not isinstance(value, str) or not _ID.match(value):
        raise TmBadRequest(f"{name}: must be an id of letters, digits, '_' or '-'")


def _check_text(value: object, name: str) -> None:
    """Required non-empty text."""
    if not isinstance(value, str) or not value.strip():
        raise TmBadRequest(f"{name}: required text")


def _check_locale(value: object) -> None:
    """A target locale tag; US English is the source and never stored as a translation."""
    if not isinstance(value, str) or not tm_settings.LOCALE_TAG.match(value):
        raise TmBadRequest(f"locale: {value!r} is not a locale tag such as 'de' or 'pt-BR'")
    if value.lower() == "en":
        raise TmBadRequest("locale: 'en' is the US English source, not a target")


class TmClient:
    """The five calls of hub plan 7.2 plus ``health``, over any ``Transport``."""

    def __init__(self, transport: Transport):
        """Wrap *transport* (``HttpTransport`` in use, a fake service in tests)."""
        self.transport = transport

    def health(self) -> Health:
        """Versions and database state; refuses an API version other than this client's."""
        data = self.transport.call("health", {})
        api = data.get("api")
        if api != API_VERSION:
            raise TmUnavailable(f"service speaks API {api!r}, this client speaks {API_VERSION}")
        writes = data.get("writes_allowed")
        if not isinstance(writes, bool):
            raise TmProtocolError("writes_allowed: expected true or false")
        return Health(api=api, service_version=_text(data, "service_version"),
                      schema_version=_count(data, "schema_version"),
                      database_state=_text(data, "database_state"), writes_allowed=writes)

    def lookup(self, source_sha256: str, context_key: str, locale: str, *, project: str,
               share: str = tm_settings.SHARE_EXACT) -> Lookup:
        """The reusable exact hit for one source, context and locale (plan 7.4 rules 1, 5, 6).

        *project* is the asking project and *share* its reuse mode for this
        locale (``tm_settings.reuse_mode``): with ``off`` only that project's
        own rows can hit. The service filters; the client checks the answer.
        """
        _check_hash(source_sha256, "source_sha256")
        _check_text(context_key, "context_key")
        _check_locale(locale)
        _check_text(project, "project")
        if share not in tm_settings.SHARE_MODES:
            raise TmBadRequest(f"share: must be one of {', '.join(tm_settings.SHARE_MODES)}")
        data = self.transport.call("lookup", {"source_sha256": source_sha256, "context_key": context_key,
                                              "locale": locale, "project": project, "share": share})
        raw_hit = data.get("hit")
        hit = None if raw_hit is None else _entry(raw_hit)
        if hit is not None:
            # Defense in depth: a hit that breaks the reuse rules is never used.
            if hit.status not in REUSABLE:
                raise TmProtocolError(f"hit {hit.id}: status {hit.status!r} is not reusable")
            if hit.locale != locale or hit.context_key != context_key:
                raise TmProtocolError(f"hit {hit.id}: answers another locale or context")
            if share == tm_settings.SHARE_OFF and hit.project != project:
                raise TmProtocolError(f"hit {hit.id}: comes from another project while sharing is off")
        bad = data.get("bad_value_hashes", [])
        if not isinstance(bad, list) or not all(isinstance(h, str) and _HASH.match(h) for h in bad):
            raise TmProtocolError("bad_value_hashes: expected a list of sha256 hashes")
        # A value marked bad can never be the hit (plan 7.4 rule 5).
        if hit is not None and hit.value_sha256 in bad:
            raise TmProtocolError(f"hit {hit.id}: its value is marked bad")
        return Lookup(hit, tuple(bad))

    def put(self, request: PutRequest) -> PutResult:
        """Store one validated value; the same value again creates nothing (idempotent by value hash)."""
        if not isinstance(request, PutRequest):
            raise TmBadRequest("put takes a PutRequest")
        for name in ("source_text", "context_key", "value", "project", "resource", "key",
                     "validator_version", "actor"):
            _check_text(getattr(request, name), name)
        _check_locale(request.locale)
        # bad goes through mark_bad (with a reason); parked is the service's own state.
        if request.status not in PUT_STATUSES:
            raise TmBadRequest(f"status: must be one of {', '.join(PUT_STATUSES)}")
        payload = asdict(request)
        # Both hashes travel with the text so the service can check them (plan 7.2 schema guard).
        payload["source_sha256"] = source_hash(request.source_text)
        payload["value_sha256"] = value_hash(request.value)
        data = self.transport.call("put", payload)
        created = data.get("created")
        if not isinstance(created, bool):
            raise TmProtocolError("created: expected true or false")
        supersedes = _text(data, "supersedes_id", optional=True)
        return PutResult(id=_text(data, "id"), created=created, supersedes_id=supersedes)

    def mark_bad(self, entry_id: str, reason: str, *, actor: str) -> MarkBadResult:
        """Mark one row bad (plan 7.5); *actor* is a role or reviewer label, never a user's real name."""
        _check_id(entry_id, "id")
        _check_text(reason, "reason")
        _check_text(actor, "actor")
        data = self.transport.call("mark_bad", {"id": entry_id, "reason": reason, "actor": actor})
        return MarkBadResult(id=_text(data, "id"), affected_usages=_count(data, "affected_usages"))

    def usages(self, source_id: str) -> list[Usage]:
        """Every project, file and key that uses *source_id*."""
        _check_id(source_id, "source_id")
        data = self.transport.call("usages", {"source_id": source_id})
        rows = data.get("usages")
        if not isinstance(rows, list):
            raise TmProtocolError("usages: expected a list")
        out: list[Usage] = []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("active"), bool):
                raise TmProtocolError("usage: expected an object with an active flag")
            values = row.get("locale_values", {})
            if not isinstance(values, dict):
                raise TmProtocolError("usage.locale_values: expected an object")
            out.append(Usage(project=_text(row, "project"), resource=_text(row, "resource"),
                             key=_text(row, "key"), context_key=_text(row, "context_key"),
                             active=row["active"], locale_values=dict(values)))
        return out

    def export(self, out_dir: Path | str) -> ExportResult:
        """Write the JSONL export (plan 7.6) into *out_dir*, an absolute folder outside the hub repository."""
        text = str(out_dir)
        if not tm_settings._is_absolute(text):
            raise TmBadRequest("out_dir: must be an absolute folder")
        if Path(text).is_absolute() and tm_settings._inside(Path(text), tm_settings.HUB_REPO):
            raise TmBadRequest("out_dir: must be outside the hub repository (plan 7.6)")
        data = self.transport.call("export", {"out_dir": text})
        files = data.get("files")
        if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
            raise TmProtocolError("files: expected a list of relative file names")
        for name in files:
            # The answer names files inside out_dir; anything else is a broken service.
            if Path(name).is_absolute() or ".." in Path(name).parts or tm_settings._is_absolute(name):
                raise TmProtocolError(f"files: {name!r} is not a relative name inside out_dir")
        return ExportResult(files=tuple(files), rows=_count(data, "rows"))


    def level_event(self, project: str, record: Mapping) -> LevelEventResult:
        """Store one C12 level record (``levels.v1``, as ``LevelStore`` writes it) in the memory's events.

        Additive to API version 1 (tm/API.md ``level_event``). The same record
        id again stores nothing (``created`` False), so a queued record sent
        twice is harmless.
        """
        _check_text(project, "project")
        if not isinstance(record, Mapping) or not isinstance(record.get("id"), str):
            raise TmBadRequest("record: a levels.v1 record with an id")
        data = self.transport.call("level_event", {"project": project, "record": dict(record)})
        created = data.get("created")
        if not isinstance(created, bool):
            raise TmProtocolError("created: expected true or false")
        return LevelEventResult(id=_text(data, "id"), created=created)

# ----- read-only readers (plan 7.2 B-ro) -----------------------------------


def open_readonly(path: Path | str, supported: tuple[int, ...] = READER_SCHEMA_VERSIONS) -> sqlite3.Connection:
    """Open the database read-only and check its schema version; the caller closes the connection.

    Refuses (TmUnavailable) a missing file or one that is not SQLite, so a
    reader can never create an empty database, and refuses
    (TmSchemaMismatch) a ``PRAGMA user_version`` outside *supported*.
    """
    file = Path(path)
    # sqlite3.connect would create a missing file without mode=ro; check first anyway.
    if not file.is_file():
        raise TmUnavailable(f"{file.name}: no translation memory database at the configured location")
    if not tm_settings.is_sqlite(file):
        raise TmUnavailable(f"{file.name}: not a SQLite database")
    conn = sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro", uri=True)
    try:
        # Belt and braces: even a statement that slips through cannot write.
        conn.execute("PRAGMA query_only = ON")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError as exc:
        conn.close()
        raise TmUnavailable(f"{file.name}: cannot be read: {exc}") from exc
    if version not in supported:
        conn.close()
        raise TmSchemaMismatch(f"{file.name}: schema version {version}; this reader supports "
                               f"{', '.join(str(v) for v in supported)}")
    return conn
