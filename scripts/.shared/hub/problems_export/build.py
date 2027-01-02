"""Build the ``problems-export.v1`` document: every problem of a project, with its fix or why it has none.

Owner's words (bug report ``infra_problems_tab_no_ai_export_and_unclear_fix``):
"there are known issues with my translations. i want to give it to an AI.
where it the report." The Problems screen joined the check and the repair
preview only for drawing; this module writes that join, uncut, for an AI.

The rules that matter:

* one snapshot: the rows, the suggested fixes and the skip reasons come from
  one read of the files by this one tool version (``health.fixes.plan`` works
  on the values the check just read, never a second read);
* no cap: every row of every severity, never the screen's 500-row list;
* the same filters give the same problem list, byte for byte, apart from
  ``generated_at``;
* project-relative paths only; no absolute path, secret or owner detail.

Read only. Nothing here writes a file.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from hub.health import catalogs, document, labels, project
from hub.health import fixes as health_fixes
from hub.health import kinds as K
from hub.health import unused as _unused
from hub.keyscan import KeyScanError
from hub.l10n import t
from hub.locale_tags import fold
from hub.memory import StoreReadError
from hub.repair import fixes as repair_fixes
from hub.repair.engine import RULE_SOFT_CHECKS
from hub.validate import VALIDATOR_VERSION
from hub.write import baseline as _baseline
# The tool's version lives in one module, shared with the saropa.com made-by records.
from hub.tool_info import tool_version

SCHEMA = "problems-export.v1"
# Scope of the written list: everything, what the filters leave, or the rows a person ticked.
SCOPE_ALL, SCOPE_SHOWN, SCOPE_SELECTED = "all", "shown", "selected"
# Reason key of a project with no translation files at all (catalog problems_export.json).
ERROR_NO_FILES = "problems_export.error.no_files"
# Catalog keys of the instructions for the AI, in the order they are written into the file.
INSTRUCTION_KEYS = tuple(f"problems_export.instructions.{n}" for n in range(1, 10))


class ExportError(RuntimeError):
    """The project cannot be read; nothing is exported. ``reason_key`` is a catalog key, ``detail`` the cause."""

    def __init__(self, reason_key: str, detail: str = "") -> None:
        """Keep the catalog key for the screen and the technical detail for the log."""
        super().__init__(detail or reason_key)
        self.reason_key = reason_key
        self.detail = detail


@dataclass(frozen=True)
class Filters:
    """What to export; empty tuples mean "every value".

    ``select`` (problem ids) overrides every other filter: a person who
    ticked rows wants exactly those rows, known or not.
    """

    severities: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()
    locales: tuple[str, ...] = ()
    search: str | None = None
    include_known: bool = False
    select: frozenset[str] | None = None

    @property
    def scope(self) -> str:
        """``selected``, ``shown`` (any filter on) or ``all``."""
        if self.select is not None:
            return SCOPE_SELECTED
        # The known filter only widens the default list, so it does not make the list a "shown" part.
        if self.severities or self.kinds or self.locales or self.search:
            return SCOPE_SHOWN
        return SCOPE_ALL

    def as_dict(self) -> dict:
        """The ``filters`` block of the document (sorted, so the same filters give the same bytes)."""
        return {"severity": sorted(self.severities), "kind": sorted(self.kinds), "locale": sorted(self.locales),
                "search": self.search or None, "include_known": self.include_known,
                "selected": None if self.select is None else len(self.select)}


@dataclass
class Snapshot:
    """One read of the project: the judged files, the uncut rows and the unused texts."""

    found: project.Found
    # None for a project with only English (no language file to judge).
    judged: catalogs.Catalogs | None
    rows: list[dict] = field(default_factory=list)
    # None when the unused scan could not run ("not counted", never "none unused").
    unused: list[dict] | None = None
    names: dict[str, str] = field(default_factory=dict)


def snapshot(hub: Path, folder: Path) -> Snapshot:
    """Read and judge the project at *folder* once, as ``health`` does, without saving anything.

    Raises :class:`ExportError` when the settings or a translation file cannot
    be read, or when there are no translation files at all.
    """
    # register=False: an export is read only, so it never registers the folder as a side effect.
    found = project.find(hub, folder, register=False)
    # A load failure is the check's own reason key, so the screen words it the same way.
    if found.error:
        raise ExportError(found.error, found.detail)
    if found.config is None:
        # Nothing at all to export: no English file and no language file.
        if not found.english_only:
            raise ExportError(ERROR_NO_FILES)
        # Only English: no translation rows, but unused texts still matter.
        try:
            unused = _unused.scan_resources(found.folder, found.english_resources).unused
        except KeyScanError:
            unused = None
        return Snapshot(found, None, [], unused, {})
    # Imported here: the language-name table belongs to the check module.
    from hub.health.check import _language_names  # noqa: PLC0415

    try:
        judged = catalogs.read(found.folder, found.config, previous={}, incremental=False)
        known = _baseline.load(_baseline.baseline_path(found.folder))
        # Dismissed warnings leave first, as in the check, so the file agrees with the screen.
        labels.drop_dismissed(judged, found.folder, hub)
    except (catalogs.ReadError, _baseline.BaselineError, StoreReadError) as exc:
        raise ExportError(project.ERROR_UNREADABLE, str(exc)) from exc
    try:
        scanned = _unused.scan(found.folder, found.config)
    except KeyScanError:
        # Could not look: unused stays null, never "none unused".
        scanned = None
    rows = document.all_rows(judged, known, scanned.where if scanned else {})
    return Snapshot(found, judged, rows, scanned.unused if scanned else None, _language_names(found.config))


def _matches(row: dict, filters: Filters) -> bool:
    """True when *row* is in the export under *filters*."""
    # A ticked row is wanted whatever the other filters say.
    if filters.select is not None:
        return row["id"] in filters.select
    # Known problems are hidden on the screen by default, so they are left out by default here too.
    if row["known"] and not filters.include_known:
        return False
    if filters.severities and row["severity"] not in filters.severities:
        return False
    if filters.kinds and row["kind"] not in filters.kinds:
        return False
    # Tags compare without case or "-"/"_" differences, as everywhere in the tool.
    if filters.locales and fold(row["locale"]) not in {fold(tag) for tag in filters.locales}:
        return False
    return _found(filters.search, row["key"], row["english"], row["value"], row["detail"])


def _found(search: str | None, *texts: str | None) -> bool:
    """True when there is no search, or any of *texts* holds it (case ignored)."""
    if not search:
        return True
    needle = search.casefold()
    return any(text and needle in text.casefold() for text in texts)


def _unused_rows(snap: Snapshot, filters: Filters) -> list[dict]:
    """``unused[]``: each text no code uses, with its ID and English file; uncertain ones are left out.

    Unused texts have no problem id, so a selection holds none of them. They
    belong to English, so a language filter without English leaves them out.
    """
    if filters.select is not None or snap.unused is None:
        return []
    if filters.severities and K.UNUSED not in filters.severities:
        return []
    if filters.kinds and K.UNUSED not in filters.kinds:
        return []
    if filters.locales and fold(document.SOURCE_LOCALE) not in {fold(tag) for tag in filters.locales}:
        return []
    # Texts a built-up ID may still read are never called unused (ruling R31), so they are not listed.
    return [{"key": u["key"], "file": u.get("file") or u["resource"], "line": u.get("line")}
            for u in snap.unused if not u["dynamic"] and _found(filters.search, u["key"])]


def suggestions(snap: Snapshot, rows: list[dict], hub: Path) -> tuple[dict[str, object], dict[str, str]]:
    """``(problem id -> repair, problem id -> skip reason key)`` for the broken rows in *rows*.

    Public since the AI brief (``hub.handover``) needs the same join: the texts a rule can fix are left out
    of a brief, and one place decides which those are.

    Every broken row goes to the engine, not only the two kinds it repairs:
    the engine then names its own reason (no safe fix) for the others, so
    each broken row without a suggestion has a reason that came from it.
    """
    # Fix: a warning row whose checks include a rule-repairable soft check (RULE_SOFT_CHECKS, the single list in
    # the repair engine) is also asked of the engine. Before, only broken rows were, so a text a rule can fix
    # (label.infinitive and the like) missed fixable_by_rule and landed in an AI brief.
    markers = {(r["resource"], r["locale"], r["key"]) for r in rows
               if r["severity"] == K.BROKEN
               or (r["severity"] == K.WARNING and RULE_SOFT_CHECKS.intersection(r["checks"]))}
    # Nothing broken: the engine is not even asked.
    if not markers or snap.judged is None:
        return {}, {}
    # *hub* goes along so a suggestion never rewrites a form accepted in the hub folder.
    plan = health_fixes.plan(markers, snap.judged, snap.found.folder, snap.found.config, hub)
    repairs = {r.row.problem_id: r for r in plan.repairs}
    skipped = {s["problem_id"]: s["reason_key"] for s in plan.skipped}
    return repairs, skipped


def _problem(row: dict, names: dict[str, str], repairs: dict, skipped: dict[str, str]) -> dict:
    """One ``problems[]`` item in the contract's field order."""
    repair = repairs.get(row["id"])
    reason = None
    # Only a broken row without a suggestion needs a reason; a warning or missing text is not repaired.
    if repair is None and row["severity"] == K.BROKEN:
        # A broken row the engine did not judge broken (its own grouping differs) has no safe fix either.
        reason = t(skipped.get(row["id"], repair_fixes.NO_SAFE_FIX))
    return {"id": row["id"], "language": names.get(row["locale"], row["locale"]), "locale": row["locale"],
            "key": row["key"], "file": row["file"], "line": row["line"], "kind": row["kind"],
            "severity": row["severity"], "checks": list(row["checks"]), "detail": row["detail"],
            "english": row["english"], "current": row["value"],
            "suggested": repair.fix.after if repair is not None else None,
            "needs_review": bool(repair.fix.needs_review) if repair is not None else False,
            "skip_reason": reason, "known": row["known"],
            # What closes a text left (health.next_step), so a count opens the same rows from this list too.
            "next": row.get("next")}


