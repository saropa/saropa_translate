"""Prompt catalog: the wording that names a masked term to the model, in one place.

Owner ruling (brand masking, M2): the ``<x1/>`` stand-in form stays, but the
prompt names the term behind it, so the model reads 'the product name
"Saropa": keep it exactly' instead of a nameless 'a product name'. The
wording lives here and nowhere else (single source of truth); ``encode``
fills it per span and ``builder`` reads the Chinese variant for the Chinese
adapter. A change to any text here changes the prompt, so it needs a
``PROMPT_VERSION`` bump (see ``hub/prompts/__init__.py``).
"""
from __future__ import annotations

import re

# Element description for a masked brand term. ``{term}`` is the escaped term text
# (see ``quote_term``), already wrapped in quotes by the template.
NAMED_TERM = 'the product name "{term}": keep it exactly'
# The same for the Chinese adapter's constraint line (Chinese quotes, Chinese wording).
NAMED_TERM_ZH = "产品名“{term}”，原样保留"

# Longest term text the prompt carries; a longer one is cut so a pasted sentence in the
# brand list can never swamp the prompt. Real product names are far shorter.
MAX_TERM_CHARS = 80
# Bidi controls (LRM, RLM, embeddings, overrides, isolates): inside a quoted term they would
# reorder the quote marks around an RTL or mixed-script name, so the model would read a
# different string than the list holds.
_BIDI = re.compile("[‎‏‪-‮⁦-⁩]")
# Control characters (newline, tab, NUL...) collapse to one space: the prompt line stays one line.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


def quote_term(term: str) -> str:
    """The term text made safe to sit between double quotes in a prompt line.

    Backslash and double quote are escaped so a term cannot close the quote and
    inject prompt text; control and bidi characters are removed; length is capped.
    The escaped text is for the prompt only: restore always uses the original
    bytes from the span mapping, never this string.
    """
    text = _BIDI.sub("", _CONTROL.sub(" ", term)).strip()
    if len(text) > MAX_TERM_CHARS:
        text = text[:MAX_TERM_CHARS].rstrip()
    return text.replace("\\", "\\\\").replace('"', '\\"')


def named_term(term: str) -> str:
    """English element description naming *term*."""
    return NAMED_TERM.format(term=quote_term(term))


def named_term_zh(term: str) -> str:
    """Chinese element description naming *term* (the Chinese quotes are not escaped: the term's own are)."""
    return NAMED_TERM_ZH.format(term=quote_term(term))
