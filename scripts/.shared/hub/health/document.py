"""Turn the judged files into ``project-check.v1`` and into the audit file's C5 block.

Pure: no file is read or written here, so every counting rule of the
contract (``docs/contracts/project-check.v1.md``) can be tested on plain
data. The rules that matter most:

* per language, ``clean + warnings + broken + missing + english_fallback ==
  total``; a text with a broken and a warning problem counts as broken;
* one problem row per (language file, text, language, kind), at most 500 rows
  per severity (per severity and kind when one language is asked for), with
  exact counts beside them;
* release needs nothing broken, nothing missing and no unused text.
"""
from __future__ import annotations

import hashlib
import json

from hub.audit.run import MISSING_FILE_RULE, UNREADABLE_FILE_RULE
from hub.memory._common import value_hash
from hub.report.numbers import floor_share
from hub.validate import HARD
from hub.validate.format import blowup_limit

from . import kinds as K
from . import next_step
from .coverage import coverage
from .catalogs import Catalogs, extra_keys

SCHEMA = "project-check.v1"
SOURCE_LOCALE = "en"
# Rows kept per severity (contract limit); counts stay exact.
ROW_LIMIT = 500
# project.state values.
OK, NO_FILES, ONLY_ENGLISH, FAILED = "ok", "no_files", "only_english", "failed"
# Separator of a counts key (locale, kind) in the stored change-note record.
_COUNT_SEP = "\x1f"


def base_document(*, generated_at: str, project: dict, state: str) -> dict:
    """A document with every field present and empty: the shape of ``no_files`` and ``failed``.

    Every listed field is always present (contracts README), so a screen
    never has to guess whether an absent field means zero.
    """
    return {"schema": SCHEMA, "generated_at": generated_at, "project": project, "state": state, "error": None,
            "source": {"locale": SOURCE_LOCALE, "files": []},
            "totals": {"languages": 0, "texts": 0, "broken": 0, "warnings": 0, "missing": 0, "unused": 0,
                       "unused_pending": False},
            "languages": [], "groups": [], "problems": [], "problems_truncated": False, "unused": [],
            "settings_notes": [], "release": {"ready": False, "blockers": []}, "since_last": None,
            "checker": {"version": "", "last_version": None},
            "extra_keys": {"count": 0, "items": []}, "saved_translations": None, "outdated_tracking": None,
            "incremental": {"reread": 0, "reused": 0}, "audit_file": None, "report_left_out": [],
            "removals": empty_removals(), "broken_files": [],
            # The one count every screen shows (coverage.py).
            "coverage": coverage([])}


# The removed texts a document lists at most (repeats first); the totals stay exact.
REMOVAL_ROWS = 200


def empty_removals() -> dict:
    """The ``removals`` block with nothing removed (also for ``no_files`` and ``failed``)."""
    return {"texts": 0, "removals": 0, "repeats": 0, "by_setting": 0, "rows": [], "truncated": False,
            "always_remove": False, "auto_ready": False, "error": None}


