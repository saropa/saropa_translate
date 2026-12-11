"""The kept answers of a preview run, and accepting them (UI plan 4.8; owner ruling in section 10).

Setup > Compare Models with "This project's texts" runs each ticked model on the
first texts of a project and shows the translations. The owner ruled that it
writes nothing to the project until the person accepts them. So:

* ``run <project> --preview`` translates as a real run does (same plan, same
  ladder, same checks) but keeps each answer (``runner.execute(keep=...)``)
  and saves them here, in the tool's own data folder, never the project;
* ``run <project> --accept-preview ID`` stores the kept answers in the
  holding database, audits them and writes what passes through
  ``commit_value`` under a new run id (``hub.translate.holding``). ``commit_value`` backs each file up
  before its first write, so ``restore <project> --run ID --apply`` (the
  screens' shared Undo) takes the accepted texts back.

One preview per project and model is kept: a new preview replaces that model's
older one (so several models can be compared and any of them accepted), and a
preview that wrote texts is removed, so the same answers are never written
twice. One that wrote nothing is kept: its answers apply again once the change
that made them stale is undone.

An answer is written only while what it was made against still holds: the
English has the same hash and the text on disk is still the one the preview
saw (``commit_value(check_previous=True)``). Otherwise it is skipped as
``stale`` and the person previews again. The write path stays the last judge
(protected, approved and blocked texts are refused there as in any run).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.memory._common import value_hash
# Kept importable from here (listed in __all__): callers catch preview.BackupError for a failed accept backup.
from hub.write.backup import BackupError  # noqa: F401
from hub.settings import paths as hub_paths
from hub.write.commit import ProjectRef, end_run

from . import holding, holding_store, runner
from .parking import ParkingLot
# The preview file itself is kept by preview_store, which never imports the adapters (hub source scan, plan
# 3.9: a module that knows catalog formats must not write files). Re-exported so callers keep using preview.X.
from .preview_store import FOLDER, VERSION, PreviewError, discard, folder_for, load, path_for, save  # noqa: F401

# The JSON schema names of the preview document and of the accept result (docs/contracts/run-preview.v1.md).
PREVIEW_SCHEMA = "run-preview.v1"
ACCEPT_SCHEMA = "run-accept.v1"
# Outcome of a kept answer whose English or text on disk changed since the preview.
STALE = "stale"


def document(project: str, preview_id: str, kept: list[dict], stopped: str | None) -> dict:
    """The preview document the screen reads and ``save`` keeps (run-preview.v1)."""
    ok = sum(1 for row in kept if row["status"] == runner.PREVIEW_OK)
    return {"schema": PREVIEW_SCHEMA, "project": project, "preview": preview_id,
            "counts": {"ok": ok, "held": len(kept) - ok}, "stopped": stopped, "items": kept}


@dataclass
class AcceptResult:
    """What accepting a preview did, per kept answer."""

    run_id: str
    written: list[dict] = field(default_factory=list)
    unchanged: list[dict] = field(default_factory=list)
    refused: list[dict] = field(default_factory=list)
    stale: list[dict] = field(default_factory=list)
    restored: tuple[str, ...] = ()

    def as_json(self, project: str, preview_id: str) -> dict:
        """The run-accept.v1 document; ``backup_run`` names the run Undo restores, only when bytes changed."""
        def rows(items):
            """The screen needs only where each text is and why it was not written."""
            return [{"resource": r["resource"], "key": r["key"], "locale": r["locale"], "reason": r.get("why")}
                    for r in items]
        return {"schema": ACCEPT_SCHEMA, "project": project, "preview": preview_id,
                "counts": {"written": len(self.written), "unchanged": len(self.unchanged),
                           "refused": len(self.refused), "stale": len(self.stale)},
                "written": rows(self.written), "refused": rows(self.refused), "stale": rows(self.stale),
                "restored": list(self.restored),
                # Undo is offered only for a run that changed a file: there is nothing to put back otherwise.
                "backup_run": self.run_id if self.written and not self.restored else None}


def _refs(project: ProjectRef) -> dict[tuple[str, str], adapter_base.ResourceRef]:
    """Locale refs by (path, locale), the same rule the run's plan uses."""
    return runner._refs(project)  # noqa: SLF001 - one rule for which files a run may write


# The only commit_value keywords a kept answer may carry: the WS27 post-edit stamps ``runner.post_edited`` returns.
_EXTRA_KEYS = frozenset({"rule_rows", "rule_set_hash", "revalidate"})


def _extra(row: dict) -> dict | None:
    """The post-edit keywords of a kept answer, or None when its ``extra`` is not one the run could have made.

    Fix: ``extra`` was passed to ``commit_value`` as it stood in the kept file. A damaged or hand-edited preview
    could add any keyword (``accept_finding`` to wave a failed check through, or ``check_previous`` again, which
    crashed with a TypeError). Only the post-edit stamps, with their types, are taken.
    """
    raw = row.get("extra") or {}
    if not isinstance(raw, dict) or set(raw) - _EXTRA_KEYS:
        return None
    extra = dict(raw)
    # Saved as a JSON list (preview_row); commit_value takes a tuple of text rows.
    if "rule_rows" in extra:
        if not isinstance(extra["rule_rows"], list) or not all(isinstance(r, str) for r in extra["rule_rows"]):
            return None
        extra["rule_rows"] = tuple(extra["rule_rows"])
    if "rule_set_hash" in extra and not (extra["rule_set_hash"] is None or isinstance(extra["rule_set_hash"], str)):
        return None
    if "revalidate" in extra and not isinstance(extra["revalidate"], bool):
        return None
    return extra


