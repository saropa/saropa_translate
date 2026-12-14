"""Put the brand back where a translation swapped it for a generic noun, or drop one English never had.

Rows are ``dnt.count`` findings: the value holds the brand a different number of times than English.

* ``restore_brand_term``: the value holds one brand fewer than English and exactly one occurrence of the
  language's generic tool noun (French ``l'outil``, Arabic ``الأداة``; the per-language table is in
  ``rule_tables.json``). The noun is replaced by the brand. Machine translation read "Saropa Translate" as
  "the tool" and the position is the one English gives it.
* ``remove_extra_brand``: the brand is in the value but nowhere in English, between two words (not before final
  punctuation): it is deleted with one space. The brand present in English and doubled in the value is never
  touched, because which of the two is the extra one is not known.

The brands are the effective list the checks use (``hub.spans.brand_list``, read through the span parser with the
project's own terms), so a term the developer added or switched off is honored the same way here and in
``dnt.count``. Rewritten sentences, transliterated brands and plural nouns match nothing and stay for a person.
Always marked for review.
"""
from __future__ import annotations

import re
from collections import Counter

from hub.spans import IcuBlock, Span
from hub.validate import ValidateContext

from . import rule_common
from .fixes import NO_SAFE_FIX, Fix, NoFix, _parse_pair

# A menu path in English ("Setup > Languages"), and one whose last segment runs on into lowercase words
# ("Translate > Commit lists them"), where the segment boundary in the translation cannot be mapped.
_MENU_PATH = re.compile(r"\S\s>\s\S")
_PATH_THEN_VERB = re.compile(r"\S\s>\s[A-Z]\S*\s+[a-z]")

# repair.v1 kinds of the two rules.
BRAND_RESTORE = "restore_brand_term"
BRAND_REMOVE = "remove_extra_brand"


def _brand_spans(parsed) -> list[Span] | None:
    """The brand (do-not-translate) spans of a message with no ICU block; None when it has a block."""
    if any(isinstance(item, IcuBlock) for item in parsed.items):
        return None
    return [s for s in parsed.items if isinstance(s, Span) and s.kind == "dnt"]


def _noun_matches(value: str, nouns: list[str], taken: list[Span]) -> list[tuple[int, int]]:
    """Every whole-word occurrence of a generic noun in *value* that is not inside a parsed span."""
    out: list[tuple[int, int]] = []
    for noun in nouns:
        # A letter right before or after means the noun is part of a longer word (a prefixed or plural form).
        pattern = re.compile(r"(?<![^\W\d_])" + re.escape(noun) + r"(?![^\W\d_])", re.IGNORECASE)
        out += [m.span() for m in pattern.finditer(value)]
    # A noun inside a placeholder or brand span is that span's text, not prose.
    return sorted(m for m in out if not any(s.start < m[1] and m[0] < s.end for s in taken))


def brand_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """The brand restored or the extra brand removed; NoFix when the row is not one of those two shapes."""
    en_parsed, tr_parsed = _parse_pair(english, value, ctx)
    en_brands, tr_brands = _brand_spans(en_parsed), _brand_spans(tr_parsed)
    if en_brands is None or tr_brands is None:
        raise NoFix(NO_SAFE_FIX)
    want, got = Counter(s.text for s in en_brands), Counter(s.text for s in tr_brands)
    lost, extra = want - got, got - want
    # Exactly one brand differs by exactly one occurrence; any other count change is a rewritten sentence.
    if sum(lost.values()) == 1 and not extra:
        (term,) = lost
        nouns = list(rule_common.tables()["brand_nouns"].get(rule_common.base_language(ctx.locale), ()))
        taken = [s for s in tr_parsed.items if isinstance(s, Span)]
        found = _noun_matches(value, nouns, taken)
        # Not exactly one generic noun: which words stand for the brand is not known.
        if len(found) != 1:
            raise NoFix(NO_SAFE_FIX)
        start, end = found[0]
        # Guard (audit rows 5, 33, 11, 40): English names a menu path. When the target lacks the path it is a
        # translation of an older English; when the path runs into a verb ("Translate > Commit lists them") the
        # target's segment boundaries cannot be checked. The brand swap is sound but the sentence is not, so the
        # row is refused and stays for retranslation.
        if _MENU_PATH.search(english) and (not _MENU_PATH.search(value) or _PATH_THEN_VERB.search(english)):
            raise NoFix(NO_SAFE_FIX)
        return rule_common.diff_fix(BRAND_RESTORE, value, value[:start] + term + value[end:])
    if sum(extra.values()) == 1 and not lost:
        (term,) = extra
        # English has the brand nowhere, so the one in the value is the extra, with no choice between two.
        if want[term]:
            raise NoFix(NO_SAFE_FIX)
        span = next(s for s in tr_brands if s.text == term)
        before, after = value[:span.start], value[span.end:]
        # Between two words only: a brand ending the sentence or standing alone leaves a dangling phrase.
        if not before.strip() or not before[-1:].isspace() or not after[:1].isspace() or not after.strip() \
                or not after.lstrip()[:1].isalnum():
            raise NoFix(NO_SAFE_FIX)
        # Guard (audit rows 13, 43): a brand English no longer has is the trace of an older English text. Refused
        # when the sentence count differs from English (row 13) or when the brand stands mid-clause, directly
        # after a word (row 43): that position marks a reworded source, not a stray insertion.
        result = before + after.lstrip(" ")
        if rule_common.sentence_count(result) != rule_common.sentence_count(english) or before.rstrip()[-1:].isalnum():
            raise NoFix(NO_SAFE_FIX)
        return rule_common.diff_fix(BRAND_REMOVE, value, result)
    raise NoFix(NO_SAFE_FIX)