def _rows(catalogs: Catalogs, baseline: frozenset, where: dict) -> list[dict]:
    """Every problem row, unsorted and uncut."""
    rows: list[dict] = []
    for pair in catalogs.pairs:
        grouped: dict[tuple[str, str], list[dict]] = {}
        fallback = pair.result.get("fallback_values") or {}
        for item in pair.result["findings"]:
            # English left in place counts as missing, so it has the one missing row below.
            if item["key"] in fallback:
                continue
            kind = K.kind_of(item["check_id"], item.get("span_kind"))
            grouped.setdefault((item["key"], kind), []).append(item)
        for (key, kind), items in grouped.items():
            checks = sorted({i["check_id"] for i in items}, key=K.check_rank)
            hard = [i for i in items if i["severity"] == HARD]
            # The row is as bad as its worst check; its headline detail is that check's.
            lead = (hard or items)[0]
            # Known only when the project's known-problems list covers every check of this exact value.
            known = all((pair.path, key, pair.locale, c, value_hash(lead["value"])) in baseline for c in checks)
            row = _row(pair, key, kind, K.BROKEN if hard else K.WARNING, checks, lead["english"],
                       lead["value"], lead["detail"], known, where)
            row["blowup"] = _blowup(items, lead["english"], lead["value"])
            rows.append(row)
        # What only the old checks found: warnings, one row per (text, kind) with no validator row.
        old: dict[tuple[str, str], list[dict]] = {}
        for item in pair.result["old_findings"]:
            if (item["key"], item["kind"]) not in grouped:
                old.setdefault((item["key"], item["kind"]), []).append(item)
        for (key, kind), items in old.items():
            # A short label and an outdated text have a check id of their own, so they can be known and
            # dismissed; the other old findings have none, so they are never "known" and have no "It's fine".
            own = K.OWN_CHECKS.get(kind)
            checks = [own] if own else []
            known = bool(checks) and (pair.path, key, pair.locale, own,
                                      value_hash(items[0]["value"])) in baseline
            row = _row(pair, key, kind, K.WARNING, checks, items[0]["english"], items[0]["value"], items[0]["detail"],
                       known, where)
            row["found_by"] = sorted({i["found_by"] for i in items})
            rows.append(row)
        for key, english in pair.result["missing"]:
            rows.append(_row(pair, key, K.MISSING, K.MISSING, [], english, None, "", False, where))
        for key, (english, value) in fallback.items():
            rows.append(_row(pair, key, K.MISSING, K.MISSING, [], english, value, "", False, where))
    return rows


def left_of(pair) -> list[tuple[str, str, bool]]:
    """``(key, english, missing)`` of every text of one language file that is left, each once.

    The one list behind every "left" number: missing texts, English left in
    place, and translations that fail a must-pass check. Texts only the rules
    still owe (``rules_pending``) are counted, not listed.
    """
    r = pair.result
    fallback = r.get("fallback_values") or {}
    out = [(key, english, True) for key, english in r["missing"]]
    out += [(key, english, True) for key, (english, _value) in fallback.items()]
    broken = {f["key"]: f["english"] for f in r["findings"] if f["severity"] == HARD and f["key"] not in fallback}
    return out + [(key, english, False) for key, english in broken.items()]


def _blowup(items: list[dict], english: str, value: str) -> dict | None:
    """``{"limit", "length"}`` of the row's ``length.blowup`` finding, or None when the row has none.

    The numbers come from the finding itself (``expected`` is the limit, ``actual`` the length), so the
    4 x + 10 rule lives only in ``validate.format``. A verdict cached before the finding carried them has
    neither number: the same module's ``blowup_limit`` fills the gap for the whole value, never a copy of
    the constants here.
    """
    found = next((i for i in items if i["check_id"] == "length.blowup"), None)
    if found is None:
        return None
    limit, length = found.get("expected"), found.get("actual")
    if limit is None or length is None:
        limit, length = blowup_limit(len(english)), len(value)
    return {"limit": limit, "length": length}


def _row(pair, key: str, kind: str, severity: str, checks: list[str], english: str, value: str | None,
         detail: str, known: bool, where: dict) -> dict:
    """One ``problems[]`` row in the contract's field order.

    ``file`` is the language file (``resource``) and ``line`` the key's line in
    it, as the adapter that read it found it. A missing text has no line (the
    key is not in the file), and a result stored before lines were kept has
    none either: both are null, never a guess.
    """
    line = None if value is None else (pair.result.get("lines") or {}).get(key)
    return {"id": K.problem_id(pair.path, key, pair.locale, kind), "kind": kind, "severity": severity,
            "checks": checks, "resource": pair.path, "key": key, "locale": pair.locale, "english": english,
            "value": value, "detail": detail, "known": known, "found_by": [], "blowup": None,
            "where": [dict(p) for p in where.get((pair.resource, key), [])], "file": pair.path, "line": line}


