"""Saved failed-translation reports, per project, in the tool's own data folder.

Layout: ``<hub>/failed_reports/<project>/failed-<stamp>.json`` with its Markdown
twin ``failed-<stamp>.md`` and ``index.json`` (the list the screen reads, newest
first, so a check never opens the reports themselves).

Never the project folder: the report is made after every check, and a check
writes nothing into the project (UI style guide 7.10).

A new report is saved only when what it says changed (its fingerprint differs
from the newest saved one) and it lists at least one failed text, so a check
that finds the same failures adds no file. At most :data:`KEEP` reports are
kept; older ones are removed with their Markdown twin.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from hub.write.atomic import atomic_write_bytes
from hub.write.backup import BackupError, safe_name

from . import markdown

# The folder under the hub folder that holds every project's reports.
FOLDER = "failed_reports"
INDEX = "index.json"
INDEX_SCHEMA = "failed-reports-index.v1"
PREFIX = "failed-"
# Reports kept per project: enough to compare a few runs, few enough to stay a short list on the screen.
KEEP = 10


class StoreError(RuntimeError):
    """The report folder cannot be used (bad project name, unwritable disk)."""


@dataclass(frozen=True)
class Saved:
    """One saved report as the index lists it."""

    stamp: str
    generated_at: str
    fingerprint: str
    items: int
    languages: int
    json: str
    md: str

    def as_dict(self) -> dict:
        """JSON-ready form (the index row and the command's ``reports[]``)."""
        return {"stamp": self.stamp, "generated_at": self.generated_at, "fingerprint": self.fingerprint,
                "items": self.items, "languages": self.languages, "json": self.json, "md": self.md}


def folder_for(hub: Path, project: str) -> Path:
    """``<hub>/failed_reports/<project>``; StoreError when the name cannot be a folder name."""
    try:
        return Path(hub) / FOLDER / safe_name(project, "project name")
    except BackupError as exc:
        raise StoreError(str(exc)) from exc


def _row(data: object, folder: Path) -> Saved | None:
    """One index row, or None when it is damaged or its files are gone (a person may delete reports)."""
    if not isinstance(data, dict):
        return None
    try:
        row = Saved(str(data["stamp"]), str(data["generated_at"]), str(data["fingerprint"]), int(data["items"]),
                    int(data["languages"]), str(folder / Path(str(data["json"])).name),
                    str(folder / Path(str(data["md"])).name))
    except (KeyError, TypeError, ValueError):
        return None
    return row if Path(row.json).is_file() else None


def listed(hub: Path, project: str) -> list[Saved]:
    """The saved reports of *project*, newest first; empty when there are none or the index is unreadable."""
    folder = folder_for(hub, project)
    try:
        data = json.loads((folder / INDEX).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # No index yet, or a damaged one: the next save writes a new one.
        return []
    rows = data.get("reports") if isinstance(data, dict) else None
    return [r for r in (_row(d, folder) for d in rows or []) if r is not None]


def _stamp(generated_at: str) -> str:
    """``20261213T180734Z`` from ``2026-12-13T18:07:34Z``: sorts by time, no character Windows refuses."""
    return generated_at.replace("-", "").replace(":", "")


def _write_index(folder: Path, rows: list[Saved]) -> None:
    """Replace the index (atomic). The paths in it are file names: the folder may move with the hub folder."""
    body = {"schema": INDEX_SCHEMA, "reports": [{**r.as_dict(), "json": Path(r.json).name, "md": Path(r.md).name}
                                                for r in rows]}
    atomic_write_bytes(folder / INDEX, (json.dumps(body, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def _remove(row: Saved) -> None:
    """Remove a report and its Markdown twin; a file already gone or held open stays for the next prune."""
    for name in (row.json, row.md):
        try:
            Path(name).unlink(missing_ok=True)
        except OSError:
            pass


def save(hub: Path, project: str, doc: dict) -> tuple[Saved | None, list[Saved]]:
    """``(the new report or None, every saved report newest first)`` after saving *doc* when it is new.

    Nothing is written when *doc* lists no failed text or says what the newest
    saved report says. Raises StoreError when the folder or a file cannot be written.
    """
    rows = listed(hub, project)
    if not doc["items"] or (rows and rows[0].fingerprint == doc["fingerprint"]):
        return None, rows
    folder = folder_for(hub, project)
    base = PREFIX + _stamp(doc["generated_at"])
    # Two reports in one second (a check right after a run) get a counter instead of replacing the first.
    taken = {Path(r.json).stem for r in rows}
    stem, number = base, 2
    while stem in taken or (folder / f"{stem}.json").exists():
        stem = f"{base}-{number}"
        number += 1
    new = Saved(stem[len(PREFIX):], doc["generated_at"], doc["fingerprint"], doc["counts"]["items"],
                doc["counts"]["languages"], str(folder / f"{stem}.json"), str(folder / f"{stem}.md"))
    try:
        folder.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(Path(new.json), (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        atomic_write_bytes(Path(new.md), markdown.render(doc).encode("utf-8"))
        rows = [new, *rows]
        for old in rows[KEEP:]:
            _remove(old)
        rows = rows[:KEEP]
        _write_index(folder, rows)
    except OSError as exc:
        raise StoreError(str(exc)) from exc
    return new, rows
