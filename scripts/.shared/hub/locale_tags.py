"""Locale tag rules that more than one hub part needs, each written once.

The prompt builder and the validator must agree on which Chinese tags are
Traditional (a model asked for one script and judged against the other fails
every string), and tag spellings differ between projects only in case and
separator.
"""
from __future__ import annotations

# Regions that write Chinese in Traditional characters when the tag names no script.
_TRADITIONAL_REGIONS = frozenset({"TW", "HK", "MO"})


def fold(tag: str) -> str:
    """*tag* for comparing: lower case with ``-`` (``pt_BR`` and ``PT-br`` are one tag)."""
    return tag.replace("_", "-").lower()


def is_traditional_chinese(locale: str) -> bool:
    """True for a Chinese locale written in Traditional characters.

    A script subtag decides when one is written (``zh-Hans-TW`` is
    Simplified); otherwise the region does.
    """
    parts = fold(locale).split("-")
    if parts[0] != "zh":
        return False
    # BCP 47 shape: a script is the four-letter subtag.
    script = next((p for p in parts[1:] if len(p) == 4 and p.isalpha()), None)
    if script is not None:
        return script == "hant"
    return any(p.upper() in _TRADITIONAL_REGIONS for p in parts[1:])