def all_rows(catalogs: Catalogs, baseline: frozenset, where: dict) -> list[dict]:
    """Every problem row in contract order, uncut: the path ``problems_export`` reads.

    The document keeps at most ROW_LIMIT rows per severity for the screens; a
    file handed to an AI must hold every row (bug report on the Problems
    export, R-P4), so this path never cuts. Same rows, same order as the
    document, only without the limit.
    """
    return sort_rows(_rows(catalogs, baseline, where))


def sort_rows(rows: list[dict]) -> list[dict]:
    """*rows* sorted in place in contract order (severity, kind, locale, file, key); returned for chaining.

    One sort for the document and the export, so a row is never in one order
    on the screen and in another in the file.
    """
    rank = {kind: i for i, kind in enumerate(K.KIND_ORDER)}
    sev = {s: i for i, s in enumerate(K.SEVERITY_ORDER)}
    rows.sort(key=lambda r: (sev[r["severity"]], rank[r["kind"]], r["locale"], r["resource"], r["key"]))
    return rows


def text_counts(catalogs: Catalogs, kept: set[str] | None = None) -> dict[str, int]:
    """Texts per severity (``broken``, ``warning``, ``missing``), counted as ``totals`` counts them.

    With *kept* None this equals ``totals.broken``, ``totals.warnings`` and
    ``totals.missing`` (the Problems chips): the same per-file key sets as
    ``_languages``, English left in place taken out, a text with a broken and
    a warning row counted as broken. With *kept* (problem ids) only texts with
    a kept row of that severity count, and a text keeps its worst severity
    over all its rows, so a filtered count is always a part of the chip.
    """
    out = {K.BROKEN: 0, K.WARNING: 0, K.MISSING: 0}

    def keep(pair, key: str, kind: str) -> bool:
        """True when the row of this text and kind is in the export (every row when nothing was filtered)."""
        return kept is None or K.problem_id(pair.path, key, pair.locale, kind) in kept

    for pair in catalogs.pairs:
        r = pair.result
        fallback = set(r["fallback"])
        # Worst severity over every row of the text, before any filter.
        hard_all = {f["key"] for f in r["findings"] if f["severity"] == HARD} - fallback
        hard = {f["key"] for f in r["findings"]
                if f["severity"] == HARD and keep(pair, f["key"], K.kind_of(f["check_id"], f.get("span_kind")))}
        out[K.BROKEN] += len(hard - fallback)
        # A warning row is any validator row that is not hard, or any old-check row.
        soft = {f["key"] for f in r["findings"]
                if f["severity"] != HARD and keep(pair, f["key"], K.kind_of(f["check_id"], f.get("span_kind")))}
        soft |= {f["key"] for f in r["old_findings"] if keep(pair, f["key"], f["kind"])}
        # A text with any hard finding is a broken text, never also a warning (as in _languages).
        out[K.WARNING] += len(soft - hard_all - fallback)
        out[K.MISSING] += sum(1 for key in [*(k for k, _english in r["missing"]), *fallback]
                              if keep(pair, key, K.MISSING))
    return out


def _sort_and_cut(rows: list[dict], locale: str | None = None) -> tuple[list[dict], bool]:
    """Rows in contract order, at most ROW_LIMIT per severity; True when any were left out.

    With *locale* only that language's rows are listed, at most ROW_LIMIT per
    (severity, kind): the shared limit filled up with the first languages, so a
    later one could say "394 broken" with none of those texts in the list.
    """
    if locale is not None:
        rows = [row for row in rows if row["locale"] == locale]
    sort_rows(rows)
    chosen: set[int] = set()
    per: dict[tuple[str, bool], int] = {}
    # Validator rows take their places first, so old-check warnings never push one out.
    for row in sorted(rows, key=lambda r: bool(r.get("found_by"))):
        # Short labels are cut on their own: thousands of them must not push other warnings out.
        # One language: every reason gets its own places, so no reason is pushed out by a larger one.
        own = row["kind"] if locale is not None else row["kind"] == K.SHORT_LABEL
        bucket = (row["severity"], own)
        per[bucket] = per.get(bucket, 0) + 1
        # Cut per severity, so a flood of missing texts cannot push broken ones out.
        if per[bucket] <= ROW_LIMIT:
            chosen.add(id(row))
    kept = [row for row in rows if id(row) in chosen]
    return kept, len(kept) < len(rows)


