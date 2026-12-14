"""The ``legacy-import.v1`` documents: list (what is there), preview (what would happen) and apply (do it).

``list`` and ``preview`` write nothing: the source folder is only read, and a settings kind plans against a working
copy that is thrown away. ``apply`` writes through the means each kind brings: all settings kinds of one run in ONE
write of the project's settings copy under the data folder (one backup run, one Undo, ``restore --run``), the
known-bad store through its own class behind the project's write approval (its own backup run), and the converted
override file into the data folder. Running ``apply`` twice adds nothing the second time.
"""
from __future__ import annotations

import contextlib
from collections.abc import Sequence
from pathlib import Path

from hub import project_config
from hub.l10n import t
from hub.memory._jsonl import StoreReadError
from hub.settings import lock
from hub.write.backup import BackupError

from . import _settings
from ._base import (
    ADD,
    ALREADY,
    SKIPPED,
    STATUSES,
    UNREADABLE,
    WRITES_HUB_FILE,
    WRITES_SETTINGS,
    Context,
    Kind,
    Plan,
    blocked,
    kind_state,
)

SCHEMA = "legacy-import.v1"
LIST, PREVIEW, APPLY = "list", "preview", "apply"
ACTIONS = (LIST, PREVIEW, APPLY)


def _kind_head(kind: Kind, files: list, entries: int) -> dict:
    """The part of a kind's row that says what it is and what the source holds."""
    state = kind_state(files, entries)
    return {"id": kind.id, "title": t(kind.title_key), "brings": t(kind.brings_key),
            "destination": t(kind.destination_key), "unit": t(kind.unit_key), "writes": kind.writes,
            "state": state, "entries": entries, "files": [f.as_dict() for f in files],
            "summary": t(f"legacy_import.state.{state}", count=entries, unit=t(kind.unit_key))}


def list_document(ctx: Context, kinds: Sequence[Kind]) -> dict:
    """What source files exist for each kind and how many entries they hold (read only)."""
    rows = []
    for kind in kinds:
        files, entries = kind.module.inventory(ctx)
        rows.append(_kind_head(kind, files, entries))
    return _document(LIST, ctx, rows, attention=any(_unreadable_file(r) for r in rows))


def _unreadable_file(row: dict) -> bool:
    """True when a source file of the row exists but cannot be read."""
    return any(f["state"] == "unreadable" for f in row["files"])


def _document(action: str, ctx: Context, rows: list[dict], attention: bool, runs: list | None = None) -> dict:
    """The top-level document around the kind rows."""
    counts = {s: 0 for s in STATUSES}
    for row in rows:
        for status, number in row.get("counts", {}).items():
            counts[status] += number
    doc = {"schema": SCHEMA, "action": action, "project": ctx.project, "source": str(ctx.source),
           "attention": attention, "kinds": rows}
    if action != LIST:
        doc["counts"] = counts
        doc["runs"] = runs or []
        doc["needs_save"] = any(r.get("needs_save") for r in rows)
        doc["summary"] = t(f"legacy_import.summary.{action}", add=counts[ADD], already=counts[ALREADY],
                           skipped=counts[SKIPPED], unreadable=counts[UNREADABLE])
    return doc


def _plan_row(kind: Kind, plan: Plan) -> dict:
    """A kind's row after planning: its head, counts, reasons, sample items, and what blocks it."""
    row = _kind_head(kind, plan.files, plan.entries)
    row.update(counts=plan.tally.counts_dict(), groups=plan.tally.groups(), items=plan.tally.items(),
               items_truncated=plan.tally.truncated, blocked=plan.blocked, apply_blocked=plan.apply_blocked,
               applied=False, written=0, run_id=None, needs_save=False)
    row.update(plan.extra)
    return row


