"""The three mechanical repairs (repair.v1 ``kind``), worked out on parsed text.

Each function takes the English, the broken value and the validator
context, and returns a :class:`Fix` or raises :class:`NoFix` with the
``repair.skip.*`` reason. None of them guesses: a fix is made only when the
spans of the English and the value line up one way and no other.

* ``placeholder_fix``: at each message level (the top level or one ICU
  branch) compare the placeholder spans (``{name}``, ``$name``, ``%s``).
  One English name gone and one new name in its place, the same number of
  times, is a rename (``restore_placeholder_name``). One English
  placeholder gone with nothing in its place is put back next to the
  punctuation mark or span that sits beside it in English, when that mark
  appears exactly once on both sides (``restore_lost_placeholder``).
* ``plural_fix``: a plural block that lacks a form the language needs gets
  that form as a copy of its own ``other`` form (``add_plural_form``), only
  when ``other`` has no words (a copy of words may need another ending). In
  ARB, an ``=N`` form Flutter also shows for other counts of the language
  (``icu.exact_form_shared``) becomes its keyword form with its own words,
  only when it writes ``N`` in digits once. Outside ARB, a missing ``one``
  is built the same way from the block's ``=1`` text, where the language's
  ``one`` holds 1. Anything else is left unchanged
  (``repair.skip.plural_needs_words``). Always marked for review.
* ``line_break_fix``: a line break typed as backslash-n made real
  (``restore_line_break``), only when the typed ones stand one for one for
  the English line breaks.

The caller re-validates every result (``engine.revalidate``) before it is
offered; these functions only build the candidate text.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from hub.locale_tags import is_unspaced
from hub.spans import IcuBlock, IcuBranch, Parsed, Run, Span, SpanParseError, parse
from hub.spans.pairing import by_argument
from hub.spans.profiles import FLUTTER_PROFILES, get_profile
from hub.validate import HARD, ValidateContext, cldr_plurals, garble, loops, parity, validate
from hub.validate.format import TYPED_NEWLINE, typed_newline_count
from hub.validate.icu import exact_spread, fixed_number, outside_case, own_number_at
from hub.validate.leaks import control_token_edits

from .kinds import PLACEHOLDER_SPANS

# repair.v1 kinds.
RENAME = "restore_placeholder_name"
LOST = "restore_lost_placeholder"
PLURAL_FORM = "add_plural_form"
# A line break typed as backslash-n made real again (line_break_fix).
LINE_BREAK = "restore_line_break"
# An echoed control token ("/no_think", "<|im_end|>") taken out of a stored value (control_token_fix).
CONTROL_TOKEN = "remove_control_token"  # secret-guard: allow (fix-kind name, not a key)
# A [[x]] token written with stray spaces ("[[ x ]]") put back in its exact form (markup_fix).
MARKUP_SPACING = "restore_markup_token"
# The open and close of one [[x]] pair that came out in the wrong order, swapped back (markup_fix).
MARKUP_ORDER = "reorder_markup_pair"
# A plural form's own singular wording put back from the value an engine write dropped it from.
SINGULAR_FORM = "restore_singular_form"
# A repeated word or phrase said once (repeat_fix): what is left is a whole translation by itself.
REPEAT_COLLAPSE = "collapse_repeat"

# Leading or trailing space put back exactly as the English has it (edge_space_fix).
EDGE_SPACE = "restore_edge_space"

# repair.v1 skip reasons (catalog keys in hub/l10n/locales/en/repair.json).
NO_SAFE_FIX = "repair.skip.no_safe_fix"
AMBIGUOUS_POSITION = "repair.skip.ambiguous_position"
AMBIGUOUS_NAME = "repair.skip.ambiguous_name"
STILL_BROKEN = "repair.skip.still_broken"
# A rule repair that would change more than the span its rule states, or leave a structural defect (span_guard).
SPAN_EXCEEDED = "repair.skip.span_exceeded"
# A plural form whose words would need another ending than any text the value already has (plural_fix).
PLURAL_NEEDS_WORDS = "repair.skip.plural_needs_words"
NOT_FOUND = "repair.skip.not_found"
# A [[x]] token lost, added, renamed or in an order no single swap settles (markup_fix): no rule can fix it safely.
MARKUP_TOKENS = "repair.skip.markup_tokens"
# A repeated or runaway text whose repeat cannot be removed and leave a whole translation (repeat_fix): the row's way
# out is Revert This Text to English, which the reason names.
REPEAT_INCOMPLETE = "repair.skip.repeat_incomplete"

# Span kinds that never serve as an anchor: whole ICU blocks (their text is
# translated, so it never matches) and edge or line-break whitespace.
_NOT_ANCHORS = frozenset({"icu", "lead_ws", "trail_ws", "newline"})
# Punctuation that is too common inside words or too tied to syntax to pin
# a position: "#" (plural number), "%" and "&" (format and entity
# characters), "*" and "@" (markdown, addresses), apostrophes (contractions).
_WEAK_MARKS = frozenset("#%&*@'’")


class NoFix(Exception):
    """No safe repair exists; ``reason_key`` is the repair.v1 skip reason."""

    def __init__(self, reason_key: str) -> None:
        """Keep the reason key; the message is the key, for logs."""
        super().__init__(reason_key)
        self.reason_key = reason_key


@dataclass(frozen=True)
class Edit:
    """One change to the value: replace ``value[start:end]`` with *text* (Python string offsets)."""

    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Fix:
    """A candidate repair: the new value and the ranges to mark.

    Fields:
        kind: a repair.v1 kind.
        after: the whole repaired value.
        before_marks, after_marks: half-open ``(start, end)`` ranges in
            Python string offsets; ``engine`` turns them into UTF-16 offsets.
        needs_review: True when a person should still read the result.
    """

    kind: str
    after: str
    before_marks: tuple[tuple[int, int], ...]
    after_marks: tuple[tuple[int, int], ...]
    needs_review: bool


def _parse_pair(english: str, value: str, ctx: ValidateContext) -> tuple[Parsed, Parsed]:
    """Both texts parsed with the context's profile; a parse failure has no safe fix."""
    try:
        return (parse(english, ctx.profile, ctx.dnt_terms, project=ctx.project),
                parse(value, ctx.profile, ctx.dnt_terms, project=ctx.project))
    except SpanParseError:
        # Text that does not parse cannot be lined up span by span.
        raise NoFix(NO_SAFE_FIX) from None


