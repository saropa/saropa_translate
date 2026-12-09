"""Language names the prompt adapters use for each target locale.

Copied from the benchmark's table (``scripts/.shared/bench/locales.py``),
not imported: the hub does not import ``bench`` at run time (WS10 plan).
Tags are matched without regard to case or ``-``/``_``. Regional tags fall
back to their language (``de-AT`` -> ``de``) except where the script or
region changes the name the model needs (Traditional Chinese, Brazilian and
European Portuguese). A project may give its own name for a locale
(``language_names`` in its config), which wins. The Chinese names for Index-Translate are
the standard ones; the vendor client's exact strings are unverified (same
note as the benchmark adapter).
"""
from __future__ import annotations

import functools
import re
import unicodedata

from hub.locale_tags import is_traditional_chinese

# English names with the script, for English-instruction prompts.
ENGLISH_NAMES: dict[str, str] = {
    "ar": "Arabic", "bn": "Bengali", "de": "German", "es": "Spanish", "fa": "Persian (Farsi)",
    "fil": "Filipino (Tagalog)", "fr": "French", "he": "Hebrew", "hi": "Hindi",
    "id": "Indonesian", "it": "Italian", "ja": "Japanese", "ko": "Korean", "nl": "Dutch",
    "pl": "Polish", "pt": "Portuguese", "pt-PT": "European Portuguese", "pt-BR": "Brazilian Portuguese",
    "ru": "Russian", "sw": "Swahili", "th": "Thai", "tr": "Turkish", "uk": "Ukrainian", "ur": "Urdu",
    "vi": "Vietnamese", "zh": "Simplified Chinese", "zh-TW": "Traditional Chinese (Taiwan)",
    "zh-Hant": "Traditional Chinese",
    # WS27 region varieties: the model must be told which variety to write, so each gets its own name.
    "es-ES": "European Spanish", "es-419": "Latin American Spanish", "es-MX": "Mexican Spanish",
    "fr-FR": "European French", "fr-CA": "Canadian French",
    "zh-CN": "Simplified Chinese (Mainland China)", "zh-HK": "Traditional Chinese (Hong Kong)",
    # Fix (owner report): these 19 target languages had no name, so name() raised and the language
    # table showed the bare tag ("bg") instead of "Bulgarian". Every hub.locale_tags.TARGET_LOCALES
    # tag now has one (test_locale_list_sync holds it so). Plain names, as schema.LANGUAGE_NAMES has.
    "bg": "Bulgarian", "ca": "Catalan", "cs": "Czech", "da": "Danish", "el": "Greek", "et": "Estonian",
    "fi": "Finnish", "hr": "Croatian", "hu": "Hungarian", "lt": "Lithuanian", "lv": "Latvian",
    "ms": "Malay", "nb": "Norwegian Bokmal", "ro": "Romanian", "sk": "Slovak", "sl": "Slovenian",
    "sv": "Swedish", "ta": "Tamil",
    # Fix (review): a bare "Serbian" let the model write Latin or Cyrillic, while hub.validate.script
    # checks sr as Cyrillic; the name names the script, as Persian (Farsi) and the Chinese rows do.
    "sr": "Serbian (Cyrillic)",
}

# Chinese names, for the Index-Translate prompt formats.
CHINESE_NAMES: dict[str, str] = {
    "ar": "阿拉伯语", "bn": "孟加拉语", "de": "德语", "es": "西班牙语", "fa": "波斯语",
    "fil": "菲律宾语", "fr": "法语", "he": "希伯来语", "hi": "印地语", "id": "印度尼西亚语",
    "it": "意大利语", "ja": "日语", "ko": "韩语", "nl": "荷兰语", "pl": "波兰语",
    "pt": "葡萄牙语", "pt-BR": "巴西葡萄牙语", "pt-PT": "欧洲葡萄牙语", "ru": "俄语", "sw": "斯瓦希里语", "th": "泰语", "tr": "土耳其语",
    "uk": "乌克兰语", "ur": "乌尔都语", "vi": "越南语", "zh": "简体中文", "zh-TW": "繁体中文（台湾）",
    "zh-Hant": "繁体中文",
    # WS27 region varieties, matching the English rows above.
    "es-ES": "欧洲西班牙语", "es-419": "拉丁美洲西班牙语", "es-MX": "墨西哥西班牙语",
    "fr-FR": "欧洲法语", "fr-CA": "加拿大法语",
    "zh-CN": "简体中文（中国大陆）", "zh-HK": "繁体中文（香港）",
    # Fix (owner report: Finnish failed with UnknownLanguage 'fi'): the 19 target languages added to
    # ENGLISH_NAMES had no row here, so the Index-Translate prompt raised for them. Standard Chinese
    # names, same rows as the English block above; test_locale_list_sync holds both tables complete.
    "bg": "保加利亚语", "ca": "加泰罗尼亚语", "cs": "捷克语", "da": "丹麦语", "el": "希腊语",
    "et": "爱沙尼亚语", "fi": "芬兰语", "hr": "克罗地亚语", "hu": "匈牙利语", "lt": "立陶宛语",
    "lv": "拉脱维亚语", "ms": "马来语", "nb": "书面挪威语", "ro": "罗马尼亚语", "sk": "斯洛伐克语",
    "sl": "斯洛文尼亚语", "sv": "瑞典语", "ta": "泰米尔语",
    # Same fix as the English row: the script is named, so the prompt agrees with the Cyrillic check.
    "sr": "塞尔维亚语（西里尔字母）",
}


