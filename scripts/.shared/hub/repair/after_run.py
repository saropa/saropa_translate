"""The clean-up every translation run ends with: safe rule fixes, then the hand-over file.

Owner decision (2026-12-13): a person is never asked to fix what the tool can
fix. A run that finished well therefore applies every safe repair (fixed
rules, no model; flagged repairs included) in the languages it
touched, through the same write path as ``repair --apply`` (backup kept, a
person's or an approved value never overwritten). Whatever still fails is
written to the failed-translations report (``hub.failed_report``), a file an
AI is handed by its path.

A failure here never fails the run: the translations are written already.
The result says what went wrong, and the screens show it.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from hub import failed_report as fr
from hub.audit import utc_stamp
from hub.memory._jsonl import StoreReadError
from hub.write.backup import BackupError, default_root
from hub.write.commit import ProjectRef

from . import engine


@dataclass
class CleanUp:
    """What the clean-up did.

    Fields:
        fixed: texts (one text in one language) fixed by rule.
        backup: the backup folder of those fixes (Undo), or None when nothing was fixed.
        left: texts that still fail, as the hand-over file lists them (whole project).
        file: the hand-over file (Markdown page) when anything is left, else None.
        error: why a step could not finish (one line), else empty.
    """

    fixed: int = 0
    backup: str | None = None
    left: int = 0
    file: str | None = None
    error: str = ""


def safe_ids(rows) -> list[str]:
    """The ids of every offered repair, those flagged ``needs_review`` included.

    Owner decision (2026-12-14): "There is no person! The tool has to fix these." A flagged repair (a plural form
    copied from another) passed the same checks as every other repair, so the clean-up writes it too.
    """
    return [r.id for r in engine.plan(rows).repairs]


def fix_by_rule(project: ProjectRef, locales: Iterable[str], hub: Path) -> tuple[int, str | None]:
    """Apply every safe repair in *locales*; ``(texts fixed, backup folder)``. Raises on a read or backup failure."""
    rows = engine.scan(project, sorted(set(locales)) or None, hub, unreadable=[])
    ids = safe_ids(rows)
    if not ids:
        return 0, None
    backup_root = project.backup_root if project.backup_root is not None else default_root()
    doc = engine.apply(project, rows, ids, Path(backup_root))
    return len(doc["written"]), doc["backup"]


def hand_over(project: ProjectRef, hub: Path) -> tuple[int, str | None]:
    """Save the failed-translations report; ``(texts still failing, its Markdown file)``. Raises on failure."""
    snap = fr.snapshot(hub, Path(project.root))
    doc = fr.build(snap, generated_at=utc_stamp(), hub=hub)
    left = doc["counts"]["items"]
    if not left:
        return 0, None
    # A report that says what the newest one says is not saved again; the newest is the file to hand over.
    _new, saved = fr.save(hub, snap.found.name, doc)
    return left, saved[0].md if saved else None


def clean_up(project: ProjectRef, locales: Iterable[str], hub: Path) -> CleanUp:
    """Fix by rule, then write the hand-over file; each step runs even when the other failed."""
    result = CleanUp()
    try:
        result.fixed, result.backup = fix_by_rule(project, locales, hub)
    except (engine.ScanError, BackupError, StoreReadError, OSError) as exc:
        result.error = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    try:
        result.left, result.file = hand_over(project, hub)
    except (fr.ReportError, fr.StoreError, OSError) as exc:
        result.error = result.error or (str(exc).splitlines()[0] if str(exc) else type(exc).__name__)
    return result