def _counts(snap: Snapshot, rows: list[dict], unused: list[dict]) -> dict:
    """``counts``: texts (the chip number) and rows per severity, for the exported rows."""
    kept = {row["id"] for row in rows}
    texts = document.text_counts(snap.judged, kept) if snap.judged is not None else \
        {K.BROKEN: 0, K.WARNING: 0, K.MISSING: 0}
    out = {sev: {"texts": texts[sev], "rows": sum(1 for r in rows if r["severity"] == sev)}
           for sev in (K.BROKEN, K.WARNING, K.MISSING)}
    # An unused text is one row of its own; null when the scan could not run.
    count = None if snap.unused is None else len(unused)
    out[K.UNUSED] = {"texts": count, "rows": count}
    return out


def register_of(config) -> dict | None:
    """``register``: the project's one register, or its rules (last matching rule wins); None without settings."""
    if config is None:
        return None
    return {"default": config.register,
            "rules": [{"value": r.value, "key": r.key, "resource": r.resource, "locales": list(r.locales)}
                      for r in config.register_rules]}


def glossary_of(hub: Path, name: str) -> list[dict]:
    """The shared glossary with the project's own over it, as a translation run merges them; [] when unreadable."""
    # Imported here: the runner is only needed for its glossary merge (it runs no model).
    from hub import settings as hub_settings  # noqa: PLC0415
    from hub.translate import runner  # noqa: PLC0415

    try:
        shared = (hub_settings.view(hub).get("shared") or {}).get("glossary") or []
    except hub_settings.SettingsError:
        # A damaged settings file means no shared glossary, as a translation run reads it.
        shared = []
    own = runner.project_settings(hub, name).get("glossary") or []
    return runner.merged_glossary(shared, own)


def build(snap: Snapshot, filters: Filters, *, generated_at: str, hub: Path) -> dict:
    """The ``problems-export.v1`` document of *snap* under *filters*."""
    rows = [row for row in snap.rows if _matches(row, filters)]
    repairs, skipped = suggestions(snap, rows, hub)
    unused = _unused_rows(snap, filters)
    config = snap.found.config
    name = config.name if config is not None else snap.found.name
    return {"schema": SCHEMA, "generated_at": generated_at, "tool_version": tool_version(),
            "validator_version": VALIDATOR_VERSION, "project": name, "scope": filters.scope,
            "filters": filters.as_dict(), "counts": _counts(snap, rows, unused),
            "instructions": [t(key) for key in INSTRUCTION_KEYS],
            "glossary": glossary_of(hub, snap.found.name), "register": register_of(config),
            "problems": [_problem(row, snap.names, repairs, skipped) for row in rows],
            "unused": unused,
            # The answers go here, in the format Import Corrections reads (write/import_overrides.py).
            "overrides": []}


# Old private names, kept so a caller written before these helpers became public keeps working.
_glossary = glossary_of
_register = register_of
_repairs = suggestions
