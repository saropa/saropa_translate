"""Repetition loops in a value (plan 4.1, WS03 task 7).

A word or phrase said three or more times is hard (``loop.run``): a model
that loops never produced a usable text, and as a soft finding it was written
into projects. CJK and single-letter runs stay soft (``loop.repeat``).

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


# A repeated unit with no letter ("000 000 000" of a written-out number) is not a repeated word.
_LETTER = re.compile(r"[^\W\d_]")


def run_span(english: str, value: str) -> tuple[int, int, int] | None:
    """Where the value says a word or phrase three or more times in a row and English does not.

    Returns ``(start of the first copy, end of the first copy, end of the last
    copy)``, or None. The check and the repair (``repair.fixes.collapse_repeat``)
    both read this, so they never disagree about what the loop is.
    """
    # English that repeats words the same way ("Go go go go") may be translated as it is.
    if _WORD_LOOP.search(english):
        return None
    for m in _WORD_LOOP.finditer(value):
        # Groups of digits recur by right; only words are a loop.
        if _LETTER.search(m.group(1)):
            return m.start(1), m.end(1), m.end()
    return None


def check(english: str, value: str) -> list[Finding]:
    """loop.run (hard) for a repeated word or phrase, else loop.repeat (soft) for the first other repeat."""
    span = run_span(english, value)
    if span is not None:
        return [finding("loop.run", f"repeated text {value[span[0]:span[2]][:40]!r}")]
    for pattern in (_WORD_LOOP, _CJK_LOOP, _CHAR_LOOP):
        # English repeats in the same way ("Go go go go"): the translation
        # may too, in its own words.
        if pattern.search(english):
            continue
        m = pattern.search(value)
        # A word-pattern match reaching here has no letters (digit groups): reported, never blocking.
        if m:
            return [finding("loop.repeat", f"repeated text {m.group()[:40]!r}")]
    return []
