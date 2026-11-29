"""Minimal ICU MessageFormat parser for the benchmark checks (plan 3.7).

E1a needs to know whether a model kept an ICU message's frame: argument names,
``plural``/``select``/``selectordinal`` keywords, selectors, offsets and
braces. This parser builds a small node tree and fails loudly on anything it
cannot read, because the plan's rule is "reject on parse failure; never
guess". The hub's own validator (Phase 2) replaces it; stored outputs are then
re-scored without rerunning a model.

Apostrophe quoting is NOT interpreted: contacts generates its ARB code with
``use-escaping`` off (plan 3.2, last row), so an apostrophe is plain text in
every catalog the test set draws from.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Kinds whose branches hold sub-messages. Other argument kinds (number, date,
# time) carry a style string, not branches.
BRANCH_KINDS = ("plural", "select", "selectordinal")

# CLDR cardinal plural categories for the 24 hub locales (Unicode CLDR 44
# plurals.xml). Kept here, in one place, because both the check and the
# prompt builders need it. ``other`` is in every set.
CLDR_CARDINAL: dict[str, frozenset[str]] = {
    "ar": frozenset({"zero", "one", "two", "few", "many", "other"}),
    "bn": frozenset({"one", "other"}),
    "de": frozenset({"one", "other"}),
    "es": frozenset({"one", "many", "other"}),
    "fa": frozenset({"one", "other"}),
    "fil": frozenset({"one", "other"}),
    "fr": frozenset({"one", "many", "other"}),
    "he": frozenset({"one", "two", "other"}),
    "hi": frozenset({"one", "other"}),
    "id": frozenset({"other"}),
    "it": frozenset({"one", "many", "other"}),
    "ja": frozenset({"other"}),
    "ko": frozenset({"other"}),
    "nl": frozenset({"one", "other"}),
    "pl": frozenset({"one", "few", "many", "other"}),
    "pt": frozenset({"one", "many", "other"}),
    "ru": frozenset({"one", "few", "many", "other"}),
    "sw": frozenset({"one", "other"}),
    "th": frozenset({"other"}),
    "tr": frozenset({"one", "other"}),
    "uk": frozenset({"one", "few", "many", "other"}),
    "ur": frozenset({"one", "other"}),
    "vi": frozenset({"other"}),
    "zh": frozenset({"other"}),
}

# Every CLDR category name; a plural selector outside this set (and not =N)
# is a translated or misspelled keyword such as "plurale" (plan 3.7 item 6).
ALL_CATEGORIES = frozenset({"zero", "one", "two", "few", "many", "other"})

_NAME = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_.]*)\s*")
# Select keys may start with a digit (contacts: "{decan, select, 1{first} ...}").
_SELECTOR = re.compile(r"\s*(=\d+|[A-Za-z0-9_][A-Za-z0-9_-]*)\s*")
_OFFSET = re.compile(r"\s*offset:\s*(\d+)\s*")
# Detects the start of a branch-kind argument, used by spans.py to decide
# whether a brace opens an ICU block or a plain token.
ICU_START = re.compile(r"\{\s*[A-Za-z_][A-Za-z0-9_.]*\s*,\s*(plural|select|selectordinal)\s*,")


class IcuError(ValueError):
    """Raised when a message cannot be parsed; callers turn it into a hard finding."""


@dataclass
class Arg:
    """A simple argument ``{name}`` or ``{name, number[, style]}``."""
    name: str
    kind: str = ""
    style: str = ""


@dataclass
class Complex:
    """A plural, select or selectordinal argument with its branches in source order."""
    name: str
    kind: str
    offset: int = 0
    branches: list[tuple[str, list]] = field(default_factory=list)


@dataclass
class Pound:
    """``#`` inside a plural branch: the formatted number."""


def parse(text: str) -> list:
    """Parse a whole message into nodes (str, Arg, Complex, Pound); raise IcuError on any defect."""
    nodes, pos = _message(text, 0, depth=0, in_plural=False)
    # A stray closing brace at top level ends _message early; that is a defect.
    if pos != len(text):
        raise IcuError(f"unexpected '}}' at {pos}")
    return nodes


