"""Language names the prompt adapters use for each target locale.

Copied from the benchmark's table (``scripts/.shared/bench/locales.py``),
not imported: the hub does not import ``bench`` at run time (WS10 plan).
Regional tags fall back to their language (``pt-BR`` -> ``pt``) except
where the region changes the language name the model needs (Traditional
Chinese, European Portuguese). The Chinese names for Index-Translate are
the standard ones; the vendor client's exact strings are unverified (same
note as the benchmark adapter).
"""
from __future__ import annotations

# English names with the script, for English-instruction prompts.
ENGLISH_NAMES: dict[str, str] = {
    "ar": "Arabic", "bn": "Bengali", "de": "German", "es": "Spanish", "fa": "Persian (Farsi)",
    "fil": "Filipino (Tagalog)", "fr": "French", "he": "Hebrew", "hi": "Hindi",
    "id": "Indonesian", "it": "Italian", "ja": "Japanese", "ko": "Korean", "nl": "Dutch",
    "pl": "Polish", "pt": "Portuguese", "pt-PT": "European Portuguese", "pt-BR": "Brazilian Portuguese",
    "ru": "Russian", "sw": "Swahili", "th": "Thai", "tr": "Turkish", "uk": "Ukrainian", "ur": "Urdu",
    "vi": "Vietnamese", "zh": "Simplified Chinese", "zh-TW": "Traditional Chinese",
    "zh-Hant": "Traditional Chinese",
}

# Chinese names, for the Index-Translate prompt formats.
CHINESE_NAMES: dict[str, str] = {
    "ar": "阿拉伯语", "bn": "孟加拉语", "de": "德语", "es": "西班牙语", "fa": "波斯语",
    "fil": "菲律宾语", "fr": "法语", "he": "希伯来语", "hi": "印地语", "id": "印度尼西亚语",
    "it": "意大利语", "ja": "日语", "ko": "韩语", "nl": "荷兰语", "pl": "波兰语",
    "pt": "葡萄牙语", "ru": "俄语", "sw": "斯瓦希里语", "th": "泰语", "tr": "土耳其语",
    "uk": "乌克兰语", "ur": "乌尔都语", "vi": "越南语", "zh": "简体中文", "zh-TW": "繁体中文",
    "zh-Hant": "繁体中文",
}


class UnknownLanguage(LookupError):
    """No name for a locale: the prompt would have to guess what language to write."""


def name(locale: str, table: dict[str, str] = ENGLISH_NAMES) -> str:
    """The language name for *locale*: exact tag, then the language subtag.

    Raises ``UnknownLanguage`` rather than sending the bare tag, so a run
    for a locale nobody named stops before it reaches a model.
    """
    tag = locale.replace("_", "-")
    # The exact tag first: pt-PT and zh-TW have their own names.
    if tag in table:
        return table[tag]
    lang = tag.split("-")[0].lower()
    if lang in table:
        return table[lang]
    raise UnknownLanguage(f"no language name for locale {locale!r}")