def _block_key(block: IcuBlock) -> tuple[str, str]:
    """What pairs an English block with the value's block (as the validator pairs them)."""
    return (block.argument, block.icu_type)


def levels(en_items: Sequence[Run | Span], tr_items: Sequence[Run | Span],
           exempt: str | None = None) -> Iterator[tuple[Sequence[Run | Span], Sequence[Run | Span], str | None]]:
    """Every (English level, value level, exempt argument) pair, top level first.

    Pairs ICU branches the way ``hub/validate/icu.py`` does, so a repair is
    judged at the same levels the validator judges: blocks by argument and
    type, branches by selector, a category English lacks against English
    ``other``. Blocks whose number or frame differs are not entered; that is
    a plural problem with no placeholder repair.
    """
    yield en_items, tr_items, exempt
    en_blocks = [s for s in en_items if isinstance(s, IcuBlock)]
    tr_blocks = [s for s in tr_items if isinstance(s, IcuBlock)]
    # Unequal block counts cannot be paired (the validator says icu.skeleton).
    if len(en_blocks) != len(tr_blocks):
        return
    for en, tr in zip(by_argument(en_blocks, _block_key), by_argument(tr_blocks, _block_key)):
        # A changed frame means the branches mean different things.
        if (en.argument, en.icu_type, en.offset) != (tr.argument, tr.icu_type, tr.offset):
            continue
        en_branches = {b.selector: b for b in en.branches}
        is_plural = en.icu_type != "select"
        for branch in tr.branches:
            en_branch = en_branches.get(branch.selector, en_branches.get("other"))
            # A select key English lacks has nothing to compare with.
            if en_branch is None or (not is_plural and branch.selector not in en_branches):
                continue
            # In "=N" plural branches the number argument may be left out (plan 3.7 item 5).
            branch_exempt = en.argument if is_plural and branch.selector.startswith("=") else None
            yield from levels(en_branch.body.items, branch.body.items, branch_exempt)


def _placeholders(items: Sequence[Run | Span], exempt: str | None) -> list[Span]:
    """Placeholder spans of one level, leaving out the exempt ``{argument}`` of an ``=N`` branch."""
    out = []
    for item in items:
        # Runs and ICU blocks are not placeholders; the block's inside is its own level.
        if not isinstance(item, Span) or isinstance(item, IcuBlock) or item.kind not in PLACEHOLDER_SPANS:
            continue
        # Same exemption as parity.compare_level, so a dropped {days} in =1 is not "lost".
        if exempt is not None and item.kind == "brace" and item.text[1:-1].strip() == exempt:
            continue
        out.append(item)
    return out


def placeholder_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """Rename or restore placeholders level by level; raise NoFix when any level is in doubt."""
    en_parsed, tr_parsed = _parse_pair(english, value, ctx)
    edits: list[Edit] = []
    kinds: set[str] = set()
    for en_items, tr_items, exempt in levels(en_parsed.items, tr_parsed.items):
        en_spans, tr_spans = _placeholders(en_items, exempt), _placeholders(tr_items, exempt)
        want = Counter((s.kind, s.text) for s in en_spans)
        got = Counter((s.kind, s.text) for s in tr_spans)
        missing, extra = want - got, got - want
        # This level already matches English.
        if not missing and not extra:
            continue
        if missing and extra:
            edits += _rename(missing, extra, want, tr_spans)
            kinds.add(RENAME)
            continue
        # Only new placeholders: removing text is never a "restore".
        if extra:
            raise NoFix(NO_SAFE_FIX)
        # More than one placeholder gone: each would need its own place.
        if sum(missing.values()) != 1:
            raise NoFix(AMBIGUOUS_POSITION)
        (kind, text), = missing
        # English uses it more than once: which occurrence was lost is unknown.
        if want[(kind, text)] != 1:
            raise NoFix(AMBIGUOUS_POSITION)
        lost = next(s for s in en_spans if (s.kind, s.text) == (kind, text))
        edits.append(_restore(english, value, en_items, tr_items, lost))
        kinds.add(LOST)
    # The problem is elsewhere (an ICU frame, for instance): nothing here to fix.
    if not edits:
        raise NoFix(NO_SAFE_FIX)
    # A rename in one branch and a lost name in another is two repairs in one; keep it to one kind.
    if len(kinds) != 1:
        raise NoFix(NO_SAFE_FIX)
    return apply_edits(value, edits, kinds.pop(), needs_review=False)


def _rename(missing: Counter, extra: Counter, want: Counter, tr_spans: list[Span]) -> list[Edit]:
    """Edits that rename the one new placeholder back to the one lost English name.

    One to one only: exactly one name lost and one name new, of the same
    span kind, the same number of times, and the new name is not an English
    name at this level (else one of two equal names would have to be picked).
    """
    if len(missing) != 1 or len(extra) != 1:
        raise NoFix(AMBIGUOUS_NAME)
    ((m_kind, m_text), m_count), = missing.items()
    ((x_kind, x_text), x_count), = extra.items()
    if m_kind != x_kind or m_count != x_count or want[(x_kind, x_text)]:
        raise NoFix(AMBIGUOUS_NAME)
    return [Edit(s.start, s.end, m_text) for s in tr_spans if (s.kind, s.text) == (x_kind, x_text)]


def _is_mark(ch: str) -> bool:
    """True when *ch* is a punctuation mark that can pin a position."""
    return unicodedata.category(ch).startswith("P") and ch not in _WEAK_MARKS


def _anchor_after(items: Sequence[Run | Span], index: int):
    """(gap, anchor) right after ``items[index]``: the whitespace, then a mark or span; or None.

    An anchor is ``("mark", character)`` or ``("span", kind, text)``. A
    letter right after the placeholder, or the end of the level, gives none.
    """
    rest = list(items[index + 1:])
    # The placeholder ends the level: nothing after it can pin it.
    if not rest:
        return None
    first = rest[0]
    if isinstance(first, Run):
        text = first.text
        gap = text[:len(text) - len(text.lstrip())]
        tail = text[len(gap):]
        if tail:
            return (gap, ("mark", tail[0])) if _is_mark(tail[0]) else None
        # Whitespace only: the next item may still be a span.
        if len(rest) < 2:
            return None
        first = rest[1]
    else:
        gap = ""
    if isinstance(first, Span) and first.kind not in _NOT_ANCHORS:
        return gap, ("span", first.kind, first.text)
    return None


