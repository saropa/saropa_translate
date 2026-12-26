"""Build the ``failed-translations.v1`` document: every failed translation of a project, ready for an AI or a person.

Owner's words (2026-12-13): "I need an easy way (screen/section) that I can use to see
reports (automatically created) that I can give to an AI (etc) for manual translation
& fixing". The Problems export (``hub.problems_export``) lists every problem of a
project, warnings and missing texts included; this report keeps only the texts that
*failed*, and puts beside each one everything a translator needs to fix it.

A text failed when any of these holds, and the report has one item per text,
language and file, with every reason joined:

* ``check``: the translation in the file fails a hard check now (a broken row of
  the project check);
* ``held``: a run's answer failed its checks and was held back, never written
  (the holding store's ``held`` rows, ``docs/contracts/holding.v1.md``);
* ``removed``: a failed translation was taken out of the file, so the app shows
  US English there (the removal ledger, ``hub.memory.removals``).

Held and removed texts are listed only while the text still needs a translation
(the check lists it as broken or missing): a text translated well since then has
nothing left to fix.

Each item carries the US English source, the target language, the failed value,
why it failed, the placeholders and plural blocks to keep, the glossary terms in
the text, and the value the file holds now (the ``from_value`` the import needs).

Read only. Nothing here writes a file; ``hub.failed_report.store`` saves the report.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.health import catalogs, document, labels, oldchecks, outdated, project, store
from hub.health import kinds as K
from hub.l10n import t
from hub.locale_tags import fold
from hub.memory import StoreReadError
from hub.memory import removals as _removals
from hub.spans import IcuBlock, SpanParseError, iter_spans, parse
from hub.tool_info import tool_version
from hub.translate import holding_store
from hub.validate import VALIDATOR_VERSION
from hub.write import baseline as _baseline

SCHEMA = "failed-translations.v1"
# Where a failure was found (``items[].reasons[].source``); the order is the order reasons are listed in.
SOURCE_CHECK, SOURCE_HELD, SOURCE_REMOVED = "check", "held", "removed"
SOURCES = (SOURCE_CHECK, SOURCE_HELD, SOURCE_REMOVED)
# The reason of a text nothing has translated yet; listed only when everything left is asked for, never counted as a
# failure source.
SOURCE_MISSING = "missing"
# Reason key of a project with no translation files at all (catalog problems_export.json).
ERROR_NO_FILES = "problems_export.error.no_files"
# Catalog keys of the instructions for the AI, in the order they are written into the file.
INSTRUCTION_KEYS = tuple(f"problems_export.failed.instructions.{n}" for n in range(1, 9))
# Span kinds that are layout, not something a translator types: kept by the checks, never listed as placeholders.
_LAYOUT_KINDS = frozenset({"lead_ws", "trail_ws", "newline"})
# Do-not-translate terms: listed apart ("keep as is"), since they are words, not code.
_DNT_KIND = "dnt"
# The profile of an adapter that names none (the parser's own default).
_DEFAULT_PROFILE = "generic"


class ReportError(RuntimeError):
    """The project cannot be read; nothing is reported. ``reason_key`` is a catalog key, ``detail`` the cause."""

    def __init__(self, reason_key: str, detail: str = "") -> None:
        """Keep the catalog key for the screen and the technical detail for the log."""
        super().__init__(detail or reason_key)
        self.reason_key = reason_key
        self.detail = detail


@dataclass
class Snapshot:
    """One read of the project, its held answers and its removal ledger."""

    found: project.Found
    # None for a project with only English (no language file to judge, so nothing can have failed).
    judged: catalogs.Catalogs | None
    rows: list[dict] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    held: list[holding_store.Row] = field(default_factory=list)
    removed: list[_removals.Removal] = field(default_factory=list)
    # Parts that could not be read (``held``, ``removed``): the report says so instead of claiming "none".
    unread: list[str] = field(default_factory=list)


def snapshot(hub: Path, folder: Path) -> Snapshot:
    """Read and judge the project at *folder* once, reusing the project check's stored verdicts.

    The project check (``health``) has just saved its per-file verdicts; they are
    read here without being saved again, so a report after a check costs a read of
    the changed files only. Raises :class:`ReportError` when the settings or a
    translation file cannot be read, or when there are no translation files at all.
    """
    # register=False: a report is read only, so it never registers the folder as a side effect.
    found = project.find(hub, folder, register=False)
    if found.error:
        raise ReportError(found.error, found.detail)
    if found.config is None:
        # Only English: no language file, so no translation has failed. No English either: nothing to read.
        if not found.english_only:
            raise ReportError(ERROR_NO_FILES)
        return Snapshot(found, None)
    # Imported here: the language-name table belongs to the check module.
    from hub.health.check import _language_names  # noqa: PLC0415

    # The same cache stamp as the check (health.check): a stale stamp reuses nothing, never a wrong verdict.
    stamp = f"{VALIDATOR_VERSION}:{found.config_stamp}:{oldchecks.rules_stamp()}"
    try:
        previous = store.load_files(hub, found.folder, stamp)
        judged = catalogs.read(found.folder, found.config, previous=previous, incremental=True,
                               history=outdated.load(hub, found.folder))
        known = _baseline.load(_baseline.baseline_path(found.folder))
        # Dismissed warnings leave first, as in the check, so the report agrees with the screen.
        labels.drop_dismissed(judged, found.folder, hub)
    except (catalogs.ReadError, _baseline.BaselineError, StoreReadError) as exc:
        raise ReportError(project.ERROR_UNREADABLE, str(exc)) from exc
    # No unused scan: unused texts never fail a translation, and the scan is the slow part of a check.
    rows = document.all_rows(judged, known, {})
    snap = Snapshot(found, judged, rows, _language_names(found.config))
    _read_held(snap, hub)
    _read_removed(snap)
    return snap


def _read_held(snap: Snapshot, hub: Path) -> None:
    """The held answers of the project's runs; a damaged or unnamed store is said, never read as "none"."""
    try:
        held_store = holding_store.HoldingStore.at(hub, snap.found.name)
        # A project no run has translated yet has no file: nothing was held. ``at`` creates nothing.
        if held_store.path.exists():
            snap.held = held_store.held()
    except holding_store.HoldingError:
        snap.unread.append(SOURCE_HELD)


