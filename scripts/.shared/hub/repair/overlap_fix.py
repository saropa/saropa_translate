"""Rule repair for ``icu.selector_overlap``: the overlapped plural branch of an ARB message is cut after a run.

``flutter gen-l10n`` gives ``=1`` and ``one`` (also ``=0``/``zero``, ``=2``/``two``) one slot and warns "The plural
part specified below is overridden by a later plural part". The branch-cutting rules live in
``hub.write.plural_forms`` (shared with its button); this module only lets the after-run clean-up use them, so a
run fixes the overlap without anyone pressing a button.
"""
from __future__ import annotations

from hub.spans.profiles import FLUTTER_PROFILES
from hub.validate import ValidateContext

from .fixes import NO_SAFE_FIX, Fix, NoFix
from . import rule_common

# repair.v1 kind of this rule.
REMOVE_OVERLAP = "remove_plural_overlap"


def overlap_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """*value* with the overridden plural branch removed; NoFix when no branch can be removed safely."""
    # Late import: hub.write imports this package through commit, so a top-level import is circular.
    from hub.write import plural_forms  # noqa: PLC0415

    # Only ARB plurals have the overlap; another profile's "=1"/"one" pair is legitimate.
    if ctx.profile not in FLUTTER_PROFILES:
        raise NoFix(NO_SAFE_FIX)
    ranges = plural_forms.extra_ranges(value, ctx.locale, english)
    # No safe change (a pair left for a hand edit): the row stays on Problems.
    if not ranges:
        raise NoFix(NO_SAFE_FIX)
    after = plural_forms.cut(value, ranges)
    # A removal only hides text gen-l10n already ignored; an inserted "=0" is new text a person should read.
    inserted = any(new for _start, _end, new in ranges)
    return rule_common.diff_fix(REMOVE_OVERLAP, value, after, needs_review=inserted)
