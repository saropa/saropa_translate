"""Known-bad ledger: the old project's list of translations it judged wrong -> the hub's known-bad store.

Source (read only): ``scripts/l10n/l10n_known_bad_translations.jsonl``, one JSON object per line::

    {"locale": "ar", "key": "entityAgeGroup", "en": "Age Group", "value": "...", "engine": "nllb",
     "event": "seed|bad|hit", "by": "audit|gate|ai", "checks": [{"id": "V7", "reason": "..."}],
     "run": "...", "ts": "2026-10-01T21:58:12Z"}

and, when present, ``l10n_reviewed_ok_translations.jsonl`` (the same fields without ``event``: values a reviewer
judged fine). The old gate treated all three events (``seed`` from the audit, ``bad`` from the gate, ``hit`` when a
known value came back) as "this value is wrong for this text", which is what a hub rejection says.

Destination: ``<project>/.saropa/translate/known_bad.jsonl`` through ``KnownBadStore`` (one rejection per text, the
language file named by its project-relative path, ``actor`` ``import``). The record keeps the old event, author,
engine, checks and run under ``legacy``, and the old time as its time. Re-running imports nothing new: a value
already rejected for a text is "already", and a value the owner withdrew in the hub is never rejected again.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections.abc import Iterator

from hub.locale_tags import fold
from hub.memory._common import StringId
from hub.memory._jsonl import StoreReadError
from hub.memory.known_bad import KnownBadStore
from hub.write import approval, file_undo
from hub.write.backup import default_root

from . import _project
from ._base import (
    ADD,
    ALREADY,
    FILE_FOUND,
    FILE_UNREADABLE,
    MAX_LINE_BYTES,
    SKIPPED,
    UNREADABLE,
    WRITES_PROJECT,
    Context,
    Kind,
    Plan,
    SourceFile,
    SourceSpec,
    Tally,
    blocked,
    locate,
    shown,
)

LEDGER = "scripts/l10n/l10n_known_bad_translations.jsonl"
REVIEWED_OK = "scripts/l10n/l10n_reviewed_ok_translations.jsonl"
# The three events the old ledger writes; each one means "this value is wrong for this text".
EVENTS = ("seed", "bad", "hit")
# Event names that end a rejection (not written by the old ledger today; read in case a newer one adds them).
WITHDRAW_EVENTS = ("withdraw", "withdrawn", "unbad", "clear")
# Who the record says made it: an import is neither the owner nor an engine.
ACTOR = "import"
# The old time format; the hub's own adds microseconds, so an imported time is padded to sort with it.
_TS = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})Z$")
# Run-prefix of the backup of the known-bad file (the backup list names the kind of write by it).
RUN_PREFIX = "legacy-import-known-bad"


def _nfc(text: str) -> str:
    """The old project's matching form: NFC and the outer whitespace removed."""
    return unicodedata.normalize("NFC", text).strip()


def _lines(found: SourceFile) -> Iterator[tuple[int, dict | None]]:
    """``(line number, row)`` of each non-blank line; the row is None for a line that is not a usable record.

    Streams the file (the real ledger is 24 MB): one line is in memory at a time.
    """
    with found.path.open("rb") as handle:
        for number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            if len(raw) > MAX_LINE_BYTES:
                yield number, None
                continue
            try:
                row = json.loads(raw.decode("utf-8-sig" if number == 1 else "utf-8"))
            except (ValueError, UnicodeDecodeError, RecursionError):
                yield number, None
                continue
            yield number, row if isinstance(row, dict) else None


def _usable(row: dict) -> bool:
    """True when the row names a text (locale, key) and its value, the fields a rejection needs."""
    return (all(isinstance(row.get(f), str) and row[f] for f in ("locale", "key"))
            and isinstance(row.get("value"), str) and isinstance(row.get("event"), str))


def inventory(ctx: Context) -> tuple[list[SourceFile], int]:
    """The source files and how many lines the ledger holds (read only; no project needed)."""
    files = [locate(ctx.source, LEDGER), locate(ctx.source, REVIEWED_OK, required=False)]
    entries = 0
    if files[0].state == FILE_FOUND:
        try:
            entries = sum(1 for _n, _r in _lines(files[0]))
        except OSError as exc:
            files[0].state, files[0].code, files[0].detail = FILE_UNREADABLE, "file_unreadable", str(exc)
    return files, entries


def _time(row: dict) -> dict:
    """``{"time": ...}`` in the hub's format from the old ``ts``, or nothing when it has no usable time."""
    match = _TS.match(str(row.get("ts", "")))
    return {"time": f"{match.group(1)}.000000Z"} if match else {}


def _reason(row: dict) -> str:
    """The reason stored with the rejection: what the old checks said, so a reviewer can read why it was bad."""
    said = []
    for check in row.get("checks") if isinstance(row.get("checks"), list) else []:
        if isinstance(check, dict) and check.get("reason"):
            said.append(f"{check.get('id', 'check')}: {check['reason']}")
    # A machine-written record (not shown through the catalog): it is data in the project's store.
    why = "; ".join(said) if said else f"marked bad in the old project ({row.get('event')})"
    return f"Imported from the old known-bad list. {why}"  # l10n-ignore: stored record text


def _legacy(row: dict) -> dict:
    """What the old ledger knew about the value, kept on the record (``legacy``)."""
    checks = [c.get("id") for c in row.get("checks", []) if isinstance(c, dict) and c.get("id")] \
        if isinstance(row.get("checks"), list) else []
    return {key: value for key, value in (
        ("event", row.get("event")), ("by", row.get("by")), ("engine", row.get("engine")), ("checks", checks),
        ("run", row.get("run")), ("en", row.get("en"))) if value not in (None, "", [])}


