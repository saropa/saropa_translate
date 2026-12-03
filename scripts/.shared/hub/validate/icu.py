"""ICU plural and select validation (plan 3.7 items 3-6, WS03 task 4).

The span parser (C1) reads ICU structurally; this module judges a
translated block against its English block:

* ``icu.skeleton``: the number of blocks, argument names, ``plural`` /
  ``select`` / ``selectordinal`` keyword, ``offset:N``, the ``=N``
  selectors and the select keys English has are kept byte for byte.
* ``icu.keyword_translated``: a translated keyword (``seleccione``,
  ``plurale``, ``jamak``), a plural category name that is not a CLDR name,
  or a select key English does not have. A hard reject, never a repair
  (plan 3.7 item 6).
* ``icu.categories``: a translated ``plural`` or ``selectordinal`` lacks a
  category CLDR requires for the locale (Russian ``few`` and ``many``),
  unless its ``=N`` selectors cover every number of that category, or the
  category is reached only for millions (``cldr_plurals`` says which).
* ``icu.hash_count``: ``#`` appears in each branch the English number of
  times, ``=N`` branches excepted (plan 3.7 items 4-5).
* Each branch body gets the full parity check of ``parity.py``; a category
  English lacks (added for the locale) is compared with English ``other``.

* ``icu.selector_overlap`` (ARB only): one plural block holds ``=0`` and
  ``zero``, ``=1`` and ``one`` or ``=2`` and ``two``. Flutter gen-l10n treats
  each pair as one branch, so the later text silently replaces the earlier.
  For the same reason ARB never requires the twin of an ``=N`` selector.
* ``icu.categories_extra`` (soft): a category the locale does not use
  (Japanese ``one``) is noted, never failed (owner ruling): ICU never
  selects it, so it cannot show wrong text.
"""
from __future__ import annotations

import re
from collections.abc import Sequence

from hub.spans import IcuBlock, Parsed, Run, Span
from hub.spans.pairing import by_argument
from hub.spans.profiles import FLUTTER_PROFILES

from . import cldr_plurals, parity
from .findings import Finding, ValidateContext, finding

_BRANCH_TYPES = ("plural", "select", "selectordinal")


def _pair_key(block: IcuBlock) -> tuple[str, str]:
    """What identifies a block's counterpart; offset is left to the frame check."""
    return (block.argument, block.icu_type)


def compare_blocks(en_blocks: Sequence[IcuBlock], tr_blocks: Sequence[IcuBlock], ctx: ValidateContext,
                   path: tuple[str, ...], under_plural: bool = False) -> list[Finding]:
    """Findings for the ICU blocks of one message level, paired by argument name and type."""
    # Blocks cannot be paired when their number differs (a block collapsed
    # into plain text, or one invented).
    if len(en_blocks) != len(tr_blocks):
        return [finding("icu.skeleton", f"English has {len(en_blocks)} ICU block(s), value {len(tr_blocks)}",
                        span_kind="icu", expected=len(en_blocks), actual=len(tr_blocks), branch=path)]
    out: list[Finding] = []
    # Block order is free (word order differs by language), so both sides are
    # ordered alike before pairing; counts are equal here, so zip drops nothing.
    for en, tr in zip(by_argument(en_blocks, _pair_key), by_argument(tr_blocks, _pair_key)):
        out += _compare_block(en, tr, ctx, path, under_plural)
    return out