def _read_removed(snap: Snapshot) -> None:
    """The removal ledger of the project; a damaged level history is said, never read as "none"."""
    try:
        snap.removed = _removals.of_project(snap.found.folder)
    except (StoreReadError, OSError):
        snap.unread.append(SOURCE_REMOVED)


# ---- one text ----------------------------------------------------------------------------------------


def _profiles(config) -> dict[str, str]:
    """Configured resource name -> span profile (the resource's own, else its adapter's)."""
    out: dict[str, str] = {}
    for resource in config.resources:
        profile = resource.profile
        if not profile:
            try:
                profile = getattr(getattr(adapters.get(resource.adapter), "ADAPTER", None), "profile", None)
            except KeyError:
                # An unknown adapter failed the read already; the default keeps this helper total.
                profile = None
        out[resource.name] = profile or _DEFAULT_PROFILE
    return out


def placeholders(english: str, profile: str, dnt_terms=(), project: str | None = None) -> dict:
    """What a translation must keep: ``placeholders`` (exact texts), ``plural_blocks`` and ``keep_as_is`` terms.

    Every list is in source order without repeats. A text that does not parse under
    its profile (a broken ICU message) gives empty lists: the English itself is in
    the item, and a guess would mislead.
    """
    out: dict = {"placeholders": [], "plural_blocks": [], "keep_as_is": []}
    try:
        parsed = parse(english, profile, tuple(dnt_terms), project=project)
    except (SpanParseError, ValueError):
        return out
    for _path, span in iter_spans(parsed):
        if isinstance(span, IcuBlock):
            block = {"argument": span.argument, "type": span.icu_type,
                     "forms": [branch.selector for branch in span.branches]}
            if block not in out["plural_blocks"]:
                out["plural_blocks"].append(block)
            continue
        if span.kind in _LAYOUT_KINDS:
            continue
        bucket = out["keep_as_is"] if span.kind == _DNT_KIND else out["placeholders"]
        if span.text not in bucket:
            bucket.append(span.text)
    return out


