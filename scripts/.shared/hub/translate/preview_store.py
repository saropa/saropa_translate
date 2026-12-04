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

import json
import os
from pathlib import Path

from hub.write.backup import BackupError, safe_name

# Under the tool's data folder (hub_root): one file per project, never inside the project.
FOLDER = "previews"
# Bumped when the saved shape changes, so an older build never misreads a newer file.
VERSION = 1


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
    # Another id means the screen showed a different preview than the one on file: refuse rather than guess.
    if data.get("preview") != preview_id:
        raise PreviewError(f"the kept preview of {project} is {data.get('preview')}, not {preview_id}; "
                           "preview the texts again")
    return data


def discard(hub_root: Path, project: str) -> None:
    """Forget the kept preview of *project* (after it was accepted); nothing when there is none."""
    path_for(hub_root, project).unlink(missing_ok=True)
