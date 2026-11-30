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
    "pt": "葡萄牙语", "pt-BR": "巴西葡萄牙语", "pt-PT": "欧洲葡萄牙语", "ru": "俄语", "sw": "斯瓦希里语", "th": "泰语", "tr": "土耳其语",
    "uk": "乌克兰语", "ur": "乌尔都语", "vi": "越南语", "zh": "简体中文", "zh-TW": "繁体中文",
    "zh-Hant": "繁体中文",
}


class UnknownLanguage(LookupError):
    """No name for a locale: the prompt would have to guess what language to write."""


# Regions whose Chinese is written in Traditional characters when the tag names no script.
_TRADITIONAL_REGIONS = frozenset({"TW", "HK", "MO"})


def _candidates(locale: str) -> list[str]:
    """Table keys to try for *locale*, most specific first, in the tables' letter case."""
    parts = locale.replace("_", "-").split("-")
    lang = parts[0].lower()
    # BCP 47 shapes: a script is four letters; a region is two letters or three digits.
    script = next((p.title() for p in parts[1:] if len(p) == 4 and p.isalpha()), None)
    region = next((p.upper() for p in parts[1:]
                   if (len(p) == 2 and p.isalpha()) or (len(p) == 3 and p.isdigit())), None)
    if lang == "zh":
        # The script decides when written (zh-Hans-TW is Simplified); otherwise the region does.
        traditional = script == "Hant" or (script is None and region in _TRADITIONAL_REGIONS)
        return ["zh-Hant" if traditional else "zh"]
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