def _anchor_before(items: Sequence[Run | Span], index: int):
    """(gap, anchor) right before ``items[index]``, mirroring ``_anchor_after``; or None."""
    rest = list(items[:index])
    # The placeholder starts the level: nothing before it can pin it.
    if not rest:
        return None
    last = rest[-1]
    if isinstance(last, Run):
        text = last.text
        head = text.rstrip()
        gap = text[len(head):]
        if head:
            return (gap, ("mark", head[-1])) if _is_mark(head[-1]) else None
        # Whitespace only: the item before may still be a span.
        if len(rest) < 2:
            return None
        last = rest[-2]
    else:
        gap = ""
    if isinstance(last, Span) and last.kind not in _NOT_ANCHORS:
        return gap, ("span", last.kind, last.text)
    return None


def _occurrences(items: Sequence[Run | Span], anchor) -> list[tuple[int, int]]:
    """(start, end) of every occurrence of *anchor* at this level, in top-level offsets.

    Marks are looked for in the runs only, so a "." inside a web address
    or a "," inside a nested block never counts.
    """
    found = []
    for item in items:
        if anchor[0] == "mark":
            # Only translatable text holds a free punctuation mark.
            if isinstance(item, Run):
                found += [(item.start + i, item.start + i + 1) for i, ch in enumerate(item.text) if ch == anchor[1]]
        elif isinstance(item, Span) and not isinstance(item, IcuBlock) and (item.kind, item.text) == anchor[1:]:
            found.append((item.start, item.end))
    return found


def _unique(en_items, tr_items, anchor) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """The one occurrence of *anchor* in English and in the value, or None when either has 0 or 2+."""
    en, tr = _occurrences(en_items, anchor), _occurrences(tr_items, anchor)
    return (en[0], tr[0]) if len(en) == 1 and len(tr) == 1 else None


def _level_text(value: str, items: Sequence[Run | Span]) -> tuple[int, int]:
    """(start, end) of a level in the value; an empty level has no extent."""
    # An empty branch body has no items, so nothing can sit before or after.
    if not items:
        return (0, 0)
    return items[0].start, items[-1].end


def _restore(english: str, value: str, en_items, tr_items, lost: Span) -> Edit:
    """The edit that puts *lost* back beside its English neighbor; NoFix when the place is in doubt.

    Every neighbor English has (a mark or span on either side) must occur
    exactly once at this level in both texts. With neighbors on both sides
    the value must hold only whitespace between them, and the English text
    between them is copied over. With one neighbor the placeholder goes
    against it, with English's spacing.
    """
    index = next(i for i, item in enumerate(en_items) if item is lost)
    after = _anchor_after(en_items, index)
    before = _anchor_before(en_items, index)
    # Letters on both sides (or a level edge): nothing pins the place.
    if after is None and before is None:
        raise NoFix(AMBIGUOUS_POSITION)
    right = _unique(en_items, tr_items, after[1]) if after else None
    left = _unique(en_items, tr_items, before[1]) if before else None
    # A neighbor that is missing or repeated on either side puts the place in doubt.
    if (after and right is None) or (before and left is None):
        raise NoFix(AMBIGUOUS_POSITION)
    lo, hi = _level_text(value, tr_items)
    lead = _space_before(en_items, index)
    trail = _space_after(en_items, index)
    if right and left:
        q, p = left[1][1], right[1][0]
        # The neighbors must be next to each other in the value, as in English.
        if q > p or value[q:p].strip():
            raise NoFix(AMBIGUOUS_POSITION)
        return Edit(q, p, english[left[0][1]:right[0][0]])
    if right:
        gap = after[0]
        p = right[1][0]
        # The value already has English's spacing before the mark: go before it.
        if gap and value[max(lo, p - len(gap)):p] == gap:
            p -= len(gap)
            gap = ""
        prefix = value[lo:p]
        # A word right before the place needs English's space before the placeholder.
        space = lead if prefix and not prefix[-1].isspace() else ""
        return Edit(p, p, space + lost.text + gap)
    gap = before[0]
    q = left[1][1]
    # The value already has English's spacing after the mark: go after it.
    if gap and value[q:min(hi, q + len(gap))] == gap:
        q += len(gap)
        gap = ""
    suffix = value[q:hi]
    # A word right after the place needs English's space after the placeholder.
    space = trail if suffix and not suffix[0].isspace() else ""
    return Edit(q, q, gap + lost.text + space)


def _space_before(items, index: int) -> str:
    """English whitespace right before ``items[index]`` (end of the run before it)."""
    prev = items[index - 1] if index > 0 else None
    # Only a run carries spacing; a span or the level start has none to copy.
    if isinstance(prev, Run):
        return prev.text[len(prev.text.rstrip()):]
    return ""


def _space_after(items, index: int) -> str:
    """English whitespace right after ``items[index]`` (start of the run after it)."""
    nxt = items[index + 1] if index + 1 < len(items) else None
    # Only a run carries spacing; a span or the level end has none to copy.
    if isinstance(nxt, Run):
        return nxt.text[:len(nxt.text) - len(nxt.text.lstrip())]
    return ""


def _blocks(parsed_items: Sequence[Run | Span]) -> Iterator[IcuBlock]:
    """Every ICU block at any depth, outermost first."""
    for item in parsed_items:
        if isinstance(item, IcuBlock):
            yield item
            for branch in item.branches:
                yield from _blocks(branch.body.items)


def _blocks_at(parsed_items: Sequence[Run | Span], path: tuple[str, ...]) -> Iterator[tuple[IcuBlock, tuple[str, ...]]]:
    """Every ICU block at any depth with its branch path (the C2 form the findings carry), outermost first."""
    for item in parsed_items:
        if isinstance(item, IcuBlock):
            yield item, path
            for branch in item.branches:
                yield from _blocks_at(branch.body.items, (*path, f"{item.argument}:{branch.selector}"))


