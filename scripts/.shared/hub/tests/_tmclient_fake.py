"""In-memory fake of the translation memory service, API version 1 (WS12 task 1).

Why a fake: the real service is Dart (tasks 2 and 3, LOCAL) and hub tests
may not open sockets. ``FakeTmService.handle`` answers one call with the
HTTP status and envelope bytes that ``tm/API.md`` specifies, so the client's
envelope parsing is exercised exactly as against the real service.
``FakeConnection`` stands in for ``http.client.HTTPConnection`` and checks
what ``HttpTransport`` sends (method, path, Host, token header).

The fake keeps the plan 7.3 and 7.4 rules that the client depends on: one
current non-bad row per (source, context, locale); a reviewed or manual row
is never replaced by a machine value; bad rows are never a hit; sharing
``off`` limits hits to the asking project's own rows. It is a test double,
not a specification: ``tm/API.md`` is the specification.
"""
from __future__ import annotations

import hashlib
import json

PROTECTED = ("reviewed", "manual")
REUSABLE = ("validated", "reviewed", "manual")
WRITABLE = ("machine", "validated", "reviewed", "manual")
# A fixed per-start token for the fake (the real one is secrets.token_urlsafe(32)).
FAKE_TOKEN = "fake-tm-token-0123456789abcdefghijklmnop"


def sha(text: str) -> str:
    """``sha256:<hex>`` of UTF-8 text, the API's hash form."""
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def ok(result: dict) -> tuple[int, bytes]:
    """A success envelope."""
    return 200, json.dumps({"ok": True, "result": result}).encode("utf-8")


def fail(status: int, code: str, message: str) -> tuple[int, bytes]:
    """An error envelope."""
    return status, json.dumps({"ok": False, "error": {"code": code, "message": message}}).encode("utf-8")


class FakeTmService:
    """The service's behavior over dicts; ``calls`` records every call name and payload."""

    def __init__(self):
        """Empty memory."""
        self.sources: dict[str, str] = {}      # source_sha256 -> source id
        self.rows: list[dict] = []
        self.usages: list[dict] = []
        self.calls: list[tuple[str, dict]] = []
        self.override: dict[str, tuple[int, bytes]] = {}
        # level_event records by id (the service stores each id once).
        self.level_events: dict[str, dict] = {}

    def call(self, name: str, payload: dict) -> dict:
        """The Transport interface: answer through the real envelope parser."""
        from hub.memory import tm_client  # noqa: PLC0415  (after _hub_env put hub on sys.path)
        return tm_client.unwrap(*self.handle(name, payload))

    def handle(self, name: str, payload: dict) -> tuple[int, bytes]:
        """``(HTTP status, body)`` for one call; ``override`` replaces an answer (malformed-answer tests)."""
        self.calls.append((name, json.loads(json.dumps(payload))))
        if name in self.override:
            return self.override[name]
        method = getattr(self, f"_{name}", None)
        if method is None:
            return fail(404, "unknown_call", name)
        return method(payload)

    # ----- calls ---------------------------------------------------------

    def _health(self, payload: dict) -> tuple[int, bytes]:
        """Versions and a ready database."""
        return ok({"api": 1, "service_version": "fake-1", "schema_version": 1, "database_state": "ready",
                   "writes_allowed": True})

    def _current(self, source_id: str, context_key: str, locale: str) -> dict | None:
        """The current non-bad row of one (source, context, locale)."""
        for row in reversed(self.rows):
            if (row["source_id"], row["context_key"], row["locale"]) == (source_id, context_key, locale) \
                    and row["status"] != "bad" and not row.get("superseded"):
                return row
        return None

    def _lookup(self, p: dict) -> tuple[int, bytes]:
        """Exact hit and bad hashes."""
        source_id = self.sources.get(p["source_sha256"])
        if source_id is None:
            return ok({"hit": None, "bad_value_hashes": []})
        bad = sorted({r["value_sha256"] for r in self.rows if r["source_id"] == source_id
                      and r["locale"] == p["locale"] and r["status"] == "bad"})
        row = self._current(source_id, p["context_key"], p["locale"])
        hit = None
        if row is not None and row["status"] in REUSABLE and (p["share"] == "exact" or row["project"] == p["project"]):
            hit = self._public(row)
        return ok({"hit": hit, "bad_value_hashes": bad})

    def _put(self, p: dict) -> tuple[int, bytes]:
        """Store one value with the service-side checks of tm/API.md."""
        if sha(p["source_text"]) != p["source_sha256"] or sha(p["value"]) != p["value_sha256"]:
            return fail(400, "hash_mismatch", "a hash does not match its text")
        if p["status"] not in WRITABLE:
            return fail(400, "bad_status", p["status"])
        source_id = self.sources.setdefault(p["source_sha256"], f"s{len(self.sources) + 1}")
        bad = {r["value_sha256"] for r in self.rows if r["source_id"] == source_id and r["locale"] == p["locale"]
               and r["status"] == "bad"}
        if p["value_sha256"] in bad:
            return fail(409, "value_marked_bad", "this value is marked bad for this source and locale")
        self._use(source_id, p)
        current = self._current(source_id, p["context_key"], p["locale"])
        if current is not None and current["value_sha256"] == p["value_sha256"]:
            return ok({"id": current["id"], "created": False, "supersedes_id": None})
        if current is not None and current["status"] in PROTECTED and p["status"] not in PROTECTED:
            return fail(409, "protected", f"row {current['id']} is {current['status']}")
        row = {"id": f"t{len(self.rows) + 1}", "source_id": source_id, "context_key": p["context_key"],
               "locale": p["locale"], "value": p["value"], "value_sha256": p["value_sha256"],
               "status": p["status"], "project": p["project"], "engine": p.get("engine"),
               "model": p.get("model"), "prompt_version": p.get("prompt_version"),
               "validator_version": p["validator_version"], "level": p.get("level")}
        if current is not None:
            current["superseded"] = True
        self.rows.append(row)
        return ok({"id": row["id"], "created": True, "supersedes_id": current["id"] if current else None})

    def _use(self, source_id: str, p: dict) -> None:
        """Record or refresh the usage of (project, resource, key)."""
        for usage in self.usages:
            if (usage["project"], usage["resource"], usage["key"]) == (p["project"], p["resource"], p["key"]):
                usage["locale_values"][p["locale"]] = p["value_sha256"]
                return
        self.usages.append({"source_id": source_id, "project": p["project"], "resource": p["resource"],
                            "key": p["key"], "context_key": p["context_key"], "active": True,
                            "locale_values": {p["locale"]: p["value_sha256"]}})

    def _mark_bad(self, p: dict) -> tuple[int, bytes]:
        """Mark a row bad and count usages still holding its value."""
        for row in self.rows:
            if row["id"] == p["id"]:
                row["status"] = "bad"
                affected = sum(1 for u in self.usages if u["source_id"] == row["source_id"]
                               and u["locale_values"].get(row["locale"]) == row["value_sha256"])
                return ok({"id": row["id"], "affected_usages": affected})
        return fail(404, "not_found", p["id"])

    def _usages(self, p: dict) -> tuple[int, bytes]:
        """Usages of one source id."""
        rows = [{k: v for k, v in u.items() if k != "source_id"} for u in self.usages
                if u["source_id"] == p["source_id"]]
        return ok({"usages": rows})

    def _export(self, p: dict) -> tuple[int, bytes]:
        """Names the files the real service would write; writes nothing."""
        locales = sorted({r["locale"] for r in self.rows})
        return ok({"files": [f"{loc}.jsonl" for loc in locales], "rows": len(self.rows)})

    def _level_event(self, p: dict) -> tuple[int, bytes]:
        """Store one level record once by id (the real service also checks the levels.v1 shape)."""
        record = p.get("record")
        if not isinstance(record, dict) or record.get("schema") != "levels.v1" or not p.get("project"):
            return fail(400, "bad_request", "record must be a levels.v1 object and project named")
        created = record["id"] not in self.level_events
        self.level_events.setdefault(record["id"], {"project": p["project"], **record})
        return ok({"id": record["id"], "created": created})

    @staticmethod
    def _public(row: dict) -> dict:
        """A row as the API returns it (internal flags removed)."""
        return {k: v for k, v in row.items() if k != "superseded"}


