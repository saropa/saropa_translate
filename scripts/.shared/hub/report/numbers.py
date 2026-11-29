"""Number rules for every report and page (hub plan 4.4, WS08 task 2).

Plan 4.4: reports never round to 100% and never call machine output
"correct". Two rules follow, kept in this one module so the Markdown, CSV,
HTML and JSON outputs cannot disagree:

1. A share is floored to one decimal, never rounded, so 2426 of 2427
   (99.958...) shows ``99.9``, not ``100.0``.
2. The headline share of a locale is ``clean``: keys present with no
   finding at all, over the total. It reaches 100 only when every key is
   present and no check flagged any of them, which is the only case in
   which a report may show 100%. ``present`` is shown as a count, never as
   a percentage, because "100% present" with open findings would read as
   "done".
"""
from __future__ import annotations

# One decimal place: the precision every page shows.
_SCALE = 10


def floor_share(part: int, whole: int) -> str | None:
    """``part / whole`` as a percentage floored to one decimal (``"99.9"``), or None when *whole* is 0.

    Integer arithmetic only, so no float rounding can lift 99.95 to 100.0.
    A zero total has no share: pages show "no keys" instead of 0% or 100%.
    """
    # Nothing to measure: a share of an empty set would be invented.
    if whole <= 0:
        return None
    # Clamp, so a damaged count can never print more than the whole.
    part = max(0, min(part, whole))
    tenths = (part * 100 * _SCALE) // whole
    return f"{tenths // _SCALE}.{tenths % _SCALE}"


def is_clean(total: int, present: int, flagged: int) -> bool:
    """True when every key is present and none has a finding (the only 100% case)."""
    return total > 0 and present == total and flagged == 0


def clean_count(present: int, flagged: int) -> int:
    """Present keys without any finding; never below zero."""
    return max(0, present - flagged)
