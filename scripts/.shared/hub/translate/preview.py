"""The kept answers of a preview run, and accepting them (UI plan 4.8; owner ruling in section 10).

"Try on This Project's Texts" on Setup > Compare Models runs the model on the
first texts of a project and shows the translations. The owner ruled that it
writes nothing to the project until the person accepts them. So:

* ``run <project> --preview`` translates as a real run does (same plan, same
  ladder, same checks) but keeps each answer (``runner.execute(keep=...)``)
  and saves them here, in the tool's own data folder, never the project;
* ``run <project> --accept-preview ID`` writes the kept answers through
  ``commit_value`` under a new run id. ``commit_value`` backs each file up
  before its first write, so ``restore <project> --run ID --apply`` (the
  screens' shared Undo) takes the accepted texts back.

One preview per project is kept: a new preview replaces the older one, and an
accepted preview is removed, so the same answers are never written twice.

An answer is written only while what it was made against still holds: the
English has the same hash and the text on disk is still the one the preview
saw (``commit_value(check_previous=True)``). Otherwise it is skipped as
``stale`` and the person previews again. The write path stays the last judge
(protected, approved and blocked texts are refused there as in any run).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.memory._common import value_hash
from hub.write.backup import BackupError, safe_name
from hub.write.commit import CHANGED_SINCE_PLAN, ProjectRef, RefusedWrite, commit_value, end_run

from . import runner

# Under the tool's data folder (hub_root): one file per project, never inside the project.
FOLDER = "previews"
# Bumped when the saved shape changes, so an older build never misreads a newer file.
VERSION = 1
# The JSON schema names of the preview document and of the accept result (docs/contracts/run-preview.v1.md).
PREVIEW_SCHEMA = "run-preview.v1"
ACCEPT_SCHEMA = "run-accept.v1"
# Outcome of a kept answer whose English or text on disk changed since the preview.
STALE = "stale"


class PreviewError(RuntimeError):
    """No preview to accept (none kept, another id, or a damaged file); the message says which."""


def path_for(hub_root: Path, project: str) -> Path:
    """``<hub_root>/previews/<project>.json``; the name is checked so it cannot leave the folder."""
    return Path(hub_root) / FOLDER / f"{safe_name(project, 'project name')}.json"


def save(hub_root: Path, document: dict) -> Path:
    """Keep *document* (one preview of one project), replacing an older one; returns the file.

    Written through a temp file and a rename, so a crash never leaves half a preview that accept could
    misread.
    """
    path = path_for(hub_root, document["project"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"version": VERSION, **document}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def load(hub_root: Path, project: str, preview_id: str) -> dict:
    """The kept preview *preview_id* of *project*; PreviewError when there is none of that id.

    The id must match: a screen that shows an older preview must never accept a newer one it has not shown.
    """
    try:
        path = path_for(hub_root, project)
    except BackupError as exc:
        # A project name that is not a safe file name can have no kept preview; said as such, not a crash.
        raise PreviewError(str(exc)) from exc
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PreviewError(f"no preview is kept for {project}; preview the texts again") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PreviewError(f"the kept preview of {project} cannot be read: {exc}") from exc
    # A file of another shape (damaged, or from a newer build) is never guessed at.
    if not isinstance(data, dict) or data.get("version") != VERSION or not isinstance(data.get("items"), list):
        raise PreviewError(f"the kept preview of {project} is not one this version can read")
    if data.get("preview") != preview_id:
        raise PreviewError(f"the kept preview of {project} is {data.get('preview')}, not {preview_id}; "
                           "preview the texts again")
    return data


def discard(hub_root: Path, project: str) -> None:
    """Forget the kept preview of *project* (after it was accepted); nothing when there is none."""
    path_for(hub_root, project).unlink(missing_ok=True)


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


def accept(project: ProjectRef, data: dict, run_id: str) -> AcceptResult:
    """Write every passing answer of the kept preview *data* through ``commit_value``; see the module doc.

    A failure part-way (BackupError: no backup, no write; or another OSError) raises ``AcceptInterrupted``
    after the run was ended, carrying what was already written, so the caller can still offer its Undo.
    """
    result = AcceptResult(run_id)
    refs = _refs(project)
    english = runner._english_entries(project)  # noqa: SLF001 - the English as the run plans it
    try:
        _accept_rows(project, data, run_id, result, refs, english)
    except OSError as exc:
        # Fix: an error part-way left the run open, so the texts already written were never re-verified,
        # and the caller lost the run id that undoes them. The run is ended, then the partial result raised.
        result.restored = end_run(run_id).restored
        raise AcceptInterrupted(exc, result) from exc
    # The run-end check re-reads every written value, as after any run, and puts back one that did not land.
    result.restored = end_run(run_id).restored
    return result


def _accept_rows(project: ProjectRef, data: dict, run_id: str, result: AcceptResult, refs, english) -> None:
    """The write loop of ``accept``: each kept answer is written, refused or skipped as stale into *result*."""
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
        try:
            # check_previous: a text someone wrote since the preview is never overwritten by it.
            done = commit_value(project, ref, row["key"], row["locale"], row["value"], provenance, run_id=run_id,
                                create_missing=True, expect_previous=row.get("previous"), check_previous=True,
                                **extra)
        except RefusedWrite as exc:
            reasons = list(exc.reasons)
            # Changed since the preview is its own outcome: previewing again is the fix, not a check to look at.
            if CHANGED_SINCE_PLAN in reasons:
                result.stale.append({**row, "why": "text_changed"})
            else:
                result.refused.append({**row, "why": ", ".join(reasons) or str(exc)})
            continue
        (result.written if done.changed else result.unchanged).append(row)


__all__ = ["ACCEPT_SCHEMA", "AcceptInterrupted", "AcceptResult", "BackupError", "PREVIEW_SCHEMA", "PreviewError", "STALE", "accept",
           "discard", "document", "load", "path_for", "save"]