class UnknownLanguage(LookupError):
    """No name for a locale: the prompt would have to guess what language to write."""


def _candidates(locale: str) -> list[str]:
    """Table keys to try for *locale*, most specific first, in the tables' letter case."""
    parts = locale.replace("_", "-").split("-")
    lang = parts[0].lower()
    # BCP 47 shape: a region is two letters or three digits.
    region = next((p.upper() for p in parts[1:]
                   if (len(p) == 2 and p.isalpha()) or (len(p) == 3 and p.isdigit())), None)
    if lang == "zh":
        # Shared with the script check, so the prompt asks for what the validator expects.
        script_row = "zh-Hant" if is_traditional_chinese(locale) else "zh"
        # Fix (WS27): this returned only the script row, so the zh-TW, zh-HK and zh-CN names were
        # never read. A region row comes first now; the script row stays the fallback for bare zh,
        # zh-Hant and regions with no row. A tag that names a script against its region's usual one
        # (zh-Hans-TW) skips the region row, which names the region's usual script.
        script = next((p.lower() for p in parts[1:] if len(p) == 4 and p.isalpha()), None)
        if region and script is None:
            return [f"zh-{region}", script_row]
        return [script_row]
    # Elsewhere only the region has names of its own; a script between them is skipped.
    return [f"{lang}-{region}", lang] if region else [lang]


# A trailing "(...)" qualifier, as in "Persian (Iran)"; dropped only as a second try (see _tag_for_english).
_TRAILING_PARENS = re.compile(r"\s*\(([^()]*)\)\s*$")
# Qualifier words that name a script. Such a qualifier changes what the model must write
# ("Serbian (Latin)" is not the Cyrillic sr row), so it is never dropped to find a match.
_SCRIPT_WORDS = frozenset({"latin", "cyrillic", "arabic", "devanagari", "simplified", "traditional",
                           "hans", "hant", "latn", "cyrl", "arab", "deva"})


def _fold_name(text: str) -> str:
    """*text* compared loosely: accents stripped, spaces collapsed, case folded.

    Why: a project override is typed by a person, so "Norwegian Bokmål" must
    meet the table's "Norwegian Bokmal". NFKD splits each accented letter into
    its base letter and a combining mark, and the marks are dropped.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    bare = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(bare.split()).casefold()


@functools.lru_cache(maxsize=1)
def _english_index() -> dict[str, str]:
    """Folded English name -> tag, from both English tables (read, not copied, so neither is duplicated).

    Fix (review of the Finnish fix): only ENGLISH_NAMES was matched, so an
    override spelled as the project picker writes it (schema.LANGUAGE_NAMES:
    "Persian", "Filipino", "Portuguese (Brazil)") reached the Chinese prompt
    in English. The picker's names are added; where both tables give one name,
    the prompt table's tag wins (it is read first and setdefault keeps it).
    Imported here, not at module top: schema imports hub.variants, which
    imports this module lazily, and a top-level import would risk a cycle.
    """
    from hub.project_config.schema import LANGUAGE_NAMES  # noqa: PLC0415 - see docstring
    index: dict[str, str] = {}
    for source in (ENGLISH_NAMES, LANGUAGE_NAMES):
        for tag, english in source.items():
            index.setdefault(_fold_name(english), tag)
    return index


def _tag_for_english(override: str) -> str | None:
    """The tag whose English name *override* is, or None when no table names it.

    The full name is tried first, so "Spanish (Latin America)" keeps its
    region row (es-419) instead of falling to plain Spanish. Only when that
    misses is a trailing parenthetical dropped ("Finnish (Suomi)" -> Finnish).
    """
    index = _english_index()
    folded = _fold_name(override)
    if folded in index:
        return index[folded]
    match = _TRAILING_PARENS.search(override)
    # No qualifier to drop: the name is simply unknown.
    if match is None:
        return None
    # A script qualifier must not be dropped: the bare name's row may name another script.
    if _SCRIPT_WORDS & set(re.split(r"[\s,/]+", _fold_name(match.group(1)))):
        return None
    # Second try: the name without its qualifier, for a qualifier no table spells.
    stripped = _fold_name(override[:match.start()])
    return index.get(stripped) if stripped else None


def name(locale: str, table: dict[str, str] = ENGLISH_NAMES, override: str | None = None) -> str:
    """The language name for *locale*: *override*, else by script and region, else the language subtag.

    *override* is the project's own English name for the locale; for another
    table it is translated when it is one of the known English names (either
    English table, accents and case ignored), and used as written otherwise.

    Raises ``UnknownLanguage`` rather than sending the bare tag, so a run
    for a locale nobody named stops before it reaches a model.
    """
    if override:
        # The English table takes the override as written: it is the project's own wording.
        if table is ENGLISH_NAMES:
            return override
        # "Brazilian Portuguese" must not sit as English inside a Chinese sentence when the table knows it.
        known = _tag_for_english(override)
        return table.get(known, override) if known else override
    for key in _candidates(locale):
        if key in table:
            return table[key]
    raise UnknownLanguage(f"no language name for locale {locale!r}")
