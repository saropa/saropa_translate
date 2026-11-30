"""Model stores and installed models, read from Ollama manifest files only.

Why files: Ollama must not be contacted (contributor rule 1). Manifest
naming and blob paths reuse ``hub.models.model_local`` so the model table
(WS17) and the profile agree on tag names.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from hub.models import model_local

# Layers holding weights or projectors; their blob must exist for the model to run.
WEIGHT_MEDIA_TYPES = ("application/vnd.ollama.image.model",
                      "application/vnd.ollama.image.projector")
# The subfolders that make up an Ollama model store (newer versions add
# manifests-v2 and metadata next to blobs and manifests). Advice that frees or
# moves a store names only these, never the folder that holds them: on Windows
# the Ollama install folder can hold a store of its own next to ollama.exe.
STORE_PARTS = ("blobs", "manifests", "manifests-v2", "metadata")
# File types that mark a folder as holding a program (ollama.exe, its DLLs,
# the uninstaller, a macOS app bundle). Such a folder is never to be deleted
# or moved whole by any advice the hub gives.
PROGRAM_SUFFIXES = (".exe", ".dll", ".app")
# Program names without a suffix (the macOS and Linux ollama binary).
PROGRAM_NAMES = ("ollama",)


def inside_git_repo(path: Path | str) -> bool:
    """True when *path* sits inside a git working tree (a source project).

    A relative path has no parents to walk; walking it would test the
    current folder instead, so it counts as outside.
    """
    p = Path(path)
    # Relative or another platform's path: nothing on this disk to test.
    if not p.is_absolute():
        return False
    for folder in (p, *p.parents):
        # The first .git found going up marks a project folder.
        if (folder / ".git").exists():
            return True
    return False


def store_parts(folder: Path | str) -> list[Path]:
    """The Ollama store subfolders present directly in *folder*, in STORE_PARTS order."""
    p = Path(folder)
    # Only real folders count; a file named "blobs" is not a store.
    return [p / name for name in STORE_PARTS if (p / name).is_dir()]


def parts_to_name(folder: Path | str) -> list[Path]:
    """The store subfolders advice names for *folder*: those on disk, else every STORE_PARTS name.

    Why: the old fallback named only blobs and manifests, so following a
    move made while the folder could not be read left manifests-v2 and
    metadata behind. STORE_PARTS is the one list of store subfolders.
    """
    parts = store_parts(folder)
    # Nothing found (folder not on this disk, or unreadable): name every part.
    return parts or [Path(folder) / name for name in STORE_PARTS]


def holds_store(folder: Path | str) -> bool:
    """True when *folder* itself holds an Ollama store (a blobs or manifests folder)."""
    p = Path(folder)
    # blobs or manifests is enough: a store mid-download can lack the other.
    return (p / "blobs").is_dir() or (p / "manifests").is_dir()


def holds_program(folder: Path | str) -> bool:
    """True when *folder* holds a program directly (ollama.exe, an uninstaller, an app bundle).

    Why: the Windows installer puts ollama.exe, its uninstaller and, when the
    app's model location is set there, a model store into one folder.
    Deleting or moving that folder removes the program.
    """
    p = Path(folder)
    # A missing folder holds nothing; an unreadable one is treated as holding a program.
    if not p.is_dir():
        return False
    try:
        children = list(p.iterdir())
    except OSError:
        # Unreadable: the safe answer is "do not touch it".
        return True
    for child in children:
        name = child.name.lower()
        # Executables, libraries and app bundles mark an install folder.
        if child.suffix.lower() in PROGRAM_SUFFIXES or name in PROGRAM_NAMES:
            return True
    return False


def whole_folder_risks(folder: Path | str, other_stores: list) -> list[str]:
    """Why *folder* must never be deleted or moved whole; empty when none was found.

    Reasons (stable ids, used in tests and texts): ``program`` (it holds a
    program), ``project`` (it is inside a source project), ``holds_store``
    (another known store sits inside it). Advice about a store always names
    its STORE_PARTS subfolders instead, so this list explains why.
    """
    p = Path(folder)
    reasons: list[str] = []
    # The Ollama install folder (or any program folder).
    if holds_program(p):
        reasons.append("program")
    # Code and history of a project.
    if inside_git_repo(p):
        reasons.append("project")
    for other in other_stores or []:
        # Skip unset values and the folder itself.
        if not other or same_folder(other, p):
            continue
        # Another store nested inside this folder would go with it.
        if folder_within(other, p):
            reasons.append("holds_store")
            break
    return reasons


def expand_folder(value: Path | str | None) -> str | None:
    """*value* as the folder Ollama would read: blanks trimmed, %VAR%/$VAR and ~ expanded; None when unset.

    Why: Windows registry variables are often REG_EXPAND_SZ
    (``%USERPROFILE%\\.ollama\\models``) and the profile keeps them raw. An
    unexpanded value never matched the store it names, so a store a Machine
    or User variable points at could be called unnamed and freeable.
    """
    text = str(value or "").strip()
    # Unset scopes give None or ""; they name no folder.
    if not text:
        return None
    return os.path.expanduser(os.path.expandvars(text))


def _key(path: Path | str) -> str:
    """A comparable form of *path*: expanded, links resolved, no trailing separator, lower case.

    Links: a junction or symlink (``%USERPROFILE%\\.ollama\\models`` linked to
    ``D:\\data\\ollama\\models``) names the same folder as its target; compared as
    text the two looked like two stores, and the alias got "delete only its
    blobs" advice that deletes the store in use. ``..`` segments and mixed
    separators are normalized the same way. Lower case: Windows paths ignore case.
    """
    text = expand_folder(path) or ""
    # Only absolute paths resolve; a relative value would resolve against the
    # hub's working folder, which is not where Ollama looks.
    if text and os.path.isabs(text):
        try:
            text = os.path.realpath(text)
        except (OSError, ValueError):
            # An unresolvable value (bad characters, a drive that errors) is compared as written.
            pass
    return text.rstrip("\\/").lower()


def same_folder(a: Path | str | None, b: Path | str | None) -> bool:
    """True when two folder values name the same folder (case and trailing slash ignored).

    Why one helper: the setup check, the gap rules and this module each
    compared folder values; a raw comparison called the same folder written
    in another case, or with a trailing separator, two stores, which made a
    store in use look inactive.
    """
    # An unset value names no folder, so it matches nothing.
    return bool(a) and bool(b) and _key(a) == _key(b)


def folder_within(inner: Path | str | None, outer: Path | str | None) -> bool:
    """True when *inner* sits below *outer* (not the same folder); either separator counts."""
    # Unset values: nothing is inside nothing.
    if not inner or not outer:
        return False
    i, o = _key(inner), _key(outer)
    return i.startswith(o + "\\") or i.startswith(o + "/")


def overlaps_store(folder: Path | str, store: Path | str | None) -> bool:
    """True when deleting *folder* would remove any part of the model store *store*.

    That is: *folder* is the store itself, holds the store, or is (or sits
    inside) one of the store's STORE_PARTS. A store nested beside another
    store's parts (``<install>/models`` next to ``<install>/blobs``) does
    not overlap: deleting ``<install>/blobs`` leaves ``models`` intact.
    """
    # No store named: nothing to protect.
    if not store:
        return False
    # The store itself, or a folder that contains it.
    if same_folder(folder, store) or folder_within(store, folder):
        return True
    for name in STORE_PARTS:
        part = Path(store) / name
        # One of the store's own subfolders, or something inside one.
        if same_folder(folder, part) or folder_within(folder, part):
            return True
    return False


def distinct_folders(values) -> list[str]:
    """The unset-free values of *values* with folder duplicates (case, trailing slash) dropped.

    Why: OLLAMA_MODELS spelled in one case in one scope and in another case,
    or with a trailing separator, in another names one folder; reporting
    them as a conflict sent the owner to change variables that already agree.
    """
    out: list[str] = []
    for value in values:
        # Unset scopes give None or ""; the first spelling of a folder is kept.
        if value and not any(same_folder(value, seen) for seen in out):
            out.append(str(value))
    return out


def move_target_conflict(target: Path | str, stores) -> bool:
    """True when moving a store's subfolders into *target* could mix or break stores.

    That is: *target* already holds any STORE_PARTS folder (two stores'
    blobs and manifests would merge), cannot be read (it may hold one), or
    is or sits inside a known store in *stores* (the store would be moved
    into itself, or a new store nested in another, the layout that made the
    install folder look freeable). A folder that only contains a store
    higher up is not a conflict: the parts land beside that store's folder.
    """
    p = Path(target)
    # An existing folder that cannot be listed may hold a store: refuse.
    if p.is_dir():
        try:
            next(iter(p.iterdir()), None)
        except OSError:
            return True
    # Any store subfolder already there means a merge.
    if store_parts(p):
        return True
    # The target is a known store, or inside one (its parts or beside them).
    return any(same_folder(p, s) or folder_within(p, s) for s in stores or [] if s)


def candidate_stores(active: Path, extra: list) -> list:
    """Active store first, then other known locations, without duplicates.

    Other locations: the per-user default and folders named by the app
    settings or other environment scopes (the caller passes them as *extra*).

    A non-active folder inside a source project that holds no store is left
    out. Why: a stale variable (on the owner's PC a Machine-scope
    OLLAMA_MODELS naming a project folder) is not a model store, and listing
    it made the Settings screen offer that project as a model folder.
    """
    seen, out = set(), []
    for index, raw in enumerate([active, *extra]):
        # Empty values come from unset scopes; skip them.
        if not raw:
            continue
        # Registry values keep %VAR% raw; read the folder Ollama would read,
        # not a relative path under the hub's working folder.
        path = Path(expand_folder(raw) or raw)
        key = _key(path)
        # The same folder named twice (case or trailing slash) counts once.
        if key in seen:
            continue
        seen.add(key)
        # Index 0 is the active store: always listed, so a missing one is reported.
        if index > 0 and inside_git_repo(path) and not holds_store(path):
            continue
        out.append(path)
    return out


def read_store(store: Path, active: bool) -> dict:
    """Summarize one store: blob count and bytes, and every manifest's model.

    ``holds_program`` and ``in_project`` tell readers (setup advice, the
    Settings screen) that the folder must never be deleted or moved whole.
    """
    info = {"path": str(store), "active": active, "exists": store.is_dir(),
            "blob_count": 0, "blob_bytes": 0, "models": [],
            "holds_program": holds_program(store), "in_project": inside_git_repo(store)}
    # A configured but missing folder is reported, never created.
    if not info["exists"]:
        return info
    blobs = store / "blobs"
    # Blob sizes come from stat only; no weight file is opened.
    if blobs.is_dir():
        for blob in blobs.iterdir():
            if blob.is_file():
                info["blob_count"] += 1
                info["blob_bytes"] += blob.stat().st_size
    root = store / "manifests"
    # A store without manifests holds no installed model.
    if not root.is_dir():
        return info
    for manifest in sorted(p for p in root.rglob("*") if p.is_file()):
        parts = manifest.relative_to(root).parts
        # Only host/namespace/repo/tag paths are model manifests.
        if len(parts) != 4:
            continue
        info["models"].append(_read_manifest(store, manifest, parts))
    return info


def _read_manifest(store: Path, manifest: Path, parts: tuple) -> dict:
    """One model row from one manifest file; a damaged file gives ``error``."""
    host, namespace, _repo, _tag = parts
    row = {"name": model_local.display_tag(*parts), "registry": host, "namespace": namespace,
           "manifest": str(manifest),
           "manifest_modified": datetime.fromtimestamp(manifest.stat().st_mtime)
           .astimezone().isoformat(timespec="seconds"),
           "size_bytes": None, "weight_bytes": 0, "weight_digests": [],
           "weight_blobs_present": None}
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        # A damaged manifest must stay visible, not vanish from the list.
        row["error"] = f"manifest unreadable: {exc}"
        return row
    layers = data.get("layers") or []
    config = data.get("config") or {}
    sizes = [x.get("size") for x in [*layers, config] if isinstance(x.get("size"), int)]
    row["size_bytes"] = sum(sizes) if sizes else None
    present = True
    for layer in layers:
        # Only weight and projector layers decide whether the model can load.
        if layer.get("mediaType") not in WEIGHT_MEDIA_TYPES or not layer.get("digest"):
            continue
        row["weight_digests"].append(layer["digest"])
        row["weight_bytes"] += layer.get("size") or 0
        # A missing weight blob makes the model unusable (gap store.blob_missing).
        if not model_local.blob_path(store, layer["digest"]).is_file():
            present = False
    row["weight_blobs_present"] = present if row["weight_digests"] else None
    return row
