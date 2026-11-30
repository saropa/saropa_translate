"""Find a project's catalogs and build a first ``project-config.v1`` (``projects add``).

Read only: this module lists folders and reads nothing but file names, and
``build_config`` returns a dict; ``hub.settings.register`` writes it.

Detected layouts (the ones whose English file and locale files share one
naming pattern, so the pattern is certain from the names alone):

* ``arb``: ``<dir>/<prefix>_en.arb`` with ``<dir>/<prefix>_<tag>.arb`` beside it.
* ``vscode_nls``: ``package.nls.json`` with ``package.nls.<tag>.json``, at the
  project root or in a subfolder whose ``package.json`` names a VS Code engine
  (an extension kept in ``extension/`` of a larger repository).

The manifest set (``vscode_nls``) is kept even when none or only some of its
locale files exist, and it targets every language of the project. VS Code
reads ``package.nls.<tag>.json`` for each language the extension ships, so a
missing one is a defect to fix (the translation run creates it), not a sign
that the language is unwanted. The project's languages are the union of the
other detected sets (``l10n/bundle.l10n.<tag>.json`` and the like); the
``l10n`` field of ``package.json`` only points at that bundle folder, which
the walk finds anyway, and nothing else declares languages without running
or parsing the project's own scripts, so nothing else is read.
* ``vscode_l10n_bundle``: ``<dir>/bundle.l10n.json`` with ``bundle.l10n.<tag>.json``.
* ``vscode_en_json`` (a VS Code extension) or ``web_json`` (anything else):
  ``<dir>/en.json`` with at least one ``<dir>/<tag>.json`` beside it.

Not detected, because their English is not a file with the locales'
naming pattern: ``html_tm`` (hash-keyed TM), ``ts_registry`` (English in
TypeScript) and ``static_json`` (JSON data). They are added by hand.

Locale tags: a file tag such as ``pt_BR`` or ``zh-cn`` becomes the hub tag
``pt-BR`` or ``zh-CN`` (language lower case, script title case, region upper
case), and ``file_tags`` records the file spelling whenever it differs, so
the adapter still finds the file.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .schema import NAME, SCHEMA

# Folders that hold build output, dependencies or tool state, never source catalogs.
SKIP_DIRS = frozenset({".git", ".hg", ".svn", "node_modules", "build", "dist", "out", ".dart_tool",
                       ".venv", "venv", "__pycache__", ".saropa-translate", "coverage", ".idea",
                       ".vscode-test", "Pods", ".gradle", "bin", "obj"})
# A locale file tag: language, then script or region parts joined by - or _.
FILE_TAG = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*$")
SOURCE_TAG = "en"
# Deep trees are not walked past this depth; catalogs sit near the top.
MAX_DEPTH = 8
# The VS Code manifest strings adapter and its English file name.
MANIFEST_ADAPTER = "vscode_nls"
MANIFEST_SOURCE = "package.nls.json"
# Sets that target every project language even with no (or some) locale files on disk.
WIDENED_ADAPTERS = (MANIFEST_ADAPTER,)
# Adapters whose files spell a tag with "_" (Flutter) or in lower case (VS Code).
UNDERSCORE_ADAPTERS = ("arb",)
LOWER_CASE_ADAPTERS = ("vscode_nls", "vscode_l10n_bundle")


@dataclass
class Detected:
    """One catalog set found in the project."""

    adapter: str
    source: str
    pattern: str
    # Hub tag -> file tag, in sorted hub-tag order.
    locales: dict[str, str] = field(default_factory=dict)
    name: str = ""


def hub_tag(file_tag: str) -> str:
    """The hub spelling of a file tag (``pt_br`` -> ``pt-BR``, ``zh_hant_tw`` -> ``zh-Hant-TW``)."""
    parts = re.split(r"[-_]", file_tag)
    out = [parts[0].lower()]
    for part in parts[1:]:
        # Four letters is a script (Hant), two letters or three digits a region.
        if len(part) == 4 and part.isalpha():
            out.append(part.title())
        elif (len(part) == 2 and part.isalpha()) or (len(part) == 3 and part.isdigit()):
            out.append(part.upper())
        else:
            out.append(part.lower())
    return "-".join(out)


def _walk(root: Path):
    """``(relative posix dir, file names)`` for each folder, skipping tool and build folders."""
    root = Path(root)
    for current, dirs, files in os.walk(root):
        rel = Path(current).relative_to(root)
        # Pruned in place so os.walk does not descend into them.
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        if len(rel.parts) >= MAX_DEPTH:
            dirs[:] = []
        yield PurePosixPath(*rel.parts).as_posix() if rel.parts else "", sorted(files)


def _join(folder: str, name: str) -> str:
    """A project-relative posix path."""
    return f"{folder}/{name}" if folder else name


def _tags(files: list[str], prefix: str, suffix: str) -> dict[str, str]:
    """Hub tag -> file tag for every ``<prefix><tag><suffix>`` file except English."""
    found: dict[str, str] = {}
    for name in files:
        if not (name.startswith(prefix) and name.endswith(suffix)) or len(name) <= len(prefix) + len(suffix):
            continue
        tag = name[len(prefix):len(name) - len(suffix)]
        # Not a tag (app_en_backup.arb), or the English file itself.
        if not FILE_TAG.match(tag) or tag.lower() == SOURCE_TAG:
            continue
        hub = hub_tag(tag)
        # Two spellings of one locale (pt_BR and pt-br) cannot both be targets.
        if hub not in found:
            found[hub] = tag
    return dict(sorted(found.items()))


def _is_vscode_extension(root: Path) -> bool:
    """True when ``package.json`` names a VS Code engine."""
    path = Path(root) / "package.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    engines = data.get("engines") if isinstance(data, dict) else None
    return isinstance(engines, dict) and "vscode" in engines


def detect(root: Path) -> list[Detected]:
    """Every detected catalog set under *root*, in walk order."""
    found: list[Detected] = []
    vscode = _is_vscode_extension(root)
    for folder, files in _walk(root):
        names = set(files)
        for name in files:
            # ARB: <prefix>_en.arb, locales as <prefix>_<tag>.arb.
            if name.endswith("_en.arb"):
                prefix = name[:-len("en.arb")]
                found.append(Detected("arb", _join(folder, name), _join(folder, prefix + "{file_tag}.arb"),
                                      _tags(files, prefix, ".arb"), prefix.rstrip("_")))
        # VS Code reads manifest strings beside the extension's package.json: the project root, or a
        # subfolder that is itself an extension (a stray package.nls.json elsewhere is not one).
        if MANIFEST_SOURCE in names and (folder == "" or _is_vscode_extension(Path(root) / folder)):
            found.append(Detected(MANIFEST_ADAPTER, _join(folder, MANIFEST_SOURCE),
                                  _join(folder, "package.nls.{file_tag}.json"),
                                  _tags(files, "package.nls.", ".json"), "manifest"))
        if "bundle.l10n.json" in names:
            found.append(Detected("vscode_l10n_bundle", _join(folder, "bundle.l10n.json"),
                                  _join(folder, "bundle.l10n.{file_tag}.json"),
                                  _tags(files, "bundle.l10n.", ".json"), "bundle"))
        if "en.json" in names:
            tags = _tags(files, "", ".json")
            # en.json alone could be any data file; locale siblings make it a catalog folder.
            if tags:
                adapter = "vscode_en_json" if vscode else "web_json"
                found.append(Detected(adapter, _join(folder, "en.json"), _join(folder, "{file_tag}.json"),
                                      tags, PurePosixPath(folder).name or "strings"))
    return found


def _resource_names(found: list[Detected]) -> list[str]:
    """A unique, valid resource name per catalog set."""
    out: list[str] = []
    for item in found:
        base = re.sub(r"[^A-Za-z0-9_.-]", "_", item.name or item.adapter).strip("._-") or item.adapter
        # Names must start with a letter or digit (schema NAME).
        if not NAME.match(base):
            base = item.adapter
        name, n = base, 2
        while name in out:
            name, n = f"{base}_{n}", n + 1
        out.append(name)
    return out


def convention_tag(adapter: str, locale: str) -> str:
    """How *adapter*'s files spell hub tag *locale* when no file shows it yet.

    One definition for detection and ``projconf``, so a language added later
    and a file created by a run get the same name.
    """
    # Flutter needs app_pt_BR.arb; a hyphen would make a file Flutter does not read.
    if adapter in UNDERSCORE_ADAPTERS:
        return locale.replace("-", "_")
    # VS Code looks up package.nls.pt-br.json and bundle.l10n.pt-br.json in lower case.
    if adapter in LOWER_CASE_ADAPTERS:
        return locale.lower()
    return locale


def widened(item: Detected) -> bool:
    """True for a set that targets every project language, whatever locale files it has (the manifest)."""
    return item.adapter in WIDENED_ADAPTERS


def kept(found: list[Detected]) -> list[Detected]:
    """The sets a config lists: those with a locale file, plus the manifest beside them.

    Fix: a manifest with no translations was dropped here, so an extension
    that declares ten languages but ships only ``package.nls.json`` was
    configured without it and its missing files (a failing build) were never
    reported. With no set holding a locale file the project is English only,
    and the result is empty, as before.
    """
    # No second language anywhere: nothing tells which languages the manifest needs.
    if not any(d.locales for d in found):
        return []
    return [d for d in found if d.locales or widened(d)]


def unlisted(found: list[Detected], sources) -> list[Detected]:
    """Manifest sets in *found* whose English file is not among *sources* (the settings' files).

    Saved settings made before the manifest was detected (or written by hand)
    leave it out, and then nothing reports its missing files. Callers show
    these; they never add them to saved settings on their own.
    """
    used = {str(s).replace("\\", "/") for s in sources if s}
    # No second language anywhere: the manifest has no language to be missing.
    return [d for d in kept(found) if widened(d) and d.source not in used]


def build_config(name: str, found: list[Detected]) -> dict | None:
    """A ``project-config.v1`` dict for *found*, or None when nothing has a locale file."""
    usable = kept(found)
    if not usable:
        return None
    project_locales = sorted({tag for d in usable for tag in d.locales})
    resources = []
    for resource_name, item in zip(_resource_names(usable), usable):
        entry: dict = {"name": resource_name, "adapter": item.adapter, "source": item.source,
                       "pattern": item.pattern}
        if widened(item):
            # The manifest takes every project language: a missing file is reported and created,
            # and a language with no file is spelled the way VS Code looks it up.
            spelled = {hub: item.locales.get(hub, convention_tag(item.adapter, hub)) for hub in project_locales}
        else:
            # Only narrow when the resource lacks some project locale.
            if list(item.locales) != project_locales:
                entry["locales"] = list(item.locales)
            spelled = dict(item.locales)
        spelled = {hub: tag for hub, tag in spelled.items() if hub != tag}
        # Only recorded where the file spelling differs from the hub's tag.
        if spelled:
            entry["file_tags"] = spelled
        resources.append(entry)
    return {"schema": SCHEMA, "name": name, "locales": project_locales, "resources": resources}