def _compare_block(en: IcuBlock, tr: IcuBlock, ctx: ValidateContext, path: tuple[str, ...],
                   under_plural: bool) -> list[Finding]:
    """Frame, selectors, categories and branches of one block pair."""
    frame_en = (en.argument, en.icu_type, en.offset)
    frame_tr = (tr.argument, tr.icu_type, tr.offset)
    # Branches of blocks with different frames mean different things; stop here.
    if frame_en != frame_tr:
        return [finding("icu.skeleton", f"frame {frame_en} became {frame_tr}", span_kind="icu", branch=path)]
    out = _selectors(en, tr, ctx, path)
    en_branches = {b.selector: b for b in en.branches}
    is_plural = en.icu_type != "select"
    for branch in tr.branches:
        # An added category is compared with English "other" (plan 3.7 item 4).
        en_branch = en_branches.get(branch.selector, en_branches.get("other"))
        # A select key English lacks was reported by _selectors; nothing to compare.
        if en_branch is None or (not is_plural and branch.selector not in en_branches):
            continue
        sub = (*path, f"{en.argument}:{branch.selector}")
        explicit = branch.selector.startswith("=")
        exempt = en.argument if is_plural and explicit else None
        out += parity.compare_level(
            en_branch.body.items, branch.body.items, ctx, sub,
            lambda e, t, c, p, _u=is_plural or under_plural: compare_blocks(e, t, c, p, _u),
            exempt_argument=exempt)
        # "#" stands for the plural number in a plural branch and in a
        # select nested inside one; =N branches may drop it (item 5).
        if (is_plural or under_plural) and not explicit:
            out += _hash_count(en_branch.body, branch.body, sub)
    return out


def _selectors(en: IcuBlock, tr: IcuBlock, ctx: ValidateContext, path: tuple[str, ...]) -> list[Finding]:
    """Selector sets: select keys and =N kept, category names valid, CLDR categories present."""
    en_sel = [b.selector for b in en.branches]
    tr_sel = [b.selector for b in tr.branches]
    out: list[Finding] = []
    if en.icu_type == "select":
        extra = sorted(set(tr_sel) - set(en_sel))
        missing = sorted(set(en_sel) - set(tr_sel))
        # A key English lacks is a translated key ("männlich" for "male").
        if extra:
            out.append(finding("icu.keyword_translated", f"{en.argument}: select keys {extra} not in English",
                               span_kind="icu", branch=path))
        if missing:
            out.append(finding("icu.skeleton", f"{en.argument}: select keys {missing} dropped",
                               span_kind="icu", branch=path))
        return out
    en_exact = sorted(s for s in en_sel if s.startswith("="))
    tr_exact = sorted(s for s in tr_sel if s.startswith("="))
    # Explicit selectors are frame, kept byte for byte (plan 3.7 item 2).
    if en_exact != tr_exact:
        out.append(finding("icu.skeleton", f"{en.argument}: explicit selectors {en_exact} became {tr_exact}",
                           span_kind="icu", branch=path))
    names = [s for s in tr_sel if not s.startswith("=")]
    bad = sorted(s for s in names if s not in cldr_plurals.ALL_CATEGORIES)
    # A non-CLDR category name is a translated keyword ("andere", "uno").
    if bad:
        out.append(finding("icu.keyword_translated", f"{en.argument}: {bad} are not CLDR plural categories",
                           span_kind="icu", branch=path))
    explicit = frozenset(int(s[1:]) for s in tr_exact)
    required = cldr_plurals.required(ctx.locale, explicit, ordinal=en.icu_type == "selectordinal",
                                     flutter=ctx.profile in FLUTTER_PROFILES)
    # Unknown locale: the table cannot say what is required, so nothing is.
    if required is not None:
        missing = sorted(required - set(names))
        if missing:
            out.append(finding("icu.categories", f"{en.argument}: {ctx.locale} needs {missing}",
                               span_kind="icu", expected=len(required), actual=len(required) - len(missing),
                               branch=path))
    # Owner ruling: an unused form is noted, not failed. "used" is the locale's
    # full set, not "required", so an optional form (es "many") is not noted.
    used = cldr_plurals.categories(ctx.locale, ordinal=en.icu_type == "selectordinal")
    # Unknown locale: nothing can be called unused.
    if used is not None:
        # Non-CLDR names are already the hard keyword finding above.
        unused = sorted((set(names) & cldr_plurals.ALL_CATEGORIES) - used)
        if unused:
            out.append(finding("icu.categories_extra", f"{en.argument}: {ctx.locale} does not use {unused}",
                               span_kind="icu", branch=path))
    return out


