"""Strip a stray bracketed English gloss from a non-Latin translation (``remove_english_gloss``).

Why it exists: ``english.bracketed`` flags values such as ``"إلغاء" (Undo)`` where the model repeated the
English term in brackets after its translation. When the bracketed text is plain English words that the English
source also holds as words (and English has no bracket of its own there), the bracket adds nothing and goes with
the space before it. A bracketed token with no vowel (``(cwd)``) or with code characters is a literal name the
sentence refers to, so it is kept. Only a gloss that follows a non-Latin phrase is removed.
"""
from __future__ import annotations

import re

from hub.validate import ValidateContext

from . import rule_common
from .fixes import NO_SAFE_FIX, Fix, NoFix

# repair.v1 kind of this rule.
REMOVE_GLOSS = "remove_english_gloss"

# A Latin-words bracket, ASCII or fullwidth, with the whitespace before it.
_GLOSS = re.compile(r"\s*[(（]([A-Za-z][A-Za-z '\-]*)[)）]")
# Quote and bracket marks that may sit between the foreign phrase and its gloss.
_QUOTES = "\"'“”«»‘’"


def gloss_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """*value* without its bracketed English glosses; NoFix when none is a safe gloss."""
    edits: list[tuple[int, int]] = []
    for match in _GLOSS.finditer(value):
        word = match.group(1).strip()
        low = word.lower()
        # A token with no vowel is a literal name (cwd), not an English word.
        if not re.search(r"[aeiouy]", low):
            continue
        # English must hold the words plainly, and must not bracket them itself.
        if not re.search(r"(?<![\w])" + re.escape(low) + r"(?![\w])", english.lower()) or f"({low})" in english.lower():
            continue
        before = value[:match.start()].rstrip().rstrip(_QUOTES)
        # Only a gloss after a non-Latin phrase: an English phrase in brackets after English is ordinary text.
        if not before or before[-1].isascii() or not before[-1].isalpha():
            continue
        edits.append(match.span())
    if not edits:
        raise NoFix(NO_SAFE_FIX)
    after = value
    for start, end in reversed(edits):
        after = after[:start] + after[end:]
    return rule_common.diff_fix(REMOVE_GLOSS, value, after)