def _selector_start(value: str, block: IcuBlock, selector: str) -> int:
    """Offset where the branch *selector* is written (before any space and its ``{``)."""
    branch = next(b for b in block.branches if b.selector == selector)
    i = branch.start - 1  # the branch's "{"
    # The ICU reader allows spacing between a selector and its brace.
    while i > 0 and value[i - 1].isspace():
        i -= 1
    return i - len(selector)


def _wordless(body: Parsed) -> bool:
    """True when *body* has no letters in its own text at any depth ("#", "{n}", "{n} ×", "(#)").

    Such a form reads the same for every count, so a copy of it is right in
    any category. Any letter ("# Elemente", "{n} файлов") may need another
    ending for the counts of another category ("1 Elemente", "21 файлов"),
    which no language-free rule can supply.
    """
    for item in body.items:
        # A nested block's branches are read too: their words are shown for the same counts.
        if isinstance(item, IcuBlock):
            if not all(_wordless(b.body) for b in item.branches):
                return False
        elif isinstance(item, Run) and any(ch.isalpha() for ch in item.text):
            return False
    return True


def _keyword_from_exact(value: str, branch: IcuBranch, count: str) -> str | None:
    """The keyword body for an ``=N`` branch: its own text with its one fixed number as *count*.

    A ``=1`` text "1 fichier" becomes "{n} fichier" (or "# fichier"): the
    language's ``one`` category is exactly the counts that take the same
    words as 1 (French 0 and 1; Russian 1, 21, 31), so the words stay right
    and only the number follows the count. *count* is the count placeholder
    in the format's syntax ("{n}" or "#", ``_count_token``). None when the
    text does not write ``N`` in digits exactly once, as a whole number on
    its own ("Один файл", "1 of 1", "1.5 MB", "1st file", "1-й";
    ``icu._standalone``): then no text is safe to write.
    """
    spans = own_number_at(branch.body, fixed_number(branch.selector), standalone=True)
    # Zero or several "N": which one is the count is not known.
    if len(spans) != 1:
        return None
    start, end = spans[0]
    return value[branch.start:start] + count + value[end:branch.end]


def _exact_form_shared(branch: IcuBranch, block: IcuBlock, locale: str) -> bool:
    """True when Flutter also shows the exact ``=N`` *branch* for counts other than N in *locale*.

    Same reading the plural check uses (``cldr_plurals.flutter_exact_spread``): French ``=1`` is shown for 0 and
    Russian ``=1`` for 21 unless a keyword or ``=0`` form takes those counts. An unreadable locale counts as shared,
    the safe side: the text is then left for a person.
    """
    selectors = tuple(b.selector for b in block.branches)
    return branch.selector in cldr_plurals.flutter_exact_spread(locale, selectors) or not locale


def _zero_from_other(value: str, block: IcuBlock, branch: IcuBranch, other: IcuBranch, locale: str) -> Edit | None:
    """The edit adding ``=0{<other>}`` before a ``=1`` form Flutter shows for 0, or None when that would be wrong.

    Why: gen-l10n compiles ``=1`` into ``one``, which French and Portuguese
    also use for 0, so "=1{Unread message}" was shown for none. A text with no
    digit cannot become ``one{{n} ...}``, but naming 0 makes the app choose
    exactly as English does. Only for ``=1`` in a language whose ``one`` is 0
    and 1 (the plural check allows that added ``=0``, ``icu._selectors``);
    Russian 21 needs real words, so it is left to a translation.
    """
    named = {b.selector for b in block.branches}
    # A block that already names 0 (either spelling), or another selector, is not this case.
    if branch.selector != "=1" or named & {"=0", "zero"} or not cldr_plurals.flutter_zero_one(locale):
        return None
    at = _selector_start(value, block, "=1")
    return Edit(at, at, f"=0{{{value[other.start:other.end]}}} ")


def _count_token(block: IcuBlock, other: IcuBranch | None, profile: str) -> str:
    """The count placeholder in the value's own syntax: "#" or "{argument}".

    Taken from the value's ``other`` text, so the added form writes the count
    the way the rest of the block does (and the "#" count check agrees); an
    ``other`` that writes neither gets "#" where the format has it (ICU
    MessageFormat), else "{argument}".
    """
    head = re.compile(r"\{\s*" + re.escape(block.argument) + r"\s*\}")
    if other is not None:
        for item in other.body.items:
            # The other text's own count, at its level: that is the syntax to follow.
            if isinstance(item, Span) and item.kind == "icu_pound":
                return "#"
            if isinstance(item, Span) and not isinstance(item, IcuBlock) and head.fullmatch(item.text):
                return item.text
    return "#" if "icu_pound" in get_profile(profile).kinds else "{" + block.argument + "}"


def _one_is_one(locale: str) -> bool:
    """True when the language's ``one`` category holds the count 1, by every table the hub has.

    The ``one`` form built from a ``=1`` text is right only then: ``one`` is
    then exactly the counts written with the same words as 1. Unsure (a
    language the tables lack, or tables that disagree, such as Vietnamese,
    whose ``one`` intl leaves out) is refused.
    """
    cats = cldr_plurals.categories(locale)
    # No "one" in the language, or a language the table does not know: nothing to build.
    if not cats or "one" not in cats:
        return False
    cover = cldr_plurals.CARDINAL_COVER.get(locale) or cldr_plurals.CARDINAL_COVER.get(locale.replace("_", "-").split("-")[0])
    # A cover table that lists "one" without 1 says the form is not 1's.
    if cover and "one" in cover and 1 not in cover["one"]:
        return False
    return cldr_plurals.flutter_category(locale, 1) == "one"


def _one_from_exact(value: str, block: IcuBlock, other: IcuBranch, missing: Sequence[str],
                    ctx: ValidateContext) -> dict[str, str]:
    """``{"one": body}`` built from the block's ``=1`` text for a non-ARB plural, or ``{}``.

    Owner-approved feature: outside ARB, ``=1`` and ``one`` are separate
    forms (ICU picks ``=1`` for 1 only), so a language whose ``one`` also
    serves other counts (Russian 21, 31; French 0) needs ``one`` beside
    ``=1``. Its text is the ``=1`` text with its one standalone digit 1 as
    the count, in the format's syntax (``_count_token``). Built only when
    every condition makes it right: a cardinal plural (never an ordinal),
    ``one`` missing, the language's ``one`` holding 1 (``_one_is_one``),
    and the ``=1`` text writing 1 once in digits on its own
    (``_keyword_from_exact``). Otherwise ``{}``: the block is left as it is
    and stays listed (``PLURAL_NEEDS_WORDS``), unless ``other`` has no words.
    ARB never gets here: there ``=1`` already is the ``one`` argument.
    """
    # Only a cardinal plural that lacks "one" can take it.
    if block.icu_type != "plural" or "one" not in missing or not _one_is_one(ctx.locale):
        return {}
    exact = next((b for b in block.branches if b.selector == "=1"), None)
    # No "=1" text to build from.
    if exact is None:
        return {}
    body = _keyword_from_exact(value, exact, _count_token(block, other, ctx.profile))
    return {"one": body} if body is not None else {}


