"""Validator findings of one value as the problem rows of ``project-check.v1``.

The check-id to kind table and the id recipe are written in
``docs/contracts/project-check.v1.md``; a hover problem must carry the same
id as the Problems row, or its link points nowhere.
"""
from __future__ import annotations

import hashlib

# Fixed kind order of the contract (rows are listed worst first, then in this order).
KINDS = ("placeholder_changed", "plural_broken", "markup_broken", "english_left", "garbage", "brand_changed",
         "script_wrong", "missing")
SEVERITIES = ("broken", "warning", "missing")
# Separator of the id recipe (U+001F), so no resource or key text can imitate a field break.
_SEP = "\x1f"

# parity.count is split by what was miscounted: these span kinds are markup, not placeholders.
_MARKUP_SPANS = frozenset({"code", "codicon", "command_uri", "url", "email", "domain"})
_MARKUP_PREFIXES = ("markup_", "html_", "md_")
# Every other check id with its kind (contract "Kinds" table).
_BY_CHECK = {
    "brace.imbalance": "placeholder_changed",
    "icu.parse": "plural_broken", "icu.skeleton": "plural_broken", "icu.categories": "plural_broken",
    "icu.hash_count": "plural_broken", "icu.keyword_translated": "plural_broken",
    "icu.categories_extra": "plural_broken",
    "parity.pair_order": "markup_broken", "parity.whitespace_edge": "markup_broken",
    "parity.newline_count": "markup_broken",
    "english.leftover": "english_left",
    "empty": "garbage", "residue.mask": "garbage", "residue.qmark": "garbage", "leak.prompt": "garbage",
    "leak.think_token": "garbage", "invented.phrase": "garbage", "known_bad": "garbage",
    "loop.repeat": "garbage", "length.ratio": "garbage", "label.infinitive": "garbage",
    "dnt.count": "brand_changed",
    "script.variant": "script_wrong", "script.foreign_letters": "script_wrong", "script.wrong": "script_wrong",
}


def kind_of(check_id: str, span_kind: str | None) -> str:
    """The problem kind of one finding."""
    if check_id == "parity.count":
        span = span_kind or ""
        # A project term (do-not-translate) that was miscounted is a changed name.
        if span == "dnt":
            return "brand_changed"
        if span in _MARKUP_SPANS or span.startswith(_MARKUP_PREFIXES):
            return "markup_broken"
        return "placeholder_changed"
    # A check added later without a row here still shows, as damaged text.
    return _BY_CHECK.get(check_id, "garbage")


def problem_id(resource: str, key: str, locale: str, kind: str) -> str:
    """``p-`` plus 16 hex characters of SHA-256 over resource, key, locale and kind."""
    digest = hashlib.sha256(_SEP.join((resource, key, locale, kind)).encode("utf-8", "surrogatepass"))
    return "p-" + digest.hexdigest()[:16]


def problems(findings, resource: str, key: str, locale: str) -> list[dict]:
    """One ``{id, kind, severity, detail}`` per kind, from validator findings.

    The severity is the worst of the kind's findings and the detail is the
    first finding of that severity (a hard one explains more than a soft one).
    """
    rows: dict[str, dict] = {}
    for item in findings:
        kind = kind_of(item.check_id, item.span_kind)
        severity = "broken" if item.severity == "hard" else "warning"
        row = rows.get(kind)
        # First finding of the kind, or a worse one than the row already has.
        if row is None or (severity == "broken" and row["severity"] != "broken"):
            rows[kind] = {"id": problem_id(resource, key, locale, kind), "kind": kind,
                          "severity": severity, "detail": item.detail}
    return sorted(rows.values(), key=lambda r: (SEVERITIES.index(r["severity"]), KINDS.index(r["kind"])))


def missing(resource: str, key: str, locale: str) -> dict:
    """The single problem of a text with no translation."""
    return {"id": problem_id(resource, key, locale, "missing"), "kind": "missing", "severity": "missing",
            "detail": ""}
