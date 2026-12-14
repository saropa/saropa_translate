"""Allowed identical texts: values the old project lets stay the same as English -> ``identical_allowed_values``.

Source (read only): ``assets/l10n/identical_allowed_values.json``::

    {"universal": ["BCC", "UTC", ...],                       # the same in EVERY language
     "by_locale": {"de": ["Apps"], "fil": ["Lat. {lat}"]}}    # the same only in the languages listed

The old lists are by TEXT (the English value), not by key, so they do not fit ``identical_allowed`` (key patterns).
The hub setting ``identical_allowed_values`` has the same two parts and every check that lets a text equal its
English (audit, write gate, translation run, health) asks it with the English text at hand. The older flat
``{"values": [...]}`` shape is read as universal, as the old tool read it. Entries are compared with the outer
whitespace removed, as the old tool compared them.

Destination: the settings copy of the project (``projconf``'s data-folder copy), so Save to Project and Undo work.
"""
from __future__ import annotations

import sys

from hub.project_config.schema import LOCALE_TAG

from . import _settings
from ._base import (
    ADD,
    ALREADY,
    FILE_FOUND,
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

SOURCE = "assets/l10n/identical_allowed_values.json"
SETTING = "identical_allowed_values"


def _lists(data: dict) -> tuple[list, dict]:
    """``(universal entries, by_locale mapping)`` of the source, tolerating the old flat ``values`` shape."""
    universal = [*(data.get("universal") if isinstance(data.get("universal"), list) else []),
                 *(data.get("values") if isinstance(data.get("values"), list) else [])]
    by_locale = data.get("by_locale") if isinstance(data.get("by_locale"), dict) else {}
    return universal, by_locale


def inventory(ctx: Context) -> tuple[list[SourceFile], int]:
    """The source file and how many texts it lists (read only)."""
    files = [locate(ctx.source, SOURCE)]
    data = read_object(files[0]) if files[0].state == FILE_FOUND else None
    if data is None:
        return files, 0
    universal, by_locale = _lists(data)
    return files, len(universal) + sum(len(v) for v in by_locale.values() if isinstance(v, list))


def _clean(entry: object) -> str | None:
    """The text with its outer whitespace removed, or None when the entry is not usable text."""
    return entry.strip() if isinstance(entry, str) and entry.strip() else None


def plan(ctx: Context) -> Plan:
    """What importing the allowed texts would add to the settings; reads only."""
    files = [locate(ctx.source, SOURCE)]
    tally = Tally(ctx.max_items)
    data = read_object(files[0]) if files[0].state == FILE_FOUND else None
    result = Plan(KIND.id, files, tally)
    if data is None:
        return result
    universal, by_locale = _lists(data)
    result.entries = len(universal) + sum(len(v) for v in by_locale.values() if isinstance(v, list))
    result.blocked = _settings.blocked_for(ctx)
    if result.blocked:
        return result
    current = ctx.settings.get(SETTING) if isinstance(ctx.settings.get(SETTING), dict) else {}
    have_universal = list(current.get("universal", []))
    have_scoped = {tag: list(texts) for tag, texts in (current.get("by_locale") or {}).items()}
    new_universal = list(have_universal)
    new_scoped = {tag: list(texts) for tag, texts in have_scoped.items()}
    seen: set[tuple[str, str]] = set()

    def consider(entry: object, scope: str, target: list, label_scope: str = "") -> None:
        """Count one entry and queue it in *target* when it is new."""
        text = _clean(entry)
        label = f"{text}{label_scope}" if text else f"{entry!r}{label_scope}"
        if text is None:
            tally.add(SKIPPED, label, code="value_not_text", file=SOURCE)
        elif (scope, text) in seen:
            tally.add(ALREADY, label, code="duplicate_in_source", file=SOURCE)
        elif text in target:
            seen.add((scope, text))
            tally.add(ALREADY, label, file=SOURCE)
        else:
            seen.add((scope, text))
            target.append(text)
            tally.add(ADD, label, file=SOURCE)

    for entry in universal:
        consider(entry, "", new_universal)
    for tag, texts in by_locale.items():
        if not isinstance(tag, str) or not LOCALE_TAG.match(tag) or not isinstance(texts, list):
            # A language the hub cannot name, or a list that is not a list: the whole group is left out, once.
            tally.add(SKIPPED, f"{tag}", code="locale_tag_invalid", file=SOURCE)
            continue
        consider_target = new_scoped.setdefault(tag, [])
        for entry in texts:
            consider(entry, tag, consider_target, f" ({tag})")
    # Languages that gained nothing are not written as empty lists.
    new_scoped = {tag: texts for tag, texts in new_scoped.items() if texts}

    def mutate(settings: dict) -> None:
        """Set the value lists (only when something was added, so a second run changes nothing)."""
        if new_universal == have_universal and new_scoped == {t: v for t, v in have_scoped.items() if v}:
            return
        block: dict = {}
        if new_universal:
            block["universal"] = new_universal
        if new_scoped:
            block["by_locale"] = new_scoped
        settings[SETTING] = block

    result.mutate = mutate
    return result


KIND = Kind("identical_values", "legacy_import.kind.identical_values.title",
            "legacy_import.kind.identical_values.brings", "legacy_import.kind.identical_values.destination",
            "legacy_import.unit.texts", WRITES_SETTINGS, (SourceSpec(SOURCE),), sys.modules[__name__])