def _read_rows(ctx: Context, files: list[SourceFile], tally: Tally):
    """The live rows of the ledger by (locale, key, value), after duplicates, withdrawals and reviewed-OK rows.

    Counts every line that is not brought in with its reason: an unreadable line, an unknown event, a
    duplicate, a withdrawn value, a value the old reviewers judged fine.
    """
    ledger, reviewed = files
    live: dict[tuple[str, str, str], tuple[int, dict]] = {}
    for number, row in _lines(ledger):
        where = f"{ledger.rel}:{number}"
        if row is None or not _usable(row):
            tally.add(UNREADABLE, f"{ledger.rel}, line {number}", code="ledger_line_unreadable", file=ledger.rel)
            continue
        slot = (fold(row["locale"]), row["key"], _nfc(row["value"]))
        event = row["event"]
        if event in WITHDRAW_EVENTS:
            # A later withdrawal ends the earlier rejection of the same value.
            if live.pop(slot, None) is not None:
                tally.add(SKIPPED, f"{row['key']} ({row['locale']})", detail=shown(row["value"]),
                          code="ledger_withdrawn", file=ledger.rel)
            continue
        if event not in EVENTS:
            tally.add(SKIPPED, where, detail=event, code="ledger_event_unknown", file=ledger.rel)
            continue
        if slot in live:
            # Seen before: the first record stays; this one adds nothing.
            tally.add(ALREADY, f"{row['key']} ({row['locale']})", detail=shown(row["value"]),
                      code="duplicate_in_source", file=ledger.rel)
            continue
        live[slot] = (number, row)
    # Values the old reviewers judged fine are not brought in as bad.
    if reviewed.state == FILE_FOUND:
        for _number, row in _lines(reviewed):
            if row is None or not _usable({**row, "event": "ok"}):
                continue
            slot = (fold(row["locale"]), row["key"], _nfc(row["value"]))
            if live.pop(slot, None) is not None:
                tally.add(SKIPPED, f"{row['key']} ({row['locale']})", detail=shown(row["value"]),
                          code="ledger_reviewed_ok", file=reviewed.rel)
    return live


def _write_gate(ctx: Context) -> dict | None:
    """The reason a real write into the project would be refused (None when it may), as a ``blocked`` marker."""
    target = ctx.extras.get("target")
    if target is None:
        return None
    reason = approval.write_refusal(target, ctx.hub)
    if reason is None:
        return None
    return blocked({approval.NOT_REGISTERED: "write_not_registered", approval.PROTECTED_FOLDER: "write_protected",
                    approval.NOT_APPROVED: "write_not_approved"}[reason])


def plan(ctx: Context) -> Plan:
    """What importing the ledger would do; reads only. The write is ``Plan.write``."""
    files, entries = inventory(ctx)
    tally = Tally(ctx.max_items)
    result = Plan(KIND.id, files, tally, entries)
    if files[0].state != FILE_FOUND:
        return result
    result.apply_blocked = _write_gate(ctx)
    try:
        live = _read_rows(ctx, files, tally)
    except OSError as exc:
        files[0].state, files[0].code, files[0].detail = FILE_UNREADABLE, "file_unreadable", str(exc)
        return result
    try:
        mapped = _project.locale_files(ctx)
        store = KnownBadStore.for_project(ctx.root)
        latest = store.latest_actions()
    except _project.ProjectUnavailable as exc:
        result.blocked = blocked("project_unavailable", exc.detail)
        return result
    except StoreReadError as exc:
        result.blocked = blocked("store_unreadable", str(exc))
        return result
    pending: list[tuple[StringId, str, str, str, dict]] = []
    queued: set[tuple[StringId, str]] = set()
    for (locale_tag, key, _text), (_number, row) in live.items():
        label = f"{key} ({row['locale']})"
        targets = mapped.get(locale_tag, [])
        if not targets:
            tally.add(SKIPPED, label, detail=shown(row["value"]), code="locale_not_in_project", file=LEDGER)
            continue
        holding = [(path, hub_locale) for path, keys, hub_locale in targets if key in keys]
        if not holding:
            tally.add(SKIPPED, label, detail=shown(row["value"]), code="key_not_in_project", file=LEDGER)
            continue
        for path, hub_locale in holding:
            # The string is named by the language file and the project's own spelling of the language.
            sid = StringId(path, key, hub_locale)
            state = latest.get((sid, row["value"]))
            if state == "reject" or (sid, row["value"]) in queued:
                tally.add(ALREADY, label, detail=shown(row["value"]), file=path)
            elif state == "withdraw":
                # The owner decided in the hub that this value is fine; an import never overrides that.
                tally.add(SKIPPED, label, detail=shown(row["value"]), code="withdrawn_here", file=path)
            else:
                queued.add((sid, row["value"]))
                tally.add(ADD, label, detail=shown(row["value"]), file=path)
                pending.append((sid, row["value"], _reason(row), ACTOR, {**_time(row), "legacy": _legacy(row)}))
    result.extra["pending"] = len(pending)

    def write() -> dict:
        """Back up the known-bad file, then append every pending rejection in one write."""
        rel = store.path.relative_to(ctx.root).as_posix()
        run = file_undo.start(ctx.extras.get("backup_root") or default_root(), ctx.project, ctx.root, [rel],
                              RUN_PREFIX)
        written = store.reject_many(pending)
        file_undo.finish(run)
        return {"written": written, "run_id": run.run_id, "file": rel}

    result.write = write
    return result


KIND = Kind("known_bad", "legacy_import.kind.known_bad.title", "legacy_import.kind.known_bad.brings",
            "legacy_import.kind.known_bad.destination", "legacy_import.unit.lines", WRITES_PROJECT,
            (SourceSpec(LEDGER), SourceSpec(REVIEWED_OK, required=False)), sys.modules[__name__])