def _languages(catalogs: Catalogs, order: list[str], names: dict[str, str],
               made_by: dict[str, str] | None = None) -> list[dict]:
    """One row per target language, in project order, with the five parts adding up to ``total``."""
    rows: dict[str, dict] = {}
    for pair in catalogs.pairs:
        r = pair.result
        fallback = set(r["fallback"])
        # English left on purpose is counted as such even when it also has a finding.
        hard = {f["key"] for f in r["findings"] if f["severity"] == HARD} - fallback
        soft = {f["key"] for f in r["findings"] + r["old_findings"]} - hard - fallback
        row = rows.setdefault(pair.locale, {"locale": pair.locale, "name": names.get(pair.locale, pair.locale),
                                            "total": 0, "clean": 0, "warnings": 0, "broken": 0, "missing": 0,
                                            "english_fallback": 0, "clean_pct": None, "rules_pending": 0,
                                            "made_by": (made_by or {}).get(pair.locale)})
        row["total"] += r["texts"]
        row["broken"] += len(hard)
        row["warnings"] += len(soft)
        # English the site left in place is not translated, so a run takes it; only English kept by a setting is done.
        row["missing"] += len(r["missing"]) + len(fallback)
        row["english_fallback"] += r["english_only"]
        row["rules_pending"] += r.get("rules_pending", 0)
    for row in rows.values():
        # Texts the rules still owe are not complete yet, though they are no work for a model.
        parts = row["broken"] + row["warnings"] + row["missing"] + row["english_fallback"] + row["rules_pending"]
        # Clamped: a damaged count must never print a negative clean figure.
        row["clean"] = max(0, row["total"] - parts)
        row["clean_pct"] = floor_share(row["clean"], row["total"])
    rank = {tag: i for i, tag in enumerate(order)}
    return sorted(rows.values(), key=lambda r: (rank.get(r["locale"], len(rank)), r["locale"]))


def _add_reasons(languages: list[dict], rows: list[dict]) -> None:
    """``languages[].reasons``: why a language has broken texts and warnings, exact, from the uncut rows.

    A language card showed counts with nothing saying what was wrong; missing
    texts need no reason of their own (``missing`` is already the reason).
    """
    found: dict[str, list[dict]] = {}
    for row in rows:
        if row["severity"] in (K.BROKEN, K.WARNING):
            found.setdefault(row["locale"], []).append(row)
    for language in languages:
        language["reasons"] = [{"kind": g["kind"], "severity": g["severity"], "count": g["count"]}
                               for g in _groups(found.get(language["locale"], []), None)]


def _add_next(languages: list[dict], rows: list[dict], catalogs: Catalogs, router: next_step.Router | None) -> None:
    """``languages[].left`` and ``languages[].next``, and ``next`` on each missing or broken row.

    Always ``left == broken + missing + rules_pending == sum(next)``. Without a
    *router* (the level history could not be read) ``next`` is None: not known,
    never a guess.
    """
    counts, steps = next_step.split(router, catalogs.pairs) if router is not None else ({}, {})
    for language in languages:
        language["left"] = language["broken"] + language["missing"] + language["rules_pending"]
        language["next"] = None if router is None else counts.get(language["locale"]) or next_step.empty()
        # How many of the texts a run does not take have no translation at all; the others are broken ones.
        language["missing_by_hand"] = 0
    by_locale = {language["locale"]: language for language in languages}
    for row in rows:
        row["next"] = steps.get((row["resource"], row["locale"], row["key"])) \
            if row["severity"] in (K.BROKEN, K.MISSING) else None
        if row["severity"] == K.MISSING and row["next"] == next_step.BY_HAND and row["locale"] in by_locale:
            by_locale[row["locale"]]["missing_by_hand"] += 1


