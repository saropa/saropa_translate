"""Translation units: what part of a string goes to the model, and how code puts it back.

Code keeps everything that is frame, the model translates only text
(hub plan 3.7 item 2, 3.9):

* **Edge whitespace** (``lead_ws``, ``trail_ws``) is cut off before the
  prompt and put back around the answer. The model never sees it, so it
  cannot drop it.
* **ICU blocks** are never sent whole. A string becomes a tree: the top
  level, with each ICU block shown as one stand-in, and one unit per branch
  body (recursively for nested blocks). Selectors, argument names, braces
  and spacing are copied by code; the CLDR categories the target locale
  needs are added (from the English ``other`` body) and the ones it does
  not use are dropped, keeping explicit ``=N`` selectors (plan 3.7 item 3).
  A keyword asked for in place of an ARB ``=N`` (or English literal
  ``one{1 file}``) is sent the singular words with the count in place of
  the digit ("{n} file"), not the English ``other`` text.
* **Sentence split** (ladder step 4) cuts a long unit without ICU into
  sentences at whitespace after ``.``, ``!`` or ``?`` inside text runs; the
  whitespace between sentences is kept by code.

A unit with no word to translate (only spans, punctuation and spaces) needs
no model call: its "translation" is its own text.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from hub.spans import IcuBlock, IcuBranch, Parsed, Run, Span
from hub.spans.profiles import FLUTTER_PROFILES
from hub.validate import ValidateContext, cldr_plurals, ordinal_forms, parity
from hub.validate.findings import finding
from hub.validate.icu import names_own_number, own_number_at, pound_count, shows_number, written_names
from hub.validate.passthrough import ends_with_initial, is_invariant_term

# Split points for ladder step 4: whitespace after sentence-ending punctuation.
_SENTENCE_GAP = re.compile(r"(?<=[.!?])\s+")
# A word character in any script; a run without one has nothing to translate.
_WORD = re.compile(r"\w", re.UNICODE)
# CLDR category order, so added categories read in the usual order.
CLDR_ORDER = cldr_plurals.ORDER


@dataclass(frozen=True)
class Unit:
    """One piece of text the model translates.

    Fields:
        path: ``()`` for the top level, else one ``argument:selector`` entry
            per enclosing ICU branch (the C2 branch path form).
        items: the unit's items with edge whitespace removed.
        lead, trail: the edge whitespace code puts back.
        hint: context for a branch unit (which form it is, the other forms),
            in English, empty at the top level.
    """

    path: tuple[str, ...]
    items: tuple[Run | Span, ...]
    lead: str = ""
    trail: str = ""
    hint: str = ""

    @property
    def text(self) -> str:
        """The unit's source text without its edges."""
        return "".join(i.text for i in self.items)

    @property
    def needs_model(self) -> bool:
        """True when a text run holds a word the model must translate.

        A unit whose only word is one invariant token (an acronym, code or measurement such as
        "UAE", "A2", "111 m") is kept as written by code: the model would only echo it, and the echo
        parked as an English copy on every run.
        """
        words = [i.text for i in self.items if isinstance(i, Run) and _WORD.search(i.text)]
        return bool(words) and not (len(words) == 1 and is_invariant_term(words[0]))


@dataclass(frozen=True)
class Branch:
    """One branch of a rebuilt ICU block.

    Fields:
        selector: the selector in the translation.
        segment: the frame bytes before the body (spacing, selector, ``{``).
        level: the body's own level (its unit and nested blocks).
        added: True for a selector the English lacks: a CLDR category (body
            from ``other``) or a keyword asked for in place of an English
            ``=N`` (body from that ``=N`` text with the count, when it has
            one standalone digit; else from ``other``).
    """

    selector: str
    segment: str
    level: Level
    added: bool = False


@dataclass(frozen=True)
class Block:
    """An ICU block at one level and the branches its translation will have."""

    block: IcuBlock
    head: str
    branches: tuple[Branch, ...]
    tail: str


@dataclass(frozen=True)
class Level:
    """One level of the unit tree: its unit and the ICU blocks inside it."""

    unit: Unit
    blocks: tuple[Block, ...] = ()

    def units(self) -> list[Unit]:
        """Every unit of the tree, this level first, then branches in order."""
        out = [self.unit]
        for blk in self.blocks:
            for branch in blk.branches:
                out += branch.level.units()
        return out


