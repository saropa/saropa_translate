"""The kept preview file of a project, in the tool's data folder (UI plan 4.8; see ``hub.translate.preview``).

Split out of ``hub.translate.preview`` so the module that writes this file
never imports the catalog adapters: the hub source scan
(``hub/tests/test_write_source_scan.py``, plan 3.9) refuses any module that
both knows catalog formats and writes files, because that is how a catalog
write could bypass ``hub.write.commit_value``. The preview file holds model
answers for review; it is never a catalog and never lives inside a project.
``hub.translate.preview`` re-exports every name here, so callers are unchanged.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from hub.write.backup import BackupError, safe_name

# Under the tool's data folder (hub_root): one folder per project with one file per model, never inside the project.
FOLDER = "previews"
# The file of a preview run with no model named (each language's own model was used).
DEFAULT_SLOT = "default"
# Bumped when the saved shape changes, so an older build never misreads a newer file.
VERSION = 1


class PreviewError(RuntimeError):
    """No preview to accept (none kept, another id, or a damaged file); the message says which."""


def folder_for(hub_root: Path, project: str) -> Path:
    """``<hub_root>/previews/<project>``; the name is checked so it cannot leave the folder."""
    return Path(hub_root) / FOLDER / safe_name(project, "project name")


def path_for(hub_root: Path, project: str, model: str = "") -> Path:
    """The kept preview of *project* made with *model* (``""``: no model named).

    A model tag holds ``/`` and ``:``, which a file name cannot, so the name is a short hash of the tag.
    """
    slot = hashlib.sha256(model.lower().encode("utf-8")).hexdigest()[:16] if model else DEFAULT_SLOT
    return folder_for(hub_root, project) / f"{slot}.json"


def save(hub_root: Path, document: dict, model: str = "") -> Path:
    """Keep *document* (one preview of one project with one model), replacing that model's older one; returns the file.

    One per model, so comparing several models on a project leaves every result acceptable (Setup >
    Compare Models); a single file kept only the last model's answers.

    Written through a temp file and a rename, so a crash never leaves half a preview that accept could
    misread.
    """
    path = path_for(hub_root, document["project"], model)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    # "slot" records which model's file this is, so accepting removes exactly this one.
    tmp.write_text(json.dumps({"version": VERSION, "slot": model, **document}, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)
    return path


def load(hub_root: Path, project: str, preview_id: str) -> dict:
    """The kept preview *preview_id* of *project*; PreviewError when there is none of that id.

    The id must match: a screen that shows an older preview must never accept a newer one it has not shown.
    """
    try:
        folder = folder_for(hub_root, project)
    except BackupError as exc:
        # A project name that is not a safe file name can have no kept preview; said as such, not a crash.
        raise PreviewError(str(exc)) from exc
    unreadable: str | None = None
    kept: list[str] = []
    # No folder lists nothing, which reads as "no preview is kept".
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            # One damaged file must not hide another model's good preview.
            unreadable = f"the kept preview of {project} cannot be read: {exc}"
            continue
        # A file of another shape (damaged, or from a newer build) is never guessed at.
        if not isinstance(data, dict) or data.get("version") != VERSION or not isinstance(data.get("items"), list):
            unreadable = f"the kept preview of {project} is not one this version can read"
            continue
        if data.get("preview") == preview_id:
            return data
        kept.append(str(data.get("preview")))
    # Another id means the screen showed a different preview than any on file: refuse rather than guess.
    if kept:
        raise PreviewError(f"the kept preview of {project} is {', '.join(kept)}, not {preview_id}; "
                           "preview the texts again")
    raise PreviewError(unreadable or f"no preview is kept for {project}; preview the texts again")


def discard(hub_root: Path, project: str, model: str = "") -> None:
    """Forget the kept preview of *project* made with *model* (after it was accepted); nothing when there is none."""
    path_for(hub_root, project, model).unlink(missing_ok=True)
