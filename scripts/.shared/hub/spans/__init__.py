"""Protected-span parser and renderer for the hub (contract C1, plan 3.5).

The hub's one placeholder parser. Every engine, prompt, validator and
repair tool parses strings through ``parse``; no other placeholder regex
exists in the hub.

Boundary (WS02 task 5): the parser finds spans in English sources and in
translations alike, so validators can compare the two. It does not look
for residue, the damaged fragments of internal mask forms that engines
leave in output (plan 3.2, "Internal mask forms"). Residue detection
belongs to WS03 (``hub/validate/``); this package holds no residue pattern.

Representation encoders (raw, tag, sentinel; ruling D8) are not here
either: they wait on the benchmark and belong to WS10.

Public interface:
    parse(text, profile="generic", dnt_terms=()) -> Parsed
    render(parsed) -> str, equal to parsed.source
    iter_spans(parsed) -> (ICU branch path, span) pairs
    SpanParseError: raised when an ICU message does not parse
"""
from __future__ import annotations

from .icu import SpanParseError
from .model import (
    PAIRED_KINDS,
    SPAN_KINDS,
    IcuBlock,
    IcuBranch,
    Parsed,
    Run,
    Span,
    SpanKind,
)
from .parser import parse
from .profiles import DEFAULT_DNT, PROFILES
from .render import iter_spans, render, render_icu

__all__ = [
    "DEFAULT_DNT", "PAIRED_KINDS", "PROFILES", "SPAN_KINDS", "IcuBlock", "IcuBranch",
    "Parsed", "Run", "Span", "SpanKind", "SpanParseError", "iter_spans", "parse",
    "render", "render_icu",
]
