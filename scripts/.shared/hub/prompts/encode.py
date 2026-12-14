"""Encoders and decoders for the raw, tag and sentinel modes (WS10 task 2, hub plan 3.6).

``encode(items, modes)`` turns one translation unit (the items of one
``Parsed`` level, see ``units``) into the text the model sees, the stand-in
map, and the element list the prompt must name. ``decode(answer, encoded)``
swaps the stand-ins back.

Decoding is exact string replacement and nothing else (plan 3.9 "never"):
it never appends a missing span (defect T5) and never deletes an unknown
one (defect T6). A stand-in the model mangled or invented stays in the text;
``decode`` reports what is left over and the C2 validators see it as
residue, so a bad decode becomes a finding, never a silent repair.

Ported in spirit from ``scripts/.shared/bench/codec.py`` (not imported: the
hub does not import ``bench`` at run time), rewritten over the hub span
model (C1), whose spans carry ids and partner links.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from hub.spans import Run, Span

from . import catalog
from . import modes as md

# What the prompt calls each span kind, so the model knows what an element
# is without seeing an example name (plan 3.6: never example names).
DESCRIPTIONS: dict[str, str] = {
    "brace": "a placeholder", "dollar": "a placeholder", "printf": "a placeholder",
    "icu": "a plural or choice message the code fills in", "icu_pound": "the number",
    "icu_quote": "a quote mark of the message syntax", "codicon": "an icon code",
    "markup_open": "a markup tag", "markup_close": "a markup tag", "html_open": "an HTML tag",
    "html_close": "an HTML tag", "html_self": "an HTML tag", "html_entity": "an HTML entity",
    "code": "code", "md_link_target": "a link target", "md_marker": "a link marker",
    "md_bold": "a bold marker", "command_uri": "a command link", "url": "a web address",
    "email": "an e-mail address", "domain": "a domain name", "dnt": "a product name",
}
# Description for a paired stand-in in tag mode: the pair wraps words.
PAIR_DESCRIPTION = "a pair of markers around words"
FALLBACK_DESCRIPTION = "a fixed element"

# Shapes of this module's own stand-ins, to report leftovers after decode.
_STANDIN = re.compile(r"</?g\d+>|<x\d+/>|ZZ\d+ZZ")


@dataclass(frozen=True)
class Element:
    """One fixed element as the prompt names it.

    Fields:
        form: what the model sees (``{count}``, ``<x1/>``, ``ZZ0ZZ``, ``<g2>...</g2>``).
        count: how many times it appears in the unit.
        description: what it is, in plain words.
        kind: the C1 span kind behind it (the opening kind for a pair).
        term: the masked brand term's own text for a ``dnt`` stand-in (the prompt names it,
            see ``catalog``), empty for every other element.
    """

    form: str
    count: int
    description: str
    kind: str
    term: str = ""


@dataclass(frozen=True)
class Encoded:
    """What one unit looks like to the model.

    Fields:
        text: the unit text with stand-ins in place.
        mapping: (stand-in, original bytes), applied by ``decode``.
        elements: the prompt's element list, in first-seen order.
        newlines: newline count the answer must keep.
        forms: span kind -> the forms (stand-ins or raw bytes) the model sees,
            for naming defects in retry prompts.
    """

    text: str
    mapping: tuple[tuple[str, str], ...] = ()
    elements: tuple[Element, ...] = ()
    newlines: int = 0
    forms: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def has_pairs(self) -> bool:
        """True when a ``<gN>`` pair is shown (the prompt explains pairs then)."""
        return any(e.form.startswith("<g") for e in self.elements)


@dataclass(frozen=True)
class Decoded:
    """Result of ``decode``: the text with stand-ins restored and any stand-in left over."""

    text: str
    leftovers: tuple[str, ...] = ()


def encode(items: Sequence[Run | Span], modes: md.ModeConfig) -> Encoded:
    """Encode one unit's items under *modes* (see the module doc)."""
    out: list[str] = []
    mapping: list[tuple[str, str]] = []
    shown: list[tuple[str, str, str, str]] = []   # (form, description, kind, term) per occurrence
    forms: dict[str, list[str]] = {}
    tag_no = 0
    sentinel_no = 0
    open_tags: dict[int, int] = {}            # span id of an open half -> its tag number
    ids = {i.id for i in items if isinstance(i, Span)}
    newlines = 0
    for item in items:
        # Text runs go to the model as they are.
        if not isinstance(item, Span):
            out.append(item.text)
            continue
        if item.kind == "newline":
            newlines += item.text.count("\n")
        mode = modes.mode_for(item.kind)
        if mode == md.RAW or item.kind in md.NEVER_ENCODED:
            out.append(item.text)
            # Raw spans are still named in the prompt, except whitespace and newlines.
            if item.kind not in md.NEVER_ENCODED:
                shown.append((item.text, _describe(item.kind), item.kind, ""))
                forms.setdefault(item.kind, []).append(item.text)
            continue
        if mode == md.SENTINEL:
            stand_in = f"ZZ{sentinel_no}ZZ"
            sentinel_no += 1
            desc = _describe(item.kind)
        else:
            stand_in, desc, tag_no = _tag(item, ids, open_tags, tag_no)
        # A masked brand term is named in the element line (owner ruling, M2): the stand-in hides
        # the word, so without the name the model sees only "a product name". Only the prompt text
        # changes; the mapping below still restores the exact original bytes.
        term = item.text if item.kind == "dnt" and desc == _describe("dnt") else ""
        if term:
            desc = catalog.named_term(term)
        out.append(stand_in)
        mapping.append((stand_in, item.text))
        # The closing half of a pair is named with its opening half.
        if not stand_in.startswith("</g"):
            shown.append((_pair_form(stand_in), desc, item.kind, term))
        forms.setdefault(item.kind, []).append(stand_in)
    return Encoded("".join(out), tuple(mapping), _elements(shown), newlines,
                   {k: tuple(v) for k, v in forms.items()})


