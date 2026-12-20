"""The Logs views of the live dashboard: which logs exist, and the text of one (owner: "surfaced in the web views").

``listing(folders)`` lists the newest logs of the given folders (the
``log_layout`` dated layout and the old flat files), newest first, each with
an ``id``. ``read(folders, id, offset)`` returns the text of the log with
that id from a byte offset, for a live tail.

Safety: the page sends an id, never a path. An id is a hash of a path the
listing itself found, and ``read`` answers only ids in the listing built at
that moment, so no request can name a file outside the logs folders
(no path traversal, no arbitrary file read).

``folders(hub_root)`` is where the helper looks: the hub's dated reports
folder, the tool's legacy reports folder (``data_paths.reports_dir``), and
each registered project's ``reports`` folder (``log_layout.project_reports``,
which gives the hub folder for a protected project).
"""
from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

import data_paths
import log_layout

# How many logs a listing holds; also the set an id is resolved against.
LIMIT = 200
# The most text one read returns (a live tail asks again from the offset it got).
READ_BYTES = 256 * 1024


# The one id rule (log_layout), kept under this name for the views' callers.
log_id = log_layout.log_id


def folders(hub_root: Path | str) -> list[Path]:
    """Every folder the Logs views read, without repeats: hub reports, legacy reports, each project's reports."""
    found: list[Path] = [log_layout.hub_reports(), data_paths.reports_dir()]
    try:
        from hub.engines.gate import _target_paths  # noqa: PLC0415 - puts target_paths on sys.path for the rule

        _target_paths()
        from hub.settings import registry  # noqa: PLC0415

        for entry in registry.load(Path(hub_root)):
            found.append(log_layout.project_reports(entry.path))
    except Exception as exc:  # noqa: BLE001 - an unreadable registry still lists the hub's own logs
        # Logged with context (was silent): project logs are missing from the list, and the record says why.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note("logs_view registry read for project log folders", exc)
    unique: dict[str, Path] = {}
    for folder in found:
        unique.setdefault(str(Path(folder).resolve()).lower(), Path(folder))
    return list(unique.values())


def others(hub_root: Path | str) -> list[Path]:
    """The tool's machine logs the Logs views also list: records in the hub data folder and the old one, errors.log, runs."""
    local = os.environ.get("LOCALAPPDATA", "").strip()
    old = Path(local) / "saropa-translate" if local else None
    # The old data folder is read only while it exists and is not the hub folder itself.
    legacy = [old] if old is not None and old.is_dir() and old.resolve() != Path(hub_root).resolve() else []
    return log_layout.find_other_logs(hub_root, legacy, [*folders(hub_root), *([old / "reports"] if old else [])])


def listing(where: Iterable[Path | str], limit: int = LIMIT, others: Iterable[Path | str] = ()) -> list[dict]:
    """The newest logs in *where*, newest first: id, name, what ran, project, start, outcome, size, path.

    *others* are the tool's machine logs (``log_layout.find_other_logs``): listed in the same order, each with its
    ``kind`` and a neutral outcome, so the helper's records, errors.log and a benchmark run are found here too.
    """
    rows = []
    for path in log_layout.find_logs(where, limit):
        info = log_layout.describe(path)
        info["id"] = log_id(path)
        rows.append(info)
    for path in others:
        info = log_layout.describe(Path(path))
        kind = log_layout.kind_of(path)
        info.update(kind=kind, id=log_id(path), outcome="unknown")
        # A benchmark run's file is always called results.jsonl: the run's folder names it.
        if kind == "bench":
            info.update(what=Path(path).parent.name, name=f"{Path(path).parent.name}/results.jsonl")
        rows.append(info)
    # One list, newest write first (the start time of a run log is text in another format, so the file time orders).
    rows.sort(key=lambda r: Path(r["path"]).stat().st_mtime if Path(r["path"]).exists() else 0, reverse=True)
    return rows[:limit]


def view(hub_root: Path | str) -> dict:
    """The ``logs`` view: the folders read (for the empty state) and the listing."""
    where = folders(hub_root)
    return {"folders": [str(f) for f in where], "hub_folder": str(log_layout.hub_reports()),
            "logs": listing(where, others=others(hub_root))}


def read(where: Iterable[Path | str], wanted: str, offset: int = 0, other_files: Iterable[Path | str] = ()) -> dict | None:
    """The ``log`` view for id *wanted* from byte *offset*; None when the id is not in the current listing."""
    for row in listing(where, others=other_files):
        # Only an id the listing just produced is answered: the page can never name a path.
        if row["id"] == wanted:
            text, after = log_layout.read_from(row["path"], max(0, int(offset)), READ_BYTES)
            # Read again after the text so the outcome matches what was read (a run that just ended).
            fresh = log_layout.describe(Path(row["path"]))
            fresh["id"] = wanted
            # cut: a first read (offset 0) of a log longer than one read starts at its newest part
            # (log_layout.read_from), so the page can say the top of the file is not shown.
            cut = offset <= 0 and after > READ_BYTES
            return {**fresh, "text": text, "offset": after, "cut": cut}
    return None
