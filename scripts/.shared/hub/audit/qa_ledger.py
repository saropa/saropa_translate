"""QA queue lifecycle: the tool closes a report when its linked checks pass (WS07, R16).

Owner rulings this module implements: reports in ``bugs/qa_queue/`` are
resolved by the tool, not by hand; status lives only in this repository (the
stub in the project carries none); and the tool never closes on absence of
evidence.

Where the status lives: one ledger file, ``bugs/qa_queue/qa_status.json``
(schema ``qa-status.v1``), written only by :func:`save` from ``findings
qa-close``. Reports are never edited, moved or deleted: a report's own
``Status`` line is what was filed, the ledger is what the tool found since.
A report with no ledger entry is ``open``.

Lifecycle (one entry per report id)::

    open ----(resolved evidence)----> closed
    closed --(linked rule fires)----> reopened
    closed --(links changed, not resolved)--> reopened
    reopened --(resolved evidence)--> closed

* **Close** only on ``resolved`` (``qa_queue.assess``): the report parsed,
  every identifier it covers has a rule, every linked rule ran in the
  project's newest audit (``config_checks``) and none of them fired. Every
  other status (no check, not audited, unverified, checks clear) leaves the
  entry as it is: no evidence neither closes nor reopens.
* **Reopen** when a closed report's linked rule fires (``detected``), or
  when its covered identifiers or linked rules changed since it was closed
  and the new set is not resolved (the closure no longer covers the report).
* Evidence older than the entry's last change is ignored, so re-running an
  old audit (``--audit FILE``) cannot undo a newer decision.
* Every change appends a history record (status, audit file, audit time,
  reason), so the ledger shows why each report is where it is.
* A ledger entry whose report file is gone is listed as an orphan and kept.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from hub.project_config._io import read_object, write_json_atomic

from . import qa_queue

SCHEMA = "qa-status.v1"
# ``findings qa-close --format json`` output schema.
CLOSE_SCHEMA = "qa-close.v1"
LEDGER_NAME = "qa_status.json"

# Reasons recorded in history; stable ids (JSON and the UI key on them).
REASON_RESOLVED = "checks_passed"
REASON_DETECTED = "check_fired"
REASON_CHANGED = "links_changed"


class LedgerError(ValueError):
    """The ledger file exists but is not a valid ``qa-status.v1`` document."""


def ledger_path(queue: Path) -> Path:
    """The ledger beside the reports it tracks (``<queue>/qa_status.json``)."""
    return Path(queue) / LEDGER_NAME


def empty() -> dict:
    """A ledger with no entries: every report open."""
    return {"schema": SCHEMA, "items": {}}


def load(path: Path) -> dict:
    """The ledger at *path*; an absent file is an empty ledger, a damaged one raises.

    A damaged ledger must not read as "every report open", or the next close
    run would rewrite it and lose every recorded closure.
    """
    try:
        doc = read_object(Path(path), label=LEDGER_NAME)
    except ValueError as exc:  # JsonFileError: unreadable, not JSON, not an object
        raise LedgerError(str(exc)) from exc
    # No ledger yet is the normal first-run state.
    if doc is None:
        return empty()
    problems = check(doc)
    if problems:
        raise LedgerError(f"{LEDGER_NAME}: " + "; ".join(problems))
    return doc


def check(doc: dict) -> list[str]:
    """Every way *doc* breaks ``qa-status.v1`` (empty when valid)."""
    problems = []
    if doc.get("schema") != SCHEMA:
        problems.append(f"schema: must be {SCHEMA!r}")
    items = doc.get("items")
    if not isinstance(items, dict):
        return problems + ["items: must be an object"]
    for key, entry in items.items():
        # Only the two stored statuses are valid; "open" is the absence of an entry.
        if not isinstance(entry, dict) or entry.get("status") not in (qa_queue.QA_CLOSED, qa_queue.QA_REOPENED):
            problems.append(f"items.{key}: status must be closed or reopened")
        elif not isinstance(entry.get("history"), list):
            problems.append(f"items.{key}.history: must be a list")
    return problems


def save(path: Path, doc: dict) -> None:
    """Write the ledger atomically (temp file, then replace); checked first so a bug cannot store garbage."""
    problems = check(doc)
    if problems:
        raise LedgerError("; ".join(problems))
    # Sorted keys give stable diffs when the owner commits the ledger.
    doc = {"schema": SCHEMA, "items": dict(sorted(doc["items"].items()))}
    write_json_atomic(Path(path), doc)


def status_of(ledger: dict, item_id: str) -> str:
    """Lifecycle status of one report: the ledger's, or ``open`` without an entry."""
    entry = ledger["items"].get(item_id)
    return entry["status"] if entry else qa_queue.QA_OPEN


