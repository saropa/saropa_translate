"""Machine-translation garble checks ported from the contacts value gate (2026-12-04).

Source: ``D:/src/contacts`` at ``7bed49cc``, read only:
``scripts/.shared/l10n/mt_value_gate.py`` (V7/V12, V13, V14, V15, V16, V17),
``scripts/.shared/l10n/mt_output_validator.py`` (chat commentary) and
``scripts/audit/ci/ci_guard_l10n_icu_syntax.py`` (code artifacts, stray
fragments). Each was found there on real catalogs; the inventory is
``docs/analysis/contacts_l10n_checks.md``.

Hard (the value can never be right; the English never has it):

* ``encoding.mojibake``: UTF-8 read as Latin-1 or cp1252 and saved again ("Ã©").
* ``leak.commentary``: the model chatted ("**Translation:**", "Here is the translation").
* ``leak.code``: invented code (``std::``, ``nullptr``) or code fragments (``}/>``).

Soft (reported for review, never blocking):

* ``loop.doubled``: the value says one thing twice ("Groups" -> "گروپس گروپس").
  ``loop.repeat`` needs three repeats; this is the two-repeat case.
* ``label.sentence``: a short name answered with a sentence ending in a period.
* ``label.alternatives``: two translations joined by a comma for a short label.
* ``english.bracketed``: English in brackets inside a non-Latin value.
* ``english.word_kept``: a one-word English label kept beside non-Latin letters.

Adaptations from contacts: everything here is soft except the three that
cannot be real text, where contacts made several hard; no allow-list file
(the project's do-not-translate terms and the row's "It's fine" take its
place); the label checks see only translatable text runs, so placeholders,
brands and links never count. Validators never repair (package ruling).
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from collections import Counter

from hub.locale_tags import language_of

from .findings import Finding, finding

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
_BOLD = "**"
# Opening words of a chat answer instead of a translation (contacts list).
_PREAMBLE = re.compile(
    r"^(?:The translation of|Here is the translation|Here's the translation|The (?:correct|sentence)"
    r"|### |\*\*Answer:|\*\*Note:)",
    re.IGNORECASE,
)


def commentary(english: str, value: str) -> list[Finding]:
    """leak.commentary (hard): chat-style text around or instead of the translation."""
    out: list[Finding] = []
    # Bold the English lacks: the model formatted an answer ("**Translation:**").
    if _BOLD in value and _BOLD not in english:
        out.append("markdown bold '**'")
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
_EDGE_PUNCT = re.compile(r"^\W+|\W+$", re.UNICODE)
# Languages written without spaces between words: word counts and neighbors mean nothing there.
_NO_SPACE = frozenset({"ja", "zh", "th", "lo", "km", "my"})
# Sentence-final marks: Latin, CJK ideographic, Devanagari danda, Urdu full stop, full-width.
_PERIOD_END = (".", "\u3002", "\u0964", "\u06d4", "\uff0e")


def _script(ch: str) -> str:
    """First word of the character's Unicode name (LATIN, ARABIC, CJK, HANGUL), "" when it has none."""
    name = unicodedata.name(ch, "")
    return name.split(" ", 1)[0] if name else ""


def _top_script(text: str) -> str:
    """The script most letters of *text* are in; LATIN when there are no letters."""
    counts = Counter(_script(c) for c in text if _LETTER.match(c))
    return counts.most_common(1)[0][0] if counts else "LATIN"


def _tokens(text: str) -> list[str]:
    """Lower-case words without leading or trailing punctuation."""
    raw = (_EDGE_PUNCT.sub("", t) for t in text.split())
    return [t.lower() for t in raw if t]