def strip_edges(items: Sequence[Run | Span]) -> tuple[str, tuple[Run | Span, ...], str]:
    """(leading whitespace, inner items, trailing whitespace) of one level."""
    items = list(items)
    lead = trail = ""
    # The parser emits edge whitespace as lead_ws / trail_ws spans.
    if items and isinstance(items[0], Span) and items[0].kind == "lead_ws":
        lead = items.pop(0).text
    if items and isinstance(items[-1], Span) and items[-1].kind == "trail_ws":
        trail = items.pop().text
    # Fix (saropa.com _split_empty_edges): an empty [[a]][[/a]] pair at either edge carries no words; masked it
    # became two adjacent stand-ins the model dropped or merged, so the whole string parked. Code keeps it
    # around the answer, like the edge whitespace, so the model never sees it.
    front, items, back = _peel_empty_pairs(items)
    return lead + front, tuple(items), back + trail


def _is_blank(item: Run | Span) -> bool:
    """True for a text run of whitespace only (the gap between two empty pairs)."""
    return isinstance(item, Run) and not item.text.strip()


def _empty_pair_at(items: Sequence[Run | Span], i: int) -> bool:
    """True when items[i] opens a markup pair that items[i + 1] closes at once (no text between)."""
    if i + 1 >= len(items):
        return False
    a, b = items[i], items[i + 1]
    return (isinstance(a, Span) and isinstance(b, Span) and a.kind == "markup_open"
            and b.kind == "markup_close" and a.partner == b.id and b.partner == a.id)


def _peel_empty_pairs(items: list[Run | Span]) -> tuple[str, list[Run | Span], str]:
    """(text of empty pairs at the front, the items between, text of empty pairs at the back).

    Whitespace between and around the peeled pairs goes with them (old
    behavior: ``\\s*`` on both sides), so the core starts and ends at a real
    item. Nothing is peeled when the core would hold no word: a string of
    only empty pairs is handled as before (its ``needs_model`` is False).
    """
    start = 0
    # Front: pairs and the blanks between them; ``start`` ends after the last peeled pair and its blanks.
    i = 0
    while True:
        while i < len(items) and _is_blank(items[i]):
            i += 1
        if not _empty_pair_at(items, i):
            break
        i += 2
        start = i
    # Blanks after the last pair join the front too, so the core begins at its first real item.
    while start and start < len(items) and _is_blank(items[start]):
        start += 1
    end = len(items)
    j = len(items)
    while True:
        while j > start and _is_blank(items[j - 1]):
            j -= 1
        if not (j - 2 >= start and _empty_pair_at(items, j - 2)):
            break
        j -= 2
        end = j
    # Likewise before the first back pair.
    while end < len(items) and end > start and _is_blank(items[end - 1]):
        end -= 1
    core = items[start:end]
    front_ws = back_ws = ""
    # Whitespace inside the run next to a peeled pair belongs to the pair's side (text runs hold their own
    # spaces: "Hello " before a trailing pair), so the model gets bare words and code keeps the gap.
    if start and core and isinstance(core[0], Run):
        first = core[0]
        kept = first.text.lstrip()
        front_ws = first.text[:len(first.text) - len(kept)]
        core = [Run(kept, first.start + len(front_ws), first.end), *core[1:]] if kept else core[1:]
    if end < len(items) and core and isinstance(core[-1], Run):
        last = core[-1]
        kept = last.text.rstrip()
        back_ws = last.text[len(kept):]
        core = [*core[:-1], Run(kept, last.start, last.start + len(kept))] if kept else core[:-1]
    # Nothing at an edge, or nothing but empty pairs would be left for the model: keep the unit whole.
    if (start == 0 and end == len(items)) or not any(isinstance(c, Run) and _WORD.search(c.text) for c in core):
        return "", items, ""
    return ("".join(x.text for x in items[:start]) + front_ws, core,
            back_ws + "".join(x.text for x in items[end:]))


def plan(parsed: Parsed, locale: str, language: str | None = None) -> Level:
    """The unit tree of *parsed* for target *locale*; *language* is the project's name for it, used in hints."""
    return _level(parsed.items, (), "", locale, language, parsed.profile in FLUTTER_PROFILES)


def _level(items: Sequence[Run | Span], path: tuple[str, ...], hint: str, locale: str,
           language: str | None, flutter: bool, written: frozenset[str] = frozenset()) -> Level:
    """One level: its unit (edges cut) and a plan for each ICU block in it.

    *written* holds the placeholder names enclosing levels write; this
    level's own are added, so a block knows whether the message shows its
    count outside it (``_selectors``).
    """
    lead, inner, trail = strip_edges(items)
    unit = Unit(path, inner, lead, trail, hint)
    # The validator's own reading of "written outside", so request and check agree (one source of truth).
    written = written | written_names(inner)
    blocks = tuple(_block(i, path, locale, language, flutter, written) for i in inner if isinstance(i, IcuBlock))
    return Level(unit, blocks)