def _groups(rows: list[dict], unused_count: int | None) -> list[dict]:
    """Row counts per (kind, severity), in contract order, with the checks behind each."""
    found: dict[tuple[str, str], dict] = {}
    for row in rows:
        group = found.setdefault((row["kind"], row["severity"]),
                                 {"kind": row["kind"], "severity": row["severity"], "count": 0, "checks": set()})
        group["count"] += 1
        group["checks"].update(row["checks"])
    out = [dict(g, checks=sorted(g["checks"], key=K.check_rank)) for g in found.values()]
    # Unused texts are counted on their own, never as rows.
    if unused_count:
        out.append({"kind": K.UNUSED, "severity": K.UNUSED, "count": unused_count, "checks": []})
    rank = {kind: i for i, kind in enumerate(K.KIND_ORDER)}
    sev = {s: i for i, s in enumerate(K.SEVERITY_ORDER)}
    return sorted(out, key=lambda g: (sev[g["severity"]], rank[g["kind"]]))


def unused_groups(unused_count: int | None) -> list[dict]:
    """``groups`` of a document with no translation rows (only English): the unused group alone, if any."""
    return _groups([], unused_count)


def _release(rows: list[dict], unused_count: int | None, broken_files: int = 0) -> dict:
    """Strict release rule: broken, missing and unused block; warnings never do.

    A language file that cannot be read (*broken_files*) is not judged at all, so the project is not ready,
    exactly as when the unused scan could not run: not ready, with no kind to point at.
    """
    counts: dict[str, int] = {}
    for row in rows:
        # Warnings are for review, not a reason to hold a release.
        if row["severity"] in (K.BROKEN, K.MISSING):
            counts[row["kind"]] = counts.get(row["kind"], 0) + 1
    if unused_count:
        counts[K.UNUSED] = unused_count
    blockers = [{"kind": kind, "count": counts[kind]} for kind in K.KIND_ORDER if counts.get(kind)]
    # An unused scan that could not run is not "none unused": not ready, with nothing to point at.
    return {"ready": not blockers and unused_count is not None and not broken_files, "blockers": blockers}


def counts_by_kind(rows: list[dict], unused_count: int | None) -> dict[str, int]:
    """``"locale U+001F kind" -> rows``, the numbers the change note compares between checks."""
    out: dict[str, int] = {}
    for row in rows:
        key = row["locale"] + _COUNT_SEP + row["kind"]
        out[key] = out.get(key, 0) + 1
    # Unused texts belong to the English files.
    if unused_count:
        out[SOURCE_LOCALE + _COUNT_SEP + K.UNUSED] = unused_count
    return out


def since_last(previous: dict | None, now: dict[str, int], order: list[str]) -> dict | None:
    """``{at, changes}`` against the last good check, or None on the first one."""
    if previous is None:
        return None
    before = {k: v for k, v in previous["counts"].items() if isinstance(v, int)}
    changes = []
    for key in set(before) | set(now):
        delta = now.get(key, 0) - before.get(key, 0)
        # Only what moved; an empty list means "checked again, nothing changed".
        if delta and _COUNT_SEP in key:
            locale, kind = key.split(_COUNT_SEP, 1)
            changes.append({"locale": locale, "kind": kind, "delta": delta})
    rank = {tag: i for i, tag in enumerate([SOURCE_LOCALE, *order])}
    kind_rank = {kind: i for i, kind in enumerate(K.KIND_ORDER)}
    changes.sort(key=lambda c: (rank.get(c["locale"], len(rank)), c["locale"], kind_rank.get(c["kind"], 99)))
    return {"at": previous["at"], "changes": changes}


