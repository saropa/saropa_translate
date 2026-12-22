"""Texts the engine never needs to see, and echoes a Latin-script language may keep.

Four rules, each decided by code and each shared by the run (what is sent), the
write gate and the checks (what is accepted), so none of them keeps its own copy:

* **Invariant terms** (``is_invariant_term``): acronyms, codes, hashtags, URLs,
  numbers and measurements ("UAE", "HVAC", "A2", "111 m", "#tag") read the same
  in every language. Sending one only gets an echo that parks as an English copy
  on every run (ported from contacts ``is_invariant_term``).
* **Name initials** (``ends_with_initial``): "A." in "A. E. Waite" is part of the
  name. A sentence cut after it would send "A." to the model alone, which
  echoes or invents text; the sentence splitter keeps it with the name.
* **Grammar fragments** (``is_grammar_fragment``): the bare article keys ("an",
  "a ") and the date joiner ("at") are not sentences. Languages without articles
  write them as an empty value (``fragment_done``); every other language needs a
  hand-written value, so the run leaves them out and the Problems row keeps Edit.
* **Echoed names** (``echo_ok``): a capital-city or landmark name ("Wat Arun")
  may stay as the English in a Latin-script language, only for keys of a listed
  class and only when the English is name-shaped. Never country names, screen
  labels or Title Case labels such as "Save".

Pure functions over strings; no file access, no state.
"""
from __future__ import annotations

import re
from collections.abc import Sequence

from hub.locale_tags import language_of

