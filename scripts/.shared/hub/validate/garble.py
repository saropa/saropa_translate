"""Machine-translation garble checks ported from the contacts value gate (2026-12-04).

Source: the Saropa ``contacts`` repository at ``7bed49cc``, read only (named
by project, not by its folder on one PC, because this file ships in the .vsix):
``scripts/.shared/l10n/mt_value_gate.py`` (V7/V12, V13, V14, V15, V16, V17),
``scripts/.shared/l10n/mt_output_validator.py`` (chat commentary) and
``scripts/audit/ci/ci_guard_l10n_icu_syntax.py`` (code artifacts, stray
fragments). Each was found there on real catalogs; the inventory is
``docs/analysis/contacts_l10n_checks.md``.

Hard (the value can never be right; the English never has it):

* ``encoding.mojibake``: UTF-8 read as Latin-1 or cp1252 and saved again ("Ã©").
* ``leak.commentary``: the model chatted ("**Translation:**", "Here is the translation",
  a stray "**" beside the English bold).
* ``leak.code``: invented code (``std::``, ``nullptr``) or code fragments (``}/>``).
* ``loop.echo``: a word said twice in a row that takes half the text or more
  ("Dublin" -> "دبلن: دبلن"). Not ported from contacts: from its bug report
  ``contacts_mt_all_adjacent_word_repeat_loops``.
* ``loop.adjacent``: a word said twice in a row at any share of the text, also across a real line
  break, where the English does not repeat a word (validator version 18). It replaces the
  equal-neighbor case of the soft ``loop.doubled`` (a new id: an id never moves between hard and
  soft). The answer is held and asked again, never edited.

Soft (reported for review, never blocking):

* ``loop.doubled``: the value says one thing twice ("Groups" -> "گروپس گروپس").
  ``loop.repeat`` needs three repeats; this is the two-repeat case.
* ``label.sentence``: a short name answered with a sentence ending in a period.
* ``label.alternatives``: two translations joined by a comma for a short label.
* ``english.bracketed``: English in brackets inside a non-Latin value.
* ``english.word_kept``: a one-word English label kept beside non-Latin letters.

Adaptations from contacts: everything ported is soft except the three that
cannot be real text, where contacts made several hard; no allow-list file
(the project's do-not-translate terms and the row's "It's fine" take its
place); the label checks see only translatable text runs, so placeholders,
brands and links never count. Validators never repair (package ruling).
"""
from __future__ import annotations

import difflib
import functools
import re
import unicodedata
from collections import Counter

from hub.locale_tags import UNSPACED_LANGUAGES, language_of

from .findings import Finding, finding
from .latin_text import kept_terms

# --- encoding.mojibake (contacts V16) -------------------------------------
# A UTF-8 lead byte shown as its Latin-1 letter, then a continuation byte shown
# as its Latin-1 or cp1252 character. Real text of any language does not put
# these letters before such a symbol.
_MOJIBAKE_LEAD = "\u00c2\u00c3\u00c4\u00c5\u00ca\u00d0\u00d1\u00d8\u00d9"
_MOJIBAKE_CONT = (
    "\u0080-\u009f\u00a1-\u00bf"
    "\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc"
    "\u2013\u2014\u2018-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122"
)
_MOJIBAKE = re.compile(f"[{_MOJIBAKE_LEAD}][{_MOJIBAKE_CONT}]")
# Placeholder bodies are names, not text, so they are left out of the search.
_BRACE = re.compile(r"\{[^{}]*\}")


def mojibake(english: str, value: str) -> list[Finding]:
    """encoding.mojibake (hard): broken characters from a wrong text encoding, absent from English."""
    hit = _MOJIBAKE.search(_BRACE.sub(" ", value))
    # English that has the same pair (a sample of broken text, say) sets the baseline.
    if not hit or _MOJIBAKE.search(english):
        return []
    return [finding("encoding.mojibake",
                    f"broken characters {hit.group(0)!r}: the text was read with the wrong encoding")]


# --- leak.commentary (contacts mt_output_validator) -------------------------
# Markdown bold never starts or sits in a translated UI text unless English has it.
BOLD = "**"
# Opening words of a chat answer instead of a translation (contacts list).
_PREAMBLE = re.compile(
    r"^(?:The translation of|Here is the translation|Here's the translation|The (?:correct|sentence)"
    r"|### |\*\*Answer:|\*\*Note:)",
    re.IGNORECASE,
)


def commentary(english: str, value: str, stray: tuple[str, str] | None = None) -> list[Finding]:
    """leak.commentary (hard): chat-style text around or instead of the translation.

    *stray* is the (English, value) translatable text, where well-formed bold
    pairs are already removed as spans; None when a side did not parse.
    """
    out: list[Finding] = []
    # Bold the English lacks: the model formatted an answer ("**Translation:**").
    if BOLD in value and BOLD not in english:
        out.append("markdown bold '**'")
    # Fix: English with a bold pair excused every "**" in the value, so "**Fetter** Text **" passed.
    # A marker the parser could not pair is counted against the English unpaired ones.
    elif stray is not None and stray[1].count(BOLD) > stray[0].count(BOLD):
        out.append("a stray markdown '**'")
    head = value.strip()
    match = _PREAMBLE.match(head)
    # English that opens the same way (an en-GB value of "The correct password") is the text itself.
    if match and not _PREAMBLE.match(english.strip()):
        out.append(f"opening {match.group(0).strip()!r}")
    if not out:
        return []
    return [finding("leak.commentary", "the model wrote a chat reply, not a translation: " + ", ".join(out),
                    actual=len(out))]


