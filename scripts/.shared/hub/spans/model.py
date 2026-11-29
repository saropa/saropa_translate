"""Protected-span data model (contract C1, hub plan 3.5).

Every engine, prompt, validator and repair tool in the hub sees a source
string as a ``Parsed``: an ordered tuple of translatable text ``Run`` items
and protected ``Span`` items. Concatenating the ``text`` of every item gives
the source back byte for byte (the parser contract, plan 3.5).

All classes are frozen so a parse result can be shared between threads and
cached without a caller changing it under another caller.

Fields use ``X | None`` unions (Python 3.10+) and ``Literal`` types; both
run on the cloud interpreter (3.13) and the owner's 3.14.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args

# Every protected span kind. The order follows plan 3.5 priority order for
# readability; the parser's own priority table lives in ``parser.py``.
# "icu_pound" and "icu_quote" are additions to the contract in the WS02
# plan (see its "Open items found"): plan 3.7 says code keeps ``#`` and
# apostrophe quoting, and a kind is the only way to keep a part of a
# branch out of the translatable runs.
SpanKind = Literal[
    "icu", "icu_pound", "icu_quote", "brace", "dollar", "printf", "codicon",
    "markup_open", "markup_close", "html_open", "html_close", "html_self", "html_entity",
    "code", "md_link_target", "md_marker", "md_bold", "command_uri", "url", "email",
    "domain", "dnt", "newline", "lead_ws", "trail_ws",
]

# The same list as a tuple, so code and tests can iterate the kinds without
# reaching into typing internals each time. One place for the literal list.
SPAN_KINDS: tuple[str, ...] = get_args(SpanKind)

# Kinds that come in linked open/close pairs. md_marker is the "[" of a
# markdown link and md_link_target its "](target)"; md_bold is "**" on
# both sides.
PAIRED_KINDS = frozenset({
    "markup_open", "markup_close", "html_open", "html_close",
    "md_marker", "md_link_target", "md_bold",
})

# ICU argument kinds whose branches hold sub-messages (plan 3.7).
IcuType = Literal["plural", "select", "selectordinal"]


@dataclass(frozen=True)
class Span:
    """One protected part of a source string; kept byte for byte by every engine.

    Fields:
        id: 1-based, unique within one top-level ``Parsed`` (ICU branch bodies
            included), assigned in source order. Validators and encoders refer
            to a span by this number.
        kind: the ``SpanKind`` that matched.
        text: the exact source characters of the span, never normalized.
        start: offset of the first character in the top-level source string.
        end: offset after the last character, so ``source[start:end] == text``.
        partner: id of the linked open or close span for paired kinds, or None
            for unpaired kinds and for a paired kind whose other half is
            missing (an unbalanced tag stays a span so validators can see it).
    """

    id: int
    kind: SpanKind
    text: str
    start: int
    end: int
    partner: int | None


@dataclass(frozen=True)
class Run:
    """Translatable text between spans.

    Fields:
        text: the exact source characters of the run.
        start: offset of the first character in the top-level source string.
        end: offset after the last character.
    """

    text: str
    start: int
    end: int


@dataclass(frozen=True)
class IcuBranch:
    """One ``selector{body}`` branch of an ICU plural, select or selectordinal block.

    Fields:
        selector: the selector exactly as written, without surrounding space
            (``=1``, ``one``, ``other``, ``male``).
        body: the branch body as its own ``Parsed``. ``body.source`` is the
            text between the branch braces; the offsets of its items index the
            top-level source string, so ``source[item.start:item.end] ==
            item.text`` holds at every depth.
        start: offset of the body's first character in the top-level source
            (just after ``{``). Contract addition: an empty body has no items,
            so without it a renderer could not place the branch.
        end: offset of the branch's closing ``}`` in the top-level source.
    """

    selector: str
    body: Parsed
    start: int
    end: int


@dataclass(frozen=True)
class IcuBlock(Span):
    """An ICU block (kind ``icu``): the whole ``{arg, plural, ...}`` as one span.

    The frame (argument, keyword, offset, selectors, braces, spacing) is the
    span text outside the branch bodies; code keeps it, and only the runs
    inside ``branches`` go to an engine (plan 3.7 item 2).

    Fields (in addition to ``Span``):
        argument: the argument name (``days``).
        icu_type: ``plural``, ``select`` or ``selectordinal``.
        offset: the ``offset:N`` value, or None when the block has none.
        branches: every branch in source order.
    """

    argument: str
    icu_type: IcuType
    offset: int | None
    branches: tuple[IcuBranch, ...]


@dataclass(frozen=True)
class Parsed:
    """A parsed string: the source, the profile used, and its items in order.

    Fields:
        source: the string that was parsed (for an ICU branch body, the body text).
        profile: the profile name the parser used (see ``profiles.py``).
        items: runs and spans in source order; their ``text`` values
            concatenate to ``source``.
    """

    source: str
    profile: str
    items: tuple[Run | Span, ...]
