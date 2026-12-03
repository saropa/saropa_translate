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
  that form as a copy of its own ``other`` form (``add_plural_form``). The
  copy is always marked for review: the words may need another ending.

The caller re-validates every result (``engine.revalidate``) before it is
offered; these functions only build the candidate text.
"""
from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from hub.spans import IcuBlock, Parsed, Run, Span, SpanParseError, parse
from hub.spans.pairing import by_argument
from hub.spans.profiles import FLUTTER_PROFILES
from hub.validate import ValidateContext, cldr_plurals

from .kinds import PLACEHOLDER_SPANS

# repair.v1 kinds.
RENAME = "restore_placeholder_name"
LOST = "restore_lost_placeholder"
PLURAL_FORM = "add_plural_form"

# repair.v1 skip reasons (catalog keys in hub/l10n/locales/en/repair.json).
NO_SAFE_FIX = "repair.skip.no_safe_fix"
AMBIGUOUS_POSITION = "repair.skip.ambiguous_position"
AMBIGUOUS_NAME = "repair.skip.ambiguous_name"
STILL_BROKEN = "repair.skip.still_broken"
NOT_FOUND = "repair.skip.not_found"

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
        return (parse(english, ctx.profile, ctx.dnt_terms), parse(value, ctx.profile, ctx.dnt_terms))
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


def _selector_start(value: str, block: IcuBlock, selector: str) -> int:
    """Offset where the branch *selector* is written (before any space and its ``{``)."""
    branch = next(b for b in block.branches if b.selector == selector)
    i = branch.start - 1  # the branch's "{"
    # The ICU reader allows spacing between a selector and its brace.
    while i > 0 and value[i - 1].isspace():
        i -= 1
    return i - len(selector)


def plural_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """Add every plural form the language needs and the value lacks, copied from its ``other``.

    Each added form goes just before ``other``, in CLDR order (zero, one,
    two, few, many), followed by one space. Always marked for review.
    """
    _, tr_parsed = _parse_pair(english, value, ctx)
    edits: list[Edit] = []
    for block in _blocks(tr_parsed.items):
        # Select blocks have keys, not plural forms.
        if block.icu_type == "select":
            continue
        selectors = [b.selector for b in block.branches]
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
        other = next(b for b in block.branches if b.selector == "other")
        body = value[other.start:other.end]
        at = _selector_start(value, block, "other")
        edits.append(Edit(at, at, "".join(f"{c}{{{body}}} " for c in missing)))
    if not edits:
        raise NoFix(NO_SAFE_FIX)
    return apply_edits(value, edits, PLURAL_FORM, needs_review=True)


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
