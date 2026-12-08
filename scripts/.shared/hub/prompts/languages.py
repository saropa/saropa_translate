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
    "sr": "Serbian", "sv": "Swedish", "ta": "Tamil",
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
    "sl": "斯洛文尼亚语", "sr": "塞尔维亚语", "sv": "瑞典语", "ta": "泰米尔语",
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


def name(locale: str, table: dict[str, str] = ENGLISH_NAMES, override: str | None = None) -> str:
    """The language name for *locale*: *override*, else by script and region, else the language subtag.

    *override* is the project's own English name for the locale; for another
    table it is translated when it is one of the known English names, and
    used as written otherwise.

    Raises ``UnknownLanguage`` rather than sending the bare tag, so a run
    for a locale nobody named stops before it reaches a model.
    """
    if override:
        # "Brazilian Portuguese" must not sit as English inside a Chinese sentence when the table knows it.
        known = next((tag for tag, english in ENGLISH_NAMES.items()
                      if english.casefold() == override.casefold()), None)
        return table.get(known, override) if known else override
    for key in _candidates(locale):
        if key in table:
            return table[key]
    raise UnknownLanguage(f"no language name for locale {locale!r}")
