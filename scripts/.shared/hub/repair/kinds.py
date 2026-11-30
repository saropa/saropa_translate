"""Problem kinds and problem ids as ``project-check.v1`` defines them (docs/contracts).

The repair command must name the same problem the project check shows,
so it works out the same ``kind`` for every validator finding and the same
``p-...`` id for every row. The table is the "Kinds" section of
``docs/contracts/project-check.v1.md``; ``hub/health`` (W2-13) builds the
check from the same table. Merge note: when both exist, one module should
own the mapping and the other import it (single source of truth).
"""
from __future__ import annotations

import hashlib

from hub.validate import Finding

# The fixed kind ids of project-check.v1, in contract order.
PLACEHOLDER = "placeholder_changed"
PLURAL = "plural_broken"
MARKUP = "markup_broken"
ENGLISH_LEFT = "english_left"
GARBAGE = "garbage"
BRAND = "brand_changed"
SCRIPT = "script_wrong"

# parity.count findings are split by the span kind they count: these are
# the placeholders a program fills in at run time.
PLACEHOLDER_SPANS = frozenset({"brace", "dollar", "printf"})
# Do-not-translate terms count as a brand change, not as markup.
BRAND_SPANS = frozenset({"dnt"})
# Structural checks on markup pairs, edges and line breaks.
_MARKUP_CHECKS = frozenset({"parity.pair_order", "parity.whitespace_edge", "parity.newline_count"})
# Script checks, hard and soft.
_SCRIPT_CHECKS = frozenset({"script.variant", "script.foreign_letters", "script.wrong"})

# The separator the contract hashes ids with (unit separator, never in a key).
_SEP = "\x1f"


def kind_of(item: Finding) -> str:
    """The project-check kind of one validator finding (contract table "Kinds")."""
    cid = item.check_id
    if cid == "parity.count":
        # One check id covers every span kind; the counted span decides the row.
        if item.span_kind in PLACEHOLDER_SPANS:
            return PLACEHOLDER
        if item.span_kind in BRAND_SPANS:
            return BRAND
        return MARKUP
    if cid == "brace.imbalance":
        return PLACEHOLDER
    # Every ICU check (parse, skeleton, categories, hash count, keyword, extra).
    if cid.startswith("icu."):
        return PLURAL
    if cid in _MARKUP_CHECKS:
        return MARKUP
    if cid == "english.leftover":
        return ENGLISH_LEFT
    if cid == "dnt.count":
        return BRAND
    if cid in _SCRIPT_CHECKS:
        return SCRIPT
    # empty, residue, leaks, invented phrases, known bad values, loops,
    # length ratio and label form: the contract calls all of these garbage.
    return GARBAGE


def _digest(*parts: str) -> str:
    """First 16 hex characters of SHA-256 over *parts* joined with U+001F (UTF-8)."""
    return hashlib.sha256(_SEP.join(parts).encode("utf-8")).hexdigest()[:16]


def problem_id(resource: str, key: str, locale: str, kind: str) -> str:
    """``p-`` id of one problem row (project-check.v1 "Problem id")."""
    return "p-" + _digest(resource, key, locale, kind)


def repair_id(problem: str, kind: str, after: str) -> str:
    """``r-`` id of one repair (repair.v1): a changed text gives a new id."""
    return "r-" + _digest(problem, kind, after)