def _block(block: IcuBlock, path: tuple[str, ...], locale: str, language: str | None, flutter: bool,
           written: frozenset[str] = frozenset()) -> Block:
    """The branches *block* gets in *locale*, with their frame segments."""
    rel = block.start
    text = block.text
    first = block.branches[0]
    # The selector of the first branch starts the first segment; before it is the head.
    sel_at = text.rfind(first.selector, 0, first.start - rel)
    # Spacing before the first selector belongs to its segment, so a category
    # added in front of it gets the same spacing as every other branch.
    head = text[:sel_at].rstrip()
    sel_at = len(head)
    segments = []
    prev_end = None
    for br in block.branches:
        start = sel_at if prev_end is None else prev_end + 1 - rel
        segments.append(text[start:br.start - rel])
        prev_end = br.end
    tail = text[block.branches[-1].end + 1 - rel:]
    english = {b.selector: b for b in block.branches}
    others = ", ".join(b.selector for b in block.branches)
    out: list[Branch] = []
    wanted = _selectors(block, locale, flutter, outside=block.argument in written)
    source_other = english.get("other", block.branches[-1])
    for selector in wanted:
        sub = (*path, f"{block.argument}:{selector}")
        if selector in english:
            idx = block.branches.index(english[selector])
            items: tuple[Run | Span, ...] = english[selector].body.items
            # English "one{1 file}" asked for as it is would bring a literal "1" into a form this language also
            # shows for other counts (icu.exact_form_shared). Fix: it was asked from English "other" ("{n} files"),
            # so the model wrote plural wording under "one". Now the singular words go with the count in place of
            # the digit ("{n} file"); English "other" stays the fallback where no single digit can be replaced.
            literal = _literal_keyword(block, selector, wanted, locale, flutter, written)
            if literal:
                items = _singular_with_count(english[selector].body, selector, source_other.body,
                                             block.argument) or source_other.body.items
            # The locale goes in too: an ordinal hint names the written form.
            hint = _hint(block, selector, others, added=False, locale=locale, language=language)
            # The model must keep the form's own words and the count it was given, not the English digit.
            if literal and items is not source_other.body.items:
                hint += _with_count_hint(selector)
            # Fix (owner-approved hardening): an "=N" kept because the count is written outside the block was
            # asked for with the plain hint, so a model could write its own "1" into it ("(1 файл)"), which
            # the check (icu.exact_form_shared) then refused on every run. The request now says what the
            # check wants. Fix (review): the same for an English keyword that writes its own digit beside an
            # outside count ("{n} {n, plural, one{(1 file)} ...}" in French): the check flags it too, so its
            # first request now carries the rule as well, not only the retry.
            if _kept_spread(block, selector, locale, flutter, written, tuple(wanted)):
                hint += NUMBER_OUTSIDE_HINT
            out.append(Branch(selector, segments[idx], _level(items, sub, hint, locale, language, flutter, written)))
        else:
            # A keyword that stands in for an English "=N" (_selectors swapped "=1" for "one" because this
            # language shows it for other counts too). Fix: it was built from English "other" like a missing
            # category, so the singular "=1{1 other record}" was sent as "{count} other records" and the model
            # wrote plural wording under "one" (bugs: infra_translate_one_form_written_from_english_other).
            # Its source is now the "=N" text with the count in place of its one standalone digit.
            # Not when the message writes the count outside the block: a second count would be wrong there
            # (the repair refuses the same case), so that form keeps the older "other" source.
            exact = _swapped_exact(block, selector, wanted, flutter, written)
            items = _singular_with_count(exact.body, exact.selector, source_other.body, block.argument) \
                if exact is not None else None
            if items is not None:
                hint = _hint(block, selector, others, added=False, locale=locale, language=language)
                hint += _swapped_hint(exact.selector, selector, block, locale, language)
                level = _level(items, sub, hint, locale, language, flutter, written)
                out.append(Branch(selector, f" {selector}{{", level, True))
                continue
            # A category English lacks (or an "=N" with no single digit to replace): translated from English
            # "other" (plan 3.7 item 4).
            hint = _hint(block, selector, others, added=True, locale=locale, language=language)
            level = _level(source_other.body.items, sub, hint, locale, language, flutter, written)
            out.append(Branch(selector, f" {selector}{{", level, True))
    return Block(block, head, tuple(out), tail)