def checker_block(previous: dict | None, version: str) -> dict:
    """``{version, last_version}``: the checker that judged this result and the one that judged the last check.

    ``last_version`` is None on the first check (nothing to compare), and "" when the last check's record predates
    the field (it was judged by an older checker, so the screen's "checker was updated" note shows once).
    Why here and not in the screen: the version constant is the validator's (single source of truth).
    """
    if previous is None:
        return {"version": version, "last_version": None}
    stored = previous.get("validator_version")
    return {"version": version, "last_version": stored if isinstance(stored, str) else ""}


def fingerprint(rows: list[dict], unused: list[dict], languages: list[dict]) -> str:
    """A hash of everything the result says, so an unchanged project writes no repeat audit file."""
    data = [sorted((r["id"], r["severity"], r["checks"], r["value"]) for r in rows),
            sorted((u["resource"], u["key"], u["dynamic"]) for u in unused), languages]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def fill(doc: dict, catalogs: Catalogs, *, order: list[str], names: dict[str, str], baseline: frozenset,
         where: dict, unused: list[dict] | None, incremental: bool, rows_locale: str | None = None,
         made_by: dict[str, str] | None = None, router: next_step.Router | None = None) -> tuple[list[dict], int | None]:
    """Fill an ``ok`` document from the judged files; returns all rows (uncut) and the unused count.

    *unused* is None when the unused scan could not run: the count is then
    null (never counted), not zero.
    """
    rows = _rows(catalogs, baseline, where)
    # Built up from code by an ID: shown, never counted or offered for removal (ruling R31).
    unused_count = None if unused is None else sum(1 for u in unused if not u["dynamic"])
    languages = _languages(catalogs, order, names, made_by)
    _add_reasons(languages, rows)
    _add_next(languages, rows, catalogs, router)
    kept, truncated = _sort_and_cut(list(rows), rows_locale)
    doc["source"]["files"] = catalogs.sources
    doc["totals"] = {"languages": len(languages), "texts": sum(f["texts"] for f in catalogs.sources),
                     "broken": sum(r["broken"] for r in languages),
                     "warnings": sum(r["warnings"] for r in languages),
                     "missing": sum(r["missing"] for r in languages),
                     "unused": unused_count, "unused_pending": False}
    doc["languages"] = languages
    doc["groups"] = _groups(rows, unused_count)
    doc["problems"] = kept
    doc["problems_truncated"] = truncated
    doc["unused"] = list(unused or [])
    extra = extra_keys(catalogs)
    # The count stays exact; only the listed keys are cut.
    doc["extra_keys"] = {"count": len(extra), "items": extra[:ROW_LIMIT]}
    # Additive to project-check.v1: the language files that could not be read, each with its card's facts.
    doc["broken_files"] = list(catalogs.broken)
    doc["release"] = _release(rows, unused_count, len(catalogs.broken))
    doc["coverage"] = coverage(languages, len(catalogs.broken))
    doc["report_left_out"] = report_left_out()
    # Without --incremental nothing was reused, by definition.
    doc["incremental"] = {"reread": len(catalogs.reread), "reused": len(catalogs.reused) if incremental else 0}
    return rows, unused_count


def report_left_out() -> list[dict]:
    """``report_left_out``: what Reports > Export Report does not show, by kind, with the texts counted.

    Fix (R-P12, work item 27 finished): the report pages listed only the
    validator findings, so this named the warning texts only the old checks
    found. Every report format now lists the audit block's ``old_findings``,
    ``missing_texts`` and key scan lists (``hub.report.c5_views.other_problems``),
    so a report made from this check leaves nothing out and the list is
    empty. The field stays in the contract so the Reports screen can still
    name a gap if a future kind is not reported.
    """
    return []


