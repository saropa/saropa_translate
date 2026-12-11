"""Register a project with the hub (``projects add``).

Two writes, both atomic JSON (``project_config._io``):

1. the per-machine registry (``registry.yaml``, JSON content until a YAML
   reader is approved): an entry ``{"path", "active": false,
   "migration_approved": false}``. Other entries and top-level fields are
   kept as they are. ``add`` never sets ``migration_approved``: the owner
   approves each project's migration (ruling D30) with ``projects approve``,
   which calls ``set_approval``.
2. ``<project>/.saropa/translate/config.yaml``, built from the catalogs
   ``project_config.detect`` finds, only when the project has no config
   yet. An existing config is never overwritten; it is validated and its
   problems are reported.

Every registry change runs under the hub's write lock (``lock.py``), so two
writers never drop each other's change.

Nothing in the project's catalogs is read or written: detection looks at
file names only, so this module never needs the catalog adapters.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from hub.project_folder import keep_committed, project_folder
from hub.project_config import CONFIG_DIR, ConfigError, config_path, detect, parse
from hub.project_config import load as load_config
from hub.project_config._io import JsonFileError, read_object, write_json_atomic

from . import paths, registry
from .lock import locked

# Outcomes of one ``add``.
ADDED = "added"
ALREADY = "already"
REFUSED = "refused"
# Config outcomes.
CONFIG_WRITTEN = "written"
CONFIG_KEPT = "kept"
CONFIG_INVALID = "invalid"
CONFIG_NONE = "none"
# Detected and kept in the hub data folder; nothing written into the project.
CONFIG_HUB = "hub"
CONFIG_FILE = "config.yaml"


@dataclass
class AddResult:
    """What ``add`` did for one folder."""

    status: str
    name: str
    path: Path
    config: str = CONFIG_NONE
    resources: list[dict] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _same(a: Path, b: Path) -> bool:
    """True when two paths name one folder (case-folded, as on Windows)."""
    return str(Path(a).resolve()).casefold() == str(Path(b).resolve()).casefold()


def _config(folder: Path, name: str, hub_file: Path | None = None) -> tuple[str, list[dict], list[str]]:
    """Validate an existing config, or detect and write a new one."""
    if config_path(folder) is not None:
        try:
            cfg = load_config(folder, name)
        except ConfigError as exc:
            return CONFIG_INVALID, [], list(exc.problems)
        return CONFIG_KEPT, [{"name": r.name, "adapter": r.adapter, "locales": list(r.locales)}
                             for r in cfg.resources], []
    # The folder lets page texts (saropa.com) bring the site's own do-not-translate names.
    data = detect.build_config(name, detect.detect(folder), folder)
    if data is None:
        return CONFIG_NONE, [], []
    # Validated before writing, so a detection mistake never leaves a config the audit refuses.
    try:
        parse(data, name, label=f"{CONFIG_DIR}/{CONFIG_FILE}")
    except ConfigError as exc:
        return CONFIG_INVALID, [], list(exc.problems)
    # *hub_file* keeps the project untouched until the person saves the settings into it.
    write_json_atomic(hub_file or project_folder(folder) / CONFIG_FILE, data)
    # A file written into the project must not be hidden by an ignored .saropa/ folder.
    if hub_file is None:
        keep_committed(folder)
    return CONFIG_HUB if hub_file else CONFIG_WRITTEN, [{"name": r["name"], "adapter": r["adapter"], "locales": r.get("locales", data["locales"])}
                            for r in data["resources"]], []


@locked
def set_approval(root: Path, name: str, approved: bool) -> registry.RegisteredProject:
    """Record the owner's migration approval of project *name* (ruling D30) and return the new entry.

    The one function that changes ``migration_approved``. It is called only
    from the owner's explicit ``projects approve`` / ``projects revoke``
    command (which refuses in an agent session); nothing in the hub calls it
    on its own. Every other field and entry of the registry is kept as is.
    Raises LookupError when *name* is not registered and
    registry.RegistryError when the registry is damaged.
    """
    projects = registry.load(root)
    # Only a registered project has an approval to change.
    if registry.find(projects, name) is None:
        raise LookupError(name)
    target = paths.registry_file(root)
    assert target is not None  # load() found entries, so the file exists
    try:
        data = read_object(target, label=target.name) or {}
    except JsonFileError as exc:
        raise registry.RegistryError(str(exc)) from exc
    data["projects"][name]["migration_approved"] = bool(approved)
    write_json_atomic(target, data)
    entry = registry.find(registry.load(root), name)
    assert entry is not None  # written just above
    return entry


@locked
def _set_field(root: Path, name: str, field_name: str, value: object) -> registry.RegisteredProject:
    """Write one field of one registry entry, keeping every other field and entry; returns the new entry.

    Raises LookupError when *name* is not registered and
    registry.RegistryError when the registry is damaged or the new value
    breaks the registry schema (checked by reading the result back).
    """
    projects = registry.load(root)
    # Only a registered project has fields to change.
    if registry.find(projects, name) is None:
        raise LookupError(name)
    target = paths.registry_file(root)
    assert target is not None  # load() found entries, so the file exists
    try:
        data = read_object(target, label=target.name) or {}
    except JsonFileError as exc:
        raise registry.RegistryError(str(exc)) from exc
    data["projects"][name][field_name] = value
    # Checked before writing, with the reader's own rules, so a bad value never reaches the file.
    registry._entry(target.name, name, data["projects"][name])
    write_json_atomic(target, data)
    entry = registry.find(registry.load(root), name)
    assert entry is not None  # written just above
    return entry


def set_active(root: Path, name: str, active: bool) -> registry.RegisteredProject:
    """Include or leave out project *name* in background and idle runs (row E1, edited on Setup > Projects).

    Only the tool's own registry is written; nothing in the project. Not an
    approval: it never lets the tool write into the project (ruling D30).
    """
    return _set_field(root, name, "active", bool(active))


# Directions of ``move``, in one place (the CLI and the Projects page send them).
MOVE_UP = "up"
MOVE_DOWN = "down"
MOVES = (MOVE_UP, MOVE_DOWN)


@locked
def move(root: Path, name: str, direction: str) -> list[registry.RegisteredProject]:
    """Move project *name* one place up or down in the owner's priority order; returns the new order.

    Writes the full ``order`` list (every registered name), so the order is
    explicit from the first move on. Moving the first project up, or the
    last one down, leaves the order as it is. Only the tool's registry is
    written, never the project. Raises LookupError when *name* is not
    registered, ValueError for an unknown direction and
    registry.RegistryError when the registry is damaged.
    """
    # Checked first so a typo never rewrites the registry.
    if direction not in MOVES:
        raise ValueError(direction)
    projects = registry.load(root)
    names = [p.name for p in projects]
    if name not in names:
        raise LookupError(name)
    i = names.index(name)
    j = i - 1 if direction == MOVE_UP else i + 1
    # At either end there is nowhere to go; the current order is the answer.
    if 0 <= j < len(names):
        names[i], names[j] = names[j], names[i]
    target = paths.registry_file(root)
    assert target is not None  # load() found entries, so the file exists
    try:
        data = read_object(target, label=target.name) or {}
    except JsonFileError as exc:
        raise registry.RegistryError(str(exc)) from exc
    data[registry.ORDER_KEY] = names
    write_json_atomic(target, data)
    return registry.load(root)


def set_locales(root: Path, name: str, locales: list[str]) -> registry.RegisteredProject:
    """Limit background runs of project *name* to *locales*; empty means every language (plan row E3)."""
    return _set_field(root, name, "locales", list(locales))


@locked
def add(root: Path, folder: Path, name: str | None = None, *, hub_config: bool = False) -> AddResult:
    """Register *folder* under *name* (default: the folder name) in the hub at *root*.

    Raises registry.RegistryError when the registry file is damaged (it is
    never replaced by an empty one).
    """
    folder = Path(folder).resolve()
    name = name or folder.name
    if not folder.is_dir():
        return AddResult(REFUSED, name, folder, problems=["not a folder"])
    if not registry.valid_name(name):
        return AddResult(REFUSED, name, folder, problems=["name must be letters, digits, '_', '.', '-'"])
    existing = registry.load(root)
    for project in existing:
        # Same folder again: report it under its registered name and still check the config.
        if _same(project.path, folder):
            kept = paths.hub_config_file(root, project.name) if hub_config else None
            status, resources, problems = _config(folder, project.name, kept)
            return AddResult(ALREADY, project.name, folder, status, resources, problems)
    if registry.find(existing, name) is not None:
        return AddResult(REFUSED, name, folder, problems=["name is registered for another folder; pass --name"])
    status, resources, problems = _config(folder, name, paths.hub_config_file(root, name) if hub_config else None)
    target = paths.registry_file(root) or (root / paths.REGISTRY_FILES[0])
    try:
        data = read_object(target, label=target.name) or {"schema": registry.SCHEMA, "projects": {}}
    except JsonFileError as exc:
        raise registry.RegistryError(str(exc)) from exc
    # Registered projects start excluded from background and idle runs: registering
    # (often silent, on the first check) is not the owner's choice to run it unattended.
    data.setdefault("projects", {})[name] = {"path": str(folder), "active": False, "migration_approved": False}
    write_json_atomic(target, data)
    return AddResult(ADDED, name, folder, status, resources, problems)
