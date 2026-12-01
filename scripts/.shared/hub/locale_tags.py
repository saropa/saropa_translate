"""Locale tag rules that more than one hub part needs, each written once.

The prompt builder and the validator must agree on which Chinese tags are
Traditional (a model asked for one script and judged against the other fails
every string), and tag spellings differ between projects only in case and
separator.
"""
from __future__ import annotations

# THE target-locale list: the one place that says which languages the hub offers and prepares
# (45 tags, spelled as the hub writes them). Every other copy derives from this or is held equal
# to it by a test (hub/tests/test_locale_list_sync.py): extension/src/screens/tabs/settings.ts
# COMMON_LANGUAGES (TypeScript cannot import Python, so it is a synced literal), the names in
# hub/project_config/schema.py LANGUAGE_NAMES, the flag table in dashboard/js/screens/flags.js,
# and Qwen's supported set. Variant spellings (pt-PT, zh-Hant, ko-KR) are not entries: they fold
# to a listed tag or to its own rule (is_traditional_chinese), so they are not a second language.
TARGET_LOCALES: tuple[str, ...] = (
    "ar", "bg", "bn", "ca", "cs", "da", "de", "el", "es", "et", "fa", "fi", "fil", "fr", "he",
    "hi", "hr", "hu", "id", "it", "ja", "ko", "lt", "lv", "ms", "nb", "nl", "pl", "pt", "pt-BR",
    "ro", "ru", "sk", "sl", "sr", "sv", "sw", "ta", "th", "tr", "uk", "ur", "vi", "zh", "zh-TW",
)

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
