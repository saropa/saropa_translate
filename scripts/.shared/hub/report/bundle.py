"""The page data bundle ``report-data.v1``: every view model in one JSON object (WS08 tasks 3 and 8).

The dashboard pages (``dashboard/``) read only this shape, through the data
layer ``dashboard/js/data.js``: the static HTML report embeds one bundle,
the fixture transport serves one from memory, and the daemon (WS11) will
serve the same views one by one. So a page renders identically from any
transport, and every number in it was computed once, in Python.

Shape::

    {"schema": "report-data.v1", "mode": "static" | "live", "generated_at": "...",
     "audit": {"state": "ok" | "empty" | "error", "error": null | "text"},
     "views": {"overview": {...}, "projects": {name: {...}}, "languages": {locale: {...}},
               "findings": {...}, "levels": {...} | null, "models": {...} | null,
               "config": {...} | null, "jobs": {...}, "pc": {...}, "setup": {...},
               "keyscan": {...}}}

``mode`` tells the pages whether actions may be offered: a static report
never shows an action button (WS08 task 6).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from . import c5_views, levels, ops_views

SCHEMA = "report-data.v1"
STATIC = "static"
LIVE = "live"
MODES = (STATIC, LIVE)
# Audit states the pages know (plan 10.4: empty and error states per page).
AUDIT_OK = "ok"
AUDIT_EMPTY = "empty"
AUDIT_ERROR = "error"


@dataclass
class Extras:
    """Optional inputs beside the audit; each None shows that page's empty state.

    Fields:
        levels: a ``levels.v1`` document (C12).
        models: the model choice view (``quality.models_view``).
        config: the configuration view (``config_views.config_view`` or ``config_error``).
        jobs: a ``jobs.v1`` daemon status document (proposal until WS11).
        profile: a C14 PC profile.
        setup_items: C16 items as dictionaries.
        expected_models: model tags the setup gaps check for.
    """

    levels: Mapping | None = None
    models: Mapping | None = None
    config: Mapping | None = None
    jobs: Mapping | None = None
    profile: Mapping | None = None
    setup_items: list | None = None
    expected_models: list = field(default_factory=list)


def _empty_audit() -> dict:
    """A valid C5-shaped document with no projects, for the error state's empty views."""
    return {"generated_at": None, "hub_version": "", "validator_version": "", "projects": []}


def _levels_view(doc: Mapping | None, mode: str) -> dict | None:
    """Level counts per project and locale; the string list only for live pages.

    A static report shows counts (task 6); the per-string list feeds the live
    filters and the action count preview.
    """
    # No levels store yet (WS09): the pages show their "no levels" state.
    if doc is None:
        return None
    rows = levels.counts(doc)
    return {"levels": list(levels.LEVELS), "actions": list(levels.ACTIONS) if mode == LIVE else [],
            "counts": rows, "totals": levels.totals(rows),
            "strings": list(doc["strings"]) if mode == LIVE else [],
            "needs_reason": sorted(levels.NEEDS_REASON), "generated_at": doc["generated_at"]}


def build(audit: Mapping | None, *, mode: str = STATIC, extras: Extras | None = None,
          audit_error: str | None = None) -> dict:
    """The bundle for *audit* (a checked C5 document) or for the error state.

    Pass ``audit=None`` with *audit_error* for an unreadable or invalid audit
    file: every C5 page then shows that error, and the other pages still
    render from *extras*.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    more = extras or Extras()
    doc = audit if audit is not None else _empty_audit()
    if audit is None:
        state = AUDIT_ERROR
    elif not audit["projects"]:
        # No project registered or audited yet: the empty state, not an error.
        state = AUDIT_EMPTY
    else:
        state = AUDIT_OK
    names = sorted(p["name"] for p in doc["projects"])
    locales = sorted({r["locale"] for p in doc["projects"] for r in p["locales"]})
    views = {
        "overview": c5_views.overview(doc),
        "projects": {n: c5_views.project_view(doc, n) for n in names},
        "languages": {loc: c5_views.language_view(doc, loc) for loc in locales},
        "findings": c5_views.findings_view(doc),
        "levels": _levels_view(more.levels, mode),
        "models": dict(more.models) if more.models is not None else None,
        "config": dict(more.config) if more.config is not None else None,
        "jobs": ops_views.jobs_view(more.jobs),
        "pc": ops_views.pc_view(more.profile, more.expected_models or None),
        "setup": ops_views.setup_view(more.setup_items),
        "keyscan": ops_views.keyscan_view(doc),
    }
    return {"schema": SCHEMA, "mode": mode, "generated_at": doc["generated_at"],
            "audit": {"state": state, "error": audit_error if audit is None else None}, "views": views}
