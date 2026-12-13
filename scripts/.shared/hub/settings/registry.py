"""Project registry reader (hub plan 9.3; read only in WS07).

The registry is per machine and names each project with its root folder.
This module reads it; ``hub.settings.register`` adds entries (``projects add``).
Schema (JSON until a YAML reader is approved)::

    {"schema": "registry.v1",
     "projects": {"saropa_lints": {"path": "D:\\\\path\\\\saropa_lints", "active": false,
                                   "migration_approved": false, "locales": ["de"]}},
     "order": ["saropa_lints"],
     "schedule": {...}}

``order`` is the owner's priority of projects (Setup > Projects, owner ruling:
one central page with on/off and sort order). ``load`` returns projects in
that order; names not listed follow by name, and a listed name that is no
longer registered is ignored. Background and idle jobs are queued in this
order. There is no per-project run window: the window is chosen per run on
Run > Translate (settings UI ruling O-S6).

``migration_approved`` records the owner's per-project migration approval
(ruling D30); how the owner records it is still open, so it defaults to
false and a project is never editable by accident. Root paths stay in the
registry and never reach audit JSON (contract C5).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from hub.project_config._io import JsonFileError, read_object

from . import paths

SCHEMA = "registry.v1"
# Top-level key holding the owner's project priority (first runs first).
ORDER_KEY = "order"
# Project names are file stems and C5 identifiers: no separators, no spaces.
NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class RegistryError(ValueError):
    """The registry file exists but is damaged or breaks the schema."""


@dataclass(frozen=True)
class RegisteredProject:
    """One registry entry.

    Fields:
        name: registry key, also the project name in C5 and C15.
        path: project root on this machine (never written to C5).
        active: whether the project is included in background and idle runs (and the
            every-project commands); off unless the owner turns it on.
        migration_approved: owner approval of this project's migration (D30).
        locales: locales the registry limits runs to, empty for "all".
    """

    name: str
    path: Path
    active: bool
    migration_approved: bool
    locales: tuple[str, ...] = ()


def valid_name(name: object) -> bool:
    """True when *name* can be a project name (registry key, file stem)."""
    return isinstance(name, str) and bool(NAME_PATTERN.match(name)) and ".." not in name


def load(root: Path) -> list[RegisteredProject]:
    """Every registered project in the owner's priority order (then by name); empty without a registry."""
    path = paths.registry_file(root)
    # No registry yet: no projects, which status reports as such.
    if path is None:
        return []
    try:
        data = read_object(path, label=path.name)
    except JsonFileError as exc:
        raise RegistryError(str(exc)) from exc
    assert data is not None  # registry_file only returns existing files
    # A different schema means fields changed meaning; refuse to guess.
    if data.get("schema") != SCHEMA:
        raise RegistryError(f"{path.name}: schema must be {SCHEMA!r}, got {data.get('schema')!r}")
    projects = data.get("projects", {})
    # The plan's layout is a mapping keyed by name; a list would lose that key.
    if not isinstance(projects, dict):
        raise RegistryError(f"{path.name}: projects must be an object keyed by project name")
    out = [_entry(path.name, name, raw) for name, raw in projects.items()]
    return sort_by_order(out, _order(path.name, data.get(ORDER_KEY)))


def _order(label: str, raw: object) -> list[str]:
    """The registry's ``order`` list; empty when absent. Refuses any other shape, like every field."""
    # Absent: a registry from before the Projects page; every project sorts by name.
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise RegistryError(f"{label}: order must be a list of project names")
    return raw


def sort_by_order(projects: list[RegisteredProject], order: list[str]) -> list[RegisteredProject]:
    """*projects* in *order* (first is highest priority); unlisted ones after, by name.

    Names in *order* that are not registered are skipped, so removing a project
    by hand never breaks the registry.
    """
    rank = {name: i for i, name in enumerate(dict.fromkeys(order))}
    # Unlisted projects share one rank past the end, so their name decides among them.
    return sorted(projects, key=lambda p: (rank.get(p.name, len(rank)), p.name))


def _entry(label: str, name: str, raw: object) -> RegisteredProject:
    """One validated entry; every problem names the project."""
    # The name becomes a file stem and a C5 identifier.
    if not valid_name(name):
        raise RegistryError(f"{label}: project name {name!r} must be letters, digits, '_', '.', '-'")
    if not isinstance(raw, dict):
        raise RegistryError(f"{label}: project {name!r} must be an object")
    root = raw.get("path")
    # Without a root folder nothing can be read for the project.
    if not isinstance(root, str) or not root.strip():
        raise RegistryError(f"{label}: project {name!r} needs a path")
    for flag in ("active", "migration_approved"):
        # A string "false" would read as true; only real booleans are accepted.
        if flag in raw and not isinstance(raw[flag], bool):
            raise RegistryError(f"{label}: project {name!r}: {flag} must be true or false")
    locales = raw.get("locales", [])
    # "all" is the plan's spelling for no limit.
    if locales == "all":
        locales = []
    if not isinstance(locales, list) or not all(isinstance(x, str) and x for x in locales):
        raise RegistryError(f"{label}: project {name!r}: locales must be a list of tags or \"all\"")
    # Off when absent: a project joins background and idle runs only when the owner
    # includes it (owner ruling: single-project focus by default), never by registering.
    return RegisteredProject(name=name, path=Path(root), active=raw.get("active", False),
                             migration_approved=raw.get("migration_approved", False),
                             locales=tuple(locales))


def find(projects: list[RegisteredProject], name: str) -> RegisteredProject | None:
    """The entry called *name* (exact match), or None."""
    for project in projects:
        # Exact: names are file stems and C5 keys, so case matters.
        if project.name == name:
            return project
    return None
