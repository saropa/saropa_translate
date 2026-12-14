"""Placeholder names in English and in a translation, and what happened to each (contract C-D render).

A placeholder is anything the app fills in: ``{name}``, ``{0}``, ``$name``,
``%s`` and the argument of an ICU block (``count`` in
``{count, plural, ...}``). Names are read from the hub's one span parser, so
this module keeps no placeholder pattern of its own except the fallback for
a translation that does not parse (see ``names_of_text``).
"""
from __future__ import annotations

import re

from hub.spans import IcuBlock, Parsed, Span, parse

# Kinds whose text names a value the app fills in.
FILLED_KINDS = frozenset({"brace", "dollar", "printf"})
# The name inside "{name}", "{ name }", "{n, number}" or "{a.b}".
_BRACE_NAME = re.compile(r"\{\s*([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*)")
# "{count, plural," and the like in a value the ICU parser refused: the
# argument is still readable even when the keyword was translated.
_ICU_ARGUMENT = re.compile(r"\{\s*([A-Za-z0-9_]+)\s*,\s*[^\s,{}]+\s*,")


def span_name(span: Span) -> str | None:
    """The name a filled span stands for, or None for spans the app does not fill."""
    if isinstance(span, IcuBlock):
        return span.argument
    if span.kind == "brace":
        match = _BRACE_NAME.match(span.text)
        return match.group(1) if match else None
    if span.kind == "dollar":
        # "${x}" and "$x" both name x.
        return span.text.lstrip("$").strip("{}")
    if span.kind == "printf":
        # "%s" has no name; the token itself is what must survive.
        return span.text
    return None


def names(parsed: Parsed) -> list[str]:
    """Every placeholder name in *parsed*, in source order, each once (ICU branches included)."""
    out: list[str] = []
    _collect(parsed, out)
    return out


def _collect(parsed: Parsed, out: list[str]) -> None:
    """Walk items depth first; a block's argument comes before the names in its branches."""
    for item in parsed.items:
        # Runs carry no placeholder.
        if not isinstance(item, Span):
            continue
        name = span_name(item)
        if name is not None and name not in out:
            out.append(name)
        if isinstance(item, IcuBlock):
            for branch in item.branches:
                _collect(branch.body, out)


def names_of_text(value: str, dnt_terms: tuple[str, ...] = (), project: str | None = None) -> list[str]:
    """Names in a value the ICU parser refused: plain spans plus the ICU arguments still readable.

    The generic profile has no ICU, so it never refuses a brace; the ICU
    argument names come from ``_ICU_ARGUMENT`` and go first, like the parsed
    order would put them.
    """
    out: list[str] = []
    for match in _ICU_ARGUMENT.finditer(value):
        # One entry per name, however many blocks share it.
        if match.group(1) not in out:
            out.append(match.group(1))
    for name in names(parse(value, "generic", dnt_terms, project=project)):
        if name not in out:
            out.append(name)
    return out


def compare(english: list[str], value: list[str]) -> list[dict]:
    """``placeholders[]``: each English name ``ok``, ``lost`` or ``renamed``, then names only the value has.

    A name English has and the value lacks is ``renamed`` when the value has a
    name English lacks to stand in for it; the two are paired in order, one to
    one, and the stand-in is not listed again as ``extra``. Unpaired names on
    either side stay ``lost`` or ``extra``.
    """
    gone = [n for n in english if n not in value]
    added = [n for n in value if n not in english]
    # Pair the first gone name with the first added name, and so on.
    renamed = dict(zip(gone, added))
    out: list[dict] = []
    for name in english:
        if name in value:
            status = "ok"
        elif name in renamed:
            status = "renamed"
        else:
            status = "lost"
        out.append({"name": name, "status": status})
    paired = set(renamed.values())
    out += [{"name": n, "status": "extra"} for n in added if n not in paired]
    return out