def _is_repeat(toks: list[str]) -> bool:
    """True when the token list is one shorter token sequence said two or more times."""
    n = len(toks)
    return any(n % p == 0 and toks == toks[:p] * (n // p) for p in range(1, n // 2 + 1))


# --- loop.doubled (contacts V13) --------------------------------------------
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


def _adjacent_dup(value_text: str) -> str | None:
    """The first pair of neighboring words, with no separator between, that are equal or near-equal."""
    near = _top_script(value_text) in _NEAR_SCRIPTS
    for line in value_text.splitlines():
        words = line.split()
        for a_raw, b_raw in zip(words, words[1:]):
            # "A, A" is a list of two items, not a doubled word.
            if a_raw[-1:] in _SEP_PUNCT:
                continue
            a, b = (_EDGE_PUNCT.sub("", t).lower() for t in (a_raw, b_raw))
            if len(a) < _ADJ_MIN_LEN or len(b) < _ADJ_MIN_LEN:
                continue
            if a == b:
                return a
            # Near-equal only where the script makes it evidence (see _NEAR_SCRIPTS).
            if (near and a[:3] == b[:3] and abs(len(a) - len(b)) <= 1
                    and difflib.SequenceMatcher(None, a, b).ratio() >= _ADJ_MIN_RATIO):
                return a
    return None


def doubled(en_text: str, value_text: str, locale: str) -> list[Finding]:
    """loop.doubled (soft): the value says the same thing twice where English does not."""
    toks, en_toks = _tokens(value_text), _tokens(en_text)
    # English that is itself a repeat ("Go go") may be translated as one, in its own words.
    if len(toks) < 2 or _is_repeat(en_toks):
        return []
    # The whole value is one phrase said twice ("Groups Groups").
    if _is_repeat(toks):
        return [finding("loop.doubled", "the whole text is one phrase said twice")]
    # A short label where one word takes half the value ("Ajouter contact contact").
    if len(en_toks) <= _SHORT_LABEL_WORDS:
        counts = Counter(t for t in toks if len(t) >= 2 and en_toks.count(t) < 2)
        if counts:
            word, n = counts.most_common(1)[0]
            if n >= 2 and n * 2 >= len(toks):
                return [finding("loop.doubled", f"the word {word!r} is said {n} times in a short label",
                                actual=n)]
    # Neighboring doubled words, unless English itself repeats a word or the language has no spaces.
    if language_of(locale) not in _NO_SPACE and len(set(en_toks)) == len(en_toks):
        word = _adjacent_dup(value_text)
        if word:
            return [finding("loop.doubled", f"the word {word!r} is written twice in a row")]
    return []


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


def label_alternatives(en_text: str, value_text: str) -> list[Finding]:
    """label.alternatives (soft): a comma the short English label lacks, so two answers were joined."""
    words = len(en_text.split())
    # A sentence's comma is grammar, and long English may have its own list.
    if not words or words > _ALT_MAX_EN_WORDS or en_text.rstrip().endswith((".", "!", "?")):
        return []
    found = [c for c in _ALT_SEPARATORS if c in value_text and c not in en_text]
    if not found:
        return []
    return [finding("label.alternatives", f"two translations joined by {found[0]!r} for a short label")]


# --- english.bracketed (contacts V15) ---------------------------------------
# English (Latin) text in round, square or full-width brackets.
_LATIN_BRACKET = re.compile(r"[(\[\uff08]\s*[A-Za-z][A-Za-z .'\-]*[A-Za-z][^()\[\]\uff08\uff09]*[)\]\uff09]")
_BRACKET_MIN_LETTERS = 3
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


def bracketed(en_text: str, value_text: str) -> list[Finding]:
    """english.bracketed (soft): English in brackets inside a non-Latin value whose English has no brackets."""
    if any(c in en_text for c in "([\uff08") or _name_gloss(en_text, value_text):
        return []
    m = _LATIN_BRACKET.search(value_text)
    # "(ab)" is not English text.
    if not m or len(re.findall(r"[A-Za-z]", m.group(0))) < _BRACKET_MIN_LETTERS:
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
    if not re.search(r"(?<![A-Za-z])" + re.escape(src) + r"(?![A-Za-z])", outside, re.IGNORECASE):
        return []
    if not any(_LETTER.match(c) and _script(c) not in ("LATIN", "") for c in value_text):
        return []
    return [finding("english.word_kept", f"the English word {src!r} is kept beside the translation")]