def plural_fix(english: str, value: str, ctx: ValidateContext, *, keep_shared: bool = False) -> Fix:
    """Add the plural forms the language needs and the value lacks, only where the added text is safe.

    Fix (owner-approved hardening): every missing form used to be a copy of
    ``other`` and a spreading ``=N`` was replaced by ``other``'s text, marked
    for review. That built wrong text ("1 Elemente ausgewählt", French "1
    contacts" for 1) and took the row off Problems. Now only two texts are
    written, each right by construction:

    * a missing form copied from an ``other`` that has no words
      (``_wordless``: "#", "{n}"), which reads the same for every count;
    * in ARB, a spreading ``=N`` (``icu.exact_form_shared``) as its keyword
      with its own words and the count in place of its one digit ``N``
      (``_keyword_from_exact``), and likewise a ``zero``, ``one`` or ``two``
      form that writes its own number;
    * in ARB, a ``=1`` text with no digit to turn into the count ("Unread
      message"), shown for 0 and 1 only (French, Portuguese), gets an added
      ``=0`` that copies ``other``: the ``=1`` words stay for 1, and 0 reads
      what English shows for 0 (``_zero_from_other``);
    * outside ARB, a missing ``one`` built the same way from the block's
      ``=1`` text, where the language's ``one`` holds 1 (``_one_from_exact``).

    Anything else raises ``NoFix(PLURAL_NEEDS_WORDS)``: the value is not
    changed and stays listed on Problems, whose plural row says to write the
    form with Edit or translate the text again. All or nothing on purpose: a
    value with one safe edit and one unsafe one would still fail its checks
    (``engine.revalidate`` refuses it as still broken), so the safe half
    alone is never offered. Each added form goes just
    before ``other``, in CLDR order (zero, one, two, few, many), followed by
    one space. Always marked for review.

    *keep_shared*: the owner accepted ``icu.exact_form_shared`` for exactly
    this value ("It's Fine"), so no form is rewritten for it; only missing
    forms are looked at.
    """
    _, tr_parsed = _parse_pair(english, value, ctx)
    edits: list[Edit] = []
    flutter = ctx.profile in FLUTTER_PROFILES
    # ARB: the "=N" forms Flutter also shows for other counts (icu.exact_form_shared), by their full branch
    # path from the check itself, so the repair replaces exactly what it reports. Fix (review): matching on
    # the last step alone also swapped an unflagged block with the same argument and selector elsewhere in
    # the text (a selectordinal "=1", say).
    # Fix: forms the owner kept on purpose were still rewritten. An acceptance covers the check on this whole
    # value, so with it nothing is swapped.
    shared = {f.branch: outside_case(f) for f in exact_spread(tr_parsed, ctx.locale)} \
        if flutter and not keep_shared else {}
    for block, path in _blocks_at(tr_parsed.items, ()):
        # Select blocks have keys, not plural forms.
        if block.icu_type == "select":
            continue
        other = next((b for b in block.branches if b.selector == "other"), None)
        # An "=N" form shown for other counts becomes its keyword. Only a cardinal plural: the check never
        # flags a selectordinal.
        swap = [b for b in block.branches if (*path, f"{block.argument}:{b.selector}") in shared] \
            if other and block.icu_type == "plural" else []
        # "=N" forms left in place because an added "=0" cured them.
        kept: set[str] = set()
        for branch in swap:
            keyword = not branch.selector.startswith("=")
            # A keyword form beside a count the message already writes must lose its digit, not gain a second
            # count: which words remain right is a person's call.
            if keyword and shared[(*path, f"{block.argument}:{branch.selector}")]:
                raise NoFix(PLURAL_NEEDS_WORDS)
            body = _keyword_from_exact(value, branch, "{" + block.argument + "}")
            # No digit "N" to turn into the count: replacing the form with "other" gave wrong words. Where only 0 is
            # the extra count, naming 0 separately keeps every written word and is right by construction.
            if body is None:
                zero = _zero_from_other(value, block, branch, other, ctx.locale) \
                    if not shared[(*path, f"{block.argument}:{branch.selector}")] else None
                if zero is None:
                    raise NoFix(PLURAL_NEEDS_WORDS)
                edits.append(zero)
                # The "=1" form stays as written: it is not swapped, and 0 now counts as named.
                kept.add(branch.selector)
                continue
            # A keyword form keeps its selector: only its body changes.
            if keyword:
                edits.append(Edit(branch.start, branch.end, body))
                continue
            at = _selector_start(value, block, branch.selector)
            name = cldr_plurals.FLUTTER_TWINS[branch.selector]
            edits.append(Edit(at, branch.end + 1, f"{name}{{{body}}}"))
        swapped = [b for b in swap if b.selector not in kept]
        selectors = [b.selector for b in block.branches if b not in swapped]
        selectors += [cldr_plurals.FLUTTER_TWINS.get(b.selector, b.selector) for b in swapped]
        # The added "=0" covers the count 0, so no keyword is owed for it.
        if kept:
            selectors.append("=0")
        explicit = frozenset(int(s[1:]) for s in selectors if s.startswith("="))
        # ARB: adding the keyword twin of an "=N" form would override that form.
        required = cldr_plurals.required(ctx.locale, explicit, ordinal=block.icu_type == "selectordinal",
                                         flutter=ctx.profile in FLUTTER_PROFILES)
        # Unknown language: nothing is required, so nothing is added.
        if required is None:
            continue
        missing = [c for c in cldr_plurals.ORDER if c in required and c not in selectors]
        if not missing:
            continue
        # Fix (review): a block without "other" raised StopIteration out of the repair; it has nothing to copy.
        if other is None:
            raise NoFix(NO_SAFE_FIX)
        built = _one_from_exact(value, block, other, missing, ctx) if not flutter else {}
        # A copy of "other" is right for another category only when "other" has no words to inflect.
        if any(c not in built for c in missing) and not _wordless(other.body):
            raise NoFix(PLURAL_NEEDS_WORDS)
        body = value[other.start:other.end]
        at = _selector_start(value, block, "other")
        edits.append(Edit(at, at, "".join(f"{c}{{{built.get(c, body)}}} " for c in missing)))
    if not edits:
        raise NoFix(NO_SAFE_FIX)
    return apply_edits(value, edits, PLURAL_FORM, needs_review=True)


