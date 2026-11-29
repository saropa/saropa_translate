"""Script share and leftover English (plan 4.1, WS03 task 7; soft).

Both checks read only the translatable text runs of the parsed value, so
brands, URLs, code spans and placeholders, which stay in Latin letters by
rule, never count as English or as the wrong script.

* ``script.wrong``: for a locale with its own script, under 30% of the
  letters are in it (threshold from ``scripts/.shared/bench/checks.py``);
  for a Latin-script locale, over half of the letters are not Latin.
* ``english.leftover``: the value repeats the English words: either the
  same text, or at least 60% of three or more English words.
"""
from __future__ import annotations

import re
import unicodedata

from hub.spans import IcuBlock, Parsed, Run

from .findings import Finding, finding

# Unicode name prefixes of the main script per non-Latin target language
# (bench/checks.py _SCRIPT plus the i18n bad_translations ranges).
_NATIVE: dict[str, tuple[str, ...]] = {
    "ar": ("ARABIC",), "fa": ("ARABIC",), "ur": ("ARABIC",), "he": ("HEBREW",),
    "bn": ("BENGALI",), "hi": ("DEVANAGARI",), "th": ("THAI",),
    "ja": ("CJK", "HIRAGANA", "KATAKANA"), "zh": ("CJK",), "ko": ("HANGUL",),
    "ru": ("CYRILLIC",), "uk": ("CYRILLIC",),
}
# A native-script share under this is wrong script (bench threshold).
NATIVE_MIN_SHARE = 0.3
# A Latin-script locale with more than this share of non-Latin letters.
FOREIGN_MAX_SHARE = 0.5
# Fewer letters than this are not judged: a brand or an abbreviation.
_MIN_LETTERS = 4
_EN_WORD = re.compile(r"[A-Za-z]{4,}")
LEFTOVER_MIN_WORDS = 3
LEFTOVER_SHARE = 0.6


def run_text(parsed: Parsed) -> str:
    """The translatable text of *parsed*: every run at every ICU depth, space-joined."""
    parts: list[str] = []
    for item in parsed.items:
        if isinstance(item, Run):
            parts.append(item.text)
        elif isinstance(item, IcuBlock):
            # Branch bodies hold the translatable text of an ICU message.
            parts.extend(run_text(b.body) for b in item.branches)
    return " ".join(parts)


def _language(locale: str) -> str:
    """Language subtag, lower case (``pt-BR`` -> ``pt``)."""
    return locale.replace("_", "-").split("-")[0].lower()


def wrong_script(value_text: str, locale: str) -> list[Finding]:
    """script.wrong (soft): letters of the value's text runs mostly in the wrong script."""
    letters = [c for c in value_text if c.isalpha()]
    # Too few letters to judge.
    if len(letters) < _MIN_LETTERS:
        return []
    prefixes = _NATIVE.get(_language(locale))
    if prefixes:
        native = sum(1 for c in letters if unicodedata.name(c, "").startswith(prefixes))
        share = native / len(letters)
        if share < NATIVE_MIN_SHARE:
            return [finding("script.wrong", f"{native} of {len(letters)} letters in the {locale} script",
                            expected=len(letters), actual=native)]
        return []
    # Latin-script locale: count letters of any other script.
    foreign = sum(1 for c in letters if "LATIN" not in unicodedata.name(c, ""))
    if foreign / len(letters) > FOREIGN_MAX_SHARE:
        return [finding("script.wrong", f"{foreign} of {len(letters)} letters not Latin for {locale}",
                        expected=0, actual=foreign)]
    return []


def english_leftover(en_text: str, value_text: str, locale: str) -> list[Finding]:
    """english.leftover (soft): the value keeps the English words instead of translating them."""
    # English targets (en-GB style variants) legitimately share every word.
    if _language(locale) == "en":
        return []
    en_words = {w.lower() for w in _EN_WORD.findall(en_text)}
    # No word of four letters or more: nothing to judge ("OK", "{0}").
    if not en_words:
        return []
    if " ".join(value_text.split()) == " ".join(en_text.split()):
        return [finding("english.leftover", "value text is identical to English")]
    tr_words = {w.lower() for w in _EN_WORD.findall(value_text)}
    kept = en_words & tr_words
    if len(en_words) >= LEFTOVER_MIN_WORDS and len(kept) / len(en_words) >= LEFTOVER_SHARE:
        return [finding("english.leftover", f"{len(kept)} of {len(en_words)} English words kept: "
                        + ", ".join(sorted(kept)[:8]), expected=len(en_words), actual=len(kept))]
    return []