def _message(text: str, pos: int, depth: int, in_plural: bool) -> tuple[list, int]:
    """Read text and arguments until the closing brace of this level (or end at depth 0)."""
    nodes: list = []
    buf: list[str] = []
    while pos < len(text):
        ch = text[pos]
        if ch == "{":
            # Flush pending text before the argument so node order matches source.
            if buf:
                nodes.append("".join(buf))
                buf = []
            node, pos = _argument(text, pos)
            nodes.append(node)
            continue
        if ch == "}":
            # Only a nested message may end on '}'; the caller consumes it.
            if depth == 0:
                break
            if buf:
                nodes.append("".join(buf))
            return nodes, pos
        if ch == "#" and in_plural:
            # '#' is special only directly inside a plural branch.
            if buf:
                nodes.append("".join(buf))
                buf = []
            nodes.append(Pound())
            pos += 1
            continue
        buf.append(ch)
        pos += 1
    if depth > 0:
        raise IcuError("unclosed branch: missing '}'")
    if buf:
        nodes.append("".join(buf))
    return nodes, pos


def _argument(text: str, pos: int):
    """Parse one ``{...}`` argument starting at *pos* (which holds '{')."""
    m = _NAME.match(text, pos + 1)
    if not m:
        raise IcuError(f"bad argument name at {pos}")
    name = m.group(1)
    pos = m.end()
    if pos < len(text) and text[pos] == "}":
        return Arg(name), pos + 1
    if pos >= len(text) or text[pos] != ",":
        raise IcuError(f"expected ',' or '}}' after argument {name!r}")
    km = _NAME.match(text, pos + 1)
    if not km:
        raise IcuError(f"bad argument kind for {name!r}")
    kind = km.group(1)
    pos = km.end()
    if kind not in BRANCH_KINDS:
        # Simple typed argument: optional style up to the closing brace, no nesting.
        style = ""
        if pos < len(text) and text[pos] == ",":
            end = text.find("}", pos)
            if end < 0:
                raise IcuError(f"unclosed style for {name!r}")
            style, pos = text[pos + 1:end].strip(), end
        if pos >= len(text) or text[pos] != "}":
            raise IcuError(f"unclosed argument {name!r}")
        return Arg(name, kind, style), pos + 1
    if pos >= len(text) or text[pos] != ",":
        raise IcuError(f"expected ',' after {kind} in {name!r}")
    pos += 1
    node = Complex(name, kind)
    # Offsets are legal on plural and selectordinal only.
    om = _OFFSET.match(text, pos)
    if om and kind != "select":
        node.offset = int(om.group(1))
        pos = om.end()
    while True:
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos < len(text) and text[pos] == "}":
            break
        sm = _SELECTOR.match(text, pos)
        if not sm:
            raise IcuError(f"bad selector in {name!r} at {pos}")
        selector = sm.group(1)
        pos = sm.end()
        if pos >= len(text) or text[pos] != "{":
            raise IcuError(f"selector {selector!r} in {name!r} has no '{{'")
        body, pos = _message(text, pos + 1, depth=1, in_plural=kind != "select")
        # _message returns at the branch's closing brace; step past it.
        pos += 1
        node.branches.append((selector, body))
    if not node.branches:
        raise IcuError(f"{kind} {name!r} has no branches")
    return node, pos + 1


def render(nodes: list) -> str:
    """Turn nodes back into source text; ``render(parse(s)) == s`` up to selector spacing."""
    out: list[str] = []
    for node in nodes:
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, Pound):
            out.append("#")
        elif isinstance(node, Arg):
            if node.kind:
                out.append("{" + node.name + ", " + node.kind + (", " + node.style if node.style else "") + "}")
            else:
                out.append("{" + node.name + "}")
        else:
            head = "{" + node.name + ", " + node.kind + ","
            if node.offset:
                head += f" offset:{node.offset}"
            out.append(head + "".join(f" {sel}{{{render(body)}}}" for sel, body in node.branches) + "}")
    return "".join(out)


def complex_nodes(nodes: list) -> list[Complex]:
    """Every Complex node at this level (not nested), in order."""
    return [n for n in nodes if isinstance(n, Complex)]


def has_icu(text: str) -> bool:
    """True when *text* contains a plural/select/selectordinal block."""
    return bool(ICU_START.search(text))
