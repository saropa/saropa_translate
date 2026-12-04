"""View models built from one C5 audit document (WS08 tasks 2 and 3, hub plan 10.4).

Every output (Markdown, CSV, the HTML pages, the JSON bundle) is built from
these plain dictionaries, so a number is computed once and every format
shows the same value. Nothing here reads a file: the caller passes a C5
document that already passed ``hub.audit.c5.check``.

Pages (plan 10.4): Overview (all projects), Project (per locale), Language
(one locale across projects) and Findings (plan 8.4).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping

from hub.validate import CHECKS

from . import numbers

HARD = "hard"
SOFT = "soft"
# Sort order of the findings list: stable, so snapshots and diffs agree.
_FINDING_ORDER = ("project", "locale", "resource", "key", "check_id", "detail")
# C17 result lists (WS23 plan, "Interface"), in the order pages show them.
KEY_SCAN_KINDS = ("missing_from_catalog", "unused_in_source", "possibly_used", "undetermined_calls")
# Lists the Problems screen counts beyond the validator findings (R-P12), in the order every format shows them:
# the old checks' warnings, texts not translated yet, texts the code does not use, and texts the code uses
# that the English file lacks.
MORE_WARNINGS = "more_warnings"
MISSING_TEXTS = "missing_texts"
UNUSED_TEXTS = "unused_texts"
NOT_IN_CATALOG = "not_in_catalog"
OTHER_LISTS = (MORE_WARNINGS, MISSING_TEXTS, UNUSED_TEXTS, NOT_IN_CATALOG)
# One row of any of those lists (also the CSV columns): fields a list does not have stay empty.
OTHER_FIELDS = ("project", "list", "locale", "resource", "key", "kind", "found_by", "english", "value", "detail")


def _flagged_keys(findings: Iterable[Mapping], locale: str) -> int:
    """Distinct (resource, key) pairs of *locale* that have at least one finding.

    One value can fail several checks; it is still one key that is not clean.
    """
    return len({(f["resource"], f["key"]) for f in findings if f["locale"] == locale})


def locale_row(project: Mapping, row: Mapping) -> dict:
    """One project and locale: the counts of C5 plus the derived clean share."""
    findings = project["findings"]
    locale = row["locale"]
    mine = [f for f in findings if f["locale"] == locale]
    flagged = _flagged_keys(findings, locale)
    # Fix: findings on English-fallback keys were subtracted from "present", which
    # does not contain those keys, so the clean count came out too low.
    clean = numbers.clean_count(row["present"], flagged - row.get("english_fallback_flagged", 0))
    return {
        "project": project["name"],
        "locale": locale,
        "total": row["total"],
        "present": row["present"],
        "missing": row["missing"],
        # Optional in C5; zero when the audit counted none.
        "english_fallback": row.get("english_fallback", 0),
        "identical_allowed": row["identical_allowed"],
        "hard": sum(1 for f in mine if f["severity"] == HARD),
        "soft": sum(1 for f in mine if f["severity"] == SOFT),
        "flagged": flagged,
        "clean": clean,
        "clean_pct": numbers.floor_share(clean, row["total"]),
        "is_clean": numbers.is_clean(row["total"], row["present"], flagged),
        "findings_by_check": dict(sorted(row["findings_by_check"].items())),
    }


def locale_rows(doc: Mapping) -> list[dict]:
    """Every project and locale row of *doc*, in project then locale order."""
    rows = [locale_row(p, r) for p in doc["projects"] for r in p["locales"]]
    rows.sort(key=lambda r: (r["project"], r["locale"]))
    return rows


def _sum(rows: list[dict]) -> dict:
    """Totals over several locale rows, with the clean share recomputed from the sums.

    Shares are never averaged: the share of the sums is the only one that
    matches the counts shown beside it.
    """
    keys = ("total", "present", "missing", "english_fallback", "identical_allowed", "hard", "soft", "flagged", "clean")
    out = {k: sum(r[k] for r in rows) for k in keys}
    out["clean_pct"] = numbers.floor_share(out["clean"], out["total"])
    # Clean only when every row is clean; an empty set is not clean (nothing measured).
    out["is_clean"] = bool(rows) and all(r["is_clean"] for r in rows)
    return out


def all_findings(doc: Mapping) -> list[dict]:
    """Every finding with its project name, in a fixed order (plan 8.4 list)."""
    rows = [{"project": p["name"], **f} for p in doc["projects"] for f in p["findings"]]
    rows.sort(key=lambda r: tuple(r[k] for k in _FINDING_ORDER))
    return rows


def _by_check(findings: Iterable[Mapping]) -> list[dict]:
    """Finding counts per check id, hard checks first, then by id."""
    counts: dict[str, int] = {}
    for item in findings:
        counts[item["check_id"]] = counts.get(item["check_id"], 0) + 1
    out = [{"check_id": c, "severity": CHECKS.get(c, SOFT), "count": n} for c, n in counts.items()]
    out.sort(key=lambda r: (r["severity"] != HARD, r["check_id"]))
    return out


def _key_scan_counts(project: Mapping) -> dict | None:
    """Counts per C17 kind for one project, or None when the audit has no key scan."""
    scan = project.get("key_scan")
    # C17 is optional in C5 (WS23 adds it); absent means "not scanned", not zero.
    if not isinstance(scan, Mapping):
        return None
    return {kind: len(scan.get(kind) or []) for kind in KEY_SCAN_KINDS}



def overview(doc: Mapping) -> dict:
    """Overview page: one row per project plus totals (plan 10.4 "Overview")."""
    rows = locale_rows(doc)
    projects = []
    for project in sorted(doc["projects"], key=lambda p: p["name"]):
        mine = [r for r in rows if r["project"] == project["name"]]
        summary = _sum(mine)
        summary.update({"name": project["name"], "locales": len(mine),
                        "config_findings": len(project["config_findings"]),
                        "key_scan": _key_scan_counts(project)})
        projects.append(summary)
    locales = sorted({r["locale"] for r in rows})
    # One totals row per language across projects, for the overview's coverage meters.
    languages = [{"locale": loc, **_sum([r for r in rows if r["locale"] == loc])} for loc in locales]
    return {"generated_at": doc["generated_at"], "hub_version": doc["hub_version"],
            "validator_version": doc["validator_version"], "projects": projects, "totals": _sum(rows),
            "locales": locales, "languages": languages}


def project_view(doc: Mapping, name: str) -> dict | None:
    """Project page for *name*, or None when the audit has no such project."""
    project = next((p for p in doc["projects"] if p["name"] == name), None)
    # An unknown name is the page's "not found" state, not an error.
    if project is None:
        return None
    rows = sorted((locale_row(project, r) for r in project["locales"]), key=lambda r: r["locale"])
    findings = [f for f in all_findings(doc) if f["project"] == name]
    return {"name": name, "generated_at": doc["generated_at"], "locales": rows, "totals": _sum(rows),
            "by_check": _by_check(findings), "findings": findings,
            "config_findings": sorted(project["config_findings"], key=lambda c: (c["rule_id"], c["evidence"])),
            "key_scan": project.get("key_scan")}


def language_view(doc: Mapping, locale: str) -> dict | None:
    """Language page: one locale across every project, or None when no project has it."""
    rows = [r for r in locale_rows(doc) if r["locale"] == locale]
    # A locale no project lists is the page's "not found" state.
    if not rows:
        return None
    findings = [f for f in all_findings(doc) if f["locale"] == locale]
    return {"locale": locale, "generated_at": doc["generated_at"], "projects": rows, "totals": _sum(rows),
            "by_check": _by_check(findings), "findings": findings}


def _other_row(project: str, kind_of_list: str, item: Mapping) -> dict:
    """One row of :func:`other_problems`: every :data:`OTHER_FIELDS` column, "" where the list has none."""
    row = {name: "" for name in OTHER_FIELDS}
    row.update({"project": project, "list": kind_of_list})
    for name in OTHER_FIELDS[2:]:
        value = item.get(name)
        # Only text fields are copied; a key scan line number goes into detail below, never as a number column.
        if isinstance(value, str):
            row[name] = value
    return row


def _project_other(project: Mapping) -> dict[str, list[dict] | None]:
    """Each :data:`OTHER_LISTS` list of one project as rows, or None when the audit does not record that list.

    None (not an empty list) for an absent field: an audit written by
    ``audit`` or before R-P12 has no ``old_findings`` or ``missing_texts``,
    and a project whose key scan did not run has no ``key_scan``. "Not
    recorded" must never read as "none", so the report names it instead.
    """
    name = project["name"]
    out: dict[str, list[dict] | None] = {}
    for kind_of_list, field_name in ((MORE_WARNINGS, "old_findings"), (MISSING_TEXTS, "missing_texts")):
        items = project.get(field_name)
        out[kind_of_list] = None if items is None else [_other_row(name, kind_of_list, i) for i in items]
    scan = project.get("key_scan")
    if not isinstance(scan, Mapping):
        out[UNUSED_TEXTS] = out[NOT_IN_CATALOG] = None
        return out
    out[UNUSED_TEXTS] = [_other_row(name, UNUSED_TEXTS, i) for i in scan.get("unused_in_source") or []]
    used = []
    for item in scan.get("missing_from_catalog") or []:
        row = _other_row(name, NOT_IN_CATALOG, item)
        # Where the code uses the text is the evidence; the C17 row has no detail of its own.
        row["detail"] = f"{item.get('file', '')}:{item.get('line', '')}"
        used.append(row)
    out[NOT_IN_CATALOG] = used
    return out


def other_problems(doc: Mapping) -> dict:
    """What the Problems screen counts beyond the validator findings, for every report format (R-P12).

    The report pages listed only ``findings``, so a report had fewer
    warnings than the Problems screen, no ID of a missing text and (outside
    the HTML key page) no unused text. This view carries the old checks'
    warnings, the missing texts, the unused texts and the texts the code
    uses that the English file lacks, and names each list the audit does
    not record (``not_listed``), so no format leaves a kind out silently.
    """
    rows: list[dict] = []
    not_listed: list[dict] = []
    for project in sorted(doc["projects"], key=lambda p: p["name"]):
        lists = _project_other(project)
        for kind_of_list in OTHER_LISTS:
            items = lists[kind_of_list]
            # Not recorded is said by name, project by project, in every format.
            if items is None:
                not_listed.append({"project": project["name"], "list": kind_of_list})
                continue
            rows += items
    order = {name: i for i, name in enumerate(OTHER_LISTS)}
    rows.sort(key=lambda r: (r["project"], order[r["list"]], r["locale"], r["resource"], r["key"], r["kind"],
                             r["detail"]))
    counts = {name: sum(1 for r in rows if r["list"] == name) for name in OTHER_LISTS}
    return {"lists": list(OTHER_LISTS), "projects": sorted(p["name"] for p in doc["projects"]), "rows": rows,
            "counts": counts, "not_listed": not_listed}


def findings_view(doc: Mapping) -> dict:
    """Findings page: the full list plus the values its filters offer, and the other problems (R-P12)."""
    rows = all_findings(doc)
    return {"generated_at": doc["generated_at"], "findings": rows,
            "filters": {"project": sorted({r["project"] for r in rows}),
                        "locale": sorted({r["locale"] for r in rows}),
                        "severity": sorted({r["severity"] for r in rows}),
                        "check_id": sorted({r["check_id"] for r in rows})},
            "other": other_problems(doc)}


def select(doc: Mapping, projects: Iterable[str] = (), locales: Iterable[str] = ()) -> dict:
    """A copy of *doc* narrowed to *projects* and *locales* (empty means all).

    Findings and ``findings_by_check`` are narrowed with their locale rows, so
    the narrowed document still passes the C5 count rule.
    """
    wanted_p, wanted_l = set(projects), set(locales)
    out = {k: v for k, v in doc.items() if k != "projects"}
    out["projects"] = []
    for project in doc["projects"]:
        # An empty filter keeps every project.
        if wanted_p and project["name"] not in wanted_p:
            continue
        kept = dict(project)
        # Only narrow by locale when asked; otherwise keep the lists as they are.
        if wanted_l:
            kept["locales"] = [r for r in project["locales"] if r["locale"] in wanted_l]
            kept["findings"] = [f for f in project["findings"] if f["locale"] in wanted_l]
            # The other per-language lists follow the same filter, or a report of one language would list
            # every language's old-check warnings and missing texts (R-P12). Absent stays absent.
            for name in ("old_findings", "missing_texts"):
                if isinstance(project.get(name), list):
                    kept[name] = [item for item in project[name] if item.get("locale") in wanted_l]
        out["projects"].append(kept)
    return out