# -- invariant terms ---------------------------------------------------------------------------------
_URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
# Digits, signs and separators only ("2026", "10:30", "50%").
_NUMERIC = re.compile(r"[0-9%+./:_ -]+")
# A hashtag or handle: "#saropaapp", "@name".
_TAG_LIKE = re.compile(r"[#@][A-Za-z0-9_]+")
# An all-caps token or a letter-digit code: "UAE", "HVAC", "A2", "ISO-8601".
_UPPER_TOKEN = re.compile(r"[A-Z0-9_\-]{2,}")
# A number and a unit from the explicit list below: "111 m", "5 km", "20%", "37 °C", "60 km/h".
# Fix: the old rule took any number plus 1-3 letters, so "5 min", "3 ads" and "2 hrs" (words that
# are translated) never reached the model. Only the symbols in _UNITS are language-neutral.
_UNITS = frozenset({
    "mm", "cm", "m", "km", "kg", "g", "mg", "t", "l", "ml", "cl", "dl", "ha", "mi", "ft", "yd", "lb", "lbs", "oz",
    # Time and binary-size symbols: "{count} ms" is as neutral as "{count} km".
    "ms", "ns", "\u00b5s", "KiB", "MiB", "GiB", "TiB", "PB",
    "mph", "kph", "km/h", "m/s", "hz", "Hz", "kHz", "MHz", "GHz", "kb", "KB", "MB", "GB", "TB", "kB", "kbps", "Mbps",
    "W", "kW", "V", "mA", "mAh", "Wh", "kWh", "px", "dpi", "fps", "rpm", "bpm", "kcal", "cal", "kJ", "dB", "hPa", "Pa",
    "m2", "m\u00b2", "km2", "km\u00b2", "m\u00b3", "\u00b0", "\u00b0C", "\u00b0F", "K", "%",
})
_NUMBER_UNIT = re.compile(r"\d+(?:[.,]\d+)?\s?(?P<unit>[^\d\s]{1,5})")
# A printf specifier ("%d", "%1$s", "%.2f", "%@"): code, not a word, when a text is read for unit symbols.
_PRINTF = re.compile(r"%(?:\d+\$)?[-+#0]*\d*(?:\.\d+)?(?:hh|h|ll|l)?[dioufFeEgGxXcs@]")
# What separates one symbol from the next; "/" is left in so "km/h" is read whole first.
_TOKEN_GAP = re.compile(r"[\s,;:()\[\]{}|+=~<>*.!?\u00b7\u00d7\u2013\u2014-]+")
# Parts allowed around a "/" in a rate ("MB/s", "km/h") beyond the units themselves, and the "x" of "4 x 2 px".
_RATE_PARTS = frozenset({"s", "h"})
# Longer all-caps text is more likely an English word that needs translating.
MAX_ACRONYM_LEN = 6
# All-caps English words that ARE translated ("OK" is "Aceptar", "ALL" is "Tout"): never an acronym.
# Fix: the list was a short sample, so MENU, EXIT, SALE and LOGIN passed through untranslated. An all-caps
# token of letters only is an acronym only when it is not one of these; a token with a digit, hyphen or
# underscore ("A2", "ISO-8601") is a code and always passes.
_CAPS_WORDS = frozenset({
    "OK", "NO", "YES", "ON", "OFF", "ALL", "NEW", "FREE", "AM", "PM", "TOP", "HOT", "OR", "AND", "NOT",
    "BACK", "NEXT", "STOP", "START", "HELP", "HOME", "MORE", "LESS", "OPEN", "SAVE", "EDIT", "DONE",
    "MENU", "EXIT", "SALE", "LOGIN", "LOGOUT", "SIGN", "SEARCH", "SHARE", "SEND", "CLOSE", "CANCEL", "DELETE",
    "REMOVE", "ADD", "APPLY", "RESET", "CLEAR", "RETRY", "SKIP", "FIND", "VIEW", "SHOW", "HIDE", "COPY", "PASTE",
    "UNDO", "REDO", "PLAY", "PAUSE", "NOW", "TODAY", "LIVE", "BEST", "SOLD", "OPENS", "CLOSED", "FULL", "EMPTY",
    "TIP", "TIPS", "NEWS", "INFO", "SETTINGS", "ABOUT", "FAQ", "PRO", "PLUS", "MAX", "MIN", "ERROR", "WARNING",
    "ALERT", "LOADING", "WAIT", "SORT", "FILTER", "SELECT", "CHOOSE", "NAME", "DATE", "TIME", "YES", "NONE",
    "ENTER", "SUBMIT", "SCAN", "WELCOME", "HI", "BYE", "THE", "FOR", "WITH", "FROM", "BUY", "SELL", "PAY",
    "OFFER", "DEAL", "DEALS", "SOON", "NEARBY", "MAP", "LIST", "GRID", "FEED", "CHAT", "CALL", "MAIL", "POST",
    "LIKE", "LOVE", "SAFE", "UNSAFE", "VIP", "AD", "ADS", "BETA", "DEMO", "TRIAL", "UPDATE", "UPGRADE", "FIX",
    "GO", "GET", "SET", "USE", "TRY", "SEE", "ASK", "TAP", "PRESS", "SWIPE", "SIGNUP", "SIGNIN", "LOGON",
})


def is_invariant_term(text: str) -> bool:
    """True when *text* is one keyword-shaped token that is the same in every language.

    Covers URLs, numbers and symbols, hashtags, short all-caps acronyms and
    letter-digit codes (UAE, HVAC, A2) and number-with-unit measurements
    ("111 m"). Text with a placeholder or an ordinary word is never invariant,
    and neither is an all-caps UI word such as "OK" or "NEW" (translated).
    """
    s = (text or "").strip()
    if not s or "{" in s:
        return False
    if _URL.fullmatch(s) or _TAG_LIKE.fullmatch(s):
        return True
    unit = _NUMBER_UNIT.fullmatch(s)
    if unit and unit.group("unit") in _UNITS:
        return True
    # A number or a symbol with no letter at all.
    if _NUMERIC.fullmatch(s):
        return True
    if _UPPER_TOKEN.fullmatch(s):
        # A digit, hyphen or underscore makes it a code; letters only must also not be an English word.
        has_code_mark = any(c.isdigit() or c in "-_" for c in s)
        if s in _CAPS_WORDS:
            return False
        # A code may run longer ("ISO-8601"); a letters-only acronym stays within MAX_ACRONYM_LEN.
        return len(s) <= (12 if has_code_mark else MAX_ACRONYM_LEN)
    return False