class _Response:
    """What ``HTTPConnection.getresponse`` returns, reduced to what the client reads."""

    def __init__(self, status: int, body: bytes):
        """Keep the status and body."""
        self.status = status
        self._body = body

    def read(self, amount: int | None = None) -> bytes:
        """The body, up to *amount* bytes."""
        return self._body if amount is None else self._body[:amount]


class FakeConnection:
    """Stands in for ``http.client.HTTPConnection``; routes to a fake service like the real server would.

    Checks the server-side rules of tm/API.md: POST only, ``/v1/<call>``,
    Host equal to ``127.0.0.1:<port>``, and the token header.
    """

    def __init__(self, service: FakeTmService, token: str = FAKE_TOKEN, *, error: Exception | None = None):
        """*error*, when given, is raised by ``request`` (service down)."""
        self.service = service
        self.token = token
        self.error = error
        self.sent: list[dict] = []

    def factory(self, host: str, port: int, timeout: float | None = None) -> FakeConnection:
        """The ``connection_factory`` for HttpTransport; records the address."""
        self.host, self.port, self.timeout = host, port, timeout
        self.closed = False
        return self

    def request(self, method: str, url: str, body: bytes = b"", headers: dict | None = None) -> None:
        """Record the request and compute the answer."""
        if self.error is not None:
            raise self.error
        headers = headers or {}
        self.sent.append({"method": method, "url": url, "body": body, "headers": dict(headers)})
        if method != "POST" or not url.startswith("/v1/"):
            self._answer = fail(404, "unknown_call", url)
        elif headers.get("Host") != f"127.0.0.1:{self.port}":
            self._answer = fail(421, "wrong_host", "host must be the loopback address")
        elif headers.get("X-Saropa-TM-Token") != self.token:
            self._answer = fail(401, "unauthorized", "missing or wrong token")
        else:
            self._answer = self.service.handle(url[len("/v1/"):], json.loads(body.decode("utf-8")))

    def getresponse(self) -> _Response:
        """The computed answer."""
        return _Response(*self._answer)

    def close(self) -> None:
        """Mark closed (the client closes after every call)."""
        self.closed = True
