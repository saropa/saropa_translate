"""Problem kinds and problem ids as ``project-check.v1`` defines them (docs/contracts).

The repair command must name the same problem the project check shows,
so it works out the same ``kind`` for every validator finding and the same
``p-...`` id for every row. The table and the id recipe are owned by
``hub/health/kinds`` (the project check); this module adds only what the
repair engine needs on top: the kind names under its own short names, the
placeholder spans a repair can restore, and the ``r-...`` repair id.
"""
from __future__ import annotations

import hashlib

from hub.health import kinds as health_kinds
from hub.validate import Finding

# The fixed kind ids of project-check.v1, taken from the owner so they cannot drift.
PLACEHOLDER = health_kinds.PLACEHOLDER
PLURAL = health_kinds.PLURAL
MARKUP = health_kinds.MARKUP
ENGLISH_LEFT = health_kinds.ENGLISH
GARBAGE = health_kinds.GARBAGE
BRAND = health_kinds.BRAND
SCRIPT = health_kinds.SCRIPT

# The placeholders a program fills in at run time: the only spans a repair
# restores by name or position (fixes.py). Which kind a finding is, is not
# decided here but by hub/health/kinds.
PLACEHOLDER_SPANS = frozenset({"brace", "dollar", "printf"})


def kind_of(item: Finding) -> str:
    """The project-check kind of one validator finding (one table: hub/health/kinds).

    Integrator fix: this module kept its own copy of the table, which called
    parity.count over ICU pound and quote spans markup while the project
    check called them placeholders, so a repair named a problem id the
    Problems tab never showed.
    """
    return health_kinds.kind_of(item.check_id, item.span_kind)


def problem_id(resource: str, key: str, locale: str, kind: str) -> str:
    """``p-`` id of one problem row: the project check's own recipe."""
    return health_kinds.problem_id(resource, key, locale, kind)


def repair_id(problem: str, kind: str, after: str) -> str:
    """``r-`` id of one repair (repair.v1): a changed text gives a new id.

    Same hashing as the problem id (U+001F separator, SHA-256, 16 hex), with
    the separator taken from the owner module.
    """
    joined = health_kinds.ID_SEPARATOR.join((problem, kind, after))
    return "r-" + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:health_kinds.ID_HEX]
