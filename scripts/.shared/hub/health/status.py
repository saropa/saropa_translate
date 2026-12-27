"""One row per registered project for the Status screen (``projects status --json``).

Read only and fast: it opens the record each project check saved (``last.json``)
and looks up the newest file of each link. Nothing is checked, scanned or
translated here, and old audit files are never read.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub import project_config
from hub.settings import paths

from . import store

SCHEMA = "projects-status.v1"
# The log and report folders of a project are one per day.
_DAY = re.compile(r"^\d{8}$")


def _newest_log(project: Path) -> str | None:
    """The newest ``*.log`` under the project's ``reports/`` (day folders, newest first), or None."""
    reports = project / "reports"
    try:
        days = sorted((d for d in reports.iterdir() if d.is_dir() and _DAY.match(d.name)), reverse=True)
        for day in days:
            # Names start with date and time, so the last by name is the newest.
            logs = sorted(day.glob("*.log"))
            if logs:
                return str(logs[-1])
    except OSError:
        # No reports folder (or an unreadable one): there is nothing to open.
        return None
    return None


def _newest_report(hub: Path, name: str) -> str | None:
    """The newest saved report of what is still left (the readable ``.md``), or None."""
    from hub.failed_report import store as reports  # noqa: PLC0415 - loaded on use

    try:
        rows = reports.listed(hub, name)
    except (OSError, ValueError):
        return None
    found = [(r.generated_at, r.md) for r in rows if Path(r.md).is_file()]
    return max(found)[1] if found else None


def _newest_handover(hub: Path, name: str) -> str | None:
    """The newest saved brief for an AI tool, or None."""
    from hub.handover import store as briefs  # noqa: PLC0415 - loaded on use

    try:
        for brief in briefs.listed(hub, name):
            file = briefs.folder_for(hub, name, brief) / briefs.MARKDOWN
            if file.is_file():
                return str(file)
    except (briefs.StoreError, OSError):
        return None
    return None


def _config_file(hub: Path, project: Path, name: str) -> str | None:
    """The settings file in use: the project's own, else the copy in the tool's folder."""
    try:
        own = project_config.config_path(project)
    except OSError:
        own = None
    if own is not None:
        return str(own)
    held = paths.hub_config_file(hub, name)
    return str(held) if held.is_file() else None


def row(hub: Path, entry) -> dict:
    """The row of one registered project (``registry.RegisteredProject``)."""
    from daemon import rule_english  # noqa: PLC0415 - the helper's rule-made English

    project = Path(entry.path)
    found = project.is_dir()
    last = store.load_last(hub, project) if found else None
    # A record saved before the counts were kept has none: the project reads as not checked yet.
    counted = last.get("coverage") if last else None
    return {"name": entry.name, "path": str(entry.path), "found": found,
            "checked_at": last["at"] if counted else None, "coverage": counted,
            "config": _config_file(hub, project, entry.name) if found else None,
            "log": _newest_log(project) if found else None,
            "report": _newest_report(hub, entry.name),
            "handover": _newest_handover(hub, entry.name),
            "rule_run": rule_english.undoable_run(hub, entry.name)}


def document(hub: Path, projects) -> dict:
    """The ``projects-status.v1`` document, in the owner's priority order."""
    return {"schema": SCHEMA, "projects": [row(hub, p) for p in projects]}
