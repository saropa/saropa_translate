"""Benchmark locales and the language names each prompt format uses (plan 5.7).

The 24 hub locales are the saropa_lints set. Plan 5.7 runs the full test set
for 12 of them and a 60-string subset for the other 12. Names live here, in
one place, so the Qwen and Index-Translate adapters never disagree on which
locale a run used.
"""
from __future__ import annotations

# Full test set (plan 5.7: "Full set for de, ar, ja, zh, he, bn, hi, th, sw, fil, fa, ur").
FULL_LOCALES: tuple[str, ...] = ("de", "ar", "ja", "zh", "he", "bn", "hi", "th", "sw", "fil", "fa", "ur")
# The other 12 hub locales get the 60-row subset only.
SUBSET_LOCALES: tuple[str, ...] = ("es", "fr", "id", "it", "ko", "nl", "pl", "pt", "ru", "tr", "uk", "vi")
ALL_LOCALES: tuple[str, ...] = FULL_LOCALES + SUBSET_LOCALES

# English names with the script, for the Qwen chat prompt. Written for this
# harness; the ported qwen_engine table is not imported (plan: the harness
# must not reuse that prompt builder).
ENGLISH_NAMES: dict[str, str] = {
    "ar": "Arabic", "bn": "Bengali", "de": "German", "es": "Spanish", "fa": "Persian (Farsi)",
    "fil": "Filipino (Tagalog)", "fr": "French", "he": "Hebrew", "hi": "Hindi",
    "id": "Indonesian", "it": "Italian", "ja": "Japanese", "ko": "Korean", "nl": "Dutch",
    "pl": "Polish", "pt": "Portuguese", "ru": "Russian", "sw": "Swahili", "th": "Thai",
    "tr": "Turkish", "uk": "Ukrainian", "ur": "Urdu", "vi": "Vietnamese",
    "zh": "Simplified Chinese",
}

# Chinese language names for the Index-Translate prompt. The model card says
# its client maps short codes to Chinese language names but does not publish
# the table; these are the standard Chinese names, so the exact strings the
# vendor client uses are unverified.
CHINESE_NAMES: dict[str, str] = {
    "ar": "阿拉伯语", "bn": "孟加拉语", "de": "德语", "es": "西班牙语", "fa": "波斯语",
    "fil": "菲律宾语", "fr": "法语", "he": "希伯来语", "hi": "印地语", "id": "印度尼西亚语",
    "it": "意大利语", "ja": "日语", "ko": "韩语", "nl": "荷兰语", "pl": "波兰语",
    "pt": "葡萄牙语", "ru": "俄语", "sw": "斯瓦希里语", "th": "泰语", "tr": "土耳其语",
    "uk": "乌克兰语", "ur": "乌尔都语", "vi": "越南语", "zh": "简体中文",
}


def parse_locales(raw: str | None) -> list[str]:
    """Comma list to locale codes; empty means all 24; unknown codes raise ValueError."""
    if not raw:
        return list(ALL_LOCALES)
    codes = [c.strip() for c in raw.split(",") if c.strip()]
    unknown = [c for c in codes if c not in ALL_LOCALES]
    if unknown:
        raise ValueError(f"unknown locale(s) {unknown}; known: {', '.join(ALL_LOCALES)}")
    return codes


def is_full(locale: str) -> bool:
    """Whether *locale* runs the full set (else the 60-row subset)."""
    return locale in FULL_LOCALES
