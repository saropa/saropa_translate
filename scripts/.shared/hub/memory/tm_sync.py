"""Keeping the translation memory in step with the hub (the ``tm_hub_wiring`` plan steps 1 and 3).

The Dart service ``saropa_tm`` is the memory's only writer (decision D19);
the hub reaches it through ``tm_client``. Two things are sent:

* every value ``commit_value`` writes into a catalog (``record_write``,
  the ``put`` call), after the validators passed it;
* every C12 level record ``LevelStore`` appends (``record_level``, the
  ``level_event`` call), so the memory's history matches ``levels.jsonl``.

Rules:

* **Only once the memory is in use.** The service writes
  ``tm.manifest.json`` in the hub folder at its first start. Without that
  file nothing is sent or queued: a PC that never ran the service is not
  filled with a queue nobody replays, and the first import (WS12 task 4)
  brings the existing catalogs in anyway.
* **Never lost, never blocking.** The catalog write is the hub's job and
  stands on its own. When the service is not running, is refused as a
  whole (``writes_stopped``, ``database_refused``) or answers something
  broken, the call goes to the outbox ``tm_outbox.jsonl`` in the hub folder,
  in order, and ``replay`` sends it later (the daemon does at start). A
  refusal about the value itself (``protected``, ``value_marked_bad``,
  ``placeholder_mismatch``) is the memory's answer, not a failure: it is
  returned and not queued.
* **Loud about damage.** A damaged outbox line stops ``replay`` with the
  line number; the file is never rewritten around it.

Tests never reach a real service: the hub folder is a temp folder
(``_isolation``) with no manifest, and sockets are blocked (``_hub_env``).
"""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path

from . import tm_client, tm_settings
from ._common import new_id, utc_now
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

OUTBOX_FILE = "tm_outbox.jsonl"
OUTBOX_SCHEMA = "tm-outbox.v1"
# The calls this module sends; anything else in the outbox is damage.
PUT, LEVEL_EVENT = "put", "level_event"
CALLS = (PUT, LEVEL_EVENT)
# Outcomes of one send.
OFF = "off"          # the memory is not in use on this PC (no manifest)
SENT = "sent"        # the service stored it (or already had it)
QUEUED = "queued"    # kept in the outbox for replay
REFUSED = "refused"  # the service judged the value and said no; nothing to retry
# Service refusals about the service's state, not the value: retried later.
RETRY_CODES = frozenset({"writes_stopped", "database_refused"})
# Seconds a single call may take before the call is queued instead (loopback; the
# client's own default is for interactive use).
TIMEOUT = 3.0
# Warnings go to the hub's log (the daemon's helper log, or the console handler of a command).
_log = logging.getLogger(__name__)
# The context key every hub write uses: the hub has no per-string context
# that tells two meanings of one English text apart yet (tm/API.md).
CONTEXT_KEY = "default"
# Provenance tiers that a person stands behind keep their status in the memory.
_HUMAN_STATUS = {"reviewed": "reviewed", "manual": "manual"}


class OutboxError(ValueError):
    """The outbox file is damaged; nothing is replayed or rewritten."""


def hub_folder(root: Path | str | None = None) -> Path:
    """The hub folder (``hub.settings.paths.hub_root``; a temp folder in tests)."""
    from hub.settings import paths as _paths  # noqa: PLC0415 - hub.settings imports this package lazily
    return Path(_paths.hub_root(root))


def in_use(root: Path | str | None = None) -> bool:
    """True once the service has started on this PC (its manifest exists in the hub folder)."""
    return tm_settings.manifest_file(hub_folder(root)).is_file()


def outbox_file(root: Path | str | None = None) -> Path:
    """``<hub folder>/tm_outbox.jsonl``."""
    return hub_folder(root) / OUTBOX_FILE


def put_payload(project: str, resource: str, key: str, locale: str, english: str, value: str,
                provenance, level: str | None) -> dict:
    """The ``PutRequest`` fields of one catalog write, as plain JSON (queued as is).

    *provenance* is the write's ``hub.memory.provenance.Provenance``. A value
    reached ``commit_value``'s write only after every hard check passed, so a
    machine value is ``validated``; a person's value keeps ``reviewed`` or
    ``manual`` and is then protected in the memory too.
    """
    return asdict(tm_client.PutRequest(
        source_text=english, context_key=CONTEXT_KEY, locale=locale, value=value,
        status=_HUMAN_STATUS.get(provenance.tier, "validated"), project=project, resource=resource, key=key,
        validator_version=provenance.validator_version, actor=provenance.actor, engine=provenance.engine,
        model=provenance.model, model_digest=provenance.model_digest, prompt_version=provenance.prompt_version,
        level=level))


def _call(client: tm_client.TmClient, call: str, payload: Mapping) -> None:
    """Send one outbox-shaped call through *client*."""
    if call == PUT:
        client.put(tm_client.PutRequest(**payload))
    elif call == LEVEL_EVENT:
        client.level_event(payload["project"], payload["record"])
    else:
        raise OutboxError(f"unknown call {call!r}")