def restore_singular_fix(previous: str, value: str, profile: str, locale: str, english: str | None = None) -> Fix:
    """*value* with the singular wording *previous* held, put back where an engine write dropped it.

    Fix (bug: contacts plural_singular_text_dropped_by_redo): a redo swapped
    ARB ``=1{1 autre enregistrement}`` for ``one`` asked from English
    ``other``, so ``one`` read like ``other`` and the only singular words
    were gone. Plural Fix never saw it: the new value passes every check, so
    no row exists to repair. The old value is the evidence (the run's
    backup); ``singular_guard.lost_pairs`` finds the pairs, the same reader
    the write guard uses.

    The form comes back as the pair's keyword (``one``) with the old
    words: an old ``=1`` text becomes its keyword form with the count in
    place of its one digit (``_keyword_from_exact``), an old keyword text is
    copied as it was. Raises ``NoFix(NO_SAFE_FIX)`` when nothing was lost,
    and ``NoFix(PLURAL_NEEDS_WORDS)`` when an old ``=N`` text writes no
    single digit to turn into the count ("Un fichier") and the target is the
    keyword form, or an exact ``=N`` form Flutter also shows for other counts
    (``_exact_form_shared``): which words stay right for those counts is a
    person's call. An exact form shown for its own count alone takes the old
    no-digit text word for word. All
    or nothing, like ``plural_fix``. Always marked for review.
    """
    # Late import: hub.write imports the repair engine's package through commit, so a top-level one is circular.
    from hub.write import singular_guard  # noqa: PLC0415

    lost = singular_guard.lost_pairs(previous, value, profile, locale, english)
    if not lost:
        raise NoFix(NO_SAFE_FIX)
    edits: list[Edit] = []
    for _ident, old_block, new_block, exact, name in lost:
        old_form = singular_guard.own_branch(old_block, exact, name)
        other = next((b for b in new_block.branches if b.selector == "other"), None)
        # Rewrite the keyword form when the value has it, else the exact form (the guard saw either).
        target = next((b for b in new_block.branches if b.selector == name),
                      next((b for b in new_block.branches if b.selector == exact), None))
        if old_form is None or target is None or other is None:
            raise NoFix(NO_SAFE_FIX)
        if old_form.selector.startswith("="):
            body = _keyword_from_exact(previous, old_form, _count_token(new_block, other, profile))
            if body is None:
                # No digit to turn into the count. Written into the keyword (``one``) form the text would also show
                # for every other count of that category (French 0, Russian 21), where "Un dossier" is wrong, so a
                # person writes words that fit them. Written into an exact "=N" form that Flutter shows for its own
                # count alone, the text is right as it stands: restored word for word.
                if target.selector.startswith("=") and not _exact_form_shared(target, new_block, locale):
                    body = previous[old_form.start:old_form.end]
                else:
                    raise NoFix(PLURAL_NEEDS_WORDS)
        else:
            # An old keyword text already writes the count the way its value does.
            body = previous[old_form.start:old_form.end]
        edits.append(Edit(target.start, target.end, body))
    return apply_edits(value, edits, SINGULAR_FORM, needs_review=True)


def line_break_fix(english: str, value: str) -> Fix:
    """Each typed backslash-n of *value* made a real line break (``restore_line_break``).

    Fix for a consumer report: 372 stored ARB values held "\\n" typed as two
    characters, which the app shows as text. Mechanical only under the same
    rule the answer parser uses (``prompts.builder._real_line_breaks``): the
    English has real line breaks and no typed one, the value has no real
    line break, and the typed ones number exactly the English breaks, so each
    stands for one English break. Any other mix has no safe fix.
    """
    breaks = english.count("\n")
    typed = [m.span() for m in TYPED_NEWLINE.finditer(value)]
    # One typed escape per English break, nothing real beside them, English with no escape of its own.
    if not breaks or len(typed) != breaks or "\n" in value or typed_newline_count(english):
        raise NoFix(NO_SAFE_FIX)
    edits = [Edit(start, end, "\n") for start, end in typed]
    return apply_edits(value, edits, LINE_BREAK, needs_review=False)


# A [[x]] or [[/x]] token as MT tends to damage it: spaces inside the brackets or around the slash.
# The strict form (no spaces) is what the span parser reads; this loose one finds both.
_LOOSE_TOKEN = re.compile(r"\[\[\s*(/?)\s*([A-Za-z0-9]+)\s*\]\]")
# The span kinds of a strict [[x]] token.
_TOKEN_KINDS = frozenset({"markup_open", "markup_close"})