def overlapping(selectors: Sequence[str]) -> list[tuple[str, str]]:
    """``(overridden, winner)`` for each ``=N`` and keyword pair among one block's *selectors*.

    The order is the block's: gen-l10n keeps whichever of the two comes later.
    """
    out: list[tuple[str, str]] = []
    for exact, name in cldr_plurals.FLUTTER_TWINS.items():
        # Only a block holding both halves loses text.
        if exact in selectors and name in selectors:
            first, second = sorted((exact, name), key=list(selectors).index)
            out.append((first, second))
    return out


def selector_overlaps(parsed: Parsed, path: tuple[str, ...] = ()) -> list[Finding]:
    """icu.selector_overlap for every plural block of *parsed* at any depth.

    Walks the value alone, not paired with English, so a block nested in an
    added or unmatched branch is judged too. The caller applies it to Flutter
    profiles only. ``selectordinal`` is left out: gen-l10n has no such part.
    """
    out: list[Finding] = []
    for item in parsed.items:
        if not isinstance(item, IcuBlock):
            continue
        if item.icu_type == "plural":
            for lost, kept in overlapping([b.selector for b in item.branches]):
                out.append(finding("icu.selector_overlap",
                                   f"{item.argument}: {lost!r} and {kept!r} are one form in Flutter; "
                                   f"the later {kept!r} replaces {lost!r}", span_kind="icu", branch=path))
        for branch in item.branches:
            out += selector_overlaps(branch.body, (*path, f"{item.argument}:{branch.selector}"))
    return out


def _pounds(body: Parsed) -> int:
    """Number of ``#`` in one branch body at its own level.

    Counts ``icu_pound`` spans and, for a select nested in a plural (where
    the parser leaves ``#`` in the text, since a select branch is not a
    plural branch), literal ``#`` in its runs. Nested blocks are counted in
    their own branches.
    """
    total = 0
    for item in body.items:
        if isinstance(item, Run):
            total += item.text.count("#")
        elif isinstance(item, Span) and item.kind == "icu_pound":
            total += 1
    return total


def _hash_count(en_body: Parsed, tr_body: Parsed, path: tuple[str, ...]) -> list[Finding]:
    """icu.hash_count: the English number of ``#`` in one branch."""
    want, got = _pounds(en_body), _pounds(tr_body)
    if want == got:
        return []
    return [finding("icu.hash_count", f"'#': English {want}, value {got}", span_kind="icu_pound",
                    expected=want, actual=got, branch=path)]


def _blocks(parsed: Parsed):
    """Every ICU block at any depth, outermost first."""
    for item in parsed.items:
        if isinstance(item, IcuBlock):
            yield item
            for branch in item.branches:
                yield from _blocks(branch.body)


def translated_keywords(english: Parsed, value: str) -> list[Finding]:
    """icu.keyword_translated for a value that did not parse because a keyword was translated.

    For every English block argument, look for ``{argument, word,`` in the
    raw value; a word other than the English keyword (``seleccione``,
    ``plurale``) is the cause of the parse failure, so it is reported
    instead of a bare ``icu.parse``.
    """
    out: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    for block in _blocks(english):
        pattern = re.compile(r"\{\s*" + re.escape(block.argument) + r"\s*,\s*([^\s,{}]+)\s*,")
        for m in pattern.finditer(value):
            word = m.group(1)
            key = (block.argument, word)
            # One finding per argument and word, however often it repeats.
            if word != block.icu_type and word not in _BRANCH_TYPES and key not in seen:
                seen.add(key)
                out.append(finding("icu.keyword_translated",
                                   f"{block.argument}: keyword {block.icu_type!r} became {word!r}", span_kind="icu"))
    return out