def _try(call: str, payload: Mapping, root, client) -> tuple[str, str | None]:
    """``(outcome, detail)`` of one attempt; never raises for a service problem."""
    try:
        client = client or tm_client.connect(hub_folder(root), timeout=TIMEOUT)
        _call(client, call, payload)
        return SENT, None
    except tm_client.TmRefused as exc:
        # The service is stopped or refused as a whole: the same call works later.
        if exc.code in RETRY_CODES:
            return QUEUED, str(exc)
        return REFUSED, str(exc)
    except tm_client.TmBadRequest as exc:
        # The hub built a call the client refuses (for example the source locale): retrying cannot help.
        return REFUSED, f"bad_request: {exc}"
    except (tm_client.TmError, OSError) as exc:
        # Not running, unreachable, timed out or a broken answer: keep it for replay.
        return QUEUED, str(exc)


def send(call: str, payload: Mapping, *, root: Path | str | None = None,
         client: tm_client.TmClient | None = None) -> str:
    """Send one call now, or queue it; returns OFF, SENT, QUEUED or REFUSED.

    *client* replaces the connection (tests pass one over the fake service).
    """
    if call not in CALLS:
        raise ValueError(f"unknown call {call!r}")
    if not in_use(root):
        return OFF
    outcome, _detail = _try(call, payload, root, client)
    if outcome == QUEUED:
        _queue(root, call, payload)
    return outcome


def _queue(root, call: str, payload: Mapping) -> None:
    """Append one call to the outbox (binary append, LF, flushed to disk)."""
    record = {"schema": OUTBOX_SCHEMA, "id": new_id(), "time": utc_now(), "call": call, "payload": dict(payload)}
    path = outbox_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        handle.write((json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())


def read_outbox(root: Path | str | None = None) -> list[dict]:
    """Every queued call in order; OutboxError naming the line for a damaged one; empty without a file."""
    path = outbox_file(root)
    if not path.is_file():
        return []
    records = []
    for number, line in enumerate(safe_read.read_text(path, "tm_sync.read_outbox", encoding="utf-8").splitlines(), start=1):
        # A blank line carries nothing (an interrupted append leaves none, but an editor may).
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise OutboxError(f"{path}: line {number} is not JSON ({exc.msg})") from exc
        if (not isinstance(record, dict) or record.get("schema") != OUTBOX_SCHEMA
                or record.get("call") not in CALLS or not isinstance(record.get("payload"), dict)):
            raise OutboxError(f"{path}: line {number} is not a {OUTBOX_SCHEMA} record")
        records.append(record)
    return records


def replay(root: Path | str | None = None, *, client: tm_client.TmClient | None = None) -> dict[str, int]:
    """Send the outbox in order; returns ``{"sent", "refused", "left"}`` counts.

    Stops at the first call that would queue again (the service went away or
    stopped writes), so the order is kept. The rest is written back through
    a temporary file and a rename; an emptied outbox is removed.
    """
    records = read_outbox(root)
    counts = {SENT: 0, REFUSED: 0, "left": 0}
    if not records:
        return counts
    done = 0
    for record in records:
        outcome, _detail = _try(record["call"], record["payload"], root, client)
        if outcome == QUEUED:
            break
        counts[outcome] += 1
        done += 1
    rest = records[done:]
    counts["left"] = len(rest)
    path = outbox_file(root)
    if not rest:
        path.unlink(missing_ok=True)
        return counts
    if done:
        temp = path.with_suffix(".jsonl.tmp")
        temp.write_bytes("".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rest)
                         .encode("utf-8"))
        os.replace(temp, path)
    return counts


def _warn(what: str, exc: BaseException) -> None:
    """Say on stderr that a memory update could not even be queued (the catalog write stands)."""
    _log.warning("translation memory: %s was not sent or queued: %s", what, exc)


def record_write(project: str, resource: str, key: str, locale: str, english: str, value: str, provenance,
                 level: str | None, *, root: Path | str | None = None,
                 client: tm_client.TmClient | None = None) -> str:
    """Send one catalog write to the memory (``put``); called by ``commit_value`` after the write."""
    try:
        return send(PUT, put_payload(project, resource, key, locale, english, value, provenance, level),
                    root=root, client=client)
    except OSError as exc:
        # The outbox itself could not be written (disk full, permissions): said, not raised, because
        # the catalog already holds the value and its history.
        _warn(f"{key} [{locale}]", exc)
        return REFUSED


def project_name(project_root: Path | str, root: Path | str | None = None) -> str:
    """The registry name of the project at *project_root*; its folder name when it is not registered."""
    from hub.settings import registry  # noqa: PLC0415 - settings import this package lazily
    wanted = Path(project_root).resolve()
    try:
        for entry in registry.load(hub_folder(root)):
            if Path(entry.path).resolve() == wanted:
                return entry.name
    except (registry.RegistryError, OSError):
        # A damaged registry is reported by the commands that own it; the folder name still names the project.
        pass
    return wanted.name


def record_level(project_root: Path | str, record: Mapping, *, root: Path | str | None = None,
                 client: tm_client.TmClient | None = None) -> str:
    """Send one C12 level record to the memory (``level_event``); called by ``LevelStore.append``."""
    # The registry is read only when the memory is in use: most PCs and every test skip it.
    if not in_use(root):
        return OFF
    try:
        payload = {"project": project_name(project_root, root), "record": dict(record)}
        return send(LEVEL_EVENT, payload, root=root, client=client)
    except OSError as exc:
        _warn(f"level record {record.get('id')}", exc)
        return REFUSED