def run(ctx: Context, kinds: Sequence[Kind], *, apply: bool, backup_root: Path | None = None) -> dict:
    """Plan every kind in turn (and write when *apply*); returns the preview or apply document.

    Settings kinds share one working copy of the settings, so a second kind plans against what the first would
    add. With *apply* the hub's write lock is held from reading the settings to writing them, so a change made at
    the same time (a settings screen) is never lost.
    """
    ctx.extras["backup_root"] = backup_root
    need_settings = any(k.writes == WRITES_SETTINGS for k in kinds)
    guard = lock.writing(ctx.hub) if apply and need_settings else contextlib.nullcontext()
    with guard:
        if need_settings:
            _settings.load(ctx)
        plans: list[Plan] = []
        for kind in kinds:
            plan = kind.module.plan(ctx)
            # A settings kind changes the shared working copy, so the next kind plans against the result.
            if plan.mutate is not None and plan.blocked is None and ctx.settings is not None:
                plan.mutate(ctx.settings)
            plans.append(plan)
        rows = [_plan_row(k, p) for k, p in zip(kinds, plans)]
        runs: list[dict] = []
        if apply:
            _apply(ctx, kinds, plans, rows, runs, backup_root)
    attention = any(_attention(row, apply) for row in rows)
    return _document(APPLY if apply else PREVIEW, ctx, rows, attention, runs)


def _attention(row: dict, applying: bool) -> bool:
    """True when a person has something to fix: an unreadable file or entry, a blocked kind, a refused write."""
    if row["blocked"] or _unreadable_file(row) or row["counts"][UNREADABLE]:
        return True
    # A write that would be refused matters only when there is something to write.
    return bool(applying and row["apply_blocked"] and row["counts"][ADD])


def _apply(ctx: Context, kinds: Sequence[Kind], plans: list[Plan], rows: list[dict], runs: list[dict],
           backup_root: Path | None) -> None:
    """Write what the plans prepared; each row gets ``applied``, ``written``, ``run_id`` and its own failure."""
    settings_rows = [(k, p, r) for k, p, r in zip(kinds, plans, rows) if k.writes == WRITES_SETTINGS]
    # Settings kinds: one write for all of them.
    ready = [(k, p, r) for k, p, r in settings_rows if p.mutate is not None and p.blocked is None]
    if ready:
        failure = None
        outcome: dict = {"changed": False}
        try:
            outcome = _settings.commit(ctx, backup_root)
        except project_config.ConfigError as exc:
            failure = blocked("settings_invalid", "; ".join(exc.problems))
        except BackupError as exc:
            failure = blocked("no_backup", str(exc))
        except OSError as exc:
            failure = blocked("write_failed", exc.strerror or type(exc).__name__)
        for _kind, _plan, row in ready:
            if failure is not None:
                row["blocked"] = failure
                continue
            row["applied"] = True
            row["written"] = row["counts"][ADD] if outcome["changed"] else 0
            row["run_id"] = outcome.get("run_id")
            row["needs_save"] = bool(outcome.get("needs_save")) and row["written"] > 0
        if failure is None and outcome.get("run_id"):
            runs.append({"run_id": outcome["run_id"], "kinds": [k.id for k, _p, _r in ready], "what": "settings"})
    # The other kinds each write by their own means.
    for kind, plan, row in zip(kinds, plans, rows):
        if kind.writes == WRITES_SETTINGS or plan.blocked is not None:
            continue
        if plan.write is None:
            # Nothing prepared (no rows to write): done, with nothing written.
            row["applied"] = plan.entries == 0 or row["counts"][ADD] == 0
            continue
        if plan.apply_blocked is not None and row["counts"][ADD]:
            # The project's write approval is missing: nothing is written, and the row says what to do.
            continue
        if kind.writes != WRITES_HUB_FILE and not row["counts"][ADD]:
            # Already everything there: no backup, no write, no run.
            row["applied"] = True
            continue
        try:
            done = plan.write()
        except (OSError, StoreReadError, BackupError, ValueError) as exc:
            row["blocked"] = blocked("write_failed", str(exc))
            continue
        row["applied"] = True
        row["written"] = done.get("written", 0)
        row["run_id"] = done.get("run_id")
        row.update({k: v for k, v in done.items() if k not in ("written", "run_id")})
        if done.get("run_id"):
            runs.append({"run_id": done["run_id"], "kinds": [kind.id], "what": kind.writes})