# --- leak.code (contacts ci_guard_l10n_icu_syntax) --------------------------
_CODE = re.compile(r"SharedPointer<|std::|nullptr|template<|typename\s")
# Fragments of code syntax that a model merged into the text.
_FRAGMENTS = re.compile(r"\}\s*/>|\}\s*,\s*'|\}\s*\]\s*,")


def code(english: str, value: str) -> list[Finding]:
    """leak.code (hard): code words or code fragments the English does not have."""
    hits = [m.group(0).strip() for pattern in (_CODE, _FRAGMENTS)
            for m in [pattern.search(value)] if m and not pattern.search(english)]
    if not hits:
        return []
    return [finding("leak.code", "code that is not in the English: " + ", ".join(repr(h) for h in hits),
                    actual=len(hits))]


# --- shared helpers for the soft checks -------------------------------------
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)
# Languages written without spaces between words: word counts and neighbors mean nothing there.
# Same single list the spacing check uses (hub.locale_tags), so the two cannot drift apart.
_NO_SPACE = UNSPACED_LANGUAGES
# Sentence-final marks: Latin, CJK ideographic, Devanagari danda, Urdu full stop, full-width.
_PERIOD_END = (".", "\u3002", "\u0964", "\u06d4", "\uff0e")


def _script(ch: str) -> str:
    """First word of the character's Unicode name (LATIN, ARABIC, CJK, HANGUL), "" when it has none."""
    name = unicodedata.name(ch, "")
    return name.split(" ", 1)[0] if name else ""


def _top_script(text: str) -> str:
    """The script most letters of *text* are in; LATIN when there are no letters."""
    # Every ASCII letter is Latin, and a text without letters is called Latin too.
    if text.isascii():
        return "LATIN"
    counts = Counter(_script(c) for c in text if _LETTER.match(c))
    return counts.most_common(1)[0][0] if counts else "LATIN"


@functools.lru_cache(maxsize=None)
def _is_edge(ch: str) -> bool:
    """True for a character that is not part of a word: not a letter, number, underscore or combining mark."""
    return ch != "_" and unicodedata.category(ch)[0] not in "LNM"


def _bare(word: str) -> str:
    """*word* without leading or trailing punctuation and symbols.

    Combining marks stay: stripping every non-word character cut the final vowel sign off
    Indic words, so two different Hindi words ("दूरी दूर") read as one word said twice.
    """
    start, end = 0, len(word)
    while start < end and _is_edge(word[start]):
        start += 1
    while end > start and _is_edge(word[end - 1]):
        end -= 1
    return word[start:end]


def _tokens(text: str) -> list[str]:
    """Lower-case words without leading or trailing punctuation."""
    raw = (_bare(t) for t in text.split())
    return [t.lower() for t in raw if t]


