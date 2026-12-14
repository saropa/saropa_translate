"""English variants: the old project's keep-US keys and protected phrases -> the project's English variant settings.

Sources (read only)::

    scripts/l10n/english_variants/keep_us_keys.json       {"keys":    ["capitalCityLandmarkAZ2", ...]}
    scripts/l10n/english_variants/protected_phrases.json  {"phrases": ["Israel Defense Forces", ...]}

Destination: ``english_variants.keep_us_keys`` and ``english_variants.protected_phrases`` of the project's settings
copy (the same lists ``projconf change --op english-variants`` fills with ``add-keep-many`` and
``add-phrase-many``). A project that keeps its English varieties under ``varieties.en`` has the same two lists as
``keep_base_keys`` and ``protected_phrases`` there (the settings refuse both spellings together), and the entries go
to those. The same entry rules as the ``-many`` operations apply: one printable line, at most 200 characters.
"""
from __future__ import annotations

import sys

from hub.cli import projconf

from . import _settings
from ._base import (
    ADD,
    ALREADY,
    FILE_FOUND,
    FILE_UNREADABLE,
    SKIPPED,
    WRITES_SETTINGS,
    Context,
    Kind,
    Plan,
    SourceFile,
    SourceSpec,
    Tally,
    locate,
    read_object,
)

KEYS_FILE = "scripts/l10n/english_variants/keep_us_keys.json"
PHRASES_FILE = "scripts/l10n/english_variants/protected_phrases.json"
# (source file, the source's list field, the destination list name in english_variants, ... in varieties.en)
PARTS = (
    (KEYS_FILE, "keys", "keep_us_keys", "keep_base_keys"),
    (PHRASES_FILE, "phrases", "protected_phrases", "protected_phrases"),
)


def _entries(found: SourceFile, field: str) -> list | None:
    """The list of a source file, or None when the file is not usable (marked unreadable) or has no such list."""
    data = read_object(found)
    if data is None:
        return None
    listed = data.get(field)
    if not isinstance(listed, list):
        found.state, found.code, found.detail = FILE_UNREADABLE, "list_missing", field
        return None
    return listed


def inventory(ctx: Context) -> tuple[list[SourceFile], int]:
    """Both source files and how many entries they hold in all (read only)."""
    files = [locate(ctx.source, rel) for rel, _f, _d, _v in PARTS]
    total = 0
    for found, (_rel, field, _dest, _var) in zip(files, PARTS):
        rows = _entries(found, field) if found.state == FILE_FOUND else None
        total += len(rows) if rows is not None else 0
    return files, total


def plan(ctx: Context) -> Plan:
    """What importing the lists would add to the settings; reads only."""
    files = [locate(ctx.source, rel, required=True) for rel, _f, _d, _v in PARTS]
    tally = Tally(ctx.max_items)
    result = Plan(KIND.id, files, tally)
    rows = []
    for found, part in zip(files, PARTS):
        listed = _entries(found, part[1]) if found.state == FILE_FOUND else None
        rows.append(listed)
        result.entries += len(listed) if listed is not None else 0
    result.blocked = _settings.blocked_for(ctx) if any(r is not None for r in rows) else None
    if result.blocked:
        return result
    settings = ctx.settings
    english = (settings or {}).get("varieties", {}).get("en") if isinstance((settings or {}).get("varieties"), dict) \
        else None
    # Where the lists live in this project: its varieties.en block when it has one, else english_variants.
    in_block = isinstance(english, dict)
    holder = english if in_block else (settings or {}).get("english_variants")
    holder = holder if isinstance(holder, dict) else {}
    additions: dict[str, list[str]] = {}
    for found, part, listed in zip(files, PARTS, rows):
        if listed is None:
            continue
        _rel, _field, dest, variety_dest = part
        name = variety_dest if in_block else dest
        have = list(holder.get(name, []))
        seen = set(have)
        for entry in listed:
            text = entry.strip() if isinstance(entry, str) else ""
            # The -many operations' rules: one printable line, not too long (so a damaged entry never reaches settings).
            if not text or not text.isprintable() or len(text) > projconf._MAX_ENTRY:  # noqa: SLF001
                tally.add(SKIPPED, repr(entry) if not text else text[:60], code="entry_invalid", file=found.rel)
            elif text in seen:
                tally.add(ALREADY, text, file=found.rel)
            else:
                seen.add(text)
                have.append(text)
                additions.setdefault(name, []).append(text)
                tally.add(ADD, text, file=found.rel)
        holder = {**holder, name: have} if additions.get(name) else holder

    def mutate(data: dict) -> None:
        """Write the extended lists into the block this project uses (only when something was added)."""
        if not additions:
            return
        if in_block:
            data["varieties"]["en"] = {**data["varieties"]["en"], **{n: holder[n] for n in additions}}
        else:
            data["english_variants"] = {**(data.get("english_variants") or {}), **{n: holder[n] for n in additions}}

    result.mutate = mutate
    return result


KIND = Kind("english_variants", "legacy_import.kind.english_variants.title",
            "legacy_import.kind.english_variants.brings", "legacy_import.kind.english_variants.destination",
            "legacy_import.unit.entries", WRITES_SETTINGS, (SourceSpec(KEYS_FILE), SourceSpec(PHRASES_FILE)),
            sys.modules[__name__])
