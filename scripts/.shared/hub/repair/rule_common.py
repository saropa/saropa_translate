"""Shared helpers of the rule repairs: the data tables and a text-difference Fix.

The table-based repairs (brand nouns, French infinitive labels, label tails, bare counts) read their wording
from ``rule_tables.json`` and never from code, so a language is added by a data entry and each word lives in
one place. The tables are read once per process.
"""
from __future__ import annotations

import json
import re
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


# A sentence mark: terminal punctuation (Latin, CJK, Arabic) followed by a space or the end of the text. A dot
# inside a file name (model_registry.json) or a menu path is not followed by a space, so it is not a mark.
_MARK_CHARS = ".!?…。！？؟"
_SENTENCE_MARK = re.compile("[" + _MARK_CHARS + "]+(?=\\s|$)")
# A colon that closes the text ("Its files:") ends the sentence that introduces a list; a colon mid-text is a
# lead-in and is not counted, so a lead-in deletion never changes the count.
_CLOSING_COLON = re.compile("[:：]\\s*$")


def sentence_count(text: str) -> int:
    """How many sentences *text* holds, read from punctuation only (no language skill needed).

    Why: a stale translation (made from an older English) usually differs from English in sentence count, and a
    rule that deletes or swaps one token cannot repair that: the result would still be the old sentence.
    Count = sentence marks, plus one for a closing colon, plus one when the text does not end with a mark;
    0 for an empty text.
    """
    stripped = text.strip()
    if not stripped:
        return 0
    marks = len(_SENTENCE_MARK.findall(stripped))
    closing = bool(_CLOSING_COLON.search(stripped))
    ends_with_mark = closing or stripped[-1] in _MARK_CHARS
    return marks + (1 if closing else 0) + (0 if ends_with_mark else 1)


def opens_sentence(text: str, start: int) -> bool:
    """True when position *start* begins a sentence of *text*: the text start, or right after a sentence mark."""
    head = text[:start].rstrip()
    # Nothing before it, or the last thing before it is a sentence mark.
    return not head or head[-1] in _MARK_CHARS