# Added to the hint of a "one" form asked for from singular English words with the count in place of
# the English digit (_singular_with_count), so the model keeps both.
SINGULAR_WITH_COUNT_HINT = (" The English text below is the singular wording with the number written as the"
                            " number element: keep the singular wording and the number element.")
# The same for a "zero" or "two" form: its words are those of 0 or 2, not singular (review: the singular wording
# was named for every keyword).
OWN_WORDS_WITH_COUNT_HINT = (" The English text below is the wording for {n} with the number written as the"
                             " number element: keep that wording and the number element.")


def form_number(selector: str) -> int | None:
    """The number a ``zero``/``one``/``two`` keyword or an ``=N`` selector names; None for any other selector.

    The one reading of "which number is this form" for every request path
    (the keep-the-words hint, the singular source's digit), so a keyword and
    its ``=N`` twin are always treated alike.
    """
    # An explicit "=N" names N itself; a keyword names its CLDR count (cldr_plurals.KEYWORD_COUNTS).
    if selector.startswith("=") and selector[1:].isdigit():
        return int(selector[1:])
    return cldr_plurals.KEYWORD_COUNTS.get(selector)


def _with_count_hint(selector: str) -> str:
    """The keep-the-words hint for form *selector* (keyword or ``=N``): singular for 1, the form's own number otherwise.

    Fix (review): the rule was keyed by the word "one" alone while the digit
    to replace was read from ``=N`` or the keyword in another place, so the
    two could disagree for an ``=1`` selector. Both read ``form_number`` now.
    """
    n = form_number(selector)
    # Only the forms of 1 are singular wording; "zero" and "two" (and =0, =2) name their own number.
    if n == 1:
        return SINGULAR_WITH_COUNT_HINT
    return OWN_WORDS_WITH_COUNT_HINT.format(n=n if n is not None else selector)


def _swapped_exact(block: IcuBlock, selector: str, wanted: list[str], flutter: bool,
                   written: frozenset[str]) -> IcuBranch | None:
    """The English ``=N`` branch keyword *selector* stands in for, when ``_selectors`` swapped it; else None.

    Fix (review): any added ``zero``, ``one`` or ``two`` beside an English
    ``=N`` was built from that ``=N`` text, also outside ARB (where ``=1``
    stays beside an added ``one``) and in selectordinal blocks. Only the
    ARB cardinal swap replaces the English ``=N``: there the keyword is
    the only form left for N, so N's own words belong in it.
    """
    # Only ARB cardinal plurals swap "=N" for its keyword (gen-l10n twins).
    if not (flutter and block.icu_type == "plural" and selector in cldr_plurals.KEYWORD_COUNTS):
        return None
    # The count written outside the block: a second count would be wrong in the form (the repair refuses it too).
    if block.argument in written:
        return None
    exact = f"={form_number(selector)}"
    # A "=N" still planned beside its keyword was not swapped, so the keyword is a plain added category.
    if exact in wanted:
        return None
    return next((b for b in block.branches if b.selector == exact), None)


def _swapped_hint(exact: str, selector: str, block: IcuBlock, locale: str, language: str | None) -> str:
    """Hint tail for a keyword asked for in place of an English ``=N`` form (``_selectors`` swap).

    Says why the form is not the English ``=N`` and which counts use it, so
    the model keeps singular words that agree with every one of them.
    """
    text = (f" The English writes this form as \"{exact}\"; in this language it is the \"{selector}\" form, also"
            f" shown for other numbers.")
    sample = cldr_plurals.examples(locale, selector, False) if locale else None
    # CLDR's integer samples are named where known (plan 3.7 item 3).
    if sample:
        text += f" In {language or _language(locale)} this form is used for numbers such as {sample}."
    return text + _with_count_hint(selector)


