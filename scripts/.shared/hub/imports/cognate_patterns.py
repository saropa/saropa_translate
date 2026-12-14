"""Cognate patterns: the old project's rules for English echoes -> the settings' ``echo_key_patterns``.

Source (read only): ``assets/l10n/cognate_patterns.json``. Two of its parts are key patterns, which the hub has a
setting for::

    "proper_name_key_patterns":   ["^capitalCity[A-Z]{2}$"]            # names that keep their English echo
    "landmark_echo_key_patterns": ["^capitalCityLandmark[A-Z]{2}\\d+$"]

The hub's ``echo_key_patterns`` setting lists full-match key patterns (no ``^`` or ``$``), whose English echo is a
correct value in a Latin-script language (``hub.validate.passthrough``). The old anchors are removed; a pattern the
hub already has built in (the two above are) counts as "already". A project that sets the list replaces the
built-in one, so new patterns are written together with the built-in ones.

The other parts have NO destination and are reported as not imported, each with the reason: the ending-based
cognate rules (``suffix_patterns``), the list of Latin-script languages, the false-friend lists and the minimum
word length. The hub accepts an English echo only through a key class or an allowed text, never by a word ending.
"""
from __future__ import annotations

import re
import sys

from hub.validate.passthrough import ECHO_KEY_PATTERNS

from . import _settings
from ._base import (
    ADD,
    ALREADY,
    FILE_FOUND,
    SKIPPED,
    UNREADABLE,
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

SOURCE = "assets/l10n/cognate_patterns.json"
SETTING = "echo_key_patterns"
# The parts that are key patterns, in file order.
KEY_PARTS = ("proper_name_key_patterns", "landmark_echo_key_patterns")
# The parts with no destination in the hub (reported, never written).
UNUSED_PARTS = ("suffix_patterns", "latin_script_locales", "false_friends", "min_word_length")


def _normalize(pattern: str) -> str:
    """The pattern as the hub writes it: full match, so the old ``^`` and ``$`` anchors are dropped."""
    text = pattern.strip()
    if text.startswith("^"):
        text = text[1:]
    # An escaped dollar (``\$``) is part of the pattern, not an anchor.
    if text.endswith("$") and not text.endswith("\\$"):
        text = text[:-1]
    return text


def _size(value: object) -> int:
    """How many entries a part of the source holds (a mapping of lists counts the inner entries)."""
    if isinstance(value, dict):
        # A group holds its endings (suffix_patterns) or its words (false_friends); anything else counts as one.
        return sum(len(v.get("suffixes", [])) if isinstance(v, dict)
                   else len(v) if isinstance(v, list) else 1 for v in value.values()) or len(value)
    if isinstance(value, list):
        return len(value)
    return 1


def inventory(ctx: Context) -> tuple[list[SourceFile], int]:
    """The source file and how many patterns it lists in all (read only)."""
    files = [locate(ctx.source, SOURCE)]
    data = read_object(files[0]) if files[0].state == FILE_FOUND else None
    if data is None:
        return files, 0
    return files, sum(_size(data[p]) for p in (*KEY_PARTS, *UNUSED_PARTS) if p in data)


def plan(ctx: Context) -> Plan:
    """What importing the key patterns would add to the settings; reads only."""
    files = [locate(ctx.source, SOURCE)]
    tally = Tally(ctx.max_items)
    data = read_object(files[0]) if files[0].state == FILE_FOUND else None
    result = Plan(KIND.id, files, tally)
    if data is None:
        return result
    result.entries = sum(_size(data[p]) for p in (*KEY_PARTS, *UNUSED_PARTS) if p in data)
    result.blocked = _settings.blocked_for(ctx)
    if result.blocked:
        return result
    own = ctx.settings.get(SETTING)
    # The list in force: the project's own, else the built-in classes (which stay when new ones are added).
    in_force = list(own) if isinstance(own, list) else list(ECHO_KEY_PATTERNS)
    new = list(in_force)
    for part in KEY_PARTS:
        for entry in data.get(part, []) if isinstance(data.get(part), list) else []:
            if not isinstance(entry, str) or not entry.strip():
                tally.add(UNREADABLE, f"{part}: {entry!r}", code="pattern_invalid", file=SOURCE)
                continue
            pattern = _normalize(entry)
            try:
                re.compile(pattern)
            except re.error as exc:
                tally.add(UNREADABLE, pattern, detail=str(exc), code="pattern_invalid", file=SOURCE)
                continue
            if pattern in new:
                tally.add(ALREADY, pattern, file=SOURCE)
            else:
                new.append(pattern)
                tally.add(ADD, pattern, file=SOURCE)
    # Parts the hub has no setting for: one line each, so nothing the old project had is silently dropped.
    for part in UNUSED_PARTS:
        if part in data:
            tally.add(SKIPPED, part, detail=str(_size(data[part])), code="cognate_no_destination", file=SOURCE)

    def mutate(settings: dict) -> None:
        """Set the pattern list (only when a pattern was added)."""
        if new != in_force:
            settings[SETTING] = new

    result.mutate = mutate
    return result


KIND = Kind("cognate_patterns", "legacy_import.kind.cognate_patterns.title",
            "legacy_import.kind.cognate_patterns.brings", "legacy_import.kind.cognate_patterns.destination",
            "legacy_import.unit.patterns", WRITES_SETTINGS, (SourceSpec(SOURCE),), sys.modules[__name__])
