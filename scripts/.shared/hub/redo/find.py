"""Which engine made each shipped value of a project (owner request: find old translations).

For every string with a value (``hub.audit.levels.collect``), the source is
looked up in this order:

1. **hub**: the newest record in the project's hub provenance
   (``.saropa/translate/provenance/<locale>.jsonl``) whose value hash equals
   the shipped value. It names the exact engine and model the hub used.
2. **old_cache**: an entry of an old generator's cache whose value equals the
   shipped value exactly (``oldcache.matching_hit``). It names the engine
   word the old provenance recorded; for Qwen that word cannot tell qwen2.5
   from qwen3, and the row says so.
3. **none**: neither matches; the engine is ``unknown``. When a cache holds a
   different value for the string, the row notes it (``cache_differs``):
   the value was changed after the cache entry was made.

Read only: project files and old caches are opened for reading and never
written.
"""
from __future__ import annotations

import fnmatch
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from hub.audit import levels as audit_levels
from hub.memory import _jsonl
from hub.memory import provenance as prov
from hub.memory._common import StringId, value_hash

from . import oldcache

SOURCE_HUB, SOURCE_OLD_CACHE, SOURCE_NONE = "hub", "old_cache", "none"
SOURCES: tuple[str, ...] = (SOURCE_HUB, SOURCE_OLD_CACHE, SOURCE_NONE)
# Engine families a row can name. "hub" is a value the hub's own engine wrote
# (its exact model is in the row); "rule" is a WS24 spelling-rule value.
ENGINES: tuple[str, ...] = ("qwen", "nllb", "google", "english", "manual", "rule", "hub", "unknown")
# Families an owner may ask to redo: values from the older engines, and the
# hub's own when a newer model is wanted. Manual and rule values are never
# redone (a person or a fixed rule made them).
REDOABLE: tuple[str, ...] = ("qwen", "nllb", "google", "english", "hub", "unknown")
NOTE_CACHE_DIFFERS = "cache_differs"


@dataclass(frozen=True)
class Found:
    """One shipped value with where it came from.

    Fields:
        row: the string (``hub.audit.levels.Row``: identity, level, English, value).
        source: ``hub``, ``old_cache`` or ``none``.
        engine: engine family (``ENGINES``).
        model: the exact model when the hub recorded one, else "".
        notes: plain-word note ids (``qwen_version_unknown``, ``cache_differs``).
        cache_folder: the old cache folder of an ``old_cache`` match.
        written: when the hub record behind a ``hub`` value was written (its ISO ``time``), else "".
            A resumed ``redo run`` reads it to leave out what its earlier parts already redid
            (``redo run --started-at``); it is not part of the JSON rows.
    """

    row: audit_levels.Row
    source: str
    engine: str
    model: str
    notes: tuple[str, ...] = ()
    cache_folder: Path | None = None
    written: str = ""

    def as_dict(self) -> dict:
        """JSON-ready form (project-relative resource; the cache folder as given on this machine)."""
        r = self.row
        return {"resource": r.resource, "key": r.key, "locale": r.locale, "level": r.level,
                "english": r.english, "value": r.value, "source": self.source, "engine": self.engine,
                "model": self.model, "notes": list(self.notes),
                "cache_folder": str(self.cache_folder) if self.cache_folder else None}


def _hub_records(project_root: Path, locales: Iterable[str]) -> dict[StringId, list[dict]]:
    """Every hub provenance record of the project by string, file order (one read per locale)."""
    out: dict[StringId, list[dict]] = {}
    for locale in sorted(set(locales)):
        try:
            path = prov.locale_file(project_root, locale)
        except ValueError:
            # A tag that cannot be a file name has no provenance file.
            continue
        for rec in _jsonl.read_records(path):
            out.setdefault(StringId.of(rec), []).append(rec)
    return out


def _family_of_record(rec: dict) -> tuple[str, str]:
    """(engine family, model) of one hub provenance record."""
    tier, actor = rec.get("tier"), rec.get("actor")
    # A person stands behind owner writes and human tiers.
    if actor == "owner" or tier in prov.HUMAN_TIERS:
        return "manual", ""
    if tier == "rule":
        return "rule", ""
    # The hub's own engine: the exact model is recorded.
    if actor == "engine":
        return "hub", str(rec.get("model") or "")
    # An import (an existing value brought in, or an old value restored): its engine word, if any.
    return oldcache.engine_of(rec.get("engine") or None, ""), str(rec.get("model") or "")


def classify(rows: Iterable[audit_levels.Row], project_root: Path,
             caches: Sequence[oldcache.OldCache]) -> list[Found]:
    """A ``Found`` per row that has a value (missing strings have no engine to find)."""
    rows = [r for r in rows if r.value is not None]
    records = _hub_records(project_root, (r.locale for r in rows))
    out: list[Found] = []
    for row in rows:
        out.append(_classify_one(row, records.get(row.sid, []), caches))
    return out


def _classify_one(row: audit_levels.Row, history: list[dict], caches: Sequence[oldcache.OldCache]) -> Found:
    """The source of one shipped value (see the module doc for the order)."""
    shipped = value_hash(row.value)
    # Newest first: a value written twice is credited to its latest write.
    for rec in reversed(history):
        if rec.get("value_hash") == shipped and not rec.get("removed"):
            engine, model = _family_of_record(rec)
            # The record's time goes along so a resumed redo can tell its own earlier writes apart (W5).
            return Found(row, SOURCE_HUB, engine, model, written=str(rec.get("time") or ""))
    hit = oldcache.matching_hit(caches, row.locale, row.english, row.value)
    if hit is not None:
        notes = (oldcache.QWEN_VERSION_UNKNOWN,) if hit.engine == "qwen" else ()
        return Found(row, SOURCE_OLD_CACHE, hit.engine, "", notes, hit.folder)
    # A cache entry with another value: the shipped text was changed later.
    notes = (NOTE_CACHE_DIFFERS,) if oldcache.any_hit(caches, row.locale, row.english) else ()
    return Found(row, SOURCE_NONE, "unknown", "", notes)