def c5_block(name: str, catalogs: Catalogs, order: list[str]) -> dict:
    """The audit file's project block (contract C5) from the same judged files.

    C5 counts differ from project-check.v1 on purpose, as the audit counts:
    a text absent on purpose is ``missing`` there, and English left in place
    is ``english_fallback`` without the texts kept in English by setting.

    Fix (R-P12): the block held only the validator findings, so a report or
    reader of the audit file had fewer warnings than the Problems screen, no
    ID of a missing text and (without the key scan) no unused text. It now
    also carries ``old_findings`` (the old checks' warning rows, as the screen
    lists them) and ``missing_texts``; unused texts stay in ``key_scan``.
    """
    rows: dict[str, dict] = {}
    findings: list[dict] = []
    old_findings: list[dict] = []
    missing_texts: list[dict] = []
    config_findings: list[dict] = []
    for pair in catalogs.pairs:
        r = pair.result
        row = rows.setdefault(pair.locale, {"total": 0, "missing": 0, "fallback": 0, "flagged": 0,
                                            "identical": 0, "by_check": {}})
        row["total"] += r["texts"]
        row["missing"] += len(r["missing"]) + r["english_only"]
        row["fallback"] += len(r["fallback"])
        row["identical"] += r["identical"]
        row["flagged"] += len({f["key"] for f in r["findings"]} & set(r["fallback"]))
        for f in r["findings"]:
            row["by_check"][f["check_id"]] = row["by_check"].get(f["check_id"], 0) + 1
            findings.append({"resource": pair.path, "key": f["key"], "locale": pair.locale,
                             "check_id": f["check_id"], "severity": f["severity"], "english": f["english"],
                             "value": f["value"], "detail": f["detail"]})
        # The same rule as the screen's rows (_rows): an old-check finding of a (text, kind) the
        # validators already reported is part of that row, not a warning of its own.
        reported = {(f["key"], K.kind_of(f["check_id"], f.get("span_kind"))) for f in r["findings"]}
        for item in r["old_findings"]:
            if (item["key"], item["kind"]) not in reported:
                old_findings.append({"resource": pair.path, "key": item["key"], "locale": pair.locale,
                                     "kind": item["kind"], "found_by": item["found_by"], "english": item["english"],
                                     "value": item["value"], "detail": item["detail"]})
        missing_texts += [{"resource": pair.path, "key": key, "locale": pair.locale, "english": english}
                          for key, english in r["missing"]]
        # Same note as the audit: a configured language without a file, said once per file.
        if r["file_missing"] and not any(c["evidence"] == pair.path for c in config_findings):
            config_findings.append({"rule_id": MISSING_FILE_RULE, "severity": "high", "evidence": pair.path,
                                    "detail": f"resource {pair.resource}: configured locale {pair.locale} "
                                              "has no file"})
    # A language file that cannot be read is one high finding in the audit file too (as ``audit`` words it).
    for item in catalogs.broken:
        where = f":{item['line']}" if item["line"] else ""
        config_findings.append({"rule_id": UNREADABLE_FILE_RULE, "severity": "high", "evidence": item["path"] + where,
                                "detail": f"resource {item['resource']}: language {item['locale']} cannot be read: "
                                          f"{item['detail']}"})
    locales = []
    rank = {tag: i for i, tag in enumerate(order)}
    for locale in sorted(rows, key=lambda t: (rank.get(t, len(rank)), t)):
        row = rows[locale]
        out = {"locale": locale, "total": row["total"], "present": row["total"] - row["missing"] - row["fallback"],
               "missing": row["missing"], "identical_allowed": row["identical"],
               "findings_by_check": dict(sorted(row["by_check"].items()))}
        # Optional in C5: written only when there is something to count.
        if row["fallback"]:
            out["english_fallback"] = row["fallback"]
        if row["flagged"]:
            out["english_fallback_flagged"] = row["flagged"]
        locales.append(out)
    return {"name": name, "locales": locales, "findings": findings, "config_findings": config_findings,
            "old_findings": old_findings, "missing_texts": missing_texts}
