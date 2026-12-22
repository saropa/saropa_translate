"""Replace fullwidth punctuation with the ordinary marks in a language that does not write it (``normalize_fullwidth_punct``).

Why it exists: ``script.fullwidth_punct`` flags values such as ``Ollama，картата`` or ``{name}（{path}）`` in Hindi,
Bengali, Bulgarian and Greek, where a model wrote the CJK-width comma and brackets. The fix is mechanical and needs
no language skill: each fullwidth ASCII variant (U+FF01-FF5E, which includes the letters and digits ``ＡＢＣ１２３``) becomes its ASCII twin, and the spacing that the
fullwidth form carried inside the glyph is written out (a space after a comma, a space before an opening bracket).
No word is touched, so no machine translation is involved. Text inside a placeholder or a markup span is left as
it is: those are parsed by the validators, and a change there would fail the parity checks anyway.
"""
from __future__ import annotations

import re

from hub.validate import ValidateContext
from hub.validate.script import FULLWIDTH_PUNCT

from . import rule_common
from .fixes import NO_SAFE_FIX, Fix, NoFix

# repair.v1 kind of this rule.
NORMALIZE_FULLWIDTH = "normalize_fullwidth_punct"

# Marks that are followed by a space in running text, and the opening brackets that are preceded by one.
_SPACE_AFTER = ",;:!?)."
_OPENERS = "("
# A placeholder written in braces: never edited.
_BRACE = re.compile(r"\{[^{}]*\}")


def _ascii(ch: str) -> str:
    """The ASCII twin of one fullwidth mark (the ideographic space becomes a plain space)."""
    # U+3000 and U+3002 have no ASCII-offset twin; every other match sits U+FEE0 above its ASCII code point.
    if ch == "\u3000":
        return " "
    return "." if ch == "\u3002" else chr(ord(ch) - 0xFEE0)


def ascii_twin_text(value: str) -> str:
    """*value* with every fullwidth mark swapped for its ASCII twin and no spacing added.

    Why: the span guard compares bracket balance of the old and the new value; a fullwidth bracket the old value
    held is not counted as a bracket, so fixing a lopsided pair would read as a change. Comparing against this
    text puts both sides on the same footing while still exposing any spacing or punctuation the rule added.
    """
    return FULLWIDTH_PUNCT.sub(lambda m: _ascii(m.group()), value)


def _normalize(value: str) -> str:
    """*value* with every fullwidth mark outside a placeholder replaced and the spacing around it written out."""
    protected = [m.span() for m in _BRACE.finditer(value)]
    out: list[str] = []
    for index, ch in enumerate(value):
        # A fullwidth mark inside {placeholder} is part of the token, not prose.
        if not FULLWIDTH_PUNCT.match(ch) or any(a <= index < b for a, b in protected):
            out.append(ch)
            continue
        mark = _ascii(ch)
        # An opening bracket glued to the word before it ("x（y）") needs the space the fullwidth glyph implied.
        if mark in _OPENERS and out and not out[-1].isspace() and out[-1] not in _OPENERS:
            out.append(" ")
        out.append(mark)
        following = value[index + 1] if index + 1 < len(value) else ""
        # A closing mark glued to the next word or opening bracket gets the space after it; before a space, the end
        # of the text or more punctuation nothing is added (that would double the space or split "),").
        # A full stop between two digits is a decimal point and keeps no space.
        # Fix: a colon between digits is a time or ratio ("10：30"), and a space there ("10: 30") would corrupt it, so
        # it follows the same digits-on-both-sides rule as the decimal point.
        decimal = mark in ".:" and out[-2:-1] and out[-2].isdigit() and following.isdigit()
        if mark in _SPACE_AFTER and not decimal and following and not following.isspace() \
                and (following.isalnum() or following in "({" or FULLWIDTH_PUNCT.match(following) and _ascii(following) in _OPENERS):
            out.append(" ")
    return "".join(out)


def fullwidth_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """*value* with fullwidth marks normalized; NoFix when nothing the English lacks is there to change."""
    after = _normalize(value)
    # Marks that English itself carries are kept as English has them (the check ignores those as well).
    if after == value or any(c in english for c in FULLWIDTH_PUNCT.findall(value)):
        raise NoFix(NO_SAFE_FIX)
    return rule_common.diff_fix(NORMALIZE_FULLWIDTH, value, after)
