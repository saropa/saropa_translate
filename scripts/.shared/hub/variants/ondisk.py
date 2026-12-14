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


def found_regional(root: Path, config) -> tuple[FoundRegional, ...]:
    """Rule-made English locales on disk that ``config.locales`` does not list, in walk order.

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
    found: dict[str, FoundRegional] = {}

    def keep(tag: str, source: str, folder: str, covered: bool) -> None:
        """Record *tag* once, unless it is not a rule locale, is configured, or an earlier set already named it."""
        canonical = english.rule_locale(tag)
        if canonical is None or fold(tag) in configured:
            return
        # An earlier set named it: keep that one, unless this one is covered and the earlier was not (a covered
        # set is the one the Add button can act on, so it must win over an uncovered duplicate).
        earlier = found.get(fold(tag))
        if earlier is not None and (earlier.covered or not covered):
            return
        found[fold(tag)] = FoundRegional(canonical, source, folder, covered)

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
