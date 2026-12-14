"""Append the placeholder a short label lost to the end of the label (``append_label_placeholder``).

Why it exists: ``restore_lost_placeholder`` needs a punctuation neighbor to know the place, so a label such as
``Download {version}`` that became ``Télécharger`` was skipped as ambiguous. In a short label there is no other
clause the slot could belong to, so the end is the place, with no language skill needed. Two shapes:

* tail: English's text from the first lost placeholder to its end holds only lost placeholders and punctuation
  (``Download {version}, {size}``): that text, with English's own separators, goes on the end;
* name: one lost placeholder that is a name (``{language}``, listed in the data file) in the middle of the
  English label: it goes on the end.

Refused (NoFix) for a text of more than the table's word limit, with sentence punctuation, with line breaks,
for a language whose labels put the object first (the table's off list), and when anything but lost
placeholders is wrong. Always marked for review: the label may need a preposition the rule cannot supply.
"""
from __future__ import annotations

import re
from collections import Counter

from hub.validate import ValidateContext

from . import rule_common
from .fixes import AMBIGUOUS_POSITION, NO_SAFE_FIX, Fix, NoFix, _parse_pair
from .placeholder_extra_fix import _top_level

# repair.v1 kind of this rule.
LABEL_TAIL = "append_label_placeholder"

# Sentence punctuation: a label has none; its presence means a sentence, where the end is not the slot.
_SENTENCE = re.compile(r"[.!?;:。！？؟]")


def tail_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """*value* with its lost placeholders appended; NoFix (with a reason) when the label is not a safe case."""
    opts = rule_common.tables()["label_tail"]
    # A language whose labels put the object before the verb: the end is the wrong place.
    if rule_common.base_language(ctx.locale) in opts["off_languages"]:
        raise NoFix(NO_SAFE_FIX)
    # Sentences, long labels and multi-line texts are not labels; the position of the token there is a guess.
    if (len(english.split()) > opts["max_words"] or "\n" in english or "\n" in value
            or _SENTENCE.search(english) or _SENTENCE.search(value) or not value.strip()):
        raise NoFix(AMBIGUOUS_POSITION)
    en_parsed, tr_parsed = _parse_pair(english, value, ctx)
    en_spans, tr_spans = _top_level(en_parsed), _top_level(tr_parsed)
    if en_spans is None or tr_spans is None:
        raise NoFix(NO_SAFE_FIX)
    want = Counter((s.kind, s.text) for s in en_spans)
    got = Counter((s.kind, s.text) for s in tr_spans)
    missing, extra = want - got, got - want
    # Only lost placeholders: a rename or an extra one is another repair.
    if not missing or extra:
        raise NoFix(NO_SAFE_FIX)
    # English order, one entry per lost occurrence.
    pending = Counter(missing)
    lost = []
    for span in en_spans:
        if pending[(span.kind, span.text)] > 0:
            pending[(span.kind, span.text)] -= 1
            lost.append(span)
    first = lost[0]
    tail = english[first.start:]
    # Tail shape: after the first lost one only lost placeholders, spaces and punctuation remain in English.
    rest = tail
    for span in lost:
        rest = rest.replace(span.text, "", 1)
    if not any(ch.isalnum() for ch in rest):
        appended = tail
    else:
        names = set(opts["name_like_tokens"])
        # Name shape: one lost name-like brace placeholder, wherever it stands in the English label.
        if len(lost) == 1 and lost[0].kind == "brace" and lost[0].text[1:-1].strip().lower() in names:
            appended = lost[0].text
        else:
            raise NoFix(AMBIGUOUS_POSITION)
    after = value.rstrip() + " " + appended
    return rule_common.diff_fix(LABEL_TAIL, value, after)