def only_units(text: str) -> bool:
    """True when every word of *text* is a unit symbol ("GB", "ms", "km/h"), with at least one present.

    Why: "{used} GB / {total} GB" is rightly the same as the English, but it is not one invariant token, so
    the answer parked. The caller removes brace placeholders (or passes parsed text runs); printf specifiers and
    numbers are skipped here. Any other word ("Add", "min") makes it False.
    """
    found = False
    for token in _TOKEN_GAP.split(_PRINTF.sub(" ", text or "")):
        # A number glued to its unit ("5km") leaves the unit; a bare number or "%" leaves nothing to judge.
        symbol = token.lstrip("0123456789%/")
        if not any(c.isalpha() for c in symbol):
            continue
        # The multiplication sign typed as a letter is a symbol, not a word.
        if symbol == "x":
            continue
        if symbol not in _UNITS and not all(p in _UNITS or p in _RATE_PARTS for p in symbol.split("/")):
            return False
        found = True
    return found


# -- name initials -----------------------------------------------------------------------------------
# A standalone capital plus period at the start or after whitespace or "(": "A." and "... Mary K.".
# The period of "U.S." does not match (the capital follows a period, not whitespace).
_TRAILING_INITIAL = re.compile(r"(?:^|[\s(])[A-Z]\.$")


def ends_with_initial(text: str) -> bool:
    """True when *text* is or ends with a lone initial ("A." or "Mary K."), which belongs with the name after it."""
    return bool(_TRAILING_INITIAL.search(text.rstrip()))


# -- grammar fragments -------------------------------------------------------------------------------
# English values an article key may hold; any other value under such a key is a real phrase ("News Article").
_ARTICLE_VALUES = frozenset({"", "a", "an", "the"})
# Languages that write no article and join sentences without a space: an empty value is the right rendering.
EMPTY_DONE_LANGUAGES = frozenset({"ja", "zh", "ko"})


def is_article_key(key: str | None, english: str) -> bool:
    """True for a grammar-article key: its name ends ``Article`` AND its English is a bare article.

    Both conditions: the suffix alone also matches real phrases ("News Article", "a Contact"),
    which must be translated.
    """
    return bool(key) and key.endswith("Article") and english.strip().lower() in _ARTICLE_VALUES


def is_joiner_key(key: str | None, english: str) -> bool:
    """True for a joiner key whose English is a bare joiner: no letters ("," or " - ") or one or two lowercase words.

    Fix: the key name alone ("Joiner" in key) also matched real phrases such as carpentryJoinerTitle =
    "Joiner Services", which were then skipped forever. The value must look like a fragment too, as the
    article rule requires.
    """
    if not key or "Joiner" not in key:
        return False
    words = english.split()
    return not any(c.isalpha() for c in english) or (len(words) <= 2 and all(w.islower() for w in words))


def is_grammar_fragment(key: str | None, english: str) -> bool:
    """True for an article key or a joiner key: a bare grammar fragment the engine cannot translate alone.

    Joiner keys are matched by name (the calendar's "at"); article keys also by value.
    """
    return bool(key) and (is_joiner_key(key, english) or is_article_key(key, english))


def fragment_done(locale: str, key: str | None, english: str, value: str | None) -> bool:
    """True when a grammar fragment's *value* is complete and needs nothing written by hand.

    * an English source that is itself empty: any empty value is right;
    * a whitespace-only joiner copied as it is (``value == english``): right in every language;
    * an empty value for an article key, or for a whitespace-only joiner, in Japanese, Chinese
      and Korean (no article, no sentence gap): right. A joiner holding a word or punctuation
      (", ", " and ") stays a gap there, since an empty value would drop the separator.
    Anything else is not done: the language needs a hand-written value.
    """
    if value is None or not is_grammar_fragment(key, english):
        return False
    if english == "":
        return True
    whitespace_only = not english.strip()
    if whitespace_only and value == english:
        return True
    return value == "" and language_of(locale) in EMPTY_DONE_LANGUAGES and (is_article_key(key, english) or whitespace_only)


