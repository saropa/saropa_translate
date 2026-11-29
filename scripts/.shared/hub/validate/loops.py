"""Repetition loops in a value (plan 4.1, WS03 task 7; soft).

A model or MT engine that loops repeats a word, a phrase or a few
characters back to back ("Linea Linea Linea", "版本版本版本",
"ـــــــــ"). Patterns copied from
``scripts/.shared/i18n/bad_translations.py`` (``_LOOP_RE``,
``_CJK_LOOP_RE``; measured there on 2026-11-27: 50 CJK hits in the old
catalogs, 0 after the repairs) and extended with a run of one letter or
combining mark. A kind of repeat English itself has is not reported.
"""
from __future__ import annotations

import re

from .findings import Finding, finding

# One to three words repeated three or more times in a row.
_WORD_LOOP = re.compile(r"(?<!\w)((?:\w+[\s,]+){0,2}\w+)(?:[\s,]+\1(?!\w)){2,}", re.IGNORECASE)
# CJK loops have no spaces: a 3+ character run twice, 2 characters three
# times, one character four times. Thai is left out: it doubles words
# legitimately.
_CJK = "[぀-ヿ㐀-鿿가-힯]"
_CJK_LOOP = re.compile(rf"({_CJK}{{3,}})\1|({_CJK}{{2}})\2\2|({_CJK})\3\3\3")
# One letter or combining mark six or more times ("̅̅̅̅̅̅" overlines,
# "ـــــــ" tatweel); punctuation runs ("......", "----") are not loops.
_CHAR_LOOP = re.compile(r"([^\W\d_]|[̀-ͯـ])\1{5,}")


def check(english: str, value: str) -> list[Finding]:
    """loop.repeat (soft): the first repeat in the value that English lacks."""
    for pattern in (_WORD_LOOP, _CJK_LOOP, _CHAR_LOOP):
        # English repeats in the same way ("Go go go go"): the translation
        # may too, in its own words.
        if pattern.search(english):
            continue
        m = pattern.search(value)
        if m:
            return [finding("loop.repeat", f"repeated text {m.group()[:40]!r}")]
    return []