def _singular_with_count(body: Parsed, selector: str, other: Parsed, argument: str) -> tuple[Run | Span, ...] | None:
    """*body*'s items with its one standalone fixed number replaced by the count placeholder of *other*.

    English ``=1{1 other record}`` becomes ``{count} other record``: the
    singular words a ``one`` form needs, with the count it must write
    because the language shows it for other numbers too. A body that
    already writes the count is returned as it is. None when there is no
    single whole digit to replace ("one file", "1 of 1", "1st") or *other*
    has no plain count placeholder to borrow: the caller then falls back
    to English ``other``.
    """
    # Already writes the count ("=1{{n} file}"): its words are right as they are, if its frame matches "other".
    if shows_number(body, argument):
        return tuple(body.items) if _same_frame(body.items, other.items) else None
    count = _count_span(other, argument)
    if count is None:
        return None
    # The same reading of the form's number as its hint (form_number), so the digit replaced is the one hinted at.
    n = form_number(selector)
    # A selector that names no number has no digit to replace: the caller falls back to English "other".
    if n is None:
        return None
    spans = own_number_at(body, n, standalone=True)
    # Zero or several digits "N": which one is the count is not known.
    if len(spans) != 1:
        return None
    start, end = spans[0]
    out: list[Run | Span] = []
    for item in body.items:
        # Only the run holding the digit is split; every other item keeps its own identity.
        if isinstance(item, Run) and item.start <= start and end <= item.end:
            cut_at, cut_end = start - item.start, end - item.start
            # Empty runs are left out, as the parser does.
            if cut_at:
                out.append(Run(item.text[:cut_at], item.start, start))
            out.append(count)
            if cut_end < len(item.text):
                out.append(Run(item.text[cut_end:], end, item.end))
        else:
            out.append(item)
    # Fix (review): the answer is checked against English "other" (icu._compare_block pairs an added or
    # swapped keyword with it), so a "=1" text with other placeholders, tags, line breaks or edge spaces than
    # "other" failed that check on every run. Such a text keeps the older "other" source.
    return tuple(out) if _same_frame(out, other.items) else None


def _same_frame(items: Sequence[Run | Span], other: Sequence[Run | Span]) -> bool:
    """True when *items* pass the validator's parity comparison against English *other* (no finding at all).

    Fix (review): this compared its own sorted multiset of spans and line
    breaks, which is looser than what the answer meets: paired tags that nest
    otherwise, brand spellings and the frame of a nested block (its offset)
    passed here and then failed ``parity.pair_order``, ``parity.count`` or
    ``icu.skeleton`` on every run. The request now asks the same comparison
    the validator runs on this form's answer (``icu._compare_block`` pairs an
    added or swapped keyword with English ``other`` and calls
    ``parity.compare_level``), so one rule decides both (one source of truth).

    Fix (review): the ``#`` count is not part of that comparison, so
    ``=1{1 record} other{# of # records}`` asked for "# record", which then
    failed ``icu.hash_count`` on every run. It is counted as the validator
    counts it (``icu.pound_count``).
    """
    # Any other number of "#" than "other" has is refused by the validator, whatever else matches.
    if pound_count(items) != pound_count(other):
        return False
    return not parity.compare_level(other, items, _FRAME_CONTEXT, (), _nested_frames)


# The context the frame comparison runs under: no parity exception (a key that has one only loosens the count, so
# a stricter frame here only falls back to "other", never asks for a form the check refuses).
_FRAME_CONTEXT = ValidateContext(locale="", profile="")


def _nested_frames(en_blocks: Sequence[IcuBlock], tr_blocks: Sequence[IcuBlock], _ctx: ValidateContext,
                   path: tuple[str, ...]) -> list:
    """``icu.skeleton`` when the nested blocks of the two texts differ in number or frame; else nothing.

    The frame (argument, type, offset), as ``icu.compare_blocks`` pairs
    them: the forms inside a nested plural are planned and checked at their
    own level, against the target language's categories, which an English
    text cannot meet and is not asked to. A nested select keeps its keys in
    every language and its ``#`` still shows the outer plural's number, so
    its ``#`` counts per key must match too (``icu.hash_count``).
    """
    frame = sorted((b.argument, b.icu_type, b.offset) for b in en_blocks)
    # Same blocks by frame, in any order (block order is free, as in compare_blocks): nothing to report.
    if frame == sorted((b.argument, b.icu_type, b.offset) for b in tr_blocks):
        # A select with another number of "#" under some key would fail on every run, as at the top of the form.
        if _select_pounds(en_blocks) == _select_pounds(tr_blocks):
            return []
    return [finding("icu.skeleton", "nested blocks differ", span_kind="icu", branch=path)]


def _select_pounds(blocks: Sequence[IcuBlock]) -> list:
    """The ``#`` count under every key of each select in *blocks*, selects inside selects included.

    Sorted, so block and key order do not matter (both are free). Nested
    plurals are left out: their ``#`` is their own number, checked at their
    own level.
    """
    return sorted(
        (block.argument, sorted(
            (branch.selector, pound_count(branch.body.items),
             _select_pounds([i for i in branch.body.items if isinstance(i, IcuBlock)]))
            for branch in block.branches))
        for block in blocks if block.icu_type == "select")


