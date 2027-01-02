"""The one count definition of the tool (plans/overview_status_and_finish.md section 1).

A translation is one text in one language, and it is in exactly one state:
done (translated and passes every must-pass check), broken (fails one) or
missing. A text with only a warning is done (owner ruling); warnings are a
separate number. Waiting for review never counts against anything (review is
optional). Every screen shows these numbers; no screen works them out again.

Regional English and region versions the rules have still to write are missing
too (owner ruling: regional English is included everywhere). ``next`` says what
closes the texts left (``next_step``), and its parts add up to ``left``.
"""
from __future__ import annotations

from .next_step import STEPS


def coverage(languages: list[dict], unreadable: int = 0) -> dict:
    """``{all, done, broken, missing, left, next, warnings, pct, unreadable}`` from ``project-check.v1`` language rows.

    *unreadable* is the number of language files that could not be read: their
    texts are in no row, so such a project is never 100%. ``pct`` is None when
    there is no text to translate (no percent to show). ``next`` is None when
    any language's split is not known.
    """
    total = sum(r["total"] for r in languages)
    broken = sum(r["broken"] for r in languages)
    # Fix: texts the rules still owe were in no state, so they read as done and a project could show 100% without them.
    missing = sum(r["missing"] + r.get("rules_pending", 0) for r in languages)
    left = broken + missing
    # Clamped: damaged counts must never print a negative number.
    done = max(0, total - left)
    # Rounded down, so 100 means finished.
    pct = done * 100 // total if total else None
    if unreadable and pct is not None:
        pct = min(pct, 99)
    parts = [r.get("next") for r in languages]
    split = None if any(p is None for p in parts) else {step: sum(p[step] for p in parts) for step in STEPS}
    return {"all": total, "done": done, "broken": broken, "missing": missing, "left": left, "next": split,
            "warnings": sum(r["warnings"] for r in languages), "pct": pct, "unreadable": unreadable}