def markup_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """Repair the order or spacing of the [[x]] tokens of an ``html_tm`` value (``restore_markup_token``, ``reorder_markup_pair``).

    Only two damages are mechanical, and only when the value holds exactly
    the English tokens (same names, same number of each):

    * a token written with spaces ("[[ a ]]", "[[/ a]]") is put back in its
      exact form;
    * a space the English had beside a token that the value dropped
      (``markup.spacing``: "guide[[a]]link") is put back, one space each,
      never doubled (ported from saropa.com ``_restore_ph_spacing``);
    * a pair whose close stands before its open is swapped back, only for a
      name that is a single pair in English (two pairs of one name leave
      "which close belongs to which open" open). Marked for review: the
      words between the two tokens stay where they are.

    A token lost, added or renamed needs new words around it, so no rule can
    fix it, and so is an order no single swap settles: ``repair.skip.markup_tokens`` says so on the row. English with no
    token is not this problem and gets the general reason.
    """
    en_parsed, _ = _parse_pair(english, value, ctx)
    want = Counter(s.text for s in en_parsed.items if isinstance(s, Span) and s.kind in _TOKEN_KINDS)
    # Not a [[x]] problem at all (a tag, a link): this repair has nothing to say about it.
    if not want:
        raise NoFix(NO_SAFE_FIX)
    # Every token the way the value writes it, in order: (start, end, exact form, name, is_close).
    found = [(m.start(), m.end(), f"[[{m.group(1)}{m.group(2)}]]", m.group(2), bool(m.group(1)))
             for m in _LOOSE_TOKEN.finditer(value)]
    # The value must hold the English tokens exactly: any lost, extra or renamed token needs a new translation.
    if Counter(exact for _s, _e, exact, _n, _c in found) != want:
        raise NoFix(MARKUP_TOKENS)
    texts = [exact for _s, _e, exact, _n, _c in found]
    swapped = False
    # Names English writes as one open and one close: only those can be put back in order without guessing.
    for name in {n for _s, _e, _x, n, _c in found}:
        opens = [i for i, t in enumerate(found) if t[3] == name and not t[4]]
        closes = [i for i, t in enumerate(found) if t[3] == name and t[4]]
        if len(opens) == 1 and len(closes) == 1 and closes[0] < opens[0]:
            texts[opens[0]], texts[closes[0]] = texts[closes[0]], texts[opens[0]]
            swapped = True
    edits = [Edit(start, end, new) for (start, end, _x, _n, _c), new in zip(found, texts) if value[start:end] != new]
    # Spaces the English had beside a token and the value dropped (machine translation): put back, one space each,
    # never doubled and never added where the English had none. Zero-width insertions at token borders, so they
    # never overlap the token edits above.
    # The tokens are read in their repaired form (spaced and swapped ones too), so one repair settles both defects.
    edits += [Edit(pos, pos, " ") for pos in parity.dropped_flank_spaces(
        english, value, ctx.locale, [(s, e, new) for (s, e, _x, _n, _c), new in zip(found, texts)])]
    if not edits:
        # Exact tokens that still cross or nest wrongly (two pairs of one name): no rule says which close goes where.
        if any(f.check_id == "parity.pair_order" for f in validate(english, value, ctx)):
            raise NoFix(MARKUP_TOKENS)
        # Tokens are already exact and in place: the problem is elsewhere in the text.
        raise NoFix(NO_SAFE_FIX)
    fix = apply_edits(value, edits, MARKUP_ORDER if swapped else MARKUP_SPACING, needs_review=swapped)
    # A swap that leaves another pair crossed, or any other hard finding: the row has no safe rule fix.
    if any(f.severity == HARD for f in validate(english, fix.after, ctx)):
        raise NoFix(MARKUP_TOKENS)
    return fix


# Brackets an echo may be written in ("X (X)"), opener to closer.
_BRACKETS = {"(": ")", "[": "]", "（": "）"}


def collapse_repeat(value: str, locale: str, *, english: str = "", profile: str = "generic",
                    dnt_terms: Sequence[str] = (), project: str | None = None) -> str | None:
    """*value* with a looped word or phrase said once ("X: X" and "X X X" -> "X"), or None when there is no loop.

    The loop is found by the checks' own readers (``loops.run_span``,
    ``garble.echo_span``). The result is only a suggestion: the caller
    validates it, and a person writes it ("Él/Él" for "He/Him" collapses to
    "Él", which is wrong).
    """
    span = loops.run_span(english, value)
    if span is None:
        # The echo check reads spans as line ends; blanking them in place keeps the offsets of the value.
        try:
            parsed = parse(value, profile, tuple(dnt_terms), project=project)
        except SpanParseError:
            return None
        chars = list(value)
        for item in parsed.items:
            # The check leaves plural and select messages alone, so there is no echo to remove in one.
            if isinstance(item, IcuBlock):
                return None
            if isinstance(item, Span) and item.kind not in ("lead_ws", "trail_ws"):
                chars[item.start:item.end] = "\n" * (item.end - item.start)
        span = garble.echo_span(english, "".join(chars), locale, english)
    if span is None:
        return None
    _start, first_end, last_end = span
    removed, tail = value[first_end:last_end], value[last_end:]
    # A bracket opened in the removed part loses its closer too; a closer of a bracket opened
    # before the removed part stays ("(X) X" -> "(X)").
    open_closers: list[str] = []
    kept = ""
    for ch in removed:
        if ch in _BRACKETS:
            open_closers.append(_BRACKETS[ch])
        elif ch in _BRACKETS.values():
            if open_closers and open_closers[-1] == ch:
                open_closers.pop()
            else:
                kept += ch
    for closer in reversed(open_closers):
        if tail.startswith(closer):
            tail = tail[1:]
    return value[:first_end] + kept + tail


# A text with the repeat taken out must keep at least this share of the English's word count to stand as a whole
# translation: "Gesundheit Gesundheit Gesundheit" for a four-word label loses most of its meaning with the repeat.
_REPEAT_MIN_WORD_SHARE = 0.5


# Unspaced scripts say the same in far fewer letters than English (a CJK character is a syllable or a word):
# the letter share against the English is scaled down by this factor.
_UNSPACED_LETTER_RATIO = 0.4


def _letters(text: str) -> int:
    """The number of letters (any script) in *text*; spaces, digits and punctuation do not count."""
    return sum(1 for c in text if c.isalpha())


def _whole_without_repeat(english: str, collapsed: str, ctx: ValidateContext) -> bool:
    """True when *collapsed* (a looped value said once) can stand as the translation by itself.

    Why: collapsing is only a repair when nothing else was lost. A text that was only the loop, for English of
    several words, leaves one word of a sentence; that needs a new translation, not a rule. Judged by letters, by
    word share against the English, and by the validator: any loop or length finding left means the text is still
    a runaway one.
    """
    if not any(c.isalpha() for c in collapsed):
        return False
    # Fix: str.split() counts a whole Japanese, Chinese or Thai sentence as one word, so a good collapse was
    # refused as repeat_incomplete. Unspaced languages are measured in letters (ignoring spaces and marks).
    if is_unspaced(ctx.locale):
        en_size, size = _letters(english), _letters(collapsed)
        # A letter count is not a word count: English words average ~5 letters, so the share is judged on
        # letters against the English letters, and a one-word English never fails it.
        if len(english.split()) > 1 and size < en_size * _REPEAT_MIN_WORD_SHARE * _UNSPACED_LETTER_RATIO:
            return False
    else:
        en_words, words = len(english.split()), len(collapsed.split())
        if en_words > 1 and words < en_words * _REPEAT_MIN_WORD_SHARE:
            return False
    # No loop or length finding may remain (hard or soft): a repeat that is still there is not removed.
    return not any(f.check_id.startswith(("loop.", "length.")) for f in validate(english, collapsed, ctx))


