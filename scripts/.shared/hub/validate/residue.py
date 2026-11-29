"""Residue: internal mask forms and ``⁇`` left in a value (plan 3.2, 3.10; WS03 task 3).

Every internal mask form any Saropa pipeline used (plan 3.2, "Internal mask
forms") is residue when it shows up in a value, including the fragments
engines leave when they half-translate a sentinel (``PH0__``, ``ПХ0``,
``Bqavkz``). A form counts only beyond the number of times English itself
contains it, so a source that legitimately mentions one is not flagged.

Checked on the raw strings, not on spans: residue is exactly what the span
parser cannot see (WS02 task 5 boundary), and fragments run into words.
"""
from __future__ import annotations

import re
from collections import Counter

from .findings import Finding, finding

# (name, pattern) per mask family; the name goes into the finding detail so
# a report can say which pipeline's sentinel leaked.
_MASK_FORMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # saropa_lints: ZZ<n>ZZ, a bare ZZ, q<n>q, and the raw shield code points.
    ("ZZ<n>ZZ", re.compile(r"ZZ\s?\d+\s?ZZ")),
    ("ZZ", re.compile(r"(?<![A-Za-z\d])ZZ(?![A-Za-z\d])")),
    ("q<n>q", re.compile(r"(?<![A-Za-z])q\d+q(?![A-Za-z])")),
    ("U+FDD0/U+FDD1", re.compile("[﷐﷑]")),
    # saropa.com and log-capture: XBQ<2 letters>VKZ and its fragments,
    # case-insensitive for the "Bqavkz" form NLLB produced.
    ("XBQ..VKZ", re.compile(r"XBQ|VKZ|(?i:bqavkz)")),
    # contacts, jupiter and NLLB-era bundles: __PH<n>__, _PH<n>_, PH<n>__,
    # "__ PH1__", "__ph 0__" (tolerant forms the old restore code accepted).
    ("__PH<n>__", re.compile(r"_{1,2}\s?(?:PH|ph|Ph)\s?\d+_{0,2}|(?<![A-Za-z])PH\d+_{1,2}")),
    # Cyrillicized PH: ПХ<n>, ПХО (letter O for zero), lower-case forms.
    ("ПХ<n>", re.compile(r"(?<![А-Яа-яЁё])(?:ПХ|пх)\s?(?:\d+|О)(?![А-Яа-яЁё])")),
    # contacts fill_ko and backlog tools.
    ("⟦PH<n>⟧", re.compile(r"⟦\s?PH\s?\d+\s?⟧")),
    ("__SRPH<n>__", re.compile(r"_{0,2}SRO?PH\d+_{0,2}")),
    # drift advisor: <B<n>>.
    ("<B<n>>", re.compile(r"<B\d+>")),
    # The hub's own tag-mode stand-ins (plan 3.6): <x1/> and <g2>...</g2>
    # must never survive the restore step.
    ("<x<n>/>", re.compile(r"<x\d+\s*/?>")),
    ("<g<n>>", re.compile(r"</?g\d+>")),
)
_QMARK = "⁇"


def _hits(text: str) -> Counter:
    """(family, matched text) counts of every mask form in *text*."""
    found: Counter = Counter()
    for name, pattern in _MASK_FORMS:
        for m in pattern.finditer(text):
            found[(name, m.group())] += 1
    return found


def check(english: str, value: str) -> list[Finding]:
    """residue.mask and residue.qmark for one value."""
    out: list[Finding] = []
    extra = _hits(value) - _hits(english)
    # One finding per family, listing the leaked texts.
    families: dict[str, list[str]] = {}
    for (name, text), n in sorted(extra.items()):
        families.setdefault(name, []).extend([text] * n)
    for name, texts in families.items():
        out.append(finding("residue.mask", f"{name} residue: {', '.join(repr(t) for t in texts)}",
                           actual=len(texts)))
    want, got = english.count(_QMARK), value.count(_QMARK)
    # "⁇" is an unrepresentable character only where English lacks it.
    if got > want:
        out.append(finding("residue.qmark", f"'⁇': English {want}, value {got}", expected=want, actual=got))
    return out
