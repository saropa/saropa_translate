"""Whitespace and line-break repair of one engine answer, applied before the answer is validated.

Owner ruling: whitespace and newline problems in model output are resolved automatically in
post-processing. This is the one implementation; the hub ladder (``hub.translate.ladder``) and the
benchmark harness (``bench.runner``) both call ``repair_output`` on every decoded answer, so a
benchmark verdict and a real run judge the same text (plan decision R25/D14).

What is repaired, and only this (the validators stay exactly as strict as they were; a repaired
answer is validated like any other):

1. **Edge whitespace.** The answer's leading and trailing whitespace (space, tab, no-break,
   ideographic, thin and narrow no-break space, and line breaks) is replaced by the source's exact
   edge. A model that added, dropped or changed an edge space gets the source's back.
2. **Edge line breaks.** Part of (1): a trailing or leading line break the model added or dropped is
   restored, but only when the whole answer then holds the source's number of line breaks. If the
   change would give a different total (a break moved from the middle to the edge), the edge is left
   alone and the answer fails as before.
3. **Line-break form.** When the source and the answer hold the same number of line breaks, the
   source's are all one form (real LF, real CRLF, or typed backslash-n) and the answer's are all one
   other form, the answer's breaks are rewritten to the source's form (typed ``\\n`` for a real
   break, CRLF for LF, and the reverse). One-to-one by count, so nothing is guessed.

What is never repaired (the answer stays as it is and fails or goes to review as before): a different
number of interior line breaks, answers with mixed break forms, a count that differs after the edge
change, an answer or source whose spans do not parse, and any whitespace inside a protected span
(placeholder, ICU branch, tag, URL, brand): breaks are found with the hub span parser, so a ``\\n``
inside a URL or command is never a break, and edge whitespace never lies inside a span because spans
start and end on non-whitespace.

A source or answer that is empty or only whitespace is returned untouched: there is no edge to anchor
on, and the ``empty`` finding must still fire.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from hub.spans import SpanParseError, iter_spans, parse
# One definition of "edge whitespace": the parser's own set, so a repaired edge is the edge the validator sees.
from hub.spans.parser import _EDGE_WS  # noqa: PLC2701 - the span parser's single definition

# What counts as an edge: the parser's edge whitespace plus real line breaks (the parser keeps those as
# their own span kind, so the edge-whitespace check never sees them; this repair owns them).
_EDGE_CHARS = _EDGE_WS + "\r\n"
# A real line break as it appears in an edge run.
_REAL_BREAK = re.compile(r"\r\n|\n|\r")

# Repair kinds, stored in the result record and shown in the benchmark report.
EDGE_WHITESPACE = "edge_whitespace"
EDGE_NEWLINE = "edge_newline"
NEWLINE_FORM = "newline_form"
# The finding id the benchmark stores (a soft finding, so the hard count never changes because of it).
REPAIRED_FINDING = "output_repaired"
# Soft finding the live runner stores when a repair changed the answer: its detail is the number of hard findings
# the answer had BEFORE the repair, so "passed before the automatic fixes" is a real figure and not a copy of the
# repaired verdict (the live record keeps only the repaired text).
UNREPAIRED_HARD_FINDING = "output_unrepaired_hard"


@dataclass(frozen=True)
class Repair:
    """An answer after repair: the text and the kinds of repair applied (empty when untouched)."""

    text: str
    kinds: tuple[str, ...] = ()

    @property
    def repaired(self) -> bool:
        """True when the text differs from the answer that came in."""
        return bool(self.kinds)


def _breaks(text: str, profile: str):
    """The span-parser line-break spans of *text* (real or typed), or None when it does not parse.

    Using the parser rather than a regex keeps a typed backslash-n inside a URL, command or code span
    out of the count, exactly as the validators count it.
    """
    try:
        return [s for _path, s in iter_spans(parse(text, profile)) if s.kind == "newline"]
    except (SpanParseError, ValueError):
        # An unparseable text (or unknown profile) cannot be judged: the caller leaves it as it is.
        return None


def _edge_split(text: str) -> tuple[str, str, str]:
    """(leading edge, core, trailing edge) of *text*; the edges are the maximal whitespace runs."""
    core = text.strip(_EDGE_CHARS)
    start = len(text) - len(text.lstrip(_EDGE_CHARS))
    return text[:start], core, text[start + len(core):]


def _align_forms(source: str, output: str, profile: str) -> str:
    """*output* with its line breaks rewritten to the source's form, or unchanged when that is not unambiguous."""
    want, got = _breaks(source, profile), _breaks(output, profile)
    if not want or not got or len(want) != len(got):
        return output
    want_forms, got_forms = {s.text for s in want}, {s.text for s in got}
    # One form on each side, and different: anything mixed has no one-to-one mapping.
    if len(want_forms) != 1 or len(got_forms) != 1 or want_forms == got_forms:
        return output
    target = want[0].text
    # From the end, so earlier offsets stay valid while the text changes length.
    for span in sorted(got, key=lambda s: s.start, reverse=True):
        output = output[:span.start] + target + output[span.end:]
    return output


def _count(text: str, profile: str) -> int:
    """Line breaks in *text* as the validators count them; the plain count when it does not parse."""
    found = _breaks(text, profile)
    return len(found) if found is not None else len(_REAL_BREAK.findall(text))


def repair_output(source: str, output: str, profile: str = "generic") -> Repair:
    """*output*, the engine answer for *source*, with its edge whitespace and line-break form repaired.

    *profile* is the span profile of the catalog format, so protected spans are read as the validators
    read them. Returns the same text with no kinds when nothing could be repaired unambiguously.
    """
    # Nothing to anchor on, or nothing to repair: leave empty and whitespace-only values to the empty check.
    if not source.strip(_EDGE_CHARS) or not output.strip(_EDGE_CHARS):
        return Repair(output)
    kinds: list[str] = []
    text = _align_forms(source, output, profile)
    if text != output:
        kinds.append(NEWLINE_FORM)
    s_lead, _s_core, s_trail = _edge_split(source)
    o_lead, o_core, o_trail = _edge_split(text)
    # An edge whose line breaks match the source's differs only in spaces: always safe to restore. An edge whose
    # breaks differ is restored only if the whole answer then has the source's count (see the module notes).
    lead = s_lead if _REAL_BREAK.findall(s_lead) == _REAL_BREAK.findall(o_lead) else None
    trail = s_trail if _REAL_BREAK.findall(s_trail) == _REAL_BREAK.findall(o_trail) else None
    if lead is None or trail is None:
        trial = (s_lead if lead is None else lead) + o_core + (s_trail if trail is None else trail)
        if _count(trial, profile) == _count(source, profile):
            lead, trail = (s_lead if lead is None else lead), (s_trail if trail is None else trail)
        else:
            # Moving the breaks would change the total: keep the answer's own edge, unrepaired, for review.
            lead = o_lead if lead is None else lead
            trail = o_trail if trail is None else trail
    for old, new in ((o_lead, lead), (o_trail, trail)):
        if old != new:
            kinds.append(EDGE_NEWLINE if _REAL_BREAK.search(old + new) else EDGE_WHITESPACE)
    return Repair(lead + o_core + trail, tuple(dict.fromkeys(kinds)))