def _count_span(other: Parsed, argument: str) -> Span | None:
    """The plain ``{argument}`` placeholder (or ``#``) span in English *other*, borrowed for a singular unit.

    Borrowed, not made: the encoder and the unit checks know it by its span
    id, and the same span already stands for the count in the ``other`` unit.
    """
    head = re.compile(r"\{\s*" + re.escape(argument) + r"\s*\}")
    for item in other.items:
        # Nested blocks are not the count itself.
        if isinstance(item, IcuBlock) or not isinstance(item, Span):
            continue
        if item.kind == "icu_pound" or head.fullmatch(item.text):
            return item
    return None


def _literal_keyword(block: IcuBlock, selector: str, wanted: list[str], locale: str, flutter: bool,
                     written: frozenset[str]) -> bool:
    """True when English keyword form *selector* names its own number and *locale* shows it for other counts too."""
    # Only an ARB cardinal keyword form of a known language can spread this way.
    if not (flutter and locale and block.icu_type == "plural" and selector in cldr_plurals.KEYWORD_COUNTS):
        return False
    # A count written outside the block is not repeated inside it.
    if block.argument in written or selector not in cldr_plurals.flutter_keyword_spread(locale, tuple(wanted)):
        return False
    bodies = {b.selector: b.body for b in block.branches}
    # "other" must write the count, or asking from it gains nothing.
    return ("other" in bodies and shows_number(bodies["other"], block.argument)
            and names_own_number(bodies[selector], selector, block.argument))


def _kept_spread(block: IcuBlock, selector: str, locale: str, flutter: bool, written: frozenset[str],
                 wanted: tuple[str, ...] = ()) -> bool:
    """True for an ARB ``=N`` (or keyword with its own digit) asked for as it is although Flutter shows it for other counts too.

    That is the number-outside case of ``_selectors``: the message writes
    the count outside the block, so the form's text must hold only words.
    The check flags any digit ``N`` written there (``icu.exact_spread``), so
    the request names that rule (``NUMBER_OUTSIDE_HINT``). A ``zero``,
    ``one`` or ``two`` form is flagged only when its text writes its own
    digit, so only an English keyword text that does is given the rule;
    *wanted* is the planned selectors, which decide where a keyword spreads.
    """
    # Only an ARB cardinal form can be shown for other counts (gen-l10n's twins).
    if not (flutter and locale and block.icu_type == "plural"):
        return False
    if block.argument not in written:
        return False
    # Fix (review): a keyword ("one{(1 file)}") beside an outside count was asked without the rule, though the
    # check flags its digit, so the first answer failed and only the retry named it.
    if selector in cldr_plurals.KEYWORD_COUNTS:
        body = next((b.body for b in block.branches if b.selector == selector), None)
        return (body is not None and selector in cldr_plurals.flutter_keyword_spread(locale, wanted)
                and bool(own_number_at(body, form_number(selector))))
    if not selector.startswith("="):
        return False
    # Fix (review): the English selectors without a keyword twin of an "=N" ("=1" with "one"), as
    # _selectors plans them; with the twin, "=1" looked exact and its hint was left out.
    english = [b.selector for b in block.branches]
    twins = {name for exact, name in cldr_plurals.FLUTTER_TWINS.items() if exact in english}
    planned = tuple(s for s in english if s not in twins)
    return selector in cldr_plurals.flutter_exact_spread(locale, planned)


# Added to the hint of an "=N" form kept as it is beside a count written outside the block (_kept_spread).
NUMBER_OUTSIDE_HINT = (" The number is written outside this form and this text is also shown for other numbers:"
                       " write only the words, with no number in digits or words.")


