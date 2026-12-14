"""Regional English files that exist on disk but the project's settings do not list.

The Regional English card used to decide from ``config.locales`` alone, so a
project that already has regional English files (for example ``en-GB``) in a
folder its settings never mention read as "Not set up". This module scans the
project with the same generic detection the Languages screen uses
(``project_config.detect``): nothing here knows a project name, a folder name
or a file-name prefix; the folders and file names come from what is on disk.

Read-only: it reads folder listings and writes nothing.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from hub.locale_tags import fold
from hub.project_config import detect, vendored

from . import english


@dataclass(frozen=True)
class FoundRegional:
    """One rule-made English locale found on disk and missing from the settings.

    Fields:
        locale: the hub tag (``en-GB``).
        source: project-relative English file of the set the locale file sits in.
        folder: project-relative folder of that set ("" for the project root).
        covered: True when a configured resource already reads that set, so adding
            the language to the settings is enough; False when no resource covers
            the folder, so a file set must be added first.
    """

    locale: str
    source: str
    folder: str
    covered: bool


def _patterns(config) -> list[tuple[str, str, str]]:
    """``(folder, prefix, suffix)`` of each resource's language-file pattern, from the settings alone.

    ``l10n/msg_{file_tag}.arb`` gives ``("l10n", "msg_", ".arb")``. A resource without a pattern, or whose
    placeholder sits in a folder name, has no file-name shape to look for elsewhere and is left out.
    """
    out: list[tuple[str, str, str]] = []
    for res in config.resources:
        pattern = str(res.cfg.get("pattern", "")).replace("\\", "/")
        name = PurePosixPath(pattern).name
        # The placeholder must be in the file name: a folder-per-language layout has no name shape to match.
        if "{file_tag}" not in name:
            continue
        prefix, _, suffix = name.partition("{file_tag}")
        folder = PurePosixPath(pattern).parent.as_posix()
        out.append(("" if folder == "." else folder, prefix, suffix))
    return out


@dataclass(frozen=True)
class FolderSet:
    """The file set a folder of uncovered regional English files would become (``folder_set``).

    Fields:
        adapter: the file format, taken from the detected set or the resource the folder's files match.
        source: project-relative English file the set reads (the matching resource's own English file when the
            folder holds none).
        pattern: project-relative language-file pattern of the folder (``<folder>/<prefix>{file_tag}<suffix>``).
        folder: project-relative folder ("" for the project root).
        label: a short word for the set's name (file-name prefix, else the folder's own name).
        locales: the hub tags found there, in walk order.
        file_tags: hub tag -> the spelling the files use.
        catalogs: True for a page-texts set, whose English is named by a glob and not one file.
    """

    adapter: str
    source: str
    pattern: str
    folder: str
    label: str
    locales: tuple[str, ...]
    file_tags: dict[str, str]
    catalogs: bool = False


def folder_set(root: Path, config, folder: str) -> FolderSet | None:
    """The file set to add for *folder*, or None when the tool found no uncovered regional English there.

    The shape comes only from what is already known, so it holds for any project:

    * a detected catalog set in the folder (its own English file beside the regional files): that set as detected;
    * otherwise the file-name shape (prefix and suffix) of the project's own resource whose language files the
      folder's files match, with that resource's adapter and English file. The English file stays where the
      project keeps it; only the folder of the language files is new.

    None when nothing qualifies (no such folder, a folder a resource covers, regional English switched off, or
    files that match no resource's shape and sit in no detected set): the caller refuses and writes nothing.
    """
    want = "" if folder in (".", "") else folder.replace("\\", "/").strip("/")
    # Only what the tool itself reports as found and uncovered can become a set: no arbitrary path is accepted.
    uncovered = [f for f in found_regional(root, config) if not f.covered and f.folder == want]
    if not uncovered:
        return None
    root = Path(root)
    tags = tuple(f.locale for f in uncovered)
    # A set detection found beside the files: its own English file, pattern and file spellings.
    for item in detect.detect(root):
        if vendored.vendored_part(item.source) is not None:
            continue
        here = PurePosixPath(item.source).parent.as_posix()
        # Every found language must be one of the set's own files (a pass-1 finding has no source to compare).
        if ("" if here == "." else here) == want and all(tag in item.locales for tag in tags):
            spelled = {hub: item.locales.get(hub, hub) for hub in tags}
            label = item.name or PurePosixPath(want).name or item.adapter
            return FolderSet(item.adapter, item.source, item.pattern, want, label, tags, spelled, item.catalogs)
    # No English file in the folder: borrow the file-name shape and English file of the resource the files match.
    try:
        names = sorted(n for n in os.listdir(root / want) if (root / want / n).is_file())
    except OSError:
        return None
    for res in config.resources:
        pattern = str(res.cfg.get("pattern", "")).replace("\\", "/")
        name = PurePosixPath(pattern).name
        source = res.cfg.get("source")
        # A resource without one English file (page texts) or a file-name placeholder has no shape to copy.
        if "{file_tag}" not in name or not isinstance(source, str) or not source:
            continue
        prefix, _, suffix = name.partition("{file_tag}")
        present = detect._tags(names, prefix, suffix)  # noqa: SLF001 - the one file-name reader
        spelled = {hub: present[hub] for hub in tags if hub in present}
        # Every found language must have a file of this shape, or the resource is not the one whose shape this is.
        if len(spelled) != len(tags):
            continue
        label = prefix.rstrip("_.-") or PurePosixPath(want).name or res.adapter
        return FolderSet(res.adapter, source, f"{want}/{name}" if want else name, want, label,
                         tags, spelled)
    return None


def found_regional(root: Path, config) -> tuple[FoundRegional, ...]:
    """Rule-made English (language, folder) pairs on disk that no settings resource reads, in walk order.

    Two generic passes, both driven by the project's own files and settings:

    1. every folder holding files named like a configured resource's language files (same prefix and suffix),
       which finds a second folder of the same catalogs even when it has no English source file;
    2. the catalog sets ``project_config.detect`` finds (any adapter).

    Empty when the project turned regional English off (the card then has nothing to offer) or when every such
    locale is already configured.
    """
    # Off by config: no locale is rule-made, so a file on disk is not a finding.
    if not config.english_variants.enabled:
        return ()
    configured = {fold(tag) for tag in config.locales}
    # The English files and folders the settings already read, to tell a covered set from an uncovered one.
    covered_sources = {str(res.cfg.get("source", "")).replace("\\", "/") for res in config.resources}
    patterns = _patterns(config)
    # Folders a settings resource reads language files from: a configured language whose files sit anywhere else is
    # a second, unread folder of that language (see ``keep``).
    covered_folders = {pfolder for pfolder, _, _ in patterns}
    # One entry per (language, folder): the same language in two folders is two findings, one per folder, so each
    # folder gets its own Set Up This Folder. Keyed by the folded tag and the folder.
    found: dict[tuple[str, str], FoundRegional] = {}

    def keep(tag: str, source: str, folder: str, covered: bool) -> None:
        """Record *tag* once per folder, unless it is not a rule locale or its folder is already read."""
        canonical = english.rule_locale(tag)
        if canonical is None:
            return
        # A configured language is a finding only for a folder no resource reads (a second folder of the same
        # language). Fix: a configured tag was dropped whatever its folder, so after the first folder was set up the
        # second folder of the same language vanished and could never be set up.
        if fold(tag) in configured and (covered or folder in covered_folders or (source and source in covered_sources)):
            return
        key = (fold(tag), folder)
        # An earlier set named it for this folder: keep that one, unless this one is covered and the earlier was not
        # (a covered set is the one the Add button can act on, so it must win over an uncovered duplicate).
        earlier = found.get(key)
        if earlier is not None and (earlier.covered or not covered):
            return
        found[key] = FoundRegional(canonical, source, folder, covered)

    root = Path(root)
    for folder, files in detect._walk(root):  # noqa: SLF001 - the one folder walk, shared so skips stay identical
        # Vendored, example and build folders hold copies the project does not own.
        if vendored.vendored_part(f"{folder}/x" if folder else "x") is not None:
            continue
        for pfolder, prefix, suffix in patterns:
            for tag in detect._tags(files, prefix, suffix):  # noqa: SLF001
                # Covered only by the pattern whose own folder this is: another resource's file-name shape that
                # happens to match here does not mean a resource reads this folder.
                keep(tag, "", folder, folder == pfolder)
    for item in detect.detect(root):
        # Vendored, example and build folders hold copies the project does not own.
        if vendored.vendored_part(item.source) is not None:
            continue
        folder = PurePosixPath(item.source).parent.as_posix()
        for tag in item.locales:
            keep(tag, item.source, "" if folder == "." else folder, item.source in covered_sources)
    return tuple(found.values())
