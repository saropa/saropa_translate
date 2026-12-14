"""Locale tag rules that more than one hub part needs, each written once.

The prompt builder and the validator must agree on which Chinese tags are
Traditional (a model asked for one script and judged against the other fails
every string), and tag spellings differ between projects only in case and
separator.
"""
from __future__ import annotations

# THE target-locale list: the one place that says which languages the hub offers and prepares
# (53 tags, spelled as the hub writes them). Every other copy derives from this or is held equal
# to it by a test (hub/tests/test_locale_list_sync.py): extension/src/screens/tabs/settings.ts
# COMMON_LANGUAGES (TypeScript cannot import Python, so it is a synced literal), the names in
# hub/project_config/schema.py LANGUAGE_NAMES, the flag table in dashboard/js/screens/flags.js,
# and Qwen's supported set.
# Region varieties of a language (WS27: pt-PT, es-419, es-ES, es-MX, fr-CA, fr-FR, zh-CN, zh-HK
# beside the older pt-BR and zh-TW) are entries, because a project ships them as their own files
# and picks one of them as the base the bare tag is written in; the default bases (es-ES, fr-FR,
# zh-CN) are listed too so a project can list a base tag and the picker, flags and prompt names
# know it. Script spellings (zh-Hant) and regions with no variety of their own (ko-KR, de-AT) are
# still not entries: they fold to a listed tag or to their own rule (is_traditional_chinese).
TARGET_LOCALES: tuple[str, ...] = (
    "ar", "bg", "bn", "ca", "cs", "da", "de", "el", "es", "es-419", "es-ES", "es-MX", "et", "fa",
    "fi", "fil", "fr", "fr-CA", "fr-FR", "he", "hi", "hr", "hu", "id", "it", "ja", "ko", "lt", "lv",
    "ms", "nb", "nl", "pl", "pt", "pt-BR", "pt-PT", "ro", "ru", "sk", "sl", "sr", "sv", "sw", "ta",
    "th", "tr", "uk", "ur", "vi", "zh", "zh-CN", "zh-HK", "zh-TW",
)

# Languages written without spaces between words (THE one list): word counts and spacing owed beside
# a token mean nothing there. bo (Tibetan) and dz (Dzongkha) separate syllables with a mark, not a
# word space; yue (Cantonese) is written like zh.
UNSPACED_LANGUAGES = frozenset({"zh", "ja", "th", "lo", "km", "my", "bo", "dz", "yue"})

# Regions that write Chinese in Traditional characters when the tag names no script.
_TRADITIONAL_REGIONS = frozenset({"TW", "HK", "MO"})


def fold(tag: str) -> str:
    """*tag* for comparing: lower case with ``-`` (``pt_BR`` and ``PT-br`` are one tag)."""
    return tag.replace("_", "-").lower()


def language_of(tag: str) -> str:
    """The language subtag of *tag*, lower case (``pt_BR`` -> ``pt``, ``zh-Hant-TW`` -> ``zh``).

    The one reduction every language-keyed check calls (script, invented words,
    infinitive labels, the old detectors, NLLB's fallback). Before WS27 each had
    its own copy of ``split("-")[0].lower()``; one place keeps them from
    disagreeing once region varieties are targets of their own.
    """
    return fold(tag).split("-")[0]


def is_unspaced(tag: str) -> bool:
    """True when the language of *tag* is written without spaces between words (``UNSPACED_LANGUAGES``)."""
    return language_of(tag) in UNSPACED_LANGUAGES


def region_of(tag: str) -> str | None:
    """The region subtag of *tag*, upper case (``es-419`` -> ``419``), or None when it names none.

    BCP 47 shape: a region is two letters or three digits after the language;
    a four-letter script subtag (``zh-Hant-TW``) is skipped, so the region
    after it is still found.
    """
    for part in fold(tag).split("-")[1:]:
        # Two letters (ISO 3166) or three digits (UN M.49, as in es-419) is a region.
        if (len(part) == 2 and part.isalpha()) or (len(part) == 3 and part.isdigit()):
            return part.upper()
    return None


def is_region_variety(tag: str) -> bool:
    """True for a language-region tag listed in TARGET_LOCALES (pt-PT, fr-CA, zh-HK, in any spelling).

    Such a tag names a variety the hub ships as its own file, so a check or
    engine that can only work per language must not quietly treat it as the
    bare language (WS27 Design 11). Regions not listed (de-AT) are not varieties.
    """
    return region_of(tag) is not None and fold(tag) in _FOLDED_TARGETS


# TARGET_LOCALES folded once, for is_region_variety.
_FOLDED_TARGETS = frozenset(fold(t) for t in TARGET_LOCALES)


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
