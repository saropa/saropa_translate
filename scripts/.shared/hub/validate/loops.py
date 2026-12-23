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

import functools
import re
import unicodedata

from .findings import Finding, finding


@functools.cache
def _mark_class() -> str:
    """Regex class body holding every combining mark (Mn, Mc, Me) up to U+1FFFF, as ranges.

    Why: Python's ``\\w`` does not match combining marks, so a Thai or Indic word with vowel signs
    ("บันทึก", "नहीं") was cut into pieces and a spaced loop of it never matched the word-run
    pattern (it fell to the soft ``loop.doubled``). The class is built once at import from the
    Unicode database, so no script is listed by hand and none can be forgotten.
    """
    ranges: list[str] = []
    start = prev = -2
    for cp in range(0x20000):
        if unicodedata.category(chr(cp)) in ("Mn", "Mc", "Me"):
            # Extend the open range while code points stay consecutive.
            if cp == prev + 1:
                prev = cp
                continue
            if start >= 0:
                ranges.append(f"{re.escape(chr(start))}-{re.escape(chr(prev))}")
            start = prev = cp
    ranges.append(f"{re.escape(chr(start))}-{re.escape(chr(prev))}")
    return "".join(ranges)


@functools.cache
def _w() -> str:
    """A letter, digit, underscore or combining mark: what makes up a word of any script.

    Fix: the mark class took 131,072 unicodedata lookups at import, slowing every import of hub.validate;
    it is now built on first use only (the loop check), and once.
    """
    return rf"[\w{_mark_class()}]"


@functools.cache
def _word_loop() -> re.Pattern:
    """One to three words repeated three or more times in a row (compiled on first use)."""
    w = _w()
    return re.compile(rf"(?<!{w})((?:{w}+[\s,]+){{0,2}}{w}+)(?:[\s,]+\1(?!{w})){{2,}}", re.IGNORECASE)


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


@functools.cache
def _words() -> re.Pattern:
    """Words of a text, punctuation and spacing ignored (compiled on first use).

    Marks stay inside the word, so a unit of two Thai or Hindi words is counted as two.
    """
    return re.compile(rf"{_w()}+")


# The word-run pattern needs its words this many times in a row.
_LOOP_COPIES = 3
# The longest repeated unit it looks for, in words.
_LOOP_UNIT = 3


@functools.cache
def _case_table() -> dict[int, int]:
    """Lower-case code points that ``re.IGNORECASE`` treats as one letter, mapped to one of them (ſ and s)."""
    # The same table the regex engine reads, so the pre-check can never call two words different when it would not.
    from re import _casefix  # noqa: PLC0415 - private to re, read once

    return {code: min(code, *others) for code, others in _casefix._EXTRA_CASES.items()}


def _may_loop(text: str) -> bool:
    """False when the word-run pattern cannot match *text*: no word comes back every one, two or three words.

    Why: the pattern backtracks over one to three words at every word of every value, and was 29% of a full
    project check on contacts (owner report 2026-12-23). A match is three copies of a unit of at most three words
    with only spaces and commas between them, so some word stands at i, i+n and i+2n; comparing the words answers
    almost every text without running the pattern.
    """
    words = _words().findall(text)
    if len(words) < _LOOP_COPIES:
        return False
    table = _case_table()
    # "İ" is replaced first: str.lower() makes two characters of it, the regex engine one plain "i".
    keys = [w.replace("\u0130", "i").lower().translate(table) for w in words]
    # The unit lengths the pattern allows.
    for step in range(1, _LOOP_UNIT + 1):
        if any(a == b == c for a, b, c in zip(keys, keys[step:], keys[2 * step:])):
            return True
    return False


def _search_words(text: str) -> re.Match | None:
    """``_word_loop().search(text)``, skipped for a text that cannot match."""
    return _word_loop().search(text) if _may_loop(text) else None


def _english_copies(english: str, unit: int) -> int:
    """The most times the English says one run of *unit* words in a row (1 when it repeats nothing)."""
    words = [w.casefold() for w in _words().findall(english)]
    best = 1
    for start in range(len(words) - unit + 1):
        phrase = words[start:start + unit]
        count = 1
        # Count the copies that follow this one immediately.
        while words[start + count * unit:start + (count + 1) * unit] == phrase:
            count += 1
        best = max(best, count)
    return best


def run_span(english: str, value: str) -> tuple[int, int, int] | None:
    """Where the value says a word or phrase three or more times in a row and English does not.

    Returns ``(start of the first copy, end of the first copy, end of the last
    copy)``, or None. The check and the repair (``repair.fixes.collapse_repeat``)
    both read this, so they never disagree about what the loop is.
    """
    # English that repeats words the same way ("Go go go go") may be translated as it is.
    if _search_words(english):
        return None
    for m in _word_loop().finditer(value) if _may_loop(value) else ():
        # Groups of digits recur by right; only words are a loop.
        if not _LETTER.search(m.group(1)):
            continue
        # An English that repeats a word of that length ("Knock knock!") may be sounded out one copy longer
        # ("Toc, toc, toc !"): not a loop unless the value repeats it more than one copy beyond the English.
        unit = len(_words().findall(m.group(1)))
        copies = len(_words().findall(m.group())) // unit
        if copies <= _english_copies(english, unit) + 1 and _english_copies(english, unit) >= 2:
            continue
        return m.start(1), m.end(1), m.end()
    return None


def check(english: str, value: str) -> list[Finding]:
    """loop.run (hard) for a repeated word or phrase, else loop.repeat (soft) for the first other repeat."""
    span = run_span(english, value)
    if span is not None:
        return [finding("loop.run", f"repeated text {value[span[0]:span[2]][:40]!r}")]
    for search in (_search_words, _CJK_LOOP.search, _CHAR_LOOP.search):
        # English repeats in the same way ("Go go go go"): the translation
        # may too, in its own words.
        if search(english):
            continue
        m = search(value)
        # A word-pattern match reaching here has no letters (digit groups): reported, never blocking.
        if m:
            return [finding("loop.repeat", f"repeated text {m.group()[:40]!r}")]
    return []