def _selectors(block: IcuBlock, locale: str, flutter: bool, outside: bool = False) -> list[str]:
    """Selectors of the translated block, in output order.

    *outside* is True when the message writes the block's count outside it
    ("{count} {count, plural, =1{file} other{files}}"): its forms are only
    the words beside the number, so an ``=N`` form stays as English has it.
    """
    english = [b.selector for b in block.branches]
    # ARB: an English block that itself holds "=1" and "one" is not copied into
    # the translation; the "=N" half is frame and stays, the keyword goes.
    if flutter and block.icu_type == "plural":
        twins = {name for exact, name in cldr_plurals.FLUTTER_TWINS.items() if exact in english}
        english = [s for s in english if s not in twins]
        # ARB: an "=N" that Flutter would also show for other counts of this language (Russian "=1": 21, 31;
        # French "=1": 0) is asked for as its keyword instead, written from English "other" with the number
        # (icu.exact_form_shared), so the text reads right for every count it is shown for.
        # Not when the number is written outside the block: the "=N" word then agrees with every count of
        # its category, and the check does not flag it either.
        spread = cldr_plurals.flutter_exact_spread(locale, tuple(english)) if locale else {}
        if outside:
            # Guard (same as the check, icu.exact_spread): an English "=N" text that writes its own fixed
            # digits ("=1{(1 file)}") would carry them into the translation, where Flutter shows them for
            # other counts too; that one is still asked for as its keyword. Every other "=N" stays.
            bodies = {b.selector: b.body for b in block.branches}
            spread = {s: c for s, c in spread.items() if own_number_at(bodies[s], int(s[1:]))}
        english = [cldr_plurals.FLUTTER_TWINS[s] if s in spread else s for s in english]
    # Select keys are frame: every one is kept, none added (plan 3.7 item 6).
    if block.icu_type == "select":
        return english
    ordinal = block.icu_type == "selectordinal"
    cats = cldr_plurals.categories(locale, ordinal)
    # Unknown locale: the table cannot say which forms exist; keep English's.
    if cats is None:
        return english
    explicit = frozenset(int(s[1:]) for s in english if s.startswith("=") and s[1:].isdigit())
    required = cldr_plurals.required(locale, explicit, ordinal, flutter) or frozenset()
    # Explicit selectors stay; named ones the locale does not use go ("one" in Japanese).
    kept = [s for s in english if s.startswith("=") or s in cats or s == "other"]
    added = [c for c in CLDR_ORDER if c in required and c not in kept and c != "other"]
    # Added categories go just before "other", where a reader expects them.
    if "other" in kept:
        at = kept.index("other")
        return kept[:at] + added + kept[at:]
    return kept + added


def _hint(block: IcuBlock, selector: str, others: str, *, added: bool, locale: str = "",
          language: str | None = None) -> str:
    """English context for a branch unit: which form it is, which counts use it, which forms exist, and how
    an ordinal is written."""
    kind = {"plural": "plural", "selectordinal": "ordinal", "select": "choice"}[block.icu_type]
    if added:
        text = (f"This is the \"{selector}\" {kind} form for {block.argument}, which the English lacks; "
                f"it is written from the English \"other\" form.")
        # Plan 3.7 item 3: say which counts use the form, when CLDR's integer samples are known.
        sample = cldr_plurals.examples(locale, selector, block.icu_type == "selectordinal") if locale else None
        if sample:
            text += f" In {language or _language(locale)} this form is used for numbers such as {sample}."
        return f"{text} The English forms are: {others}.{_written_hint(block, selector, locale, language)}"
    return (f"This is the \"{selector}\" {kind} form for {block.argument}. The English forms are: {others}."
            f"{_written_hint(block, selector, locale, language)}")


def _written_hint(block: IcuBlock, selector: str, locale: str, language: str | None) -> str:
    """How the locale writes this ordinal ("1er"), or "" so the hint keeps its older wording.

    Empty for plural and select blocks, for ``=N`` selectors and for a locale
    ``ordinal_forms`` has no entry for.
    """
    if block.icu_type != "selectordinal":
        return ""
    entry = ordinal_forms.written(locale, selector)
    if entry is None:
        return ""
    usual, *variants = entry.forms
    text = (f" In {language or _language(locale)} the ordinal number in this form is written like "
            f"{ordinal_forms.shown(entry, usual)}")
    # Gender, plural and case forms are choices the sentence decides, so all are named.
    if variants:
        text += " (" + "; ".join(f"{v.variant}: {ordinal_forms.shown(entry, v)}" for v in variants) + ")"
    # Without this a model can type the sample digits instead of the string's number.
    return f"{text}. {entry.sample} only stands for the number: keep the string's own number element in its place."


def assemble(level: Level, answers: Mapping[tuple[str, ...], str]) -> str:
    """The translated string from one decoded answer per unit path.

    Each ICU block's original bytes in the top answer (the decoded stand-in)
    are replaced by the rebuilt translated block. A model that dropped the
    stand-in leaves no block to replace: the value then lacks the block and
    the validators report it, nothing is appended.
    """
    unit = level.unit
    text = answers[unit.path]
    for blk in level.blocks:
        bodies = [assemble(b.level, answers) for b in blk.branches]
        rebuilt = blk.head + "".join(f"{b.segment}{body}}}" for b, body in zip(blk.branches, bodies)) + blk.tail
        text = text.replace(blk.block.text, rebuilt)
    return unit.lead + text + unit.trail


