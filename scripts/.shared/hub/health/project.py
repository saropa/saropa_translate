"""Which project a folder is, its settings, and its silent registration in the tool's data folder.

The open folder is the project (owner ruling: no control chooses it). This
module answers, for that folder:

* its name and whether the tool's data folder knows it (``registered``);
* its settings: the project's own ``.saropa/translate/config.*`` first, then
  the copy the tool keeps in its data folder, then what detection finds;
* what kind of project it is (Flutter, VS Code extension, web JSON).

A folder with translation files is registered on its first check, the way
``projects add --hub-config`` does it: the registry entry and any detected
settings go into the tool's data folder, never into the project. A folder
already registered is never registered again, so a settings copy changed
through ``projconf`` is not replaced by a fresh detection.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub import project_config as _pc
from hub.adapters import base
from hub.project_config import ProjectConfig, detect
from hub.settings import paths, register, registry
from hub.write import arb_manifest

from .catalogs import ReadError

# project.kind values (contract project-check.v1).
FLUTTER = "flutter"
VSCODE = "vscode_extension"
WEB = "web_json"
UNKNOWN = "unknown"
# The file every Flutter (and plain Dart) project has.
PUBSPEC = "pubspec.yaml"
# Reason keys of a failed check (catalog hub/l10n/locales/en/health.json).
ERROR_CONFIG = "health.error.config"
ERROR_UNREADABLE = "health.error.unreadable"
# Name used when the folder name has nothing a project name may hold.
FALLBACK_NAME = "project"
_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


@dataclass
class Found:
    """What the check knows about the folder before reading any text."""

    folder: Path
    name: str
    registered: bool = False
    kind: str = UNKNOWN
    config: ProjectConfig | None = None
    # English files of a project that has no other language yet: {resource, texts}.
    english_only: list[dict] = field(default_factory=list)
    # Key-scan resource configs of those English files ({name, adapter, source, pattern, locales: []}),
    # so the unused-text scan runs without settings: an English-only project has none to load.
    english_resources: list[dict] = field(default_factory=list)
    # Set when the check cannot go on: a health.error.* key, and the technical detail for the log.
    error: str | None = None
    detail: str = ""

    @property
    def config_stamp(self) -> str:
        """A hash of the settings in use; any change to them makes every stored verdict stale."""
        return hashlib.sha256(repr(self.config).encode("utf-8")).hexdigest()


def safe_name(folder: Path) -> str:
    """The folder name made into a valid project name (letters, digits, ``_ . -``)."""
    name = _UNSAFE.sub("_", Path(folder).name).strip("._-")
    # A name of only symbols (or a drive root) still needs some name.
    return name if registry.valid_name(name) else FALLBACK_NAME


def _same(a: Path, b: Path) -> bool:
    """True when two paths name one folder (case-folded, as on Windows)."""
    return str(Path(a).resolve()).casefold() == str(Path(b).resolve()).casefold()


def _registered(hub: Path, folder: Path) -> tuple[registry.RegisteredProject | None, bool]:
    """``(entry for this folder or None, registry usable)``.

    A damaged registry is never rewritten here: the check goes on without
    registering, and ``projects`` reports the damage.
    """
    try:
        entries = registry.load(hub)
    except registry.RegistryError:
        return None, False
    return next((e for e in entries if _same(e.path, folder)), None), True


def _register(hub: Path, folder: Path, name: str) -> str | None:
    """Register *folder* silently; its registered name, or None when that was not possible.

    ``hub_config=True`` keeps detected settings in the tool's data folder, so
    the project is never written to. A name taken by another folder, or a
    write that fails, leaves the folder unregistered; the check still runs.
    """
    try:
        result = register.add(hub, folder, name, hub_config=True)
    except (registry.RegistryError, OSError):
        return None
    # REFUSED: the name belongs to another folder (or is not a valid name).
    if result.status in (register.ADDED, register.ALREADY):
        return result.name
    return None


def project_kind(folder: Path, adapter_names: list[str]) -> str:
    """``flutter``, ``vscode_extension``, ``web_json`` or ``unknown``, from files the project has."""
    # Flutter needs both a pubspec.yaml and Flutter text. Fix: the pubspec alone made a pure Dart package
    # (saropa_lints) "flutter", so Setup offered it the Flutter text list's folder and English file.
    if (folder / PUBSPEC).is_file() and ("arb" in adapter_names or arb_manifest.has_text_list(folder)):
        return FLUTTER
    if detect._is_vscode_extension(folder):  # noqa: SLF001 - the one shared definition of "extension"
        return VSCODE
    if WEB in adapter_names:
        return WEB
    return UNKNOWN


def english_resources(found: list[detect.Detected]) -> list[dict]:
    """Key-scan resource configs of detected English files, for a project with no other language yet.

    The same shape ``keyscan.resource_cfgs`` gives for saved settings, named
    the way detection names resources, with no target languages. Only read
    by the unused-text scan; nothing is saved from it.
    """
    # One name per set, unique, as a config built from the same detection would have it.
    names = detect._resource_names(found)  # noqa: SLF001 - the one shared definition of resource names
    return [{"name": name, "adapter": item.adapter, "source": item.source, "pattern": item.pattern, "locales": []}
            for name, item in zip(names, found)]


def _english_texts(folder: Path, found: list[detect.Detected]) -> list[dict]:
    """``{resource, texts}`` of each detected English file (project with no other language yet)."""
    out: list[dict] = []
    for item in found:
        try:
            adapter = adapters.get(item.adapter)
            # No languages: discover returns the English file only.
            refs = adapter.discover(folder, {"source": item.source, "pattern": item.pattern, "locales": []})
            for source in [r for r in refs if r.is_source]:
                out.append({"resource": source.path, "texts": len(adapter.read(folder, source, source))})
        except (KeyError, base.AdapterError) as exc:
            raise ReadError(f"{item.source}: {exc}") from exc
    return out


def name_at(hub: Path, folder: Path) -> str:
    """The name the tool keeps *folder*'s data under, read from the registry alone (no project file is read)."""
    folder = Path(folder).resolve()
    entry, _usable = _registered(hub, folder)
    return entry.name if entry else safe_name(folder)