def _glossary_terms(english: str, locale: str, glossary: list[dict]) -> list[dict]:
    """The glossary terms the English text holds, each with its translation for *locale* (None when it has none)."""
    out = []
    for item in glossary:
        term = item.get("term")
        # Only terms the text holds: the rest of the glossary is in the document's own glossary list.
        if not term or term not in english:
            continue
        translations = item.get("translations") or {}
        # The locale as written, else any spelling of it ("pt_BR" for "pt-BR").
        text = translations.get(locale)
        if text is None:
            text = next((v for k, v in translations.items() if fold(k) == fold(locale)), None)
        out.append({"term": term, "translation": text})
    return out


def _finding_checks(findings) -> list[str]:
    """The check ids of stored finding dicts (``Finding.as_dict``), in order, without repeats."""
    out: list[str] = []
    for item in findings or []:
        check = item.get("check_id") if isinstance(item, dict) else None
        if check and check not in out:
            out.append(check)
    return out


def _finding_details(findings) -> list[str]:
    """The details of stored finding dicts, in order, without repeats or blanks."""
    out: list[str] = []
    for item in findings or []:
        detail = item.get("detail") if isinstance(item, dict) else None
        if detail and detail not in out:
            out.append(detail)
    return out


def _check_reason(row: dict) -> dict:
    """The reason of a broken row: the value in the file fails a hard check."""
    return {"source": SOURCE_CHECK, "value": row["value"], "checks": list(row["checks"]),
            "why": t("problems_export.failed.why.check", detail=row["detail"] or row["kind"])}


def _held_reason(row: holding_store.Row) -> dict:
    """The reason of a held answer: a run's answer failed its checks and was never written."""
    details = _finding_details(row.hard)
    detail = "; ".join(details) or row.reason or ""
    return {"source": SOURCE_HELD, "value": row.value, "checks": _finding_checks(row.hard),
            "why": t("problems_export.failed.why.held", detail=detail) if detail else t("problems_export.failed.why.held_plain"),
            "at": row.audited_at or row.created_at, "model": row.model or None}


def _removed_reason(removal: _removals.Removal) -> dict:
    """The reason of a removed translation: it failed and was taken out, so the app shows US English."""
    why = t("problems_export.failed.why.removed", count=removal.count)
    # A text removed again and again needs more than a new run: the report says so.
    if removal.repeat:
        why += " " + t("problems_export.failed.why.repeat")
    return {"source": SOURCE_REMOVED, "value": removal.last_value, "checks": list(removal.checks), "why": why,
            "at": removal.last_at, "count": removal.count}


def _identity(path: str, locale: str, key: str) -> tuple[str, str, str]:
    """The matching identity of one text in one language file (tags compare without case or ``-``/``_``)."""
    return (path, fold(locale), key)


