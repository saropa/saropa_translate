"""Native language names (endonyms) and the brand-like names the script checks must not judge.

A language list inside a translated string shows each language in its OWN
script ("עברית, हिन्दी, Русский" inside a Hebrew value). The script checks
(``script.foreign_letters``, ``script.wrong``, ``script.variant``) would flag
the Devanagari and Cyrillic letters as a mixed-in script, a false hard
failure on every such list. ``strip_endonyms`` removes whole names before
those checks read the text (ported from saropa.com
``validate_tm_integrity.strip_endonyms`` and its ``ENDONYMS`` table).

Validators never repair: the strip only decides what the script checks look
at; the stored value is never changed.

``saropa_*`` package names and the ``#saropaapp`` hashtag are ASCII, so no
script check reads them as another script; ``is_saropa_name`` names that rule
in one place so a test (and any future brand check) can pin it.
"""
from __future__ import annotations

import re
import unicodedata

# One name per language, in its own script. Source: the saropa.com ENDONYMS table
# (23 languages) widened to every hub target language (hub.locale_tags.TARGET_LOCALES),
# plus the English and Chinese-script names a language picker shows. A name is
# only a whole-word match (see strip_endonyms), so a short name cannot hide a
# stray word that merely contains its letters.
ENDONYMS: dict[str, str] = {
    "en": "English", "en-GB": "English (UK)",
    "ar": "العربية", "bg": "Български", "bn": "বাংলা", "ca": "Català", "cs": "Čeština",
    "da": "Dansk", "de": "Deutsch", "el": "Ελληνικά", "es": "Español", "et": "Eesti",
    "fa": "فارسی", "fi": "Suomi", "fil": "Filipino", "fr": "Français", "he": "עברית",
    "hi": "हिन्दी", "hr": "Hrvatski", "hu": "Magyar", "id": "Bahasa Indonesia", "it": "Italiano",
    "ja": "日本語", "ko": "한국어", "lt": "Lietuvių", "lv": "Latviešu", "ms": "Bahasa Melayu",
    "nb": "Norsk bokmål", "nl": "Nederlands", "pl": "Polski", "pt": "Português",
    "pt-BR": "Português (Brasil)", "ro": "Română", "ru": "Русский", "sk": "Slovenčina",
    "sl": "Slovenščina", "sr": "Српски", "sv": "Svenska", "sw": "Kiswahili", "ta": "தமிழ்",
    "th": "ไทย", "tr": "Türkçe", "uk": "Українська", "ur": "اردو", "vi": "Tiếng Việt",
    # The two Chinese writings are both shown in a picker, so both names are known.
    "zh": "中文", "zh-Hans": "简体中文", "zh-Hant": "繁體中文",
    # Regional target languages (hub.locale_tags.TARGET_LOCALES): without a row of their own a list that holds
    # native names would have to fall back to the bare language name for them (native_name below).
    "es-ES": "Español (España)", "es-419": "Español (Latinoamérica)", "es-MX": "Español (México)",
    "fr-FR": "Français (France)", "fr-CA": "Français (Canada)", "pt-PT": "Português (Portugal)",
    "zh-CN": "简体中文 (中国大陆)", "zh-TW": "繁體中文 (台灣)", "zh-HK": "繁體中文 (香港)",
}


def native_name(tag: str) -> str | None:
    """The language's name in its own script, or None when this table has none for *tag*.

    Why here: this table is the one place the hub keeps native names (the script checks read it too), so a
    language list that holds native names (``locale_register``) takes them from here instead of a second copy.
    The exact tag is tried first (``pt-BR``), then its language subtag (``de-AT`` -> ``de``); case and ``_`` vs
    ``-`` do not matter.
    """
    folded = {key.lower(): value for key, value in ENDONYMS.items()}
    norm = tag.strip().replace("_", "-").lower()
    if norm in folded:
        return folded[norm]
    # A region with no row of its own reads as its language: the closest honest native name.
    return folded.get(norm.split("-")[0])

# Longest name first, so "English (UK)" is tried before "English" and "Português (Brasil)"
# before "Português"; a shorter name must never eat the head of a longer one.
_NAME_RE = re.compile("|".join(re.escape(n) for n in sorted(set(ENDONYMS.values()), key=len, reverse=True)))


def _is_word_char(ch: str) -> bool:
    """True for a letter, combining mark or digit in any script.

    ``str.isalnum`` misses combining marks (Devanagari, Hebrew and Arabic vowel signs), which
    would let a name glued to a mark-extended word count as a whole name.
    """
    return unicodedata.category(ch)[0] in "LMN"


def strip_endonyms(text: str) -> str:
    """*text* with each whole native language name replaced by a space.

    Whole name only: a match touching a word character on either side stays,
    so a stray word that merely contains a name's letters is still judged.
    The space keeps neighbors from fusing into a new word. Text with no
    non-ASCII character holds no endonym but "English" (Latin, never judged)
    and is returned as it is.
    """
    if text.isascii():
        return text

    def _replace(match: re.Match) -> str:
        """The space for a standalone name, the name itself when it is glued to a word."""
        before = text[match.start() - 1] if match.start() > 0 else " "
        after = text[match.end()] if match.end() < len(text) else " "
        # Glued to a word: not a standalone name, leave it for the checks.
        return match.group() if _is_word_char(before) or _is_word_char(after) else " "

    return _NAME_RE.sub(_replace, text)


# saropa_lints, saropa_drift_advisor ... and the #saropaapp hashtag: ASCII brand-like names.
_SAROPA_NAME = re.compile(r"(?:\bsaropa_[a-z0-9_]+|#saropaapp)", re.IGNORECASE)


def strip_saropa_names(text: str) -> str:
    """*text* with each ``saropa_*`` name and ``#saropaapp`` replaced by a space.

    These ASCII names are copied from the English as written in every language. Left in, their
    Latin letters would count as "not the language's script" (``script.wrong``) and as English
    words kept (``english.leftover``) in a value that is translated correctly around them.
    """
    return _SAROPA_NAME.sub(" ", text)


def is_saropa_name(token: str) -> bool:
    """True when *token* is a ``saropa_*`` package name or the ``#saropaapp`` hashtag.

    Such a token is copied from the English source as written in every language, so it
    is never a mangled brand and never a foreign script (it is pure ASCII).
    """
    return _SAROPA_NAME.fullmatch(token) is not None
