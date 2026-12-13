"""Write-time guard: an engine value never replaces singular plural wording with the ``other`` text.

Why (bugs: infra_translate_one_form_written_from_english_other): a redo
run asked for the French ``one`` form from English ``other`` and wrote
``one{{count} autres dossiers} other{{count} autres dossiers}`` over a value
whose ``=1{1 autre enregistrement}`` held the only singular wording. No
validator can see that: whether ``one`` text is singular is grammar, and in
some languages ``one`` and ``other`` read alike. The old value is the
evidence. A form of a zero/one/two pair (``=N`` or its keyword) whose words
differed from ``other`` in the old value, and whose every form in the new
value is word for word the new ``other``, has been lost; the write is then
refused and the old value stays.

Words are compared with the count normalized: the count placeholder (or
``#``) and the form's own standalone digit ("1 dossier") read as the same
token, so ``=1{1 dossier}`` beside ``other{{n} dossier}`` (a language that
does not change the noun) is not counted as singular wording.

Narrowed (review) so a right translation is not refused:

* ARB only, and only where the language shows the keyword for more counts
  than its own number (``cldr_plurals.flutter_keyword_spread``: French and
  Bengali ``one`` for 0, Russian for 21). That is the only case the request
  ever swapped a ``=N`` away, and where the number is one alone (Turkish
  ``one`` is 1 only) "Bir dosya" becoming "{n} dosya" reads right.
* Only where the English pair has words of its own beside English
  ``other`` (when the English is given): an English that words 1 like
  every other count gives the translation nothing to keep.
* ``hub.write.commit`` also skips it when the English changed since the old
  value was written: that old text answers another English. The English it
  answered is read from the level history, else from the provenance record
  that wrote exactly that text (``commit._previous_source``).

Known limits, each pinned by a test in ``hub/tests/test_singular_one_source.py``:

* A singular written as a number word. Bengali ``=1{একটি ফাইল}`` ("one
  file", with the number as a word) and the right new ``one{{n}টি ফাইল}``,
  word for word ``other``: only the digit "1" is read as the count, so no
  rule over the two strings can tell this from lost singular wording
  (``test_number_word_singular_is_still_guarded``). The answer is refused
  and held for a person by the runner (``parking.HOLD_SINGULAR_KEPT``):
  listed on Problems with the answer as the start of Write by Hand, saved
  with Edit when its words are right, and not sent again on every run.
* An old text with no recorded English (typed by hand or imported, so
  neither the level history nor provenance knows which English it
  answered) counts as written for the current English and stays guarded
  (``test_no_recorded_history_counts_as_unchanged_english``). Keeping a
  person's wording is the safe side; the answer is held as above.

Pure functions over the strings; ``hub.write.commit`` calls
``lost_singular`` for engine writes only (owner edits, restores and imports
are a person's or an undo's call).
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from hub.spans import IcuBlock, Parsed, Run, Span, SpanParseError, parse
from hub.spans.profiles import FLUTTER_PROFILES
from hub.validate import cldr_plurals
from hub.validate.icu import own_number_at

# The stand-in every count reading becomes before two texts are compared.
_COUNT = "\x00count\x00"
# Each =N form and its keyword twin are one pair: either one can hold the singular words.
_PAIRS: tuple[tuple[str, str], ...] = tuple(cldr_plurals.FLUTTER_TWINS.items())


def lost_singular(previous: str | None, value: str | None, profile: str, locale: str = "",
                  english: str | None = None) -> list[str]:
    """Branch paths (``count:one``) whose distinct own wording *value* drops; empty when nothing is lost.

    Empty when either text is missing or cannot be parsed under *profile*
    (the validators report a broken value; this guard judges only wording),
    outside ARB, and for an unknown *locale*. *english*, when given, must
    word the pair apart from its ``other`` too.
    """
    return ["/".join((*ident[0], f"{old_block.argument}:{name}"))
            for ident, old_block, _new, _exact, name in lost_pairs(previous, value, profile, locale, english)]


def lost_pairs(previous: str | None, value: str | None, profile: str, locale: str = "",
               english: str | None = None) -> list[tuple[tuple, IcuBlock, IcuBlock, str, str]]:
    """``(ident, old block, new block, exact selector, keyword)`` of every pair *value* drops; the one reader of the rule.

    Shared by the write guard (``lost_singular``) and the recovery that puts
    the wording back (``hub.repair.fixes.restore_singular_fix``), so the two
    can never disagree on what counts as lost.
    """
    # A new key or a removal has no old wording to protect, or no new wording to judge.
    if not previous or not value:
        return []
    # Only gen-l10n's twins swap "=N" for a keyword shown for other counts; an unknown language has no table.
    if profile not in FLUTTER_PROFILES or not locale:
        return []
    try:
        old = parse(previous, profile)
        new = parse(value, profile)
        source = parse(english, profile) if english is not None else None
    except (SpanParseError, ValueError):
        return []
    new_blocks = _indexed(new.items)
    en_blocks = _indexed(source.items) if source is not None else None
    out: list[tuple[tuple, IcuBlock, IcuBlock, str, str]] = []
    for ident, old_block in _indexed(old.items).items():
        new_block = new_blocks.get(ident)
        # The block moved or went: a structure change is the validators' business, not this guard's.
        if new_block is None:
            continue
        spread = cldr_plurals.flutter_keyword_spread(locale, tuple(b.selector for b in new_block.branches))
        for exact, name in _PAIRS:
            # Where the keyword is shown for its own number alone, "{n} ..." there reads right: nothing is lost.
            if name not in spread and exact not in cldr_plurals.flutter_exact_spread(
                    locale, tuple(b.selector for b in new_block.branches)):
                continue
            # The English gives this pair no words of its own: the translation has none to keep.
            if en_blocks is not None and not _has_own(en_blocks.get(ident), exact, name):
                continue
            if _has_own(old_block, exact, name) and _only_other(new_block, exact, name):
                out.append((ident, old_block, new_block, exact, name))
    return out


def own_branch(block: IcuBlock | None, exact: str, name: str):
    """The form of the pair whose words differ from *block*'s ``other`` (count normalized), ``=N`` first; else None.

    The recovery copies this form's wording back (``fixes.restore_singular_fix``); ``_has_own`` is its yes/no.
    """
    other = _branch(block, "other") if block is not None else None
    # No block or no "other" to compare against: no own wording can be told.
    if other is None:
        return None
    words = _words(other.body, None, block.argument)
    own = [b for b in block.branches if b.selector in (exact, name)
           and _words(b.body, b.selector, block.argument) != words]
    # The exact form first: its words are the singular text the old value held on purpose.
    return next((b for b in own if b.selector == exact), own[0] if own else None)


def _has_own(block: IcuBlock | None, exact: str, name: str) -> bool:
    """True when *block* has a form of the pair whose words differ from its ``other`` (count normalized)."""
    return own_branch(block, exact, name) is not None


def _only_other(block: IcuBlock, exact: str, name: str) -> bool:
    """True when *block* has a form of the pair and every such form is word for word its ``other``."""
    other = _branch(block, "other")
    forms = [b for b in block.branches if b.selector in (exact, name)]
    # No "other", or no form of the pair at all: not "worded like other", so not judged here.
    if other is None or not forms:
        return False
    words = _words(other.body, None, block.argument)
    return all(_words(b.body, b.selector, block.argument) == words for b in forms)


def _indexed(items: Sequence) -> dict[tuple[tuple[str, ...], str, int], IcuBlock]:
    """Plural blocks keyed by (enclosing path, argument, occurrence among blocks with that path and argument).

    Fix (review): keyed by path and argument alone, two blocks on the same
    argument side by side ("{n, plural, ...} of {n, plural, ...}") shared a
    key, so the second was judged against the first. They pair by order now.
    """
    out: dict[tuple[tuple[str, ...], str, int], IcuBlock] = {}
    seen: dict[tuple[tuple[str, ...], str], int] = {}
    for path, block in _plural_blocks(items, ()):
        n = seen.get((path, block.argument), 0)
        seen[(path, block.argument)] = n + 1
        out[(path, block.argument, n)] = block
    return out


def _words(body: Parsed, selector: str | None, argument: str) -> str:
    """*body* as comparable text: count placeholders and the form's own standalone digit become one token.

    Nested blocks are kept as their source text (their own pairs are judged
    at their own path); edge whitespace is dropped.
    """
    head = re.compile(r"\{\s*" + re.escape(argument) + r"\s*\}")
    # The form's own number ("1" in "=1{1 dossier}") reads as the count it stands for.
    digits = set()
    if selector is not None:
        n = int(selector[1:]) if selector.startswith("=") else cldr_plurals.KEYWORD_COUNTS.get(selector)
        if n is not None:
            digits = set(own_number_at(body, n, standalone=True))
    parts: list[str] = []
    for item in body.items:
        if isinstance(item, Run):
            parts.append(_replace(item, digits))
        elif isinstance(item, Span) and not isinstance(item, IcuBlock) and (
                item.kind == "icu_pound" or head.fullmatch(item.text)):
            parts.append(_COUNT)
        else:
            parts.append(item.text)
    return " ".join("".join(parts).split())


def _replace(run: Run, digits: set[tuple[int, int]]) -> str:
    """*run*'s text with each of *digits* (source offsets) inside it read as the count token."""
    text = run.text
    # Right to left, so earlier offsets stay valid.
    for start, end in sorted(digits, reverse=True):
        if run.start <= start and end <= run.end:
            text = text[:start - run.start] + _COUNT + text[end - run.start:]
    return text


def _branch(block: IcuBlock, selector: str):
    """The branch of *block* with *selector*, or None."""
    return next((b for b in block.branches if b.selector == selector), None)


def _plural_blocks(items: Sequence, path: tuple[str, ...]) -> Iterator[tuple[tuple[str, ...], IcuBlock]]:
    """Every cardinal plural block at any depth, keyed by the enclosing ``argument:selector`` path."""
    for item in items:
        # Only ICU blocks have branches; select and ordinal blocks are walked for nested plurals.
        if not isinstance(item, IcuBlock):
            continue
        if item.icu_type == "plural":
            yield path, item
        for branch in item.branches:
            yield from _plural_blocks(branch.body.items, (*path, f"{item.argument}:{branch.selector}"))
