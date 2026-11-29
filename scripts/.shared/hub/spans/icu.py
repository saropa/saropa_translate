"""Structural ICU MessageFormat reader for the span parser (plan 3.7 items 1-2).

Source: started from the benchmark's ``scripts/.shared/bench/icu.py``
(copied, not imported, because WS15 re-scores the benchmark with hub code),
then changed to work on offsets into the source string so the parser can
keep every frame byte (selector spacing included) and round-trip exactly.

This module reads one block's frame: argument, keyword, ``offset:N``,
selectors and the extent of each branch body. The branch bodies themselves
are parsed by ``parser.py`` with the same profile, which is how nested
blocks, ``#`` and spans inside branches are found. Every defect raises
``SpanParseError``: the plan rule is "reject on parse failure; never guess".

ICU validation (CLDR categories per locale, branch parity) is not here; it
belongs to WS03 (``hub/validate/icu.py``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Argument kinds whose branches hold sub-messages.
BRANCH_TYPES = ("plural", "select", "selectordinal")

# Start of a branch-kind argument: "{name, plural," etc. The parser uses it
# to decide whether a brace opens an ICU block or a plain token.
ICU_START = re.compile(r"\{\s*([A-Za-z_][A-Za-z0-9_.]*)\s*,\s*(plural|select|selectordinal)\s*,")
_OFFSET = re.compile(r"\s*offset:\s*(\d+)")
# Plural selectors: "=N" or a keyword. Select keys may start with a digit
# (contacts: "{decan, select, 1{first} ...}"), so the keyword pattern allows it.
_SELECTOR = re.compile(r"\s*(=\d+|[A-Za-z0-9_][A-Za-z0-9_-]*)\s*")
# Characters an ICU apostrophe can quote: syntax braces, "#" (meaningful in a
# plural branch) and "|" (ICU choice syntax, quoted by the ICU rules too).
_QUOTABLE = "{}#|"


class SpanParseError(ValueError):
    """Raised when an ICU message cannot be parsed; callers turn it into a hard finding."""


@dataclass(frozen=True)
class BlockFrame:
    """The frame of one ICU block, as offsets into the source string.

    Fields:
        end: offset after the block's closing brace.
        argument: the argument name.
        icu_type: plural, select or selectordinal.
        offset: the ``offset:N`` value or None.
        branches: (selector, body_start, body_end) per branch, where
            ``body_end`` is the offset of the branch's closing brace.
    """

    end: int
    argument: str
    icu_type: str
    offset: int | None
    branches: tuple[tuple[str, int, int], ...]


def quote_end(source: str, pos: int, limit: int, in_plural: bool) -> int | None:
    """End offset of the ICU quoted literal starting at *pos*, or None when *pos* starts none.

    ICU rules (apostrophe mode DOUBLE_OPTIONAL, the ICU default): ``''`` is
    one literal apostrophe; an apostrophe right before a syntax character
    starts a quoted literal that runs to the next single apostrophe; any
    other apostrophe is plain text. An unterminated quote runs to *limit*,
    as in ICU, and the brace check then reports the swallowed brace.
    """
    # Only an apostrophe can start a quote.
    if source[pos] != "'" or pos + 1 >= limit:
        return None
    nxt = source[pos + 1]
    # A doubled apostrophe is an escaped literal apostrophe.
    if nxt == "'":
        return pos + 2
    # "#" is syntax only directly inside a plural branch, so quoting it
    # elsewhere is plain text.
    if nxt not in _QUOTABLE or (nxt == "#" and not in_plural):
        return None
    i = pos + 1
    while i < limit:
        if source[i] == "'":
            # A doubled apostrophe inside a quote stays inside it.
            if i + 1 < limit and source[i + 1] == "'":
                i += 2
                continue
            return i + 1
        i += 1
    return limit


def _body_end(source: str, start: int, limit: int, quoting: bool, in_plural: bool) -> int:
    """Offset of the brace that closes the branch body starting at *start*."""
    depth = 0
    i = start
    while i < limit:
        ch = source[i]
        # Quoted literals can hold braces that do not count.
        if quoting and ch == "'":
            q = quote_end(source, i, limit, in_plural)
            if q is not None:
                i = q
                continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            # Depth 0 means this brace closes the body itself.
            if depth == 0:
                return i
            depth -= 1
        i += 1
    raise SpanParseError(f"unclosed ICU branch starting at {start}: missing '}}'")


def read_block(source: str, pos: int, limit: int, quoting: bool) -> BlockFrame:
    """Read the ICU block whose ``{`` is at *pos*; raise SpanParseError on any defect."""
    m = ICU_START.match(source, pos, limit)
    # The caller checks ICU_START first; this guards direct use.
    if not m:
        raise SpanParseError(f"no ICU block at {pos}")
    argument, icu_type = m.group(1), m.group(2)
    i = m.end()
    offset = None
    om = _OFFSET.match(source, i, limit)
    if om:
        # Offsets are legal on plural and selectordinal only (ICU syntax).
        if icu_type == "select":
            raise SpanParseError(f"offset is not allowed in select {argument!r}")
        offset = int(om.group(1))
        i = om.end()
    branches: list[tuple[str, int, int]] = []
    seen: set[str] = set()
    in_plural = icu_type != "select"
    while True:
        # Spacing between branches is frame text; skip it.
        while i < limit and source[i].isspace():
            i += 1
        if i >= limit:
            raise SpanParseError(f"unclosed ICU block {argument!r}: missing '}}'")
        if source[i] == "}":
            break
        sm = _SELECTOR.match(source, i, limit)
        if not sm:
            raise SpanParseError(f"bad selector in {argument!r} at {i}")
        selector = sm.group(1)
        # "=N" selectors exist for plural kinds only; select keys are words.
        if icu_type == "select" and selector.startswith("="):
            raise SpanParseError(f"explicit selector {selector!r} is not allowed in select {argument!r}")
        # A repeated selector makes one branch unreachable; ICU rejects it.
        if selector in seen:
            raise SpanParseError(f"duplicate selector {selector!r} in {argument!r}")
        seen.add(selector)
        i = sm.end()
        if i >= limit or source[i] != "{":
            raise SpanParseError(f"selector {selector!r} in {argument!r} has no '{{'")
        body_start = i + 1
        body_end = _body_end(source, body_start, limit, quoting, in_plural)
        branches.append((selector, body_start, body_end))
        i = body_end + 1
    if not branches:
        raise SpanParseError(f"{icu_type} {argument!r} has no branches")
    # ICU requires the "other" branch as the fallback for every value.
    if "other" not in seen:
        raise SpanParseError(f"{icu_type} {argument!r} has no 'other' branch")
    return BlockFrame(i + 1, argument, icu_type, offset, tuple(branches))