def _item_id(path: str, locale: str, key: str) -> str:
    """``f-`` plus 16 hex of SHA-256 over file, language and key: stable while the text keeps failing."""
    joined = f"{path}\x1f{locale}\x1f{key}"
    return "f-" + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _items(snap: Snapshot, glossary: list[dict], everything: bool = False) -> list[dict]:
    """Every failed text, in project-check order (broken first, then missing), one item per text and language file.

    With *everything*, a text that is only missing is listed too: Finish hands over all that is left, not only
    what a run tried and failed.
    """
    config = snap.found.config
    profiles = _profiles(config)
    resource_of = {pair.path: pair.resource for pair in snap.judged.pairs} if snap.judged is not None else {}
    # The newest held answer of each text (a text held by several runs is one item, with its latest answer).
    held: dict[tuple[str, str, str], holding_store.Row] = {}
    for row in sorted(snap.held, key=lambda r: (r.audited_at or r.created_at or "")):
        held[_identity(row.resource, row.locale, row.key)] = row
    removed = {_identity(r.resource, r.locale, r.key): r for r in snap.removed}
    items: dict[tuple[str, str, str], dict] = {}
    for row in snap.rows:
        ident = _identity(row["file"], row["locale"], row["key"])
        broken = row["severity"] == K.BROKEN
        # A missing text failed only when a run held its answer or a failed value was removed from it.
        tried = ident in held or ident in removed
        # *everything* (Finish) keeps plain missing texts as well.
        if not broken and not (row["severity"] == K.MISSING and (tried or everything)):
            continue
        item = items.get(ident)
        if item is None:
            resource = resource_of.get(row["file"], "")
            kept = placeholders(row["english"], profiles.get(resource, _DEFAULT_PROFILE), config.dnt_terms,
                           config.name)
            item = items[ident] = {
                "id": _item_id(row["file"], row["locale"], row["key"]),
                "language": snap.names.get(row["locale"], row["locale"]), "locale": row["locale"],
                "key": row["key"], "file": row["file"], "line": row["line"],
                "english": row["english"],
                # What the file holds now: the import's from_value (null when the app shows US English there).
                "current": row["value"],
                "failed_value": None, "reasons": [], "checks": [],
                **kept, "glossary": _glossary_terms(row["english"], row["locale"], glossary),
                "repeat": False, "known": bool(row["known"])}
        if broken:
            item["reasons"].append(_check_reason(row))
            item["known"] = item["known"] and bool(row["known"])
    for ident, item in items.items():
        if ident in held:
            item["reasons"].append(_held_reason(held[ident]))
        if ident in removed:
            item["reasons"].append(_removed_reason(removed[ident]))
            item["repeat"] = removed[ident].repeat
        # A plain missing text has no failure to quote; it still needs a reason on its line.
        if not item["reasons"]:
            item["reasons"].append({"source": SOURCE_MISSING, "value": None, "checks": [],
                                    "why": t("problems_export.failed.why.missing")})
        # The failed value is the newest bad text: the one in the file, else the held answer, else the removed one.
        item["failed_value"] = next((r["value"] for r in item["reasons"] if r["value"] is not None), None)
        item["checks"] = sorted({c for r in item["reasons"] for c in r["checks"]}, key=K.check_rank)
    return list(items.values())


def _register(config) -> dict | None:
    """``register``: the project's one register, or its rules (last matching rule wins); None without settings."""
    if config is None:
        return None
    return {"default": config.register,
            "rules": [{"value": r.value, "key": r.key, "resource": r.resource, "locales": list(r.locales)}
                      for r in config.register_rules]}


def glossary(hub: Path, name: str) -> list[dict]:
    """The shared glossary with the project's own over it, as a translation run merges them; [] when unreadable."""
    # Imported here: the Problems export owns this merge; one copy of it.
    from hub.problems_export.build import _glossary  # noqa: PLC0415

    return _glossary(hub, name)


def fingerprint(items: list[dict]) -> str:
    """A hash of what the report says, without its time: the same failures give the same fingerprint."""
    data = json.dumps(items, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _counts(items: list[dict]) -> dict:
    """``counts``: items, languages, and items per source (an item with two reasons counts for both)."""
    out = {"items": len(items), "languages": len({fold(i["locale"]) for i in items}),
           "repeats": sum(1 for i in items if i["repeat"])}
    for source in SOURCES:
        out[source] = sum(1 for i in items if any(r["source"] == source for r in i["reasons"]))
    return out


def build(snap: Snapshot, *, generated_at: str, hub: Path, everything: bool = False) -> dict:
    """The ``failed-translations.v1`` document of *snap*."""
    config = snap.found.config
    name = config.name if config is not None else snap.found.name
    terms = glossary(hub, snap.found.name) if config is not None else []
    items = _items(snap, terms, everything) if snap.judged is not None else []
    return {"schema": SCHEMA, "generated_at": generated_at, "tool_version": tool_version(),
            "validator_version": VALIDATOR_VERSION, "project": name, "source_language": document.SOURCE_LOCALE,
            "fingerprint": fingerprint(items), "counts": _counts(items), "unread": sorted(snap.unread),
            "instructions": [t(key) for key in INSTRUCTION_KEYS],
            "glossary": terms, "register": _register(config), "items": items,
            # The answers go here, in the format Import Corrections reads (write/import_overrides.py).
            "overrides": []}
