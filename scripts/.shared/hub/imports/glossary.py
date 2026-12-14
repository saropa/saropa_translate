"""Glossary: the old project's concept terms -> the project's ``glossary`` entries.

Source (read only): ``scripts/.shared/arb_translate/translation_glossary.json``::

    {"concepts": [{"id": "first-responders", "match": ["first responder"],
                   "concept": "professional emergency personnel ...",
                   "terms": {"de": "Rettungskraefte", "fr": "Premiers intervenants", ...}}]}

A concept is one idea with a vetted term per language, found in the English text by its ``match`` phrases. A hub
glossary entry is ``{"term", "translations": {locale: text}, "note"}``, so each ``match`` phrase becomes one entry
(its ``term``), every language term becomes a translation, and the concept's description becomes the note. The
old matching was a case-insensitive substring search on the English text; the entry keeps the phrase as written.

The project's own choices win: a language the glossary already has a different term for is kept as it is and
reported (``glossary_differs``), never overwritten. The entry shape is the one ``hub.settings.fields`` validates.
"""
from __future__ import annotations

import copy
import sys

from hub.project_config.schema import LOCALE_TAG
from hub.settings import fields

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
    shown,
)

SOURCE = "scripts/.shared/arb_translate/translation_glossary.json"


def _concepts(found: SourceFile) -> list | None:
    """The ``concepts`` list of the source, or None after marking the file unreadable."""
    data = read_object(found)
    if data is None:
        return None
    concepts = data.get("concepts")
    if not isinstance(concepts, list):
        found.state, found.code, found.detail = FILE_UNREADABLE, "concepts_not_list", ""
        return None
    return concepts


def inventory(ctx: Context) -> tuple[list[SourceFile], int]:
    """The source file and how many concepts it lists (read only)."""
    files = [locate(ctx.source, SOURCE)]
    concepts = _concepts(files[0]) if files[0].state == FILE_FOUND else None
    return files, len(concepts) if concepts is not None else 0


def _tag_key(tag: str) -> str:
    """A language tag for comparison: case and ``-``/``_`` do not matter."""
    return tag.replace("_", "-").lower()


def plan(ctx: Context) -> Plan:
    """What importing the concepts would add to the project's glossary; reads only."""
    files = [locate(ctx.source, SOURCE)]
    tally = Tally(ctx.max_items)
    concepts = _concepts(files[0]) if files[0].state == FILE_FOUND else None
    result = Plan(KIND.id, files, tally, len(concepts) if concepts is not None else 0)
    if concepts is None:
        return result
    result.blocked = _settings.blocked_for(ctx)
    if result.blocked:
        return result
    existing = ctx.settings.get("glossary")
    # A working copy: a phrase two concepts share is then seen as present by the second one.
    rows = [copy.deepcopy(r) for r in existing if isinstance(r, dict)] if isinstance(existing, list) else []
    changed = False
    for number, concept in enumerate(concepts, start=1):
        concept = concept if isinstance(concept, dict) else {}
        name = str(concept.get("id") or f"concept {number}")
        phrases = [m.strip() for m in concept.get("match", []) if isinstance(m, str) and m.strip()] \
            if isinstance(concept.get("match"), list) else []
        if not phrases:
            tally.add(SKIPPED, name, code="concept_no_phrase", file=SOURCE)
            continue
        translations: dict[str, str] = {}
        terms = concept.get("terms") if isinstance(concept.get("terms"), dict) else {}
        for tag, text in terms.items():
            if isinstance(tag, str) and LOCALE_TAG.match(tag) and isinstance(text, str) and text.strip():
                translations[tag] = text.strip()
            else:
                tally.add(SKIPPED, f"{name} ({tag})", detail=shown(str(text)), code="term_invalid", file=SOURCE)
        if not translations:
            tally.add(SKIPPED, name, code="concept_no_terms", file=SOURCE)
            continue
        note = concept.get("concept").strip() if isinstance(concept.get("concept"), str) else ""
        for phrase in phrases:
            row = next((r for r in rows if r.get("term") == phrase), None)
            if row is None:
                entry = {"term": phrase, "translations": dict(translations)}
                if note:
                    entry["note"] = note
                # The same rules the settings screen and ``projconf`` apply to an entry.
                if fields._glossary([entry], "glossary"):  # noqa: SLF001
                    tally.add(SKIPPED, phrase, code="term_invalid", file=SOURCE)
                    continue
                rows.append(entry)
                changed = True
                tally.add(ADD, phrase, detail=f"{len(translations)}", file=SOURCE)
                continue
            have = {_tag_key(tag): (tag, text) for tag, text in (row.get("translations") or {}).items()}
            fresh = {tag: text for tag, text in translations.items() if _tag_key(tag) not in have}
            differs = [tag for tag, text in translations.items()
                       if _tag_key(tag) in have and have[_tag_key(tag)][1] != text]
            if fresh:
                row["translations"] = {**(row.get("translations") or {}), **fresh}
                if note and not row.get("note"):
                    row["note"] = note
                changed = True
                tally.add(ADD, phrase, detail=f"{len(fresh)}", file=SOURCE)
            elif differs:
                # Every language it could add already has the project's own term.
                tally.add(SKIPPED, phrase, detail=", ".join(differs), code="glossary_differs", file=SOURCE)
            else:
                tally.add(ALREADY, phrase, file=SOURCE)

    def mutate(settings: dict) -> None:
        """Replace the glossary with the merged entries (only when something was added)."""
        if changed:
            settings["glossary"] = rows

    result.mutate = mutate
    return result


KIND = Kind("glossary", "legacy_import.kind.glossary.title", "legacy_import.kind.glossary.brings",
            "legacy_import.kind.glossary.destination", "legacy_import.unit.concepts", WRITES_SETTINGS,
            (SourceSpec(SOURCE),), sys.modules[__name__])
