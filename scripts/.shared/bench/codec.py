"""Placeholder representation modes: raw, tag and sentinel (plan 3.6).

``encode`` turns the English string into what the model sees and returns the
element list the prompt must name; ``decode`` swaps the stand-ins back.

Decoding is exact string replacement and nothing else. It never appends a
missing span (defect T5) and never deletes an unknown one (defect T6): the
benchmark measures what the model returned, so a stand-in the model mangled
stays in the text and ``checks`` reports it as residue.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from bench import spans as sp

MODES = ("raw", "tag", "sentinel")


@dataclass
class Encoded:
    """What one mode sends: the text, the stand-in map, and the prompt element list."""
    mode: str
    text: str
    # (stand-in, original bytes), applied in order by decode().
    mapping: list[tuple[str, str]] = field(default_factory=list)
    # (form the model sees, times it appears, description) for the prompt.
    elements: list[tuple[str, int, str]] = field(default_factory=list)


def _encodable(span: sp.Span, mode: str) -> bool:
    """Whether *mode* replaces this span with a stand-in."""
    if span.type in sp.NEVER_ENCODED:
        return False
    if mode == "raw":
        return False
    if mode == "tag":
        return span.type not in sp.RAW_IN_TAG_MODE
    return True


def encode(text: str, mode: str) -> Encoded:
    """Encode *text* for *mode*; raises ValueError for an unknown mode."""
    if mode not in MODES:
        raise ValueError(f"unknown placeholder mode {mode!r}; choose from {MODES}")
    found = sp.tokenize(text)
    out: list[str] = []
    mapping: list[tuple[str, str]] = []
    shown: list[tuple[str, str]] = []  # (form seen, description) per occurrence
    pos = 0
    counter = 0
    open_ids: list[tuple[str, int]] = []  # (pair name, tag id) for tag-mode pairs
    for span in found:
        out.append(text[pos:span.start])
        pos = span.end
        if not _encodable(span, mode):
            out.append(span.text)
            # Raw spans are still named in the prompt, except whitespace,
            # newlines and the ICU frame, which get their own instruction.
            if span.type not in sp.NEVER_ENCODED:
                shown.append((span.text, sp.DESCRIPTIONS.get(span.type, "a fixed element")))
            continue
        if mode == "tag" and span.type in sp.OPEN_TYPES:
            counter += 1
            stand_in = f"<g{counter}>"
            open_ids.append((sp.pair_name(span), counter))
        elif mode == "tag" and span.type in sp.CLOSE_TYPES:
            name = sp.pair_name(span)
            # Close the most recent open of the same pair; an orphan close
            # (English already unbalanced) gets its own self-closing tag.
            match = next((i for i in range(len(open_ids) - 1, -1, -1) if open_ids[i][0] == name), None)
            if match is None:
                counter += 1
                stand_in = f"<x{counter}/>"
            else:
                stand_in = f"</g{open_ids.pop(match)[1]}>"
        elif mode == "tag":
            counter += 1
            stand_in = f"<x{counter}/>"
        else:
            stand_in = f"ZZ{counter}ZZ"
            counter += 1
        out.append(stand_in)
        mapping.append((stand_in, span.text))
        shown.append((stand_in, sp.DESCRIPTIONS.get(span.type, "a fixed element")))
    out.append(text[pos:])
    # Count identical forms once with their number of occurrences, keeping
    # first-seen order so the prompt reads in source order.
    counts = Counter(form for form, _ in shown)
    elements: list[tuple[str, int, str]] = []
    seen: set[str] = set()
    for form, desc in shown:
        if form in seen:
            continue
        seen.add(form)
        elements.append((form, counts[form], desc))
    return Encoded(mode, "".join(out), mapping, elements)


def decode(answer: str, encoded: Encoded) -> str:
    """Swap stand-ins back to their original bytes; everything else stays as returned."""
    # Longest stand-ins first so "ZZ1ZZ" never eats part of "ZZ11ZZ" (the
    # trailing "ZZ" already prevents it; ordering keeps tags safe too).
    result = answer
    for stand_in, original in sorted(encoded.mapping, key=lambda p: len(p[0]), reverse=True):
        result = result.replace(stand_in, original)
    return result