def apply_status(rows: Iterable[qa_queue.Assessed], ledger: dict) -> list[qa_queue.Assessed]:
    """*rows* with ``qa_status`` filled from the ledger (rows are changed in place and returned)."""
    rows = list(rows)
    for row in rows:
        row.qa_status = status_of(ledger, row.item.id)
    return rows


@dataclass
class Change:
    """One lifecycle move made (or, with a dry run, proposed) by :func:`reconcile`."""

    id: str
    project: str
    before: str  # qa status before
    after: str  # qa status after
    reason: str  # REASON_* id
    audit: str
    generated_at: str
    checks: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        """JSON form (``from``/``to`` read better than before/after in a UI)."""
        return {"id": self.id, "project": self.project, "from": self.before, "to": self.after,
                "reason": self.reason, "audit": self.audit, "generated_at": self.generated_at,
                "checks": list(self.checks), "evidence": list(self.evidence)}


def _decide(row: qa_queue.Assessed, entry: dict | None) -> tuple[str, str] | None:
    """``(new status, reason)`` for one report, or None when nothing changes."""
    current = entry["status"] if entry else qa_queue.QA_OPEN
    # No audit behind the status (no check, not audited): nothing to act on.
    if not row.generated_at:
        return None
    # Evidence older than the last recorded change cannot overrule it.
    if entry and row.generated_at < entry.get("generated_at", ""):
        return None
    if row.tool_status == qa_queue.RESOLVED:
        # An unparsed report may cover identifiers the intake could not read.
        if not row.item.parsed:
            return None
        if current != qa_queue.QA_CLOSED:
            return qa_queue.QA_CLOSED, REASON_RESOLVED
        # Already closed: re-record only when the closure now covers other links.
        if _links(row) != _links_of(entry):
            return qa_queue.QA_CLOSED, REASON_RESOLVED
        return None
    # Only a closed report can be reopened; open and reopened ones stay as they are.
    if current != qa_queue.QA_CLOSED:
        return None
    if row.tool_status == qa_queue.DETECTED:
        return qa_queue.QA_REOPENED, REASON_DETECTED
    if _links(row) != _links_of(entry):
        return qa_queue.QA_REOPENED, REASON_CHANGED
    # Unverified, not audited, checks clear with the same links: no evidence either way.
    return None


def _links(row: qa_queue.Assessed) -> tuple[list[str], list[str]]:
    """The identifiers and rules a closure covers, as stored in the ledger."""
    return list(row.item.refs), list(row.item.checks)


def _links_of(entry: dict) -> tuple[list[str], list[str]]:
    """The identifiers and rules recorded at the entry's last change."""
    return list(entry.get("refs", [])), list(entry.get("checks", []))


def reconcile(rows: Iterable[qa_queue.Assessed], ledger: dict, *, at: str) -> tuple[dict, list[Change]]:
    """The ledger after applying the lifecycle to *rows*, and the changes made.

    *ledger* is not modified; the returned copy is what :func:`save` writes.
    *at* is the time of this run (UTC stamp), kept in history beside the
    audit's own time.
    """
    items = {key: dict(value, history=list(value.get("history", []))) for key, value in ledger["items"].items()}
    changes: list[Change] = []
    for row in rows:
        entry = items.get(row.item.id)
        decision = _decide(row, entry)
        if decision is None:
            continue
        after, reason = decision
        before = entry["status"] if entry else qa_queue.QA_OPEN
        refs, checks = _links(row)
        record = {"status": after, "reason": reason, "audit": row.audit, "generated_at": row.generated_at,
                  "at": at}
        # Firing evidence explains a reopen; a close has none by definition.
        if row.evidence:
            record["evidence"] = list(row.evidence)
        history = (entry or {}).get("history", []) + [record]
        items[row.item.id] = {"status": after, "project": row.item.project, "file": row.item.file,
                              "audit": row.audit, "generated_at": row.generated_at, "at": at,
                              "refs": refs, "checks": checks, "history": history}
        changes.append(Change(id=row.item.id, project=row.item.project, before=before, after=after, reason=reason,
                              audit=row.audit, generated_at=row.generated_at, checks=checks,
                              evidence=list(row.evidence)))
    return {"schema": SCHEMA, "items": items}, changes


def orphans(ledger: dict, items: Iterable[qa_queue.QaItem]) -> list[str]:
    """Ledger ids with no report in the queue (renamed or removed files); kept, never pruned."""
    present = {i.id for i in items}
    return sorted(key for key in ledger["items"] if key not in present)