def _is_repeat(toks: list[str]) -> bool:
    """True when the token list is one shorter token sequence said two or more times."""
    n = len(toks)
    return any(n % p == 0 and toks == toks[:p] * (n // p) for p in range(1, n // 2 + 1))


# --- loop.doubled (contacts V13) --------------------------------------------
# One run of letters in the English: a possessive or hyphen suffix is not part of a name.
_NAME = re.compile(r"[^\W\d_]+")


def _name_at(words: list[str], start: int, names: dict[str, str]) -> tuple[int, str]:
    """(next index, text) at *start*: a whole spaced name joined, else the one word unchanged."""
    joined, parts = "", []
    for j in range(start, len(words)):
        word = _bare(words[j])
        # Punctuation between two words (or standing alone) separates them, so they are not one name.
        if not word or (parts and not (words[j - 1].endswith(parts[-1]) and words[j].startswith(word))):
            break
        parts.append(word)
        joined += parts[-1].casefold()
        # Only a spelling that holds a double needs the excuse.
        if joined in names and any(a.casefold() == b.casefold() for a, b in zip(parts, parts[1:])):
            # Keep the punctuation around the name as it was.
            head = words[start][:words[start].find(parts[0])]
            tail = words[j][words[j].rfind(parts[-1]) + len(parts[-1]):]
            return j + 1, head + names[joined] + tail
        # No name starts this way, so no later word can complete one.
        if not any(n.startswith(joined) for n in names):
            break
    return start + 1, words[start]


def _join_names(english: str, value_text: str) -> str:
    """*value_text* with a joined English name that was written spaced put back together.

    Fix for a false positive: "DuckDuckGo" written "Duck Duck Go" read as a doubled word.
    Only a name with a capital inside it counts, and the value must spell all of it, in words
    that include the double, with no punctuation between them; any other repeat is still judged.
    """
    names = {n.casefold(): n for n in _NAME.findall(english) if any(c.isupper() for c in n[1:]) and not n.isupper()}
    if not names:
        return value_text
    lines = []
    # Line by line: a newline stands for a protected span, and a name does not reach across it.
    for line in value_text.split("\n"):
        words, out, i = line.split(), [], 0
        while i < len(words):
            end, text = _name_at(words, i, names)
            out.append(text)
            i = end
        lines.append(" ".join(out))
    return "\n".join(lines)


# Neighboring words shorter than this are not judged ("la la" is a word in some languages).
_ADJ_MIN_LEN = 3
# Near-equal neighbors (Arabic "النيجر نيجر") count only at this similarity or more.
_ADJ_MIN_RATIO = 0.75
# Scripts where a near-equal pair is evidence: in fusional languages ("Kontakt Kontakte") it is grammar.
_NEAR_SCRIPTS = frozenset({"ARABIC", "HEBREW"})
# A separator after the first word makes the pair a list ("Kontakt, Kontakt"), not a stutter.
_SEP_PUNCT = ",;:/\u060c\u061b\u3001\uff0c|-\u2013\u2014&+"
# English of at most this many words counts as a short label for the "one word is half the value" rule.
_SHORT_LABEL_WORDS = 3


# Word pairs that are correct grammar when written twice, per language: reduplication
# ("sik sik", "dheere dheere"), idioms ("passo passo") and a pronoun beside its article
# ("Sie sie", "der der"). Each was a false positive on committed catalogs (measured on
# 516,662 pairs of contacts, saropa_lints, drift advisor and log capture).
_REAL_DOUBLES: dict[str, frozenset[str]] = {
    "de": frozenset({"sie", "die", "der", "das"}),
    "fr": frozenset({"vous", "nous"}),
    "it": frozenset({"passo", "mano", "via", "piano"}),
    "tr": frozenset({"sık", "ayrı", "bol", "zaman", "yavaş", "ara"}),
    "vi": frozenset({"song", "mãi", "năm", "lỗi", "dần", "luôn", "đều", "từ"}),
    "sw": frozenset({"huo", "hilo", "ile", "hizo", "pole"}),
    "fa": frozenset({"تک", "کم"}),
    "ur": frozenset({"میں", "بار", "چھوٹی", "چھوٹے", "الگ", "ایک", "ہوئے", "آہستہ", "ساتھ", "کبھی",
                     "دھیرے", "اپنی", "اپنے"}),
    "hi": frozenset({"धीरे", "अलग", "बार", "कभी", "एक", "छोटी", "छोटे", "साथ", "अपने", "कुछ"}),
    "bn": frozenset({"কখনও", "কখনো", "ছোট", "ধীরে", "আলাদা"}),
}
# Different words that share a stem and stand together by right ("grandfather grandmother").
_REAL_PAIRS: dict[str, frozenset[tuple[str, str]]] = {
    "ur": frozenset({("دادا", "دادی"), ("نانا", "نانی")}),
}
# Arabic conjunction and article prefixes. Left on, any two words that both start "wal-"
# ("national and international") pass the shared-stem test of the near-equal rule.
_ARABIC_PREFIXES = ("وال", "بال", "كال", "فال", "ال", "لل")


def _stem(word: str) -> str:
    """*word* without a leading Arabic article, when enough of the word is left to compare."""
    for prefix in _ARABIC_PREFIXES:
        if word.startswith(prefix) and len(word) - len(prefix) >= _ADJ_MIN_LEN:
            return word[len(prefix):]
    return word


def _real_double(word: str, second_raw: str, lang: str) -> bool:
    """True when *word* written twice is correct grammar in *lang*."""
    if word not in _REAL_DOUBLES.get(lang, frozenset()):
        return False
    # German capitalizes the formal "Sie"; elsewhere a capitalized second word is a
    # title-case label said twice ("Zaman Zaman" for "... Time"), not reduplication.
    return lang == "de" or not second_raw[:1].isupper()


# Marks that end a sentence, so the words around them belong to different sentences.
_SENTENCE_END = ".!?。؟।۔．！？…"


def _adjacent_dup(value_text: str, lang: str) -> str | None:
    """The first pair of neighboring words, with no separator between, that are equal or near-equal."""
    near = _top_script(value_text) in _NEAR_SCRIPTS
    for line in value_text.splitlines():
        words = line.split()
        for a_raw, b_raw in zip(words, words[1:]):
            # "A, A" is a list of two items, and "... A. A ..." two sentences, not a doubled word.
            if a_raw[-1:] in _SEP_PUNCT or a_raw[-1:] in _SENTENCE_END:
                continue
            a, b = (_bare(t).lower() for t in (a_raw, b_raw))
            if len(a) < _ADJ_MIN_LEN or len(b) < _ADJ_MIN_LEN:
                continue
            if a == b:
                # Reduplication is skipped, and the rest of the line is still searched.
                if _real_double(a, b_raw, lang):
                    continue
                return a
            # Near-equal only where the script makes it evidence (see _NEAR_SCRIPTS).
            if not near or (a, b) in _REAL_PAIRS.get(lang, frozenset()):
                continue
            # The words and their stems must both share a start: a common "wal-" alone is not alike.
            x, y = _stem(a), _stem(b)
            if (a[:3] == b[:3] and x[:3] == y[:3] and abs(len(a) - len(b)) <= 1
                    and difflib.SequenceMatcher(None, a, b).ratio() >= _ADJ_MIN_RATIO):
                return a
    return None


def _countable(word: str) -> bool:
    """True when repeats of *word* say something: Latin particles of two letters ("de", "ya") recur by right."""
    if len(word) < 2:
        return False
    # Two-letter words of other scripts are full words (Korean, Chinese), so only Latin is held to three.
    return len(word) >= _ADJ_MIN_LEN or _top_script(word) != "LATIN"


def doubled(en_text: str, value_text: str, locale: str, english: str = "") -> list[Finding]:
    """loop.doubled (soft): the value says the same thing twice where English does not.

    *english* is the whole source: a name excused there may be a protected span, absent from *en_text*.
    """
    value_text = _join_names(english or en_text, value_text)
    toks, en_toks = _tokens(value_text), _tokens(en_text)
    # English that is itself a repeat ("Go go") may be translated as one, in its own words.
    if len(toks) < 2 or _is_repeat(en_toks):
        return []
    # The whole value is one phrase said twice ("Groups Groups").
    if _is_repeat(toks):
        return [finding("loop.doubled", "the whole text is one phrase said twice")]
    # English that repeats a word or lists items is translated with the same repeats.
    en_repeats = len(set(en_toks)) != len(en_toks)
    en_lists = any(c in en_text for c in _ALT_SEPARATORS)
    # A text with a placeholder or tag inside (a line break here) is a sentence frame, not a
    # label: its verb or particle recurs around the gap.
    framed = "\n" in value_text
    # A short label where one word takes half the value ("Ajouter contact contact").
    if len(en_toks) <= _SHORT_LABEL_WORDS and not (en_repeats or en_lists or framed):
        counts = Counter(t for t in toks if _countable(t))
        if counts:
            word, n = counts.most_common(1)[0]
            if n >= 2 and n * 2 >= len(toks):
                return [finding("loop.doubled", f"the word {word!r} is said {n} times in a short label",
                                actual=n)]
    # Neighboring doubled words, unless English itself repeats a word or the language has no spaces.
    lang = language_of(locale)
    if lang not in _NO_SPACE and not en_repeats:
        word = _adjacent_dup(value_text, lang)
        if word:
            return [finding("loop.doubled", f"the word {word!r} is written twice in a row")]
    return []


# --- loop.echo (hard) ---------------------------------------------------------
# What may stand between two copies of an echo besides spaces: a colon, dashes, a slash,
# brackets and the middle dot ("X: X", "X-X", "X (X)"). A comma or sentence end makes a list
# or two sentences, so those are not here.
_ECHO_SEPARATORS = ":\\-–—/()\\[\\]（）·"
# One echo token: a run of anything that is neither a space nor a separator.
_ECHO_TOKEN = re.compile(rf"[^\s{_ECHO_SEPARATORS}]+")
# The text allowed between the two copies: spaces on one line and separators.
_ECHO_GAP = re.compile(rf"(?:[^\S\n]|[{_ECHO_SEPARATORS}])+")
# An all-capital word of 2 to 6 letters in the English: an acronym the value may spell out.
_ENGLISH_ACRONYM = re.compile(r"(?<![A-Za-z])[A-Z]{2,6}(?![A-Za-z])")
# Letter names of a spelled-out acronym are at most this long ("بي بي سي" for BBC).
_ACRONYM_LETTER_LEN = 2
# Languages that form plurals by saying a word twice with a hyphen ("anak-anak").
_HYPHEN_REDUPLICATION = frozenset({"id", "ms", "jv", "su", "tl", "fil"})
# Hyphens a suffix written after a placeholder may start with ("{name}-কে").
_HYPHENS = ("-", "‐", "‑", "–")


def _echo_tokens(text: str) -> list[tuple[str, str, int, int]]:
    """``(folded word, word as written, start, end)`` of every word with a letter in it.

    Punctuation at a word's edges is left out of the offsets, so a comma after
    a word falls into the gap and keeps the pair from counting as adjacent.
    Combining marks stay part of the word (``_bare``).
    """
    out = []
    for m in _ECHO_TOKEN.finditer(text):
        word = _bare(m.group())
        # Numbers and symbols ("16×16") are not words, so they never pair.
        if not word or not _LETTER.search(word):
            continue
        start = m.start() + m.group().find(word)
        out.append((unicodedata.normalize("NFC", word).casefold(), word, start, start + len(word)))
    return out


def _adjacent(text: str, left_end: int, right_start: int) -> bool:
    """True when only spaces and echo separators stand between two words on one line."""
    gap = text[left_end:right_start]
    return bool(_ECHO_GAP.fullmatch(gap)) and not any(c in gap for c in _SENTENCE_END)


def _after_span(text: str, start: int, span_char: str = "\n") -> bool:
    """True when the word at *start* is glued to a protected span (a line end), as a suffix is.

    *span_char* is what stands for a span in *text*: a line end for ``echo_span``, a marker
    of its own for ``adjacent_span`` (where a line end is a real line break, not a span).
    """
    head = text[:start]
    if head.endswith(_HYPHENS):
        head = head[:-1]
    # A marker of its own is padded with a space on each side (SPAN_MARK); the line end is not.
    if span_char != "\n":
        head = head.rstrip(" ")
    return head.endswith(span_char)


# Separators that make a label word and the same word after it two items, not a stutter
# ("تم: تم تغيير" = "Done: done changing"). Subset of the echo separators: colon, Arabic comma, dashes.
_LABEL_SEPARATORS = ":،-–—"
# Arabic number words that translate English "one" and recur in "one by one" / "one or one" phrasings.
_NUMBER_WORDS: dict[str, frozenset[str]] = {"ar": frozenset({"واحد", "واحدة"})}
# English "one" as a word, counted to see whether the source itself repeats it.
_ENGLISH_ONE = re.compile(r"\bone\b", re.IGNORECASE)


def _echo_excused(text: str, english: str, lang: str, first, second, span_char: str = "\n") -> bool:
    """True when this pair of equal words is correct in the value (the report's correct values)."""
    # The language's own reduplication ("sik sik", German "Sie sie").
    if _real_double(first[1].lower(), second[1], lang):
        return True
    # Fix: a label word, a separator and the same word starting the next phrase ("تم: تم تغيير") flagged
    # as a stutter. A separator between the copies makes them two items; real stutters have none. The pair
    # alone ("X: X") has no other text, so it stays an echo.
    gap = text[first[3]:second[2]]
    if any(c in gap for c in _LABEL_SEPARATORS):
        rest = text[:first[2]] + text[second[3]:]
        if _LETTER.search(rest):
            return True
    # Fix: a number word said twice where the English itself says "one" twice ("one by one" = "واحدة واحدة").
    if first[1].lower() in _NUMBER_WORDS.get(lang, frozenset()) and len(_ENGLISH_ONE.findall(english)) >= 2:
        return True
    # A hyphenated plural ("anak-anak").
    if lang in _HYPHEN_REDUPLICATION and text[first[3]:second[2]] in _HYPHENS:
        return True
    # An acronym spelled letter by letter in another script: two short "letter names" alike.
    letters = sum(1 for c in first[1] if _LETTER.match(c))
    if letters <= _ACRONYM_LETTER_LEN and _ENGLISH_ACRONYM.search(english):
        return True
    # A case suffix on a placeholder followed by the same syllable as a word of its own.
    return _after_span(text, first[2], span_char)


def echo_span(en_text: str, value_text: str, locale: str, english: str = "") -> tuple[int, int, int] | None:
    """Where the value says one word twice in a row and the repeat is a loop.

    *value_text* is the translatable text with each protected span as a line
    end (``script.split_text``, or a copy of the value with the spans blanked
    to line ends, so the offsets are the value's own). Returns ``(start of the
    first copy, end of the first copy, end of the last copy)`` in
    *value_text*, or None. The check and the repair both read this.
    """
    lang = language_of(locale)
    # Without spaces between words, neighbors mean nothing.
    if lang in _NO_SPACE:
        return None
    source = english or en_text
    # English that is a repeat ("Go go", "win-win negotiations") may be translated as one.
    if _is_repeat(_tokens(en_text)):
        return None
    en_tokens = _echo_tokens(source)
    if any(a[0] == b[0] and _adjacent(source, a[3], b[2]) for a, b in zip(en_tokens, en_tokens[1:])):
        return None
    tokens = _echo_tokens(value_text)
    words = [tok[0] for tok in tokens]
    # A joined English name written spaced ("Duck Duck Go") is the name, not a repeat.
    joined = _join_names(source, value_text)
    allowed = None
    if joined != value_text:
        left = _echo_tokens(joined)
        allowed = {a[0] for a, b in zip(left, left[1:]) if a[0] == b[0] and _adjacent(joined, a[3], b[2])}
    for i in range(len(tokens) - 1):
        first, second = tokens[i], tokens[i + 1]
        if first[0] != second[0] or not _adjacent(value_text, first[3], second[2]):
            continue
        # The pair vanished once the name was put back together.
        if allowed is not None and first[0] not in allowed:
            continue
        if _echo_excused(value_text, source, lang, first, second):
            continue
        # Weight: a repeat inside a long sentence can be grammar; half the text or more cannot.
        if words.count(first[0]) * 2 < len(words) and not _is_repeat(words):
            continue
        # Every further adjacent copy belongs to the same loop.
        last = i + 1
        while (last + 1 < len(tokens) and tokens[last + 1][0] == first[0]
               and _adjacent(value_text, tokens[last][3], tokens[last + 1][2])):
            last += 1
        return first[2], first[3], tokens[last][3]
    return None


def echo(en_text: str, value_text: str, locale: str, english: str = "") -> list[Finding]:
    """loop.echo (hard): a word said twice in a row that makes up half the text or more."""
    span = echo_span(en_text, value_text, locale, english)
    if span is None:
        return []
    word = value_text[span[0]:span[1]]
    return [finding("loop.echo", f"the word {word!r} is said twice in a row")]


# --- loop.adjacent (hard) -----------------------------------------------------
# What stands for a protected span in the text ``adjacent_span`` reads: a control character no value
# holds, with a space on each side so it is a token of its own. A real line break stays a line break,
# so a word repeated across one ("Helse- og idrettsdag" / "Idrettsdag") is still found.
SPAN_MARK = " \x00 "
# The text allowed between two copies: spaces, line breaks and the echo separators. A comma or a
# sentence end makes a list or two sentences, so those are not here.
_ADJ_GAP = re.compile(rf"(?:\s|[{_ECHO_SEPARATORS}])+")


def _joined_pairs(tokens: list, text: str) -> list[tuple]:
    """The neighboring equal-word pairs of *tokens*: both words equal and only a gap between them."""
    return [(a, b) for a, b in zip(tokens, tokens[1:])
            if a[0] == b[0] and _ADJ_GAP.fullmatch(text[a[3]:b[2]])
            and not any(c in text[a[3]:b[2]] for c in _SENTENCE_END)]


def adjacent_span(en_text: str, value_text: str, locale: str, english: str = "") -> tuple[int, int, int] | None:
    """Where the value says a word twice in a row, at any weight, and the English does not.

    *value_text* is the translatable text with ``SPAN_MARK`` where each protected span stands
    (``script.split_text(parsed, SPAN_MARK)``). Unlike ``echo_span`` this has no half-the-text
    weight (a repeat inside a long sentence is a defect when the English has none) and it reads
    across a real line break. Returns ``(start of the first copy, end of the first copy, end of
    the second copy)`` or None. Languages without spaces between words return None, as echo does.
    """
    lang = language_of(locale)
    # Without spaces between words, neighbors mean nothing.
    if lang in _NO_SPACE:
        return None
    source = english or en_text
    # English that repeats a word (any word, "Go go", "win-win", "bye bye") may be translated as it is.
    if _is_repeat(_tokens(en_text)) or _joined_pairs(_echo_tokens(source), source):
        return None
    tokens = _echo_tokens(value_text)
    # A joined English name written spaced ("Duck Duck Go") is the name, not a repeat.
    joined = _join_names(source, value_text)
    allowed = None
    if joined != value_text:
        left = _echo_tokens(joined)
        allowed = {a[0] for a, _ in _joined_pairs(left, joined)}
    for first, second in _joined_pairs(tokens, value_text):
        # The pair vanished once the name was put back together.
        if allowed is not None and first[0] not in allowed:
            continue
        # Two-letter Latin words ("la la", "da da") recur by right; other scripts' two-letter words are words.
        if not _countable(first[0]):
            continue
        if _echo_excused(value_text, source, lang, first, second, SPAN_MARK.strip()):
            continue
        return first[2], first[3], second[3]
    return None


def adjacent(en_text: str, value_text: str, locale: str, english: str = "") -> list[Finding]:
    """loop.adjacent (hard): a word said twice in a row that the English does not say twice."""
    span = adjacent_span(en_text, value_text, locale, english)
    if span is None:
        return []
    word = value_text[span[0]:span[1]]
    return [finding("loop.adjacent", f"the word {word!r} is said twice in a row")]


# --- label.sentence (contacts V7 and V12) -----------------------------------
# A short name grows into a sentence when it gains at least this many words and ends in a period.
_SENTENCE_EXTRA_WORDS = 3
# Languages where word counts are not evidence (one syllable per word, or no spaces).
_SENTENCE_EXEMPT = frozenset({"vi"}) | _NO_SPACE
# Urdu labels often end in a full stop and use many particles: the period is not evidence there.
_PERIOD_EXEMPT = frozenset({"ur"})


def label_sentence(en_text: str, value_text: str, locale: str) -> list[Finding]:
    """label.sentence (soft): a name of three words or fewer answered with a sentence ending in a period."""
    lang = language_of(locale)
    if lang in _SENTENCE_EXEMPT or lang in _PERIOD_EXEMPT:
        return []
    en_words, words = len(en_text.split()), len(value_text.split())
    # English that is a sentence itself, or longer than a name, may be answered with one.
    if not en_words or en_words > _SHORT_LABEL_WORDS or en_text.rstrip().endswith(_PERIOD_END):
        return []
    # Contacts' owner ruling: soft, because "Escolha seu contato." can be right.
    if value_text.rstrip().endswith(_PERIOD_END) and words - en_words >= _SENTENCE_EXTRA_WORDS:
        return [finding("label.sentence", f"a short name became a sentence of {words} words",
                        expected=en_words, actual=words)]
    return []


# --- label.alternatives (contacts V14) --------------------------------------
# English of more words than this is a phrase whose commas can be grammar.
_ALT_MAX_EN_WORDS = 4
# Comma, Arabic comma, ideographic comma, full-width comma.
_ALT_SEPARATORS = (",", "\u060c", "\u3001", "\uff0c")


# A comma between digits is a decimal or thousands mark ("2.5" -> "2,5").
_DIGIT_COMMA = re.compile(r"(?<=\d)[,\uff0c\u060c](?=\d)")
# A comma beside a placeholder or tag: the caller writes each protected span as a newline
# (script.split_text), so the comma of a form of address ("Privet, {name}") sits beside one.
_SPAN_COMMA = re.compile(r"[,\u060c\u3001\uff0c][^\S\n]*\n|\n[^\S\n]*[,\u060c\u3001\uff0c]")
# Words that take a comma before them by grammar (a subordinate or relative clause).
_CLAUSE_WORDS: dict[str, str] = {
    "ru": "что|чтобы|котор\\w+|если|когда|где|чем|а|но",
    "uk": "що|щоб|як\\w*|коли|де|ніж|а|але",
    "be": "што|каб|як\\w*|калі|дзе|а|але",
    "pl": "że|żeby|aby|by|któr\\w+|jeśli|gdy|gdzie|niż|a|ale",
    "cs": "že|aby|kter\\w+|pokud|když|kde|než|ale",
    "sk": "že|aby|ktor\\w+|ak|keď|kde|než|ale",
    "de": "um|die|der|das|den|dem|wenn|dass|damit|weil|wo|ob|aber",
}
# Politeness openers set off by a comma ("Por favor, ...").
_POLITE = re.compile(r"(?:^|\s)(?:por favor|per favore|s['’]il vous pla[iî]t|пожалуйста|будь ласка)\s*,|"
                     r",\s*(?:por favor|per favore|s['’]il vous pla[iî]t|пожалуйста|будь ласка)", re.IGNORECASE)


def _joining_commas(value_text: str, lang: str) -> str:
    """*value_text* without the commas that grammar or number format explains."""
    text = _SPAN_COMMA.sub("\n", _DIGIT_COMMA.sub("", value_text))
    text = _POLITE.sub(" ", text)
    words = _CLAUSE_WORDS.get(lang)
    # The comma before a clause word belongs to the sentence, not to a second answer.
    if words:
        text = re.sub(rf",(?=\s*(?:{words})\b)", "", text, flags=re.IGNORECASE)
    return text


def label_alternatives(en_text: str, value_text: str, locale: str = "") -> list[Finding]:
    """label.alternatives (soft): a comma the short English label lacks, so two answers were joined."""
    words = len(en_text.split())
    # A sentence's comma is grammar, and long English may have its own list.
    if not words or words > _ALT_MAX_EN_WORDS or en_text.rstrip().endswith((".", "!", "?")):
        return []
    # English with its own comma is a list or an address: the translation writes it with the
    # language's comma (ideographic, Arabic), which is not a second answer.
    if any(c in en_text for c in _ALT_SEPARATORS):
        return []
    judged = _joining_commas(value_text, language_of(locale) if locale else "")
    found = [c for c in _ALT_SEPARATORS if c in judged]
    if not found:
        return []
    return [finding("label.alternatives", f"two translations joined by {found[0]!r} for a short label")]


# --- english.bracketed (contacts V15) ---------------------------------------
# English (Latin) text in round, square or full-width brackets.
_LATIN_BRACKET = re.compile(r"[(\[\uff08]\s*[A-Za-z][A-Za-z .'\-]*[A-Za-z][^()\[\]\uff08\uff09]*[)\]\uff09]")
_BRACKET_MIN_LETTERS = 3
# English of at least this many words is running text, where an editor may gloss a name.
_GLOSS_MIN_EN_WORDS = 8
# One word of capitals: an abbreviation.
_ABBREVIATION = re.compile(r"[A-Z][A-Z.\-]{1,7}")
# Scripts where a Latin gloss in brackets is common practice, not left English.
_CJK_SCRIPTS = frozenset({"CJK", "HIRAGANA", "KATAKANA", "HANGUL"})
# Short words a proper name may hold in lower case ("Bank of America", "Rio de Janeiro").
_NAME_CONNECTORS = frozenset({
    "a", "al", "an", "and", "at", "da", "das", "de", "del", "della", "der", "des", "di", "do", "dos",
    "du", "el", "en", "et", "for", "in", "la", "las", "le", "les", "lo", "los", "of", "on", "or", "the",
    "to", "und", "van", "von", "y", "es", "bin", "ibn", "ten", "zu", "dei", "degli",
})
_GLOSS_SHAPE = re.compile(r"(?P<t>[^()]+?)\s*\((?P<b>[^()]+)\)")


def _norm(text: str) -> str:
    """Whitespace and case folded, for comparing a bracket with the English."""
    return " ".join(text.split()).casefold()


def _proper_name(en_text: str) -> bool:
    """True when every word starts upper case, apart from short connectors."""
    for word in en_text.split():
        if word.casefold() in _NAME_CONNECTORS:
            continue
        first = next((c for c in word if c.isalpha()), "")
        if first and not first.isupper():
            return False
    return True


def _name_gloss(en_text: str, value_text: str) -> bool:
    """The accepted shape "<non-Latin name> (<English name>)" for a multi-word proper name."""
    if len(en_text.split()) < 2 or not _proper_name(en_text):
        return False
    m = _GLOSS_SHAPE.fullmatch(value_text.strip())
    if not m or _norm(m.group("b")) != _norm(en_text):
        return False
    scripts = {_script(c) for c in m.group("t") if _LETTER.match(c)}
    return bool(scripts) and "LATIN" not in scripts


def _name_in_text(en_text: str, inner: str) -> bool:
    """True when *inner* is a name of two or more words quoted from running English text.

    A translated description that gives a person's or event's original name in brackets
    is ordinary editorial practice. A short label is still judged.
    """
    return (len(en_text.split()) >= _GLOSS_MIN_EN_WORDS and len(inner.split()) >= 2
            and inner in en_text and _proper_name(inner))


def bracketed(en_text: str, value_text: str, project: str | None = None) -> list[Finding]:
    """english.bracketed (soft): English in brackets inside a non-Latin value whose English has no brackets.

    *project* selects the brand layers (accepted terms) that count as kept words.
    """
    if any(c in en_text for c in "([\uff08") or _name_gloss(en_text, value_text):
        return []
    m = _LATIN_BRACKET.search(value_text)
    # "(ab)" is not English text.
    if not m or len(re.findall(r"[A-Za-z]", m.group(0))) < _BRACKET_MIN_LETTERS:
        return []
    # An abbreviation in capitals ("(SADC)", "(IFRS)") is the international short form, not left English.
    if _ABBREVIATION.fullmatch(m.group(0)[1:-1].strip()):
        return []
    if _name_in_text(en_text, m.group(0)[1:-1].strip()):
        return []
    # Fix: "(cwd)" in an Arabic sentence is the literal setting name English also holds, written in Latin so the
    # user can find it. A vowel-less token that occurs in the English text, or a kept brand or term, is not a
    # left-over English word.
    inner = m.group(0)[1:-1].strip()
    # Fix: kept_terms() was called without the project, so a brand the developer accepted for it ("(Acme)") was
    # judged as left-over English and a repair could delete it. The project now selects its brand layers.
    if inner in kept_terms(project) or (not re.search(r"[aeiouyAEIOUY]", inner) and re.search(rf"\b{re.escape(inner)}\b", en_text)):
        return []
    rest = _top_script(value_text.replace(m.group(0), " "))
    # Latin-script values are judged by english.leftover; CJK values often carry a Latin gloss.
    if rest == "LATIN" or rest in _CJK_SCRIPTS:
        return []
    return [finding("english.bracketed", f"English in brackets: {m.group(0)}")]


# --- english.word_kept (contacts V17) ---------------------------------------
_ONE_WORD = re.compile(r"[A-Za-z]{3,}")
_ANY_BRACKET = re.compile(r"[(\[\uff08][^()\[\]\uff08\uff09]*[)\]\uff09]")
# Languages whose own script is not Latin: only there is a Latin word beside the text evidence.
_NON_LATIN = frozenset({"ar", "fa", "ur", "he", "bn", "hi", "th", "ja", "zh", "ko", "ru", "uk", "el",
                        "bg", "sr", "mk", "ka", "hy", "am", "ta", "te", "kn", "ml", "mr", "gu", "pa",
                        "ne", "si", "km", "lo", "my", "kk", "ky", "mn", "be", "ps", "sd", "yi"})


def word_kept(en_text: str, value_text: str, locale: str, dnt_terms: tuple[str, ...]) -> list[Finding]:
    """english.word_kept (soft): a one-word English label left as a Latin word beside the translation."""
    src = en_text.strip()
    if not _ONE_WORD.fullmatch(src) or value_text.strip() == src or language_of(locale) not in _NON_LATIN:
        return []
    # Acronyms and mixed case (SIM, URL, vCard) and the project's own terms stay in Latin on purpose.
    if src.isupper() or any(c.isupper() for c in src[1:]) or src.casefold() in {t.casefold() for t in dnt_terms}:
        return []
    # Bracketed English is english.bracketed's finding.
    outside = _ANY_BRACKET.sub(" ", value_text)
    kept = re.findall(r"(?<![A-Za-z])" + re.escape(src) + r"(?![A-Za-z])", outside, re.IGNORECASE)
    if not kept:
        return []
    # A lower-case source written all in capitals ("gps" -> "GPS") is the acronym, spelled correctly.
    if src.islower() and all(k.isupper() for k in kept):
        return []
    if not any(_LETTER.match(c) and _script(c) not in ("LATIN", "") for c in value_text):
        return []
    return [finding("english.word_kept", f"the English word {src!r} is kept beside the translation")]
