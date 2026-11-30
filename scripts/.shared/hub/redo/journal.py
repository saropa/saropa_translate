"""The redo journal: old and new value of every redone string, for the owner's review.

One append-only JSON-lines file per project in the hub folder
(``<hub>/redo/<project>.jsonl``), never in the project: the review is the
hub's work, and the project's own state stays what ``commit_value`` writes.

Two record kinds:

* ``redo``: written after a run for each string whose value the run
  changed: identity, English, the old value with its engine, the new value
  with its model, the run id. Its decision starts as ``pending``.
* ``decision``: the owner kept the new value or restored the old one. Undo
  is another decision record; no record is ever changed or removed.
* ``dismiss``: the owner chose to keep a listed translation as it is (the
  Review page's Keep). It holds the hash of the value kept, so the string
  is listed again as soon as its value changes.

Entry numbers (``number``) are positions in the file's ``redo`` records,
counted from 1, so the owner can name strings by number in the page and on
the command line; ``id`` is the stable identity.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from hub.memory._common import new_id, utc_now
from hub.project_config._io import append_jsonl, read_jsonl

FOLDER = "redo"
SCHEMA = "redo-journal.v1"
KIND_REDO, KIND_DECISION, KIND_DISMISS = "redo", "decision", "dismiss"
PENDING, KEPT, RESTORED = "pending", "kept", "restored"
DECISIONS: tuple[str, ...] = (KEPT, RESTORED)


def journal_file(hub_root: Path, project: str) -> Path:
    """``<hub>/redo/<project>.jsonl`` (the project name is a registry key: a plain file stem)."""
    return Path(hub_root) / FOLDER / f"{project}.jsonl"


@dataclass(frozen=True)
class Entry:
    """One redone string with its current decision."""

    number: int
    record: dict
    decision: str

    @property
    def id(self) -> str:
        """The stable entry id."""
        return str(self.record["id"])


def add_redo(hub_root: Path, project: str, *, run_id: str, resource: str, key: str, locale: str,
             english: str, old_value: str | None, old_engine: str, old_source: str, new_value: str | None,
             model: str) -> dict:
    """Append one ``redo`` record and return it."""
    rec = {"schema": SCHEMA, "kind": KIND_REDO, "id": new_id(), "time": utc_now(), "run_id": run_id,
           "project": project, "resource": resource, "key": key, "locale": locale, "english": english,
           "old_value": old_value, "old_engine": old_engine, "old_source": old_source,
           "new_value": new_value, "model": model}
    append_jsonl(journal_file(hub_root, project), rec)
    return rec


def add_decision(hub_root: Path, project: str, entry_id: str, decision: str, reason: str | None = None) -> dict:
    """Append one ``decision`` record (``kept`` or ``restored``) and return it."""
    # Only the two decisions exist; anything else would read as pending forever.
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {', '.join(DECISIONS)}")
    rec = {"schema": SCHEMA, "kind": KIND_DECISION, "id": new_id(), "time": utc_now(), "entry": entry_id,
           "decision": decision, "reason": reason}
    append_jsonl(journal_file(hub_root, project), rec)
    return rec


def add_dismiss(hub_root: Path, project: str, resource: str, key: str, locale: str, value_hash: str | None,
                reason: str | None = None) -> dict:
    """Append one ``dismiss`` record (keep this value; stop listing it until it changes) and return it."""
    rec = {"schema": SCHEMA, "kind": KIND_DISMISS, "id": new_id(), "time": utc_now(), "resource": resource,
           "key": key, "locale": locale, "value_hash": value_hash, "reason": reason}
    append_jsonl(journal_file(hub_root, project), rec)
    return rec


def dismissed(hub_root: Path, project: str) -> set[tuple[str, str, str, str | None]]:
    """(resource, key, locale, value hash) of every value the owner chose to keep as it is."""
    path = journal_file(hub_root, project)
    return {(str(r.get("resource")), str(r.get("key")), str(r.get("locale")), r.get("value_hash"))
            for r in read_jsonl(path, label=path.name) if r.get("kind") == KIND_DISMISS}


def entries(hub_root: Path, project: str) -> list[Entry]:
    """Every ``redo`` record of the project with its latest decision, in file order."""
    path = journal_file(hub_root, project)
    records = read_jsonl(path, label=path.name)
    latest: dict[str, str] = {}
    for rec in records:
        # A later decision on the same entry replaces an earlier one (undo).
        if rec.get("kind") == KIND_DECISION:
            latest[str(rec.get("entry"))] = str(rec.get("decision"))
    redo = [r for r in records if r.get("kind") == KIND_REDO]
    return [Entry(n, r, latest.get(str(r["id"]), PENDING)) for n, r in enumerate(redo, start=1)]


def pick(all_entries: Iterable[Entry], *, numbers: Iterable[int] = (), run_id: str | None = None,
         decision: str | None = None) -> list[Entry]:
    """Entries by number, run and decision; no number means every entry of the run (or all)."""
    wanted = set(numbers)
    out = []
    for e in all_entries:
        if wanted and e.number not in wanted:
            continue
        if run_id and e.record.get("run_id") != run_id:
            continue
        if decision and e.decision != decision:
            continue
        out.append(e)
    return out


def newest_run(all_entries: Iterable[Entry]) -> str | None:
    """The run id of the last ``redo`` record, or None when the journal is empty."""
    last = None
    for e in all_entries:
        last = e.record.get("run_id")
    return last
