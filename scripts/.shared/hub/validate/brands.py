"""Do-not-translate term count (plan 3.8 last sentence, WS03 task 6).

Brand and do-not-translate terms must appear the English number of times,
in Latin script. The span parser (C1) already finds the terms with
mark-aware word boundaries, from the shared list plus the project's
``dnt_terms``; matching is byte-exact, so a transliterated or translated
term ("Saropa Fusseln", "サロパ") is simply not found and the count drops.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from hub.spans import Span

from .findings import Finding, finding


def compare(en: Sequence[Span], tr: Sequence[Span], path: tuple[str, ...]) -> list[Finding]:
    """dnt.count: every do-not-translate term of one level, the English number of times."""
    want = Counter(s.text for s in en if s.kind == "dnt")
    got = Counter(s.text for s in tr if s.kind == "dnt")
    out = []
    # Sorted for a stable finding order between runs.
    for term in sorted(set(want) | set(got)):
        if want[term] != got[term]:
            out.append(finding("dnt.count", f"{term!r}: English {want[term]}, value {got[term]}",
                               span_kind="dnt", expected=want[term], actual=got[term], branch=path))
    return out