@dataclass(frozen=True)
class Split:
    """A unit cut into lines or sentences (ladder step 4)."""

    parts: tuple[tuple[Run | Span, ...], ...]
    gaps: tuple[str, ...] = field(default_factory=tuple)

    def join(self, answers: Sequence[str]) -> str:
        """The parts' answers with the original whitespace between them."""
        out = [answers[0]]
        for gap, answer in zip(self.gaps, answers[1:]):
            out.append(gap + answer)
        return "".join(out)


def split_sentences(unit: Unit) -> Split | None:
    """*unit* cut at sentence gaps inside text runs, or None when it has one sentence or ICU.

    ICU units are already split by branch; a gap inside a span (a URL with
    ". ") is never a split point because only runs are searched.
    """
    if any(isinstance(i, IcuBlock) for i in unit.items):
        return None
    parts: list[list[Run | Span]] = [[]]
    gaps: list[str] = []
    for item in unit.items:
        if isinstance(item, Span):
            parts[-1].append(item)
            continue
        pos = 0
        for m in _SENTENCE_GAP.finditer(item.text):
            # Whitespace at the very end of a run before a span is not a gap
            # unless text follows; a split must leave words on both sides.
            if m.end() == len(item.text) and item is unit.items[-1]:
                continue
            # A lone initial ("A." in "A. E. Waite") stays attached to the name after it: cut here, the
            # model would get "A." alone and echo or invent text. Only the text before this gap in the
            # current sentence is read, so an initial at a run's start counts too.
            if ends_with_initial(item.text[pos:m.start()]):
                continue
            parts[-1].append(Run(item.text[pos:m.start()], item.start + pos, item.start + m.start()))
            gaps.append(m.group())
            parts.append([])
            pos = m.end()
        if pos < len(item.text):
            parts[-1].append(Run(item.text[pos:], item.start + pos, item.end))
    # Drop empty runs left by a gap at a run edge.
    cleaned = [tuple(i for i in p if not (isinstance(i, Run) and not i.text)) for p in parts]
    if len(cleaned) < 2 or any(not p for p in cleaned):
        return None
    return Split(tuple(cleaned), tuple(gaps))


def split_lines(unit: Unit) -> Split | None:
    """*unit* cut at its line breaks, or None when it has none, has ICU, or starts or ends with one.

    The breaks and the spaces around them become the gaps, so the joined
    answer has the English's line breaks byte for byte: the model never sees
    them and so cannot drop them.
    """
    # ICU units are split by branch first; cutting through a block would break its braces.
    if any(isinstance(i, IcuBlock) for i in unit.items):
        return None
    parts: list[list[Run | Span]] = [[]]
    gaps: list[str] = []
    gap = ""
    for item in unit.items:
        if isinstance(item, Span) and item.kind == "newline":
            # Spaces before the first break of a gap belong to the gap, not to the line above.
            if not gap and parts[-1] and isinstance(parts[-1][-1], Run):
                run = parts[-1][-1]
                kept = run.text.rstrip()
                gap = run.text[len(kept):]
                parts[-1][-1] = Run(kept, run.start, run.start + len(kept))
            gap += item.text
            continue
        if gap:
            # Spaces after the break (indentation) belong to the gap too.
            if isinstance(item, Run):
                rest = item.text.lstrip()
                pad = item.text[:len(item.text) - len(rest)]
                gap += pad
                # Only spacing, as between two breaks: the gap goes on.
                if not rest:
                    continue
                item = Run(rest, item.start + len(pad), item.end)
            gaps.append(gap)
            parts.append([])
            gap = ""
        parts[-1].append(item)
    # No break at all, or a break left open at the end with no line after it.
    if gap or not gaps:
        return None
    cleaned = [tuple(i for i in p if not (isinstance(i, Run) and not i.text)) for p in parts]
    # A text starting with a break has an empty first line.
    if any(not p for p in cleaned):
        return None
    return Split(tuple(cleaned), tuple(gaps))


def _language(locale: str) -> str:
    """The language's English name for hints; the tag when the table lacks it."""
    from . import languages  # noqa: PLC0415 - small table, keeps the import list short
    try:
        return languages.name(locale)
    except languages.UnknownLanguage:
        return locale
