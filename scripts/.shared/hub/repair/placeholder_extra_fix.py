"""Delete the one placeholder a stale translation still holds and English no longer has (``remove_extra_placeholder``).

Why it exists: the English text was rewritten after the translation was made (``{code}`` left the message, a count
moved into a pill), so the stored translation keeps a token the program no longer fills in. The existing
``placeholder_fix`` never removes text, so these rows had no button. Four shapes are deletions that leave the
sentence whole, each found without reading the language:

* parenthetical: the token sits in ``( ... )``; the bracket group goes with the space before it;
* trailing list: English ends with a colon and the value ends ``: {token}``; the token goes, the colon stays;
* lead-in: ``lead-in with {token}: rest`` where ``rest`` starts with English's first placeholder; the lead-in goes;
* bare count: the token is a bare count (``{count}``); it goes with one space beside it.

A token inside a rewritten clause matches no shape and is left alone (NoFix): deleting it would leave a dangling
phrase. Every result must hold exactly English's placeholders. Always marked for review: the remainder's grammar
is not checked.
"""
from __future__ import annotations

import re
from collections import Counter

from hub.spans import IcuBlock, Span
from hub.validate import ValidateContext

from . import rule_common
from .fixes import NO_SAFE_FIX, Fix, NoFix, _parse_pair, _placeholders

# repair.v1 kind of this rule.
EXTRA_PLACEHOLDER = "remove_extra_placeholder"

_OPEN, _CLOSE = "(（", ")）"
_COLONS = ":："


def _top_level(parsed) -> list[Span] | None:
    """The placeholders of a message with no ICU block, or None when it has one (blocks are their own levels)."""
    if any(isinstance(item, IcuBlock) for item in parsed.items):
        return None
    return _placeholders(parsed.items, None)


def _parenthetical(value: str, span: Span) -> tuple[int, int] | None:
    """(start, end) of the bracket group around *span*, including the whitespace before it; None when not in one."""
    open_at = max((value.rfind(ch, 0, span.start) for ch in _OPEN), default=-1)
    # A closing bracket between the opener and the token means the token is outside that group.
    if open_at < 0 or any(ch in value[open_at:span.start] for ch in _CLOSE):
        return None
    closes = [i for i in (value.find(ch, span.end) for ch in _CLOSE) if i >= 0]
    if not closes:
        return None
    close_at = min(closes)
    # An opener before the closer would nest another group inside this one.
    if any(ch in value[span.end:close_at] for ch in _OPEN):
        return None
    start = open_at
    while start > 0 and value[start - 1].isspace():
        start -= 1
    return start, close_at + 1


def _lead_in(english: str, value: str, span: Span, first_en: str | None) -> str | None:
    """The text after the colon when the token sits in a lead-in whose rest starts like English; else None."""
    colon = min((i for i in (value.find(ch, span.end) for ch in _COLONS) if i >= 0), default=-1)
    # The lead-in must be one clause: no colon before the token, and the token before the first colon.
    if colon < 0 or any(ch in value[:span.start] for ch in _COLONS):
        return None
    rest = value[colon + 1:].lstrip()
    # The rest must start the way English does (its first placeholder), or be English whole.
    if rest and ((first_en and rest.startswith(first_en)) or rest.strip() == english.strip()):
        return rest
    return None


def extra_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """The value without its one extra placeholder, in one of the four shapes; NoFix when no shape fits."""
    en_parsed, tr_parsed = _parse_pair(english, value, ctx)
    en_spans, tr_spans = _top_level(en_parsed), _top_level(tr_parsed)
    # A message with plural or select blocks has levels this rule does not read.
    if en_spans is None or tr_spans is None:
        raise NoFix(NO_SAFE_FIX)
    want = Counter((s.kind, s.text) for s in en_spans)
    got = Counter((s.kind, s.text) for s in tr_spans)
    extra, missing = got - want, want - got
    # One extra placeholder and nothing lost: any other mix is a rename or a loss, not a stale leftover.
    if missing or sum(extra.values()) != 1:
        raise NoFix(NO_SAFE_FIX)
    (kind, text), = extra
    span = next(s for s in tr_spans if (s.kind, s.text) == (kind, text))
    first_en = en_spans[0].text if en_spans and en_parsed.items and en_parsed.items[0] is en_spans[0] else None
    bare_counts = set(rule_common.tables()["placeholder_extra"]["bare_count_tokens"])
    after: str | None = None
    # Shape 1: the token sits in a bracket group: the group goes.
    group = _parenthetical(value, span)
    if group is not None:
        after = value[:group[0]] + value[group[1]:]
    if after is None:
        rest = _lead_in(english, value, span, first_en)
        # Shape 2: a lead-in that mentions the token goes, and the text English starts with stays.
        if rest is not None:
            after = rest
    if after is None and value[span.end:].strip() == "":
        head = value[:span.start].rstrip()
        # Shape 3: English ends with a colon and the value ends ": {token}": the token goes, the colon stays.
        if head and head[-1] in _COLONS and english.rstrip()[-1:] in _COLONS:
            after = head
    if after is None and span.kind == "brace" and span.text[1:-1].strip().lower() in bare_counts:
        # Guard (audit row 51, translate.head.waiting.other fr): a count that opens a sentence is that sentence's
        # determiner or subject ("{count} textes sont ..."); without it a bare noun starts the sentence
        # ("Textes sont ...") which is wrong. Refused: the row goes to retranslation instead of a wrong write.
        if rule_common.opens_sentence(value, span.start):
            raise NoFix(NO_SAFE_FIX)
        # Shape 4: a bare count goes with the whitespace on one side, so no double space is left.
        if span.start == 0:
            after = value[span.end:].lstrip()
        else:
            after = value[:span.start].rstrip() + value[span.end:]
        # English starts with a capital and the remainder now starts lowercase: restore the capital.
        if after[:1].islower() and english[:1].isupper():
            after = after[0].upper() + after[1:]
    if after is None or not after.strip():
        raise NoFix(NO_SAFE_FIX)
    # The result must hold exactly English's placeholders: a deletion that took another one is not a repair.
    _, after_parsed = _parse_pair(english, after, ctx)
    after_spans = _top_level(after_parsed)
    if after_spans is None or Counter((s.kind, s.text) for s in after_spans) != want:
        raise NoFix(NO_SAFE_FIX)
    # Guard (audit rows 15, 19, 47, 57): an extra placeholder in a text with another sentence count than English
    # marks a translation of an older English. Deleting the token clears the check but leaves the outdated text,
    # so the row is refused and stays for retranslation / the handover brief. Counted on the result so a
    # deleted lead-in or bracket group (which carries no sentence mark of its own) cannot change the count.
    if rule_common.sentence_count(after) != rule_common.sentence_count(english):
        raise NoFix(NO_SAFE_FIX)
    return rule_common.diff_fix(EXTRA_PLACEHOLDER, value, after)