def find(hub: Path, folder: Path, *, register: bool = True) -> Found:
    """Name, registration, settings and kind of the project at *folder* (a folder that exists).

    *register* False reads the same settings without the silent registration:
    ``problems_export`` is read only and must not change the tool's registry
    as a side effect of writing a file for an AI.
    """
    folder = Path(folder).resolve()
    entry, usable = _registered(hub, folder)
    # Not registering is the same as a registry that cannot be written: every later step reads only.
    usable = usable and register
    name = entry.name if entry else safe_name(folder)
    found = Found(folder, name, registered=entry is not None)
    hub_file = paths.hub_config_file(hub, name) if entry else None
    # Settings already exist (the project's own file, or the tool's copy): use them.
    if _pc.config_path(folder) is not None or (hub_file is not None and hub_file.is_file()):
        try:
            found.config = _pc.load(folder, name, fallback=hub_file)
        except _pc.ConfigError as exc:
            found.error, found.detail = ERROR_CONFIG, "; ".join(exc.problems)
            return found
        # Known settings, unknown folder: register it under the settings' own name.
        if entry is None and usable:
            wanted = found.config.name if registry.valid_name(found.config.name) else name
            registered = _register(hub, folder, wanted)
            if registered is not None:
                found.name, found.registered = registered, True
        found.kind = project_kind(folder, [r.adapter for r in found.config.resources])
        return found
    detected = detect.detect(folder)
    found.kind = project_kind(folder, [d.adapter for d in detected])
    # The folder lets page texts (saropa.com) bring the site's own do-not-translate names.
    data = detect.build_config(name, detected, folder)
    # Nothing with a second language: either only English files or none at all.
    if data is None:
        try:
            found.english_only = _english_texts(folder, detected)
            # Only sets that have an English file can be scanned for unused texts.
            if found.english_only:
                found.english_resources = english_resources(detected)
        except ReadError as exc:
            found.error, found.detail = ERROR_UNREADABLE, str(exc)
        return found
    if usable:
        registered = _register(hub, folder, name)
        if registered is not None:
            found.name, found.registered = registered, True
    copy = paths.hub_config_file(hub, found.name)
    try:
        # The registered copy is the one projconf edits; read it back rather than trust memory.
        if found.registered and copy.is_file():
            found.config = _pc.load(folder, found.name, fallback=copy)
        else:
            found.config = _pc.parse(data, found.name)
    except _pc.ConfigError as exc:
        found.error, found.detail = ERROR_CONFIG, "; ".join(exc.problems)
    return found
