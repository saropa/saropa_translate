"""Interim project loader for ``set`` and ``check`` (WS09), until WS07's config loader is merged.

Reads ``<project>/.saropa-translate/config.json``: the JSON form of the
schema WS07 task 1 accepts until the YAML reader is decided (PyYAML is a
new dependency and needs the owner's permission). Only the fields the write
path uses are read:

``name``
    project name (defaults to the folder name).
``resources``
    list of resource configs, each with ``adapter`` plus that adapter's keys (C4).
``dnt_terms``
    list of do-not-translate terms.
``parity_exceptions``
    list of objects ``{"pattern", "approved"}`` (key glob and approval
    date); an entry without an approval date is refused (WS07 task 3 rule).

When WS07's loader lands, ``load_project`` becomes a thin call to it; the
WS09 plan lists this under "Open items found".
"""
from __future__ import annotations

import json
from pathlib import Path

from hub.memory._common import STATE_FOLDER

from .commit import ProjectRef

CONFIG_JSON = "config.json"


class ProjectConfigError(ValueError):
    """The project config is missing, unreadable or incomplete."""


def load_project(root: Path, backup_root: Path | None = None) -> ProjectRef:
    """The ProjectRef of the project at *root*; ProjectConfigError on any problem."""
    root = Path(root).resolve()
    path = root / STATE_FOLDER / CONFIG_JSON
    # No config means the project is not set up for the hub; never guess resources.
    if not path.is_file():
        raise ProjectConfigError(f"no {STATE_FOLDER}/{CONFIG_JSON} in {root}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProjectConfigError(f"{path}: unreadable: {exc}") from exc
    # The top level must be an object of named fields.
    if not isinstance(data, dict):
        raise ProjectConfigError(f"{path}: top level must be an object")
    resources = data.get("resources")
    # An empty resource list would make check pass on nothing (plan 3.10 Q1, Q2).
    if not isinstance(resources, list) or not resources or not all(isinstance(r, dict) for r in resources):
        raise ProjectConfigError(f"{path}: resources must be a non-empty list of objects")
    for number, res in enumerate(resources, start=1):
        # Without an adapter name no resource can be read.
        if not isinstance(res.get("adapter"), str):
            raise ProjectConfigError(f"{path}: resource {number} has no adapter")
    return ProjectRef(
        name=str(data.get("name") or root.name),
        root=root,
        resources=tuple(resources),
        dnt_terms=tuple(_strings(data.get("dnt_terms", []), path, "dnt_terms")),
        parity_exceptions=tuple(_exceptions(data.get("parity_exceptions", []), path)),
        backup_root=backup_root,
    )


def _strings(value, path: Path, what: str) -> list[str]:
    """A list of strings, or ProjectConfigError."""
    # A bare string would iterate as characters.
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ProjectConfigError(f"{path}: {what} must be a list of strings")
    return value


def _exceptions(value, path: Path) -> list[str]:
    """Parity exception patterns; objects need an approval date (plan 3.8)."""
    if not isinstance(value, list):
        raise ProjectConfigError(f"{path}: parity_exceptions must be a list")
    out = []
    for item in value:
        # Each exception must carry its approval date (a bare pattern has none).
        if isinstance(item, dict) and isinstance(item.get("pattern"), str) and item.get("approved"):
            out.append(item["pattern"])
        else:
            raise ProjectConfigError(f"{path}: parity exception {item!r} needs a pattern and an approval date")
    return out