class AcceptInterrupted(RuntimeError):
    """Accepting stopped part-way (no backup could be made, or a file could not be written).

    Fields:
        result: what was already written before the failure; its ``run_id`` undoes those texts.
    """

    def __init__(self, cause: BaseException, result: AcceptResult) -> None:
        """The message is the cause's, so the person sees what actually failed."""
        super().__init__(str(cause))
        self.cause = cause
        self.result = result


def accept(project: ProjectRef, data: dict, run_id: str,
           store: holding_store.HoldingStore | None = None) -> AcceptResult:
    """Write every passing answer of the kept preview *data* through the holding database; see the module doc.

    *store* None is the project's database in the tool's default data folder.

    A failure part-way (BackupError: no backup, no write; or another OSError) raises ``AcceptInterrupted``
    after the run was ended, carrying what was already written, so the caller can still offer its Undo.
    """
    result = AcceptResult(run_id)
    # Opened first: a damaged database stops the accept before anything is written.
    store = store or holding_store.HoldingStore.open(hub_paths.hub_root(), project.name)
    refs = _refs(project)
    english = runner._english_entries(project)  # noqa: SLF001 - the English as the run plans it
    try:
        _accept_rows(project, data, run_id, result, refs, english, store)
    except (OSError, holding_store.HoldingError) as exc:
        # Fix: an error part-way left the run open, so the texts already written were never re-verified,
        # and the caller lost the run id that undoes them. The run is ended, then the partial result raised.
        result.restored = end_run(run_id).restored
        raise AcceptInterrupted(exc, result) from exc
    # The run-end check re-reads every written value, as after any run, and puts back one that did not land.
    result.restored = end_run(run_id).restored
    return result


def _accept_rows(project: ProjectRef, data: dict, run_id: str, result: AcceptResult, refs, english,
                 store: holding_store.HoldingStore) -> None:
    """The write loop of ``accept``: each kept answer is written, refused or skipped as stale into *result*."""
    parking = ParkingLot.for_project(project.root)
    for row in data.get("items") or []:
        # Held answers were never offered for accepting; only the ones shown as passing are written.
        if not isinstance(row, dict) or row.get("status") != runner.PREVIEW_OK or not isinstance(row.get("value"), str):
            continue
        # Fix: a damaged row (a list where a path belongs, a missing key) crashed accept part-way with a
        # TypeError or KeyError; it is refused as damaged and the other answers still go through.
        if not all(isinstance(row.get(f), str) for f in ("resource", "resource_name", "key", "locale")):
            result.refused.append({**{f: row.get(f) for f in ("resource", "key", "locale")}, "why": "damaged_preview"})
            continue
        ref = refs.get((row.get("resource"), row.get("locale")))
        entry = english.get((row.get("resource_name"), row.get("key")))
        # The file left the config, or the English changed since the preview: the answer was made for other text.
        if ref is None or entry is None or value_hash(entry.english) != row.get("english_hash"):
            result.stale.append({**row, "why": "english_changed"})
            continue
        extra = _extra(row)
        # A kept answer with keywords the run never makes is not written: it is refused, never guessed at.
        if extra is None:
            result.refused.append({**row, "why": "damaged_preview"})
            continue
        provenance = runner.engine_provenance(row.get("model") or "", row.get("model_digest"),
                                              row.get("prompt_version") or runner.PROMPT_VERSION)
        previous = row.get("previous")
        kept_extra = {**extra, "create_missing": True}
        # Stored as plain JSON.
        if "rule_rows" in kept_extra:
            kept_extra["rule_rows"] = list(kept_extra["rule_rows"])
        row_id = store.stage([holding_store.StagedAnswer(
            run_id=run_id, writer=holding.WRITER_PREVIEW, resource=ref.path, resource_name=row["resource_name"],
            key=row["key"], locale=row["locale"], english=entry.english,
            previous=previous if isinstance(previous, str) else None, value=row["value"],
            provenance=asdict(provenance), model=row.get("model") or "", model_digest=row.get("model_digest"),
            prompt_version=provenance.prompt_version or "", commit_extra=kept_extra)])[0]
        # The audit and the write are pinned to the previewed text: one saved since is never overwritten.
        outcome, detail = holding.process(project, store, parking, store.get(row_id), run_id, ref)
        if outcome == runner.WRITTEN:
            result.written.append(row)
        elif outcome == runner.UNCHANGED:
            result.unchanged.append(row)
        elif store.get(row_id).state == holding_store.STALE:
            # Changed since the preview is its own outcome: previewing again is the fix, not a check to look at.
            why = "english_changed" if store.get(row_id).reason == holding.ENGLISH_CHANGED else "text_changed"
            result.stale.append({**row, "why": why})
        else:
            result.refused.append({**row, "why": detail or outcome})


__all__ = ["ACCEPT_SCHEMA", "AcceptInterrupted", "AcceptResult", "BackupError", "PREVIEW_SCHEMA", "PreviewError", "STALE", "accept",
           "discard", "document", "folder_for", "load", "path_for", "save"]
