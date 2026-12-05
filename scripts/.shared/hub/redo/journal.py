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

Pending runs (UX redesign W7): a redo run writes its plan (every string it
may change, with the old value) to ``<hub>/redo/<project>.pending/<run>.json``
before the first model loads, and removes it once it has journaled its
changes. Why: the journal was written only after every model finished, so a
redo that was stopped (the screen's Stop ends the process at once) or cut off
by the editor closing left its finished part out of the journal, and that
part could never be listed or undone. A pending file left behind by a process
that no longer runs is settled by the next ``redo`` command: every planned
string whose value changed is journaled under the run's id, then the file goes.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from hub.memory._common import new_id, utc_now
from hub.project_config._io import JsonFileError, append_jsonl, read_jsonl, read_object, write_json_atomic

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


# ---- pending runs (UX redesign W7) ------------------------------------------------------------

PENDING_SCHEMA = "redo-pending.v1"


def pending_folder(hub_root: Path, project: str) -> Path:
    """``<hub>/redo/<project>.pending``: one file per redo run that has not journaled its changes yet."""
    return Path(hub_root) / FOLDER / f"{project}.pending"


def write_pending(hub_root: Path, project: str, run_id: str, items: list[dict], *, pid: int, stamp: int) -> Path:
    """Record a redo run's plan before it writes anything, and return the file.

    *items* are the strings the run may change, each with its old value (the
    fields of ``add_redo`` except ``new_value``). *pid* and *stamp* (the
    process start time) say which process owns the run, so another command
    never settles a run that is still going.
    """
    path = pending_folder(hub_root, project) / f"{run_id}.json"
    # Written whole or not at all: a half file could not be settled.
    write_json_atomic(path, {"schema": PENDING_SCHEMA, "run_id": run_id, "project": project, "pid": pid,
                             "stamp": stamp, "time": utc_now(), "items": items})
    return path


def pending_runs(hub_root: Path, project: str) -> list[tuple[Path, dict]]:
    """Every pending run file of the project with its document, oldest name first.

    A file that cannot be read or is not a pending document is removed: it is
    the hub's own bookkeeping, nothing in it can be settled, and kept it would
    be read again by every command.
    """
    folder = pending_folder(hub_root, project)
    # No folder: no redo has ever been cut off.
    if not folder.is_dir():
        return []
    out: list[tuple[Path, dict]] = []
    for path in sorted(folder.glob("*.json")):
        try:
            doc = read_object(path, label=path.name)
        except JsonFileError:
            doc = None
        # Damaged or foreign: dropped (see above); a file held open by a scanner is left for the next command.
        if not doc or doc.get("schema") != PENDING_SCHEMA or not isinstance(doc.get("items"), list):
            drop_pending(path)
            continue
        out.append((path, doc))
    return out


def drop_pending(path: Path) -> None:
    """Remove a pending file once its run is journaled; one that cannot go now is settled again later (no duplicates)."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        # Held open (a virus scanner): the next settle journals nothing twice (journaled() skips them) and tries again.
        pass


def journaled(hub_root: Path, project: str, run_id: str) -> set[tuple[str, str, str]]:
    """(resource, key, locale) of every string already journaled for *run_id*, so a settle never adds one twice."""
    return {(str(e.record.get("resource")), str(e.record.get("key")), str(e.record.get("locale")))
            for e in entries(hub_root, project) if e.record.get("run_id") == run_id}