# -- echoed names ------------------------------------------------------------------------------------
# The default key classes whose English echo is a correct value in a Latin-script language (from contacts'
# cognate_patterns.json: ``proper_name_key_patterns`` and ``landmark_echo_key_patterns``). Full-match
# regular expressions on the key. A project sets its own list as ``echo_key_patterns`` in its settings (``ProjectConfig.identical_ok`` passes it to ``echo_ok``).
ECHO_KEY_PATTERNS: tuple[str, ...] = (
    # The capital city's own name: capitalCityFR.
    r"capitalCity[A-Z]{2}",
    # A landmark of a capital: capitalCityLandmarkFR3.
    r"capitalCityLandmark[A-Z]{2}\d+",
)
# Words 1 to 5 make a name; longer capitalized runs are headings or sentences.
NAME_MAX_WORDS = 5
# Lowercase words real names carry inside ("Port-au-Prince", "Rick and Morty", "Città di San Marino").
_JOINERS = frozenset({
    "a", "an", "and", "at", "de", "del", "for", "in", "la", "le", "of", "on", "or", "the", "to", "van", "von",
    "au", "aux", "du", "des", "di", "da", "el", "al", "en", "es",
})


def is_name_shaped(english: str) -> bool:
    """True for a 1 to 5 word title-case proper name with no placeholder ("Port Vila Market", "Wat Arun").

    "Save" or "Delete Backup" are title case too, which is why a name is accepted only together with a
    key of a listed class (``echo_ok``): the shape alone is not evidence of a name.
    """
    text = english.strip()
    words = text.split()
    if not 1 <= len(words) <= NAME_MAX_WORDS or "{" in text or "}" in text:
        return False
    for index, word in enumerate(words):
        for part_index, part in enumerate(re.split(r"[-‐‑]", word)):
            letters = re.sub(r"^[^\w]+", "", part)
            if not letters:
                continue
            first = letters[0]
            # A digit inside a name is fine ("Terminal 3"), but a name never opens with one.
            if not first.isalpha():
                if index == 0:
                    return False
                continue
            if first.isupper():
                continue
            # A lowercase joiner inside a name ("Port-au-Prince"), never as the first part of the first word.
            if (index > 0 or part_index > 0) and letters.lower() in _JOINERS:
                continue
            # An elided prefix or clitic around an apostrophe ("d'Ivoire", "John's").
            head, _, tail = re.sub(r"[’ʼ]", "'", letters).partition("'")
            if tail and head.lower() in ("d", "l") and index > 0:
                continue
            return False
    return True


def echo_key_class(key: str, patterns: Sequence[str] = ECHO_KEY_PATTERNS) -> str | None:
    """The pattern of the echo class *key* belongs to, or None (country names, screen labels and the like)."""
    return next((p for p in patterns if re.fullmatch(p, key)), None)


def is_latin_locale(locale: str) -> bool:
    """True when *locale* is written in Latin letters only (a non-Latin language never accepts an echo)."""
    # Imported late: script imports this module, so a top-level import would be circular.
    from . import script  # noqa: PLC0415

    return script._allowed_scripts(locale) == ()  # noqa: SLF001 - one table of language scripts


def echo_ok(key: str, locale: str, english: str | None = None, patterns: Sequence[str] = ECHO_KEY_PATTERNS) -> bool:
    """True when an English echo is a correct value for *key* in *locale*.

    The key must be of a listed class, the language Latin-script, and (when *english* is given) the
    English name-shaped. Non-Latin languages reject an echo: a Latin name on screen is the wrong script.
    """
    if echo_key_class(key, patterns) is None or not is_latin_locale(locale):
        return False
    return english is None or is_name_shaped(english)
