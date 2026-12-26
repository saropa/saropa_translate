"""The one count definition of the tool (plans/overview_status_and_finish.md section 1).

A translation is one text in one language, and it is in exactly one state:
done (translated and passes every must-pass check), broken (fails one) or
missing. A text with only a warning is done (owner ruling); warnings are a
separate number. Waiting for review never counts against anything (review is
optional). Every screen shows these numbers; no screen works them out again.
"""
from __future__ import annotations


def coverage(languages: list[dict], unreadable: int = 0) -> dict:
    """``{all, done, broken, missing, left, warnings, pct, unreadable}`` from ``project-check.v1`` language rows.

    *unreadable* is the number of language files that could not be read: their
    texts are in no row, so such a project is never 100%. ``pct`` is None when
    there is no text to translate (no percent to show).
    """
    total = sum(r["total"] for r in languages)
    broken = sum(r["broken"] for r in languages)
    missing = sum(r["missing"] for r in languages)
    left = broken + missing
    # Clamped: damaged counts must never print a negative number.
    done = max(0, total - left)
    # Rounded down, so 100 means finished.
    pct = done * 100 // total if total else None
    if unreadable and pct is not None:
        pct = min(pct, 99)
    return {"all": total, "done": done, "broken": broken, "missing": missing, "left": left,
            "warnings": sum(r["warnings"] for r in languages), "pct": pct, "unreadable": unreadable}
