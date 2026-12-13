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
from collections import Counter
from collections.abc import Callable, Sequence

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
    out += _edges(en, tr, path)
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


def _edges(en: list[Span], tr: list[Span], path: tuple[str, ...]) -> list[Finding]:
    """parity.whitespace_edge: leading and trailing whitespace byte for byte."""
    out = []
    for kind in ("lead_ws", "trail_ws"):
        want, got = _edge(en, kind), _edge(tr, kind)
        if want != got:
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
