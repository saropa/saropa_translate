"""Script checks and leftover English (plan 4.1, WS03 task 7).

Two hard checks name single characters that can never be right:

* ``script.variant``: a Simplified Chinese character in a Traditional
  Chinese locale (zh-TW, zh-HK, zh-MO, zh-Hant);
* ``script.foreign_letters``: a Sindhi or Arabic letter in Urdu, and (since
  validator version 8) in any language with a known script, a letter of a
  script that is neither its own, Latin, nor one English uses.

The two soft checks read only the translatable text runs of the parsed value, so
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
from functools import lru_cache

from hub.locale_tags import fold, is_traditional_chinese, language_of
from hub.spans import IcuBlock, Parsed, Run, Span

from .endonyms import strip_endonyms, strip_saropa_names
from .findings import Finding, finding
from .latin_text import FUNCTION_WORDS, blank, kept_terms
from .passthrough import is_invariant_term

# Unicode name prefixes of the main script per non-Latin target language
# (bench/checks.py _SCRIPT plus the i18n bad_translations ranges).
_NATIVE: dict[str, tuple[str, ...]] = {
    "ar": ("ARABIC",), "fa": ("ARABIC",), "ur": ("ARABIC",), "he": ("HEBREW",),
    "bn": ("BENGALI",), "hi": ("DEVANAGARI",), "th": ("THAI",),
    "ja": ("CJK", "HIRAGANA", "KATAKANA"), "zh": ("CJK",), "ko": ("HANGUL",),
    "ru": ("CYRILLIC",), "uk": ("CYRILLIC",),
    # Fix: Greek, Bulgarian and Tamil were missing, so wrong_script judged them as Latin-script locales and flagged
    # every correct value ("76 of 76 letters not Latin for el"): about 20,000 false findings, which flooded the
    # Problems window. Each now has its own script to be judged by.
    "el": ("GREEK",), "bg": ("CYRILLIC",), "ta": ("TAMIL",),
}
# A native-script share under this is wrong script (bench threshold).
NATIVE_MIN_SHARE = 0.3
# A Latin-script locale with more than this share of non-Latin letters.
FOREIGN_MAX_SHARE = 0.5
# Fewer letters than this are not judged: a brand or an abbreviation.
_MIN_LETTERS = 4
# Fix: the pattern was ASCII-only, so the French "unit\u00e9" was read as the English word "unit" (its first four
# letters) and counted as kept. A Unicode letter run keeps an accented word whole, so it no longer equals English.
_EN_WORD = re.compile(r"[^\W\d_]{4,}")
LEFTOVER_MIN_WORDS = 3
LEFTOVER_SHARE = 0.6
# Audit fix (docs/analysis/checker_exemptions_audit.md): an English function word left standing beside native text
# ("依存関係 in pubspec.yaml") is an English word kept, which the 4-letter word count cannot see. The word list is
# latin_text.FUNCTION_WORDS, the one list that also keeps these words from being read as command words.
_PLAIN_WORD = re.compile(r"[A-Za-z]+")
# Round, square, full-width and corner brackets with their content.
_BRACKETED = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|（[^（）]*）|「[^「」]*」|『[^『』]*』")


def _split_script_runs(text: str) -> str:
    """*text* with a space wherever a Latin letter touches a letter of another script, so each run reads alone.

    Audit fix: the Unicode word pattern added for the French "unité" also joins Latin letters to CJK or Cyrillic
    letters written without a space ("Drift debug serverを選択", "ВлияниеCascade Delete"), so the English words in
    them were read as one foreign word and stopped counting as kept. Splitting at the script change restores that
    and keeps an accented Latin word whole.
    """
    out: list[str] = []
    prev_latin: bool | None = None
    for ch in text:
        if ch.isalpha():
            latin = _name(ch).startswith("LATIN")
            # A change between a Latin and a non-Latin letter ends the run.
            if prev_latin is not None and latin != prev_latin:
                out.append(" ")
            prev_latin = latin
        else:
            prev_latin = None
        out.append(ch)
    return "".join(out)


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


def split_text(parsed: Parsed, span_mark: str = "\n") -> str:
    """The top-level runs of *parsed* with *span_mark* (a newline) where a protected span stands.

    *span_mark* lets a check tell a typed line break from a span: ``loop.adjacent`` reads a repeat
    across a real line break but never across a span, so it passes its own marker.

    For checks about neighboring words and commas: ``run_text`` closes the gap a
    placeholder, brand or tag leaves, which makes its two sides look adjacent.
    Edge whitespace spans are plain spaces. ICU blocks are not read (callers skip ICU values).
    """
    parts: list[str] = []
    for item in parsed.items:
        if isinstance(item, Run):
            parts.append(item.text)
        elif isinstance(item, Span):
            if item.kind in ("lead_ws", "trail_ws"):
                parts.append(" ")
            # The parser reads a line break as a span too; with a marker of the caller's own it stays a
            # line break, so a repeat across it ("idrettsdag" / "Idrettsdag") is still seen as neighbors.
            elif item.kind == "newline" and span_mark != "\n":
                parts.append("\n")
            else:
                parts.append(span_mark)
    return "".join(parts)


def _language(locale: str) -> str:
    """Language subtag, lower case (``pt-BR`` -> ``pt``).

    Through ``locale_tags.language_of`` (WS27): one reduction for every check,
    so a region variety (fr-CA) is judged by its language's script here.
    """
    return language_of(locale)


# GB2312 level 1 (the 3755 common Simplified Chinese characters) ends at lead
# byte 0xD7. Level 2 is left out: it holds rare characters that both writing
# systems share and Big5 merely lacks, which would be false positives.
_GB_LEVEL1_LEAD = range(0xB0, 0xD8)
# Common characters Big5 (cp950) lacks that Traditional text still uses: Hong
# Kong standard forms and accepted variants. Precision over recall.
# The last four are the Hong Kong forms of "lie down", "chimney" and "scallion"
# and the cheque numeral three; they were reported as Simplified.
_SHARED_FORMS = frozenset("着凉减决况冲凑猫温户内脱悦税兑蜕麽踪卧囱葱叁")
# Simplified forms Big5 does carry (as archaic characters) but modern
# Traditional text writes otherwise (U+590D for U+8907, U+5FA9 or U+8986).
_EXTRA_SIMPLIFIED = frozenset("复")


def _encodes(char: str, codec: str) -> bool:
    """True when the standard-library *codec* has *char*."""
    try:
        char.encode(codec)
    except UnicodeEncodeError:
        return False
    return True


@lru_cache(maxsize=4096)
def _is_simplified_only(char: str) -> bool:
    """True when *char* is a common Simplified character that Traditional text does not use.

    The standard library's codec tables stand in for a character list (no
    download, no dependency): a common GB2312 character that Big5 cannot
    encode is a Simplified form. Characters the two systems share, and many
    Simplified forms that are also old Traditional characters, are in Big5,
    so they are never reported.
    """
    if char in _EXTRA_SIMPLIFIED:
        return True
    # Below the CJK ideographs, or a shared form: not evidence.
    if char < "\u3400" or char in _SHARED_FORMS or not _encodes(char, "gb2312"):
        return False
    return char.encode("gb2312")[0] in _GB_LEVEL1_LEAD and not _encodes(char, "cp950")


def is_simplified_only(char: str) -> bool:
    """Public name of the Simplified-only test, for WS27 written-in detection (one rule, not a copy)."""
    return _is_simplified_only(char)


@lru_cache(maxsize=4096)
def is_traditional_only(char: str) -> bool:
    """True when *char* is a common Traditional character that Simplified text does not use (WS27 Design 6b).

    The mirror of :func:`_is_simplified_only` with the same codec tables: a
    CJK character Big5 encodes and GB2312 cannot. Shared forms are in both
    tables, so they are never evidence either way.
    """
    # Below the CJK ideographs, or a shared form: not evidence.
    if char < "㐀" or char in _SHARED_FORMS:
        return False
    return _encodes(char, "cp950") and not _encodes(char, "gb2312")


def simplified_in_traditional(english: str, value_text: str, locale: str) -> list[Finding]:
    """script.variant (hard): Simplified characters in a Traditional Chinese value."""
    # Only Traditional locales are judged; these characters are correct elsewhere.
    if not is_traditional_chinese(locale):
        return []
    # Native language names ("简体中文" in a language list) are written in their own script on purpose.
    value_text = strip_endonyms(value_text)
    # A character English itself shows (a language picker's autonym) is excused.
    hits = [c for c in value_text if c not in english and _is_simplified_only(c)]
    if not hits:
        return []
    shown = " ".join(f"{c} U+{ord(c):04X}" for c in list(dict.fromkeys(hits))[:8])
    return [finding("script.variant", f"Simplified characters in {locale}: {shown}",
                    expected=0, actual=len(hits))]


# Sindhi and Arabic share Urdu's script, so script.wrong passes them. Copied
# from i18n/bad_translations.py (a test pins the two copies together): letters
# of Sindhi (some also Saraiki or Pashto) outside the Urdu alphabet, and the
# Arabic yeh, kaf, teh marbuta and alef maksura that Urdu writes otherwise.
_SINDHI_ONLY = re.compile(
    "[\u067a\u067b\u067d\u067f\u0680\u0683\u0684\u0687\u068a\u068c\u068d\u068f\u0699\u06a6\u06aa\u06b1\u06b3\u06bb\u06fd\u06fe]"
)
_ARABIC_IN_UR = re.compile("[\u064a\u0643\u0629\u0649]")


def urdu_foreign_letters(english: str, value: str, locale: str) -> list[Finding]:
    """script.foreign_letters (hard): Sindhi or Arabic letters in an Urdu value."""
    if _language(locale) != "ur":
        return []
    out: list[Finding] = []
    for label, pattern in (("Sindhi", _SINDHI_ONLY), ("Arabic", _ARABIC_IN_UR)):
        # Every match is examined: a letter English carries must not hide a later one it lacks.
        hits = [c for c in pattern.findall(value) if c not in english]
        if hits:
            shown = " ".join(f"U+{ord(c):04X}" for c in dict.fromkeys(hits))
            out.append(finding("script.foreign_letters", f"{label} letters in Urdu: {shown}",
                               expected=0, actual=len(hits)))
    return out


# Scripts a value may use per language, by the first word of the Unicode
# character name. Latin is allowed everywhere (brands, codes, abbreviations
# stay in Latin letters). A language not listed is not judged: guessing its
# script would refuse good values.
_LATIN = ("LATIN",)
_ALLOWED_SCRIPTS: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(("ar", "fa", "ur", "ps", "sd", "ug"), ("ARABIC",)),
    **dict.fromkeys(("he", "yi"), ("HEBREW",)),
    **dict.fromkeys(("hi", "mr", "ne", "sa"), ("DEVANAGARI",)),
    **dict.fromkeys(("bn", "as"), ("BENGALI",)),
    "pa": ("GURMUKHI",), "gu": ("GUJARATI",), "or": ("ORIYA",), "ta": ("TAMIL",),
    "te": ("TELUGU",), "kn": ("KANNADA",), "ml": ("MALAYALAM",), "si": ("SINHALA",),
    "th": ("THAI",), "lo": ("LAO",), "km": ("KHMER",), "my": ("MYANMAR",),
    "ka": ("GEORGIAN",), "hy": ("ARMENIAN",), **dict.fromkeys(("am", "ti"), ("ETHIOPIC",)),
    "el": ("GREEK",),
    **dict.fromkeys(("ru", "uk", "be", "bg", "mk", "sr", "kk", "ky", "mn", "tg"), ("CYRILLIC",)),
    "ja": ("CJK", "HIRAGANA", "KATAKANA"), "zh": ("CJK",), "ko": ("HANGUL", "CJK"),
    **dict.fromkeys((
        "en", "de", "fr", "es", "it", "pt", "nl", "sv", "da", "nb", "no", "nn", "fi", "is", "pl",
        "cs", "sk", "sl", "hr", "bs", "ro", "hu", "et", "lv", "lt", "tr", "az", "id", "ms", "vi",
        "tl", "fil", "sw", "af", "ca", "eu", "gl", "ga", "cy", "sq", "mt", "lb", "ha", "yo", "ig",
        "zu", "xh", "so", "mi", "eo", "jv", "su", "ceb", "ht",
    ), ()),
}
# Every script name this check can recognize. A letter whose name starts
# with another word (FULLWIDTH, MODIFIER, IDEOGRAPHIC, BOPOMOFO, COMBINING)
# is never evidence either way.
_KNOWN_SCRIPTS = frozenset(
    s for scripts in _ALLOWED_SCRIPTS.values() for s in scripts
) | frozenset(_LATIN)


@lru_cache(maxsize=None)
def _script_of(char: str) -> str | None:
    """The known script of a letter or combining mark, else None (digits, punctuation, unknown names).

    Kept per character (bounded by Unicode): a project check asks this of every
    character of every translated text, and the name lookup was a tenth of
    judging a language file.
    """
    # Vowel signs and viramas are marks, not letters, yet they belong to a script ("BENGALI VOWEL SIGN AA").
    if not (char.isalpha() or unicodedata.category(char) in ("Mn", "Mc")):
        return None
    head = unicodedata.name(char, "").split(" ", 1)[0]
    return head if head in _KNOWN_SCRIPTS else None


# Script subtags a locale may name, with the scripts such a value uses.
_SUBTAG_SCRIPTS: dict[str, tuple[str, ...]] = {
    "arab": ("ARABIC",), "cyrl": ("CYRILLIC",), "latn": (), "deva": ("DEVANAGARI",), "beng": ("BENGALI",),
    "guru": ("GURMUKHI",), "hebr": ("HEBREW",), "grek": ("GREEK",), "hans": ("CJK",), "hant": ("CJK",),
}
# Regions that write the language in another script than its default: Punjabi in Pakistan is Shahmukhi.
_REGION_SCRIPTS: dict[tuple[str, str], tuple[str, ...]] = {("pa", "pk"): ("ARABIC",)}


def _allowed_scripts(locale: str) -> tuple[str, ...] | None:
    """The scripts of *locale* beside Latin, or None when it cannot be told.

    A written script subtag decides (``az-Arab``, ``sr-Latn``): judging such a
    value by the language's default script refused every correct string. An
    unlisted subtag is not judged.
    """
    parts = fold(locale).split("-")
    # BCP 47 shape: a script is the four-letter subtag.
    subtag = next((p for p in parts[1:] if len(p) == 4 and p.isalpha()), None)
    if subtag is not None:
        return _SUBTAG_SCRIPTS.get(subtag)
    for region in parts[1:]:
        if (parts[0], region) in _REGION_SCRIPTS:
            return _REGION_SCRIPTS[(parts[0], region)]
    return _ALLOWED_SCRIPTS.get(_language(locale))


def _is_symbol_greek(text: str, i: int) -> bool:
    """True for a Greek letter standing alone among other scripts: a unit or math symbol ("\u03bcs", "\u0394")."""
    neighbors = text[max(i - 1, 0):i] + text[i + 1:i + 2]
    return not any(_script_of(c) == "GREEK" for c in neighbors)


def foreign_script_letters(english: str, value_text: str, locale: str) -> list[Finding]:
    """script.foreign_letters (hard): letters of another known script inside the value's text runs.

    Fix for a consumer report (about 211 findings, most in Hindi and Urdu):
    an engine mixed letters of a neighboring script into a value (Bengali or
    Gurmukhi signs in Hindi, Devanagari in Urdu). ``script.wrong`` judges
    only the share of native letters, so a few stray ones passed. A letter is
    allowed when it is in the language's own script, in Latin, or in a script
    English itself uses (a language picker's autonym).
    """
    allowed = _allowed_scripts(locale)
    # A language with no entry is not judged (see _ALLOWED_SCRIPTS).
    if allowed is None:
        return []
    # ASCII holds no letter or mark of a script but Latin, which every language may use.
    if value_text.isascii():
        return []
    # A language list shows each language in its own script (Hindi in Devanagari inside a Hebrew
    # string): whole native names are not a mixed-in script, so they are removed before judging.
    value_text = strip_endonyms(value_text)
    ok = set(allowed) | set(_LATIN) | {s for c in english if (s := _script_of(c))}
    hits: dict[str, list[str]] = {}
    for i, c in enumerate(value_text):
        script = _script_of(c)
        # A lone Greek letter is a symbol in any language ("Time in \u03bcs"), not a mixed-in script.
        if script == "GREEK" and script not in ok and _is_symbol_greek(value_text, i):
            continue
        if script is not None and script not in ok:
            hits.setdefault(script, []).append(c)
    if not hits:
        return []
    shown = "; ".join(
        f"{script} " + " ".join(f"{c} U+{ord(c):04X}" for c in list(dict.fromkeys(chars))[:6])
        for script, chars in sorted(hits.items()))
    count = sum(len(chars) for chars in hits.values())
    return [finding("script.foreign_letters", f"letters of another script in {locale}: {shown}",
                    expected=0, actual=count)]


@lru_cache(maxsize=None)
def _name(char: str) -> str:
    """The Unicode name of *char* ("" when it has none), kept per character (see _script_of)."""
    return unicodedata.name(char, "")


def wrong_script(value_text: str, locale: str, en_text: str | None = None, project: str | None = None,
                 raw_en: str | None = None, raw_value: str | None = None) -> list[Finding]:
    """script.wrong (soft): letters of the value's text runs mostly in the wrong script.

    Fix: with *en_text* given, Latin text that English holds too (commands, ``--flags``, file names, kept terms)
    is left out of the letter count, so an Arabic sentence around ``translate.py llamacpp install`` is no longer
    judged on the Latin letters of the command. A value that mangles the command is judged in full.
    """
    if en_text is not None:
        value_text = blank(en_text, value_text, kept_terms(project), raw_en, raw_value)[1]
    # Whole native language names are in their own script by design (see foreign_script_letters); saropa_* names
    # and #saropaapp are copied Latin text, not a sign the value was left untranslated.
    value_text = strip_saropa_names(strip_endonyms(value_text))
    letters = [c for c in value_text if c.isalpha()]
    # Too few letters to judge.
    if len(letters) < _MIN_LETTERS:
        return []
    prefixes = _NATIVE.get(_language(locale))
    if prefixes:
        native = sum(1 for c in letters if _name(c).startswith(prefixes))
        share = native / len(letters)
        if share < NATIVE_MIN_SHARE:
            return [finding("script.wrong", f"{native} of {len(letters)} letters in the {locale} script",
                            expected=len(letters), actual=native)]
        return []
    # Latin-script locale: count letters of any other script.
    foreign = sum(1 for c in letters if "LATIN" not in _name(c))
    if foreign / len(letters) > FOREIGN_MAX_SHARE:
        return [finding("script.wrong", f"{foreign} of {len(letters)} letters not Latin for {locale}",
                        expected=0, actual=foreign)]
    return []


def _stray_english(en_text: str, value_text: str, locale: str) -> list[Finding]:
    """english.leftover for a non-Latin value that keeps an English function word or repeats the English phrase.

    Only languages with a native script are judged (a Latin-script language shares such words by accident).
    * a lowercase English function word ("in", "of") that the English holds and the value keeps as its own token;
    * the whole blanked English phrase of two words or more, repeated verbatim in the value ("Log Tags Теги").
    Code, flags, commands and brands are already blanked, so ``pubspec.yaml`` or ``--flag`` never count.
    """
    if _language(locale) not in _NATIVE:
        return []
    en_tokens = {w.lower() for w in _PLAIN_WORD.findall(en_text)}
    # A name or term glossed in brackets ("コトバンク (Fluid Ounces)", "قلعه سنت المو (Fort St. Elmo)") is a deliberate
    # original-name note that english.bracketed judges; it is not English left in the sentence, so it is cut out.
    split_value = _split_script_runs(_BRACKETED.sub(" ", value_text))
    for token in split_value.split():
        word = token.strip(".,;:!?()[]\"'")
        if word in FUNCTION_WORDS and word in en_tokens:
            return [finding("english.leftover", f"English word '{word}' kept in the text")]
    phrase = " ".join(en_text.split())
    words = phrase.split()
    if len(words) >= 2 and all(len(w) >= 3 for w in words) and phrase.lower() in " ".join(split_value.split()).lower():
        return [finding("english.leftover", "the value repeats the English text")]
    return []


def english_leftover(en_text: str, value_text: str, locale: str, project: str | None = None,
                     raw_en: str | None = None, raw_value: str | None = None) -> list[Finding]:
    """english.leftover (soft): the value keeps the English words instead of translating them."""
    # English targets (en-GB style variants) legitimately share every word.
    if _language(locale) == "en":
        return []
    # saropa_* names and #saropaapp stay as written in every language: they are no English words kept.
    en_text, value_text = strip_saropa_names(en_text), strip_saropa_names(value_text)
    # Fix: commands, flags, file names and kept terms that both sides hold are Latin by design; they are left out
    # before words are counted (see latin_text). A value that mangles one of them is judged in full.
    en_text, value_text = blank(en_text, value_text, kept_terms(project), raw_en, raw_value)
    en_words = {w.lower() for w in _EN_WORD.findall(en_text)}
    # No word of four letters or more: nothing to judge ("OK", "{0}").
    if not en_words:
        return []
    # An acronym, code or measurement (HVAC, A2, 111 m) is the same in every language: keeping it is right.
    if is_invariant_term(en_text):
        return []
    if " ".join(value_text.split()) == " ".join(en_text.split()):
        return [finding("english.leftover", "value text is identical to English")]
    # Audit fix: a stray English function word and an echoed English phrase are judged before the share test (see
    # _stray_english); both are invisible to it (a 2-letter word, or fewer than three words).
    stray = _stray_english(en_text, value_text, locale)
    if stray:
        return stray
    tr_words = {w.lower() for w in _EN_WORD.findall(_split_script_runs(value_text))}
    kept = en_words & tr_words
    if len(en_words) >= LEFTOVER_MIN_WORDS and len(kept) / len(en_words) >= LEFTOVER_SHARE:
        return [finding("english.leftover", f"{len(kept)} of {len(en_words)} English words kept: "
                        + ", ".join(sorted(kept)[:8]), expected=len(en_words), actual=len(kept))]
    return []


# Fullwidth ASCII variants (U+FF01-FF5E, the CJK-width copies of ! to ~), the ideographic space and the ideographic
# full stop U+3002 (a model's full stop at the end of a Bengali sentence). They are
# normal punctuation only in Japanese and Chinese; in any other language they are a model's stray CJK habit.
FULLWIDTH_PUNCT = re.compile("[\uff01-\uff5e\u3000\u3002]")
# Languages whose own punctuation lives in the fullwidth block, so the check never judges them.
FULLWIDTH_OK = frozenset({"ja", "zh"})


def fullwidth_punct(english: str, value: str, locale: str) -> list[Finding]:
    """script.fullwidth_punct (soft): a fullwidth punctuation mark in a language that does not write it.

    Why: models used for Hindi, Bengali, Bulgarian and Greek wrote ``，`` and ``（）`` where the language uses
    ``,`` and ``()``. The raw texts are compared, so a mark the English itself carries is not a defect. The rule
    repair ``normalize_fullwidth_punct`` clears it, so the check is soft: it routes the row to that repair and
    never blocks a write.
    """
    # Japanese and Chinese write these marks as ordinary punctuation.
    if _language(locale) in FULLWIDTH_OK:
        return []
    marks = [c for c in FULLWIDTH_PUNCT.findall(value) if c not in english]
    if not marks:
        return []
    shown = " ".join(f"U+{ord(c):04X}" for c in dict.fromkeys(marks))
    return [finding("script.fullwidth_punct", f"fullwidth punctuation in {locale}: {shown}",
                    expected=0, actual=len(marks))]