def _tag(span: Span, ids: set[int], open_tags: dict[int, int], tag_no: int) -> tuple[str, str, int]:
    """Tag-mode stand-in for *span*: ``<gN>``/``</gN>`` for a linked pair, else ``<xN/>``."""
    partner = span.partner
    # A pair whose other half is in this unit becomes <gN>...</gN>.
    if partner is not None and partner in ids:
        if partner in open_tags:
            return f"</g{open_tags.pop(partner)}>", PAIR_DESCRIPTION, tag_no
        tag_no += 1
        open_tags[span.id] = tag_no
        return f"<g{tag_no}>", PAIR_DESCRIPTION, tag_no
    # A single span, or a half whose partner is missing (unbalanced English).
    tag_no += 1
    return f"<x{tag_no}/>", _describe(span.kind), tag_no


def _pair_form(stand_in: str) -> str:
    """``<g2>`` is named as ``<g2>...</g2>`` so the prompt shows both halves."""
    if stand_in.startswith("<g"):
        return f"{stand_in}...</{stand_in[1:]}"
    return stand_in


def _describe(kind: str) -> str:
    """Plain description of a span kind."""
    return DESCRIPTIONS.get(kind, FALLBACK_DESCRIPTION)


def _elements(shown: list[tuple[str, str, str, str]]) -> tuple[Element, ...]:
    """One element per distinct form, with its count, in first-seen order."""
    counts = Counter(form for form, _d, _k, _t in shown)
    seen: set[str] = set()
    out: list[Element] = []
    for form, desc, kind, term in shown:
        # Repeated forms ({count} twice) are listed once with their count.
        if form in seen:
            continue
        seen.add(form)
        out.append(Element(form, counts[form], desc, kind, term))
    return tuple(out)


def decode(answer: str, encoded: Encoded) -> Decoded:
    """Swap stand-ins back to their original bytes; everything else stays as returned.

    Longest stand-ins first so ``<x1/>`` never matches inside ``<x11/>``
    (the closing ``/>`` already prevents it; the order keeps every shape safe).
    """
    result = answer
    for stand_in, original in sorted(encoded.mapping, key=lambda p: len(p[0]), reverse=True):
        result = result.replace(stand_in, original)
    # Stand-in shapes still present were invented or mangled by the model, unless
    # the original bytes themselves look like one (a source that contains "<x1/>").
    originals = "".join(o for _s, o in encoded.mapping)
    leftovers = tuple(m for m in _STANDIN.findall(result) if m not in originals)
    return Decoded(result, leftovers)