@dataclass(frozen=True)
class Selection:
    """Filters over ``Found`` rows; an empty field passes everything."""

    engines: frozenset[str] = frozenset()
    sources: frozenset[str] = frozenset()
    models: tuple[str, ...] = ()
    locales: frozenset[str] = frozenset()
    keys: tuple[str, ...] = ()
    resources: frozenset[str] = frozenset()
    # Explicit (resource, key, locale) strings chosen on the Review page; None passes all.
    selection: frozenset[tuple[str, str, str]] | None = None

    def __post_init__(self) -> None:
        """Refuse an engine or source name that does not exist (a typo would match nothing)."""
        bad = sorted(set(self.engines) - set(ENGINES)) + sorted(set(self.sources) - set(SOURCES))
        if bad:
            raise ValueError(f"unknown engine or source: {', '.join(bad)}; engines are {', '.join(ENGINES)}, "
                             f"sources are {', '.join(SOURCES)}")

    def passes(self, f: Found) -> bool:
        """True when *f* passes every filter."""
        r = f.row
        if self.selection is not None and (r.resource, r.key, r.locale) not in self.selection:
            return False
        if self.engines and f.engine not in self.engines:
            return False
        if self.sources and f.source not in self.sources:
            return False
        # Model globs match the hub's exact model tag ("qwen3*").
        if self.models and not any(fnmatch.fnmatchcase(f.model, m) for m in self.models):
            return False
        if self.locales and r.locale not in self.locales:
            return False
        if self.keys and not any(fnmatch.fnmatchcase(r.key, k) for k in self.keys):
            return False
        return not (self.resources and r.resource not in self.resources and r.resource_name not in self.resources)


def select(found: Iterable[Found], sel: Selection) -> list[Found]:
    """Rows passing *sel*, in a fixed order (resource, key, locale)."""
    return sorted((f for f in found if sel.passes(f)), key=lambda f: (f.row.resource, f.row.key, f.row.locale))


def summary(found: Iterable[Found]) -> dict:
    """Counts by engine, by source and by engine and locale (every engine listed, 0 included)."""
    by_engine = dict.fromkeys(ENGINES, 0)
    by_source = dict.fromkeys(SOURCES, 0)
    by_locale: dict[str, dict[str, int]] = {}
    total = 0
    for f in found:
        total += 1
        by_engine[f.engine] += 1
        by_source[f.source] += 1
        slot = by_locale.setdefault(f.row.locale, {})
        slot[f.engine] = slot.get(f.engine, 0) + 1
    return {"total": total, "by_engine": by_engine, "by_source": by_source,
            "by_locale": dict(sorted(by_locale.items()))}


# ---- the Review page's list ------------------------------------------------------------

# Why a translation is listed for review. Old engines are the ones the owner
# named (Qwen from the old records, NLLB, Google) and values left in English.
OLD_ENGINES: tuple[str, ...] = ("qwen", "nllb", "google", "english")
REASON_PROBLEM, REASON_ENGLISH_CHANGED, REASON_REDONE = "problem", "english_changed", "redone"
REASONS: tuple[str, ...] = (REASON_PROBLEM, REASON_ENGLISH_CHANGED, *OLD_ENGINES, REASON_REDONE)
# Levels a person approved: an old engine alone is no reason to list them again.
_APPROVED = ("blind_approved", "native_approved")


def attention(found: Iterable[Found], pending: Iterable, dismissed: set) -> list[dict]:
    """The translations that need a look, each with every reason it is listed (Review page).

    *pending* are the redo journal entries not decided yet; a row is
    ``redone`` while its value is still the redo's new value. *dismissed*
    holds (resource, key, locale, value hash) the owner chose to keep as
    they are; such a row is left out until its value changes.
    """
    redone = {(e.record["resource"], e.record["key"], e.record["locale"]): e for e in pending}
    out = []
    for f in found:
        r = f.row
        ident = (r.resource, r.key, r.locale)
        # Kept as it is by the owner, and unchanged since: not listed again.
        if (*ident, value_hash(r.value)) in dismissed:
            continue
        reasons = []
        if r.findings or r.level == "failed":
            reasons.append(REASON_PROBLEM)
        if r.level == "outdated" or r.source_changed is True:
            reasons.append(REASON_ENGLISH_CHANGED)
        if f.engine in OLD_ENGINES and r.level not in _APPROVED:
            reasons.append(f.engine)
        entry = redone.get(ident)
        # Only while the shipped value is still the redo's result.
        if entry is not None and entry.record.get("new_value") == r.value:
            reasons.append(REASON_REDONE)
        if not reasons:
            continue
        item = f.as_dict()
        # The hard check ids, so the Review list can group held texts by what is wrong with them.
        item.update({"findings": list(r.findings)})
        item.update({"reasons": reasons, "entry": entry.number if REASON_REDONE in reasons else None,
                     "old_value": entry.record.get("old_value") if REASON_REDONE in reasons else None})
        out.append(item)
    return out