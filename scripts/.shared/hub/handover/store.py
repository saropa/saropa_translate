"""Saved briefs, per project, in the tool's own data folder (never in the project).

Layout: ``<hub>/handovers/<project>/<brief id>/`` holding

* ``brief.json``: the brief, for a tool;
* ``brief.md``: the same brief as Markdown, for pasting into an AI tool;
* ``manifest.json``: what the files held when the brief was made, so a check can compare;
* ``check.json``: the newest check of this brief (written by a check, absent before the first one).

A brief is never written into the project: making one changes no translation file, and a check
writes nothing into the project either (UI style guide 7.10).
"""
from __future__ import annotations

import json
from pathlib import Path

from hub.write.atomic import atomic_write_bytes
from hub.write.backup import BackupError, case_collision, safe_name

# The folder under the hub folder that holds every project's briefs.
FOLDER = "handovers"
BRIEF, MARKDOWN, MANIFEST, CHECK = "brief.json", "brief.md", "manifest.json", "check.json"


class StoreError(RuntimeError):
    """The brief folder cannot be used (bad project name or brief id, unwritable disk)."""


def folder_for(hub: Path, project: str, brief_id: str | None = None) -> Path:
    """``<hub>/handovers/<project>[/<brief id>]``; StoreError when a name cannot be a folder name."""
    try:
        base = Path(hub) / FOLDER / safe_name(project, "project name")
        # Fix: "Foo" and "foo" opened one briefs folder on a case-insensitive disk, so one project listed, checked and
        # wrote the other's briefs. The folder belongs to the spelling that made it; any other spelling has none.
        if case_collision(base.parent, base.name):
            raise BackupError(f"the briefs folder for {project!r} belongs to a project spelled differently")
        # A brief id comes from a command line: it must be a plain folder name, never a path out of the folder.
        return base if brief_id is None else base / safe_name(brief_id, "brief id")
    except BackupError as exc:
        raise StoreError(str(exc)) from exc


def _encode(doc: dict) -> bytes:
    """UTF-8 JSON, two-space indent, non-ASCII kept (an AI tool reads the file as text)."""
    return (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def save(hub: Path, project: str, brief_id: str, brief: dict, markdown: str, manifest: dict) -> Path:
    """Write the three files of a new brief and return its folder; StoreError when a file cannot be written."""
    folder = folder_for(hub, project, brief_id)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(folder / BRIEF, _encode(brief))
        atomic_write_bytes(folder / MARKDOWN, markdown.encode("utf-8"))
        # The manifest goes last: a folder with a manifest is a complete brief (listed() relies on it).
        atomic_write_bytes(folder / MANIFEST, _encode(manifest))
    except OSError as exc:
        raise StoreError(str(exc)) from exc
    return folder


def _read(path: Path) -> dict | None:
    """A JSON object from *path*, or None when it is missing or damaged (a person may delete files)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# The parts of a manifest every reader indexes without a default, with the type each must have. A person may
# damage a saved manifest by hand; a reader must see "no such brief", never a KeyError traceback.
_MANIFEST_TEXT = ("id", "project", "group", "title", "locale", "language", "generated_at", "backup_run", "backup_root")


def _usable(doc: dict | None) -> bool:
    """True when *doc* has every part of a manifest the check, list and follow-up read (and of the right type)."""
    if doc is None:
        return False
    if not all(isinstance(doc.get(k), str) for k in _MANIFEST_TEXT):
        return False
    # root_run is optional (a chain of one has none), but a present one must be a run id.
    if doc.get("root_run") is not None and not isinstance(doc["root_run"], str):
        return False
    if not (isinstance(doc.get("part"), int) and isinstance(doc.get("parts"), int)):
        return False
    files = doc.get("files")
    if not (isinstance(files, dict) and all(isinstance(v, dict) and isinstance(v.get("keys"), dict) and "sha256" in v
                                            for v in files.values())):
        return False
    items = doc.get("items")
    # Each listed text carries the parts the check compares (from_value may be None: a key that had no value).
    return isinstance(items, list) and all(
        isinstance(i, dict) and all(isinstance(i.get(k), str) for k in ("id", "key", "file", "locale", "kind", "english"))
        and "from_value" in i for i in items)


def manifest(hub: Path, project: str, brief_id: str) -> dict | None:
    """The manifest of a saved brief, or None when there is no such brief (or its id is not a folder name).

    A manifest that is damaged (a part missing or of the wrong type) is no brief either.
    """
    try:
        doc = _read(folder_for(hub, project, brief_id) / MANIFEST)
    except StoreError:
        return None
    return doc if _usable(doc) else None


def brief(hub: Path, project: str, brief_id: str) -> dict | None:
    """The saved brief document, or None."""
    try:
        return _read(folder_for(hub, project, brief_id) / BRIEF)
    except StoreError:
        return None


def last_check(hub: Path, project: str, brief_id: str) -> dict | None:
    """The newest saved check of a brief, or None before the first check."""
    try:
        return _read(folder_for(hub, project, brief_id) / CHECK)
    except StoreError:
        return None


def save_check(hub: Path, project: str, brief_id: str, result: dict) -> None:
    """Keep the newest check of a brief (only the part a list needs); StoreError when it cannot be written."""
    keep = {"generated_at": result["generated_at"], "verdict": result["verdict"], "counts": result["counts"],
            "summary": result["summary"]}
    try:
        atomic_write_bytes(folder_for(hub, project, brief_id) / CHECK, _encode(keep))
    except OSError as exc:
        raise StoreError(str(exc)) from exc


def listed(hub: Path, project: str) -> list[str]:
    """The ids of the saved briefs of *project*, newest first; empty when there are none."""
    try:
        base = folder_for(hub, project)
    except StoreError:
        return []
    if not base.is_dir():
        return []
    found = []
    for child in base.iterdir():
        data = _read(child / MANIFEST) if child.is_dir() else None
        # A folder without a readable manifest is a half-made brief; it is not listed.
        if data is not None:
            found.append((str(data.get("generated_at", "")), child.name))
    # Time then id, newest first: two briefs of one second differ in the id's random part.
    return [name for _stamp, name in sorted(found, reverse=True)]
