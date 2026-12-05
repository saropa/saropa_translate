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

Pure functions over the two strings; ``hub.write.commit`` calls
``lost_singular`` for engine writes only (owner edits, restores and imports
are a person's or an undo's call).
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

from hub.spans import IcuBlock, Parsed, Run, Span, SpanParseError, parse
from hub.validate import cldr_plurals
from hub.validate.icu import own_number_at

# The stand-in every count reading becomes before two texts are compared.
_COUNT = "\x00count\x00"
# Each =N form and its keyword twin are one pair: either one can hold the singular words.
_PAIRS: tuple[tuple[str, str], ...] = tuple(cldr_plurals.FLUTTER_TWINS.items())


def lost_singular(previous: str | None, value: str | None, profile: str) -> list[str]:
    """Branch paths (``count:one``) whose distinct singular wording *value* drops; empty when nothing is lost.

    Empty when either text is missing or cannot be parsed under *profile*
    (the validators report a broken value; this guard judges only wording).
    """
    # A new key or a removal has no old wording to protect, or no new wording to judge.
    if not previous or not value:
        return []
    try:
        old = parse(previous, profile)
        new = parse(value, profile)
    except (SpanParseError, ValueError):
        return []
    # Keyed by enclosing path and argument: two plural blocks side by side have different arguments.
    new_blocks = {(path, block.argument): block for path, block in _plural_blocks(new.items, ())}
    out: list[str] = []
    for path, old_block in _plural_blocks(old.items, ()):
        new_block = new_blocks.get((path, old_block.argument))
        # The block moved or went: a structure change is the validators' business, not this guard's.
        if new_block is None:
            continue
        out += ["/".join((*path, f"{old_block.argument}:{name}"))
                for exact, name in _PAIRS if _pair_lost(old_block, new_block, exact, name)]
    return out


def _pair_lost(old: IcuBlock, new: IcuBlock, exact: str, name: str) -> bool:
    """True when the ``exact``/``name`` pair had words of its own in *old* and has only ``other``'s in *new*."""
    old_other, new_other = _branch(old, "other"), _branch(new, "other")
    # Without "other" on both sides there is nothing to compare against.
    if old_other is None or new_other is None:
        return False
    old_forms = [b for b in old.branches if b.selector in (exact, name)]
    new_forms = [b for b in new.branches if b.selector in (exact, name)]
    # The new value has no form of this pair at all: not "worded like other", so not judged here.
    if not old_forms or not new_forms:
        return False
    other_old = _words(old_other.body, None, old.argument)
    other_new = _words(new_other.body, None, new.argument)
    had_own = any(_words(b.body, b.selector, old.argument) != other_old for b in old_forms)
    keeps_own = any(_words(b.body, b.selector, new.argument) != other_new for b in new_forms)
    return had_own and not keeps_own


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