def repeat_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """Say a repeated word or phrase once (``collapse_repeat``), only when what is left is a whole translation.

    The loop is the one the checks found (``collapse_repeat``). A back-to-back repeat ("X: X", "X X X") goes; the
    rest of the text stays as written. When the text without the repeat is not a whole translation (it was mostly
    the loop, or the answer runs on past it), no rule can mend it: ``repair.skip.repeat_incomplete`` says so, and
    the row's own Revert This Text to English is the fix.
    """
    collapsed = collapse_repeat(value, ctx.locale, english=english, profile=ctx.profile, dnt_terms=ctx.dnt_terms,
                              project=ctx.project)
    # No loop the readers can find (a runaway answer with no repeat), or nothing to remove.
    if collapsed is None or collapsed == value or not _whole_without_repeat(english, collapsed, ctx):
        raise NoFix(REPEAT_INCOMPLETE)
    # The removed part is what the value has beyond the text both share at its ends: marked on the old side.
    head = 0
    while head < len(collapsed) and value[head] == collapsed[head]:
        head += 1
    tail = 0
    while tail < len(collapsed) - head and value[len(value) - 1 - tail] == collapsed[len(collapsed) - 1 - tail]:
        tail += 1
    fix = apply_edits(value, [Edit(head, len(value) - tail, "")], REPEAT_COLLAPSE, needs_review=False)
    # A bracket closer dropped with its opener is a second, separate removal: the ends no longer line up, so the
    # collapsed text itself is the fix, with nothing marked, rather than a mark on the wrong characters.
    return fix if fix.after == collapsed else Fix(REPEAT_COLLAPSE, collapsed, (), (), False)


def edge_space_fix(english: str, value: str, locale: str = "") -> Fix:
    """*value* with the English leading and trailing whitespace (``restore_edge_space``).

    Why: a joiner such as " and " stored as "e" glues the words around it
    ("XeY") and nothing repaired it, so it stayed blocking the commit check.
    Mechanical: no word changes, only the space at the two ends, which the
    check requires byte for byte. A language that writes no space keeps an end
    it rightly dropped: a row flagged for the other end reaches this, and
    copying both ends put the space back.
    """
    core = value.strip()
    # English that is only space (a sentence joiner " ") is the whole text; an empty value takes it as it is.
    if not english.strip():
        after = english
    elif not core:
        # Words are missing altogether: that is a translation's job, not spacing.
        raise NoFix(NO_SAFE_FIX)
    else:
        lead = english[:len(english) - len(english.lstrip())]
        trail = english[len(english.rstrip()):]
        # The check's own rule (parity._unspaced_edge): an end with no space, beside a character of the
        # language's own script or punctuation, is right in Japanese, Chinese and the other unspaced languages.
        if is_unspaced(locale):
            if not lead.strip(" ") and value == value.lstrip() and not core[0].isascii():
                lead = ""
            if not trail.strip(" ") and value == value.rstrip() and not core[-1].isascii():
                trail = ""
        after = lead + core + trail
    # Nothing to change means the finding is about something this cannot reach.
    if after == value:
        raise NoFix(NO_SAFE_FIX)
    head = len(value) - len(value.lstrip())
    edits = [Edit(0, len(value), after)] if not core else [
        Edit(0, head, after[:len(after) - len(after.lstrip())]),
        Edit(len(value.rstrip()), len(value), after[len(after.rstrip()):])]
    # Only the ends that differ are marked as changed.
    edits = [e for e in edits if value[e.start:e.end] != e.text]
    return apply_edits(value, edits, EDGE_SPACE, needs_review=False)


def control_token_fix(english: str, value: str) -> Fix:
    """*value* without the control tokens a model echoed into it (``remove_control_token``).

    A stored value that holds ``/no_think``, ``<|im_end|>``, ``<|endoftext|>`` or ``[INST]`` (``leak.think_token``)
    is a model's template text, never part of the translation. Mechanical: the tokens the English lacks are cut
    with the spaces touching them (``leaks.control_token_edits``, the same rule the engine path applies to a raw
    reply), nothing else changes. A think block is not a token: its text would stay, so it has no safe fix and
    the caller's re-validation refuses the result (STILL_BROKEN). No token to cut means no safe fix.
    """
    edits = [Edit(start, end, text) for start, end, text in control_token_edits(value, english)]
    if not edits:
        raise NoFix(NO_SAFE_FIX)
    return apply_edits(value, edits, CONTROL_TOKEN, needs_review=False)


def apply_edits(value: str, edits: Sequence[Edit], kind: str, *, needs_review: bool) -> Fix:
    """The value with *edits* applied, and the marks of what changed on each side.

    Edits must not overlap (each level and each block owns its own part of
    the text); overlapping edits mean the fix is not mechanical.
    """
    ordered = sorted(edits, key=lambda e: (e.start, e.end))
    for a, b in zip(ordered, ordered[1:]):
        # Two edits on the same characters cannot both be right.
        if b.start < a.end:
            raise NoFix(NO_SAFE_FIX)
    parts: list[str] = []
    before_marks: list[tuple[int, int]] = []
    after_marks: list[tuple[int, int]] = []
    pos = 0
    out_len = 0
    for edit in ordered:
        parts.append(value[pos:edit.start])
        out_len += edit.start - pos
        # A pure insertion marks nothing on the old side.
        if edit.end > edit.start:
            before_marks.append((edit.start, edit.end))
        # A pure deletion marks nothing on the new side.
        if edit.text:
            after_marks.append((out_len, out_len + len(edit.text)))
        parts.append(edit.text)
        out_len += len(edit.text)
        pos = edit.end
    parts.append(value[pos:])
    return Fix(kind, "".join(parts), tuple(before_marks), tuple(after_marks), needs_review)
