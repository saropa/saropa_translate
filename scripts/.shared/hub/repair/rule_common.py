"""Shared helpers of the rule repairs: the data tables and a text-difference Fix.

The table-based repairs (brand nouns, French infinitive labels, label tails, bare counts) read their wording
from ``rule_tables.json`` and never from code, so a language is added by a data entry and each word lives in
one place. The tables are read once per process.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .fixes import Fix

# The one data file of the table-based repairs, next to this module.
TABLES_FILE = Path(__file__).with_name("rule_tables.json")


@lru_cache(maxsize=1)
def tables() -> dict:
    """The parsed ``rule_tables.json`` (read once; a damaged file is a packaging defect and raises)."""
    return json.loads(TABLES_FILE.read_text(encoding="utf-8"))


def base_language(locale: str) -> str:
    """The language part of a locale tag in lower case (``fr-CA`` and ``fr_CA`` give ``fr``)."""
    return locale.replace("_", "-").split("-")[0].lower()


def diff_fix(kind: str, value: str, after: str, *, needs_review: bool = True) -> Fix:
    """A Fix for *value* becoming *after*, with marks over the part that differs.

    Why: several rules build the whole new text (a capital letter fixed beside a deletion), so their edits can
    touch the same characters; marking the difference between the two texts is exact for them all. The marks
    are the span between the common start and the common end, on each side.
    """
    head = 0
    limit = min(len(value), len(after))
    while head < limit and value[head] == after[head]:
        head += 1
    tail = 0
    while tail < limit - head and value[len(value) - 1 - tail] == after[len(after) - 1 - tail]:
        tail += 1
    before_marks = ((head, len(value) - tail),) if len(value) - tail > head else ()
    after_marks = ((head, len(after) - tail),) if len(after) - tail > head else ()
    return Fix(kind, after, before_marks, after_marks, needs_review)
