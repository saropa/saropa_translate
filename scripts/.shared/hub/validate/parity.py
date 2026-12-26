"""Token-multiset parity per message level (plan 3.8, WS03 task 2).

A message level is the top-level string or one ICU branch body. At each
level the value must hold the same spans as English, compared by kind and
exact bytes (``Counter``), with order free except for paired spans, which
must close after they open and nest as in English. Edge whitespace must
match byte for byte and the newline count must match.

ICU blocks are not compared here: ``icu.py`` checks their frames and calls
back into ``compare_level`` for each branch, so the same rules hold inside
branches (plan 3.8 "outside ICU and per ICU branch").

No heuristics excuse a difference (plan 3.8): the only allowed count
difference is a config ``parity_exceptions`` match, passed in as
``ValidateContext.parity_exception``.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Sequence

from hub.locale_tags import is_unspaced
from hub.spans import PAIRED_KINDS, IcuBlock, Run, Span

from . import brands
from .findings import Finding, ValidateContext, finding

# Kinds the multiset count leaves to their own checks: edges and newlines
# (own ids), ICU blocks (icu.py), "#" (icu.hash_count) and do-not-translate
# terms (dnt.count).
_NOT_COUNTED = frozenset({"lead_ws", "trail_ws", "newline", "icu", "icu_pound", "dnt"})

# Callback type for ICU comparison, injected by the caller to avoid an
# import cycle (icu.py calls compare_level for branch bodies).
IcuCompare = Callable[[Sequence[IcuBlock], Sequence[IcuBlock], ValidateContext, tuple[str, ...]], list[Finding]]


def spans_of(items: Sequence[Run | Span]) -> list[Span]:
    """The spans of one level in source order (ICU blocks included, their insides not)."""
    return [i for i in items if isinstance(i, Span)]


def compare_level(en_items: Sequence[Run | Span], tr_items: Sequence[Run | Span], ctx: ValidateContext,
                  path: tuple[str, ...], icu_compare: IcuCompare | None,
                  exempt_argument: str | None = None) -> list[Finding]:
    """Every parity finding for one level, then the ICU blocks of that level.

    *exempt_argument* is the plural argument name inside an ``=N`` branch,
    where English ``=1{1 day}`` may omit ``{days}`` and the value may too
    (plan 3.7 item 5); its brace is left out of the count on both sides.
    """
    en, tr = spans_of(en_items), spans_of(tr_items)
    out: list[Finding] = []
    out += _counts(en, tr, ctx, path, exempt_argument)
    out += _edges(en, tr, path, tr_items, ctx.locale)
    out += _newlines(en, tr, path)
    out += _pairs(en, tr, path)
    out += brands.compare(en, tr, path)
    # ICU frames only exist in ICU profiles; the caller passes None otherwise.
    if icu_compare is not None:
        en_blocks = [s for s in en if isinstance(s, IcuBlock)]
        tr_blocks = [s for s in tr if isinstance(s, IcuBlock)]
        if en_blocks or tr_blocks:
            out += icu_compare(en_blocks, tr_blocks, ctx, path)
    return out


# A well-formed markup token of the html_tm profile (same shape as the span parser's "markup" pattern).
_MARKUP_TOKEN = re.compile(r"\[\[/?[A-Za-z0-9]+\]\]")


def stray_markup(english: str, value: str, ctx: ValidateContext) -> list[Finding]:
    """parity.count for a half-written ``[[ ... ]]`` token left in the value (html_tm).

    The span parser only knows ``[[b]]`` / ``[[/b]]``; a spaced or broken
    token such as ``[[ b ]]`` is plain text to it, so the multiset count
    saw nothing wrong with a value that kept every valid token and added a
    stray one. Raw text on purpose: after the valid tokens are removed,
    each leftover double bracket must also be in English.
    """
    # A config parity exception allows any count difference for this key.
    if ctx.parity_exception:
        return []
    want = len(re.findall(r"\[\[|\]\]", _MARKUP_TOKEN.sub("", english)))
    got = len(re.findall(r"\[\[|\]\]", _MARKUP_TOKEN.sub("", value)))
    # Only extra strays are damage; English's own literal brackets set the baseline.
    if got <= want:
        return []
    return [finding("parity.count", f"stray [[ or ]] outside a markup token: English {want}, value {got}",
                    span_kind="markup_open", expected=want, actual=got)]


# Languages written without spaces between words (hub.locale_tags.UNSPACED_LANGUAGES, the one list): a
# space English put beside a token is not owed there ("the [[a]]link[[/a]] page" is correctly
# "[[a]]链接[[/a]]页面"), so the spacing check leaves them alone.


def _is_punct(ch: str) -> bool:
    """True for punctuation of any script (Unicode category P*: quotes, brackets, stops, CJK marks)."""
    return unicodedata.category(ch).startswith("P")


def _flank_spaces(text: str) -> list[tuple[str, bool, bool]]:
    """Each ``[[x]]`` token of *text* in order as (token, space before it, space after it).

    Only a space or tab counts (a line break beside a token is the newline
    check's business, and a repair must never turn one into a space).
    """
    out = []
    for m in _MARKUP_TOKEN.finditer(text):
        before = m.start() > 0 and text[m.start() - 1] in _HSPACE
        after = m.end() < len(text) and text[m.end()] in _HSPACE
        out.append((m.group(0), before, after))
    return out


# Horizontal whitespace that counts as the spacing beside a token (no line breaks).
_HSPACE = " \t\u00a0"


def dropped_flank_spaces(english: str, value: str, locale: str = "",
                         tokens: Sequence[tuple[int, int, str]] | None = None) -> list[int]:
    """Offsets in *value* where a space the English had beside a ``[[x]]`` token is missing.

    Machine translation keeps the tokens but drops the space the English had
    next to them, gluing the words either side of an inline element together
    ("guide[[a]](linked)[[/a]]for details"). Ported from saropa.com
    ``_restore_ph_spacing``: only spaces the English had are owed, an
    existing space is never doubled and a space the English lacked is never
    asked for. Occurrences of one token are matched in order (the n-th
    "[[b]]" of the value against the n-th of the English), so a token used
    twice with different spacing is judged per use.

    Direction-free on purpose: right-to-left text is stored in logical
    order, so "before" and "after" in the string are the same for Arabic and
    Hebrew as for English; only the display flips, and a space stays a space.
    The offsets are sorted and unique, so two tokens that touch ("[[/a]][[b]]"
    with English "[[/a]] [[b]]") ask for one space, not two.

    *tokens* are the value's tokens as (start, end, exact form) when the
    caller has already read them (the repair reads a spaced "[[ a ]]" as the
    token it will become); by default the strict ``[[x]]`` tokens are read.
    """
    # No spaces between words in these languages: nothing is owed beside a token.
    if is_unspaced(locale):
        return []
    wanted: dict[str, list[tuple[bool, bool]]] = {}
    for token, before, after in _flank_spaces(english):
        wanted.setdefault(token, []).append((before, after))
    seen: Counter = Counter()
    gaps: set[int] = set()
    # Characters that belong to a markup token: a neighbor "]" or "[" of a touching token is its bracket, not
    # punctuation of the text, so the punctuation exemption below must not read it.
    in_token = {i for m in _MARKUP_TOKEN.finditer(value) for i in range(m.start(), m.end())}
    if tokens is None:
        tokens = [(m.start(), m.end(), m.group(0)) for m in _MARKUP_TOKEN.finditer(value)]
    for start, end, token in tokens:
        uses = wanted.get(token, [])
        nth = seen[token]
        seen[token] += 1
        # An extra token the English never had is the count check's problem, not spacing.
        if nth >= len(uses):
            continue
        before, after = uses[nth]
        # A space owed before the token and not there (a space or break already present is left alone).
        # Fix: a neighbor that is punctuation or a quote ("«[[a]]", "[[/a]].", "“[[b]]") sits tight against the
        # token in correct text, and a space inserted there would end up inside the quote; it is not a glued word.
        if before and start > 0 and not value[start - 1].isspace() \
                and (start - 1 in in_token or not _is_punct(value[start - 1])):
            gaps.add(start)
        # Likewise after it.
        if after and end < len(value) and not value[end].isspace() \
                and (end in in_token or not _is_punct(value[end])):
            gaps.add(end)
    return sorted(gaps)


def markup_spacing(english: str, value: str, ctx: ValidateContext) -> list[Finding]:
    """markup.spacing (hard): a space the English had beside a ``[[x]]`` token is missing (html_tm).

    Hard, like every defect the write path blocks, so a stored value with
    glued words lands in Problems where ``markup_fix`` repairs it (the
    repair engine only builds rows from hard findings). A config parity
    exception allows any token difference for the key.
    """
    # A config parity exception allows any count difference for this key.
    if ctx.parity_exception:
        return []
    gaps = dropped_flank_spaces(english, value, ctx.locale)
    if not gaps:
        return []
    return [finding("markup.spacing", f"{len(gaps)} space(s) the English has beside a [[ ]] token are missing",
                    expected=0, actual=len(gaps))]


def _is_argument(span: Span, argument: str | None) -> bool:
    """True when *span* is the brace ``{argument}`` (any inner spacing) of an exempt branch."""
    return argument is not None and span.kind == "brace" and span.text[1:-1].strip() == argument


def _counts(en: list[Span], tr: list[Span], ctx: ValidateContext, path: tuple[str, ...],
            exempt: str | None) -> list[Finding]:
    """parity.count: each span by kind and exact bytes, the English number of times."""
    # A config parity exception allows any count difference for this key.
    if ctx.parity_exception:
        return []
    want = Counter((s.kind, s.text) for s in en if s.kind not in _NOT_COUNTED and not _is_argument(s, exempt))
    got = Counter((s.kind, s.text) for s in tr if s.kind not in _NOT_COUNTED and not _is_argument(s, exempt))
    out = []
    # Sorted so the finding order is stable between runs (stored verdicts compare).
    for kind, text in sorted(set(want) | set(got)):
        if want[(kind, text)] != got[(kind, text)]:
            out.append(finding(
                "parity.count", f"{text!r} ({kind}): English {want[(kind, text)]}, value {got[(kind, text)]}",
                span_kind=kind, expected=want[(kind, text)], actual=got[(kind, text)], branch=path))
    return out


def _edge(spans: list[Span], kind: str) -> str:
    """The text of the level's leading or trailing whitespace span, or ''."""
    return next((s.text for s in spans if s.kind == kind), "")


def _unspaced_edge(items: Sequence[Run | Span], kind: str, want: str, locale: str) -> bool:
    """True when a language written without spaces rightly drops the English edge space on the *kind* side.

    Fix (false positive): a Japanese or Chinese joiner ("、" for ", ", "そして"
    for " and ") was failed for lacking a space the language does not write;
    ``markup.spacing`` already exempts these languages. Only a plain space, and
    only beside a character of the language's own script or punctuation: an
    ASCII "," or an untranslated word there still needs the space.
    """
    # A line break or tab is layout, not word spacing, and stays owed.
    if not is_unspaced(locale) or want.strip(" "):
        return False
    # The whole level, words included: the edge spans themselves are left out.
    body = "".join(i.text for i in items if not (isinstance(i, Span) and i.kind in ("lead_ws", "trail_ws")))
    # Nothing but the space in English (a sentence joiner): these languages join with nothing.
    if not body:
        return True
    ch = body[0] if kind == "lead_ws" else body[-1]
    return not ch.isascii()


def _edges(en: list[Span], tr: list[Span], path: tuple[str, ...], items: Sequence[Run | Span],
           locale: str) -> list[Finding]:
    """parity.whitespace_edge: leading and trailing whitespace byte for byte."""
    out = []
    for kind in ("lead_ws", "trail_ws"):
        want, got = _edge(en, kind), _edge(tr, kind)
        # A dropped space that the language does not write is not damage.
        if want != got and not (not got and _unspaced_edge(items, kind, want, locale)):
            out.append(finding("parity.whitespace_edge", f"{kind}: English {want!r}, value {got!r}",
                               span_kind=kind, branch=path))
    return out


def _newlines(en: list[Span], tr: list[Span], path: tuple[str, ...]) -> list[Finding]:
    """parity.newline_count: the same number of newlines (real or escaped), any form."""
    want = sum(1 for s in en if s.kind == "newline")
    got = sum(1 for s in tr if s.kind == "newline")
    if want == got:
        return []
    return [finding("parity.newline_count", f"newlines: English {want}, value {got}",
                    span_kind="newline", expected=want, actual=got, branch=path)]


def _nesting(spans: list[Span]) -> tuple[Counter, bool]:
    """(relations, well_formed) for the paired spans of one level.

    A relation is (open text, close text, enclosing open text or None), so
    two levels with the same relations nest the same way whatever order
    their siblings take. Well formed means every paired span has its
    partner, every close follows its open and no two pairs cross.
    """
    by_id = {s.id: s for s in spans}
    stack: list[Span] = []
    relations: Counter = Counter()
    ok = True
    for s in spans:
        # Unpaired kinds do not take part in nesting.
        if s.kind not in PAIRED_KINDS:
            continue
        partner = by_id.get(s.partner) if s.partner is not None else None
        # A half without a partner (lost close, close before its open).
        if partner is None:
            ok = False
            continue
        # The first half seen of a pair opens it.
        if partner.start > s.start:
            stack.append(s)
            continue
        # A close must match the innermost open pair; otherwise pairs cross.
        if not stack or stack[-1].id != partner.id:
            ok = False
            if partner in stack:
                stack.remove(partner)
            continue
        stack.pop()
        parent = stack[-1].text if stack else None
        relations[(partner.text, s.text, parent)] += 1
    # An open left on the stack never closed.
    if stack:
        ok = False
    return relations, ok


def _pairs(en: list[Span], tr: list[Span], path: tuple[str, ...]) -> list[Finding]:
    """parity.pair_order: paired spans close after they open and nest as in English."""
    en_rel, en_ok = _nesting(en)
    # English that is itself badly nested cannot set the rule.
    if not en_ok:
        return []
    tr_rel, tr_ok = _nesting(tr)
    if not tr_ok:
        return [finding("parity.pair_order", "a paired span closes before it opens, lacks its partner or crosses another pair",
                        branch=path)]
    # Same counts but different nesting (a pair moved inside or out of another).
    if tr_rel != en_rel and Counter((o, c) for o, c, _ in en_rel.elements()) == Counter((o, c) for o, c, _ in tr_rel.elements()):
        return [finding("parity.pair_order", "paired spans nest differently from English", branch=path)]
    return []
