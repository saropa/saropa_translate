"""Whole-value checks: empty, brace balance, known-bad, length ratio, button labels.

Hard (plan 3.10): ``empty``, ``brace.imbalance``, ``known_bad``; and
``newline.escaped``, a line break typed as backslash and "n"; and
``length.blowup``, a value over 4 times English plus 10 characters.
Soft (plan 4.1, WS03 task 7): ``length.ratio`` outside 0.3-3.0 and
``label.infinitive`` for es, fr, it and pt button labels, where UI
convention is the infinitive ("Guardar", "Enregistrer", "Salvare").
"""
from __future__ import annotations

import re

from hub.locale_tags import language_of
from hub.spans import IcuBlock, Parsed, Run, Span, SpanParseError, parse

from .findings import Finding, ValidateContext, finding
from .passthrough import is_invariant_term, only_units

# Plan 3.10 soft rule: length ratio outside 0.3-3.0.
RATIO_MIN, RATIO_MAX = 0.3, 3.0
# Ratios of very short strings are noise ("OK" -> "Aceptar" is 3.5), so a
# value this short or shorter is not judged; a short English label that
# grew into a sentence is longer than this and still is.
_RATIO_MIN_VALUE_LEN = 12
# Hard limit for an extreme blowup (an echoed rule list or a loop): longer than
# 4 x English + 10 characters. Source: saropa.com bug
# saropa_com_mt_tm_prompt_echo_and_repetition ("4 x source length + 10").
BLOWUP_FACTOR, BLOWUP_SLACK = 4, 10


def blowup_limit(english_length: int) -> int:
    """The longest value ``length.blowup`` lets through for an English text of *english_length* characters.

    The one place the 4 x + 10 rule is computed; the finding's ``expected`` is this limit and its ``actual``
    the measured length, so a screen shows both without knowing the rule.
    """
    return BLOWUP_FACTOR * english_length + BLOWUP_SLACK


def is_empty(english: str, value: str) -> bool:
    """True when the value is empty or only whitespace while English has text."""
    return not value.strip() and bool(english.strip())


def empty(english: str, value: str) -> list[Finding]:
    """empty: nothing translated for a non-empty source."""
    if is_empty(english, value):
        return [finding("empty", "value is empty or whitespace for a non-empty English source")]
    return []


def braces(english: str, value: str) -> list[Finding]:
    """brace.imbalance: the net brace depth differs from English's.

    Raw count on purpose: in a non-ICU format a stray ``{`` is not any span,
    so the span counts cannot see it. English with an odd brace sets the
    baseline rather than failing every value.
    """
    want = english.count("{") - english.count("}")
    got = value.count("{") - value.count("}")
    if want == got:
        return []
    return [finding("brace.imbalance", f"net braces: English {want:+d}, value {got:+d}", expected=want, actual=got)]


# A letter or digit in any script: a text run without one has nothing to translate.
_WORD_CHAR = re.compile(r"\w")


def has_words(english: str, profile: str) -> bool:
    """True when *english* has anything to translate: a letter or digit outside its protected spans.

    "{symbol} {code}" or "{count} - {name}" has none, so its right translation
    is itself and the English-copy rule must not refuse it. ICU branch bodies
    count. Do-not-translate terms count as words: a brand name equal to the
    English stays the project's ``identical_allowed`` decision. A text that
    does not parse counts as having words, so nothing is let through on a guess.

    A text whose only word is one invariant token (an acronym, code or measurement: "UAE", "A2",
    "111 m") has nothing to translate either: its right translation is itself, which is also why
    the run never sends it (``Unit.needs_model``).
    """
    try:
        pending = [parse(english, profile)]
    except SpanParseError:
        return True
    # Text runs holding a word; more than one, or one that is not an invariant token, means a translation.
    words: list[str] = []
    while pending:
        for item in pending.pop().items:
            if isinstance(item, IcuBlock):
                pending += [b.body for b in item.branches]
            # Brand names are protected as spans although they are words: always something to decide.
            elif isinstance(item, Span) and item.kind == "dnt" and _WORD_CHAR.search(item.text):
                return True
            elif isinstance(item, Run) and _WORD_CHAR.search(item.text):
                words.append(item.text)
    # Fix: "{count} ms" or two unit runs ("{a} GB / {b} GB") counted as words, so the write gate refused the
    # identical answer the ladder accepts. Units alone are nothing that must differ from the English.
    if only_units(" ".join(words)):
        return False
    return bool(words) and not (len(words) == 1 and is_invariant_term(words[0]))


# A backslash followed by "n" that is not itself an escaped backslash ("\\n").
TYPED_NEWLINE = re.compile(r"(?<!\\)\\n")


def typed_newline_count(text: str) -> int:
    """How many line breaks *text* holds as the two characters backslash and "n"."""
    return len(TYPED_NEWLINE.findall(text))


def escaped_newlines(english: str, value: str) -> list[Finding]:
    """newline.escaped (hard): more typed backslash-n sequences than English has.

    Fix for a consumer report (583 refused ARB values): an engine answered
    with "\\n" typed as two characters where English has a real line break.
    The span parser counts real and escaped newlines alike (one ``newline``
    kind, so a catalog that stores escapes still parses), which let
    ``parity.newline_count`` pass these values and the app show a literal
    backslash. The count is raw and relative to English, so a source that
    really shows "\\n" (a help text about escapes) sets its own baseline.
    """
    want, got = typed_newline_count(english), typed_newline_count(value)
    if got <= want:
        return []
    return [finding("newline.escaped", f"line breaks typed as backslash-n: English {want}, value {got}",
                    span_kind="newline", expected=want, actual=got)]


def known_bad(value: str, ctx: ValidateContext) -> list[Finding]:
    """known_bad: a value a reviewer already rejected for this string (plan 4.3 step 4)."""
    if value in ctx.known_bad_values:
        return [finding("known_bad", "value is on the known-bad list for this string")]
    return []


def _icu_measure(parsed: Parsed) -> tuple[int, list[int]] | None:
    """(length outside every ICU block, length of each branch body), or None without a top-level ICU block."""
    outside, bodies, has_icu = 0, [], False
    for item in parsed.items:
        if isinstance(item, IcuBlock):
            has_icu = True
            bodies += [len(b.body.source) for b in item.branches]
        else:
            outside += len(item.text)
    return (outside, bodies) if has_icu else None


def length_blowup(english: str, value: str, en_parsed: Parsed | None = None,
                  tr_parsed: Parsed | None = None) -> list[Finding]:
    """length.blowup (hard): value longer than BLOWUP_FACTOR x English plus BLOWUP_SLACK characters.

    ICU values are judged per part. Fix for a false hard finding: Arabic has
    six plural branches against English's two, so a correct value, with its
    extra selectors and bodies, passed 4 x the whole English string. Text
    outside the blocks is held to the English text outside its blocks, and
    each branch body to the longest English branch body, so an echo or loop
    in any one part still fires while added branches never count.

    Fix for the saropa.com TM report (48 entries up to 5936 characters for a
    58-character source): a model echoed its own rule list or looped, and the
    soft ``length.ratio`` (3.0) only reported it, so the page generator
    accepted it. A separate hard id, because an id never moves between hard
    and soft. The slack keeps a short English label that legitimately grows
    into a phrase (``OK`` -> a long word) out of this check; those still get
    the soft ratio finding.
    """
    # Empty English has no length to compare against.
    if not english:
        return []
    en_icu = _icu_measure(en_parsed) if en_parsed is not None else None
    tr_icu = _icu_measure(tr_parsed) if tr_parsed is not None else None
    # Both sides ICU: per-part limits, because the whole-string rule punishes the extra CLDR branches.
    if en_icu is not None and tr_icu is not None and en_icu[1]:
        body_limit = BLOWUP_FACTOR * max(en_icu[1]) + BLOWUP_SLACK
        outside_limit = BLOWUP_FACTOR * en_icu[0] + BLOWUP_SLACK
        longest_body = max(tr_icu[1], default=0)
        if tr_icu[0] <= outside_limit and longest_body <= body_limit:
            return []
        # The "Long values" review list shows the limit and the length of the part that broke it, so the
        # finding carries those two numbers (single source of truth: the screen never recomputes the rule).
        if tr_icu[0] > outside_limit:
            part_limit, part_length = outside_limit, tr_icu[0]
        else:
            part_limit, part_length = body_limit, longest_body
        return [finding("length.blowup",
                        f"length {len(value)} has a part more than {BLOWUP_FACTOR} times its English part plus {BLOWUP_SLACK}",
                        expected=part_limit, actual=part_length)]
    limit = blowup_limit(len(english))
    if len(value) <= limit:
        return []
    return [finding("length.blowup",
                    f"length {len(value)} is more than {BLOWUP_FACTOR} times English {len(english)} plus {BLOWUP_SLACK}",
                    expected=limit, actual=len(value))]


# English length floor for the ratio test (see length_ratio).
RATIO_MIN_BASE = 12
# English this short or shorter (acronyms like "FS", "AI") is not judged by length.
_RATIO_MIN_ENGLISH_LEN = 2


def length_ratio(english: str, value: str) -> list[Finding]:
    """length.ratio (soft): value length over English length outside 0.3-3.0."""
    # Short values are not judged (see _RATIO_MIN_VALUE_LEN); nor is empty English.
    if len(value) <= _RATIO_MIN_VALUE_LEN or not english:
        return []
    # Fix: English of two characters or fewer (acronyms such as "FS", "AI") has no meaningful length to
    # compare: any translation, correct or not, is many times longer, so the ratio is noise there.
    if len(english.strip()) <= _RATIO_MIN_ENGLISH_LEN:
        return []
    # Fix: a short English word grows in a correct translation ("Saving..." to "Enregistrement en cours...",
    # "In use" to "En cours d'utilisation"), so the ratio is taken against at least RATIO_MIN_BASE characters
    # of English: a value of up to 3 x 12 = 36 characters never trips the upper bound. The hard length.blowup
    # check (4 x English + 10) still catches echoes and loops, which no short value can be.
    # Exception: an abbreviation in capitals ("FS", "AI") keeps its exact length. A word of several letters
    # grows in translation, but a 2-letter abbreviation that became 13 letters ("FS" read as "financial
    # system") is a likelier mistranslation, and no length rule can tell it from "AI" (a correct 16 letters), so
    # the old test keeps flagging both for a reader rather than hide the mistranslation.
    abbreviation = len(english.strip()) <= 4 and english.strip().isalpha() and english.strip().isupper()
    ratio = len(value) / (len(english) if abbreviation else max(len(english), RATIO_MIN_BASE))
    if RATIO_MIN <= ratio <= RATIO_MAX:
        return []
    return [finding("length.ratio", f"length {len(value)} is {ratio:.2f} times English {len(english)}",
                    expected=len(english), actual=len(value))]


# English verbs that start a button or command label. Source:
# scripts/.shared/i18n/verify_locales.py LABELS (verbs only; "ok", "yes",
# "no", "done", "back", "next" and "later" are not verbs in a label),
# plus common command verbs of the Saropa extensions.
_LABEL_VERBS = frozenset(["dismiss", "cancel", "close", "ignore", "open", "apply", "save", "delete", "remove", "retry", "refresh", "copy", "edit", "add", "show", "hide", "undo", "reset", "clear", "confirm", "continue", "install", "update", "export", "import", "rename", "search", "run", "stop", "start", "send", "share", "select", "download", "upload", "create", "view", "accept", "reject", "approve", "browse", "change", "choose", "connect", "disable", "enable", "fix", "filter", "find", "load", "merge", "move", "pause", "print", "publish", "restart", "restore", "resume", "scan", "sort", "submit", "sync", "test", "translate", "try", "uninstall", "unlock", "lock", "verify", "check", "collapse", "expand", "discard", "keep", "replace", "skip"])
# Infinitive endings per language, with the clitic forms a label can take
# ("Guardarlo", "Salvarlo"); words are compared lower-cased.
_INFINITIVE = {
    "es": re.compile(r"(?:ar|er|ir|ír)(?:lo|la|los|las|le|les|se|me|te|nos)?$"),
    "pt": re.compile(r"(?:ar|er|ir|or|ôr)(?:-(?:lo|la|los|las|se|me|te|nos))?$"),
    "fr": re.compile(r"(?:er|ir|re|oir)$"),
    "it": re.compile(r"(?:are|ere|ire|rre|ar|er|ir)(?:lo|la|li|le|si|mi|ti|ci|ne)?$"),
}
_SENTENCE_END = re.compile(r"[.!?;:…]\s*$")
# Fix (analysis class 5): an English label that is a status or a noun phrase, not a button, reads as an
# infinitive-less value in a correct translation ("Check failed" to "Vérification échouée", "Test date" to
# "Date du test"). The last English word tells: a past participle, a closing preposition, or a head noun.
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")
_STATUS_END = frozenset({"since", "by", "from", "only"})
_NOUN_HEADS = frozenset({"date", "history", "options", "log", "size", "preview", "key"})
_PARTICIPLE_EXCEPT = frozenset({"made", "done"})
# Fix: a head noun alone said "not a button", so "Show log", "View history" and "Export log" (real buttons, verb
# plus object) were never judged. The head noun now exempts the label only when the FIRST word is one that also
# works as a modifier noun ("Test date", "Search history", "Check log"); a clear action verb leads a button.
_MODIFIER_LEADS = frozenset({"test", "check", "filter", "search", "run", "sort", "scan", "sync", "update", "change"})
# "Import preview" is the title of a preview pane (overview.settings.preview.title), not a command; only this head
# takes these extra leads, so "Export log" and "Show preview" stay buttons.
_HEAD_EXTRA_LEADS = {"preview": frozenset({"import", "export"})}
# "Delete Key" names the keyboard key, not an action; this is the only lead that makes "key" a noun phrase.
_KEY_NAME_LEADS = frozenset({"delete"})


def is_participle(word: str) -> bool:
    """True when *word* (lower-cased) reads as a past participle or a status word: "failed", "made", "done".

    The one test the check (``label.infinitive``) and the repair (``restore_label_infinitive``) share, so they
    cannot disagree about which labels are statuses. "-eed" is not a participle ("need", "speed") and a word of
    three letters or fewer ("red", "bed") is too short to be one.
    """
    return (word.endswith("ed") and not word.endswith("eed") and len(word) > 3) or word in _PARTICIPLE_EXCEPT


def _is_status_or_noun_label(english: str) -> bool:
    """True when the English label ends in a participle, since/by/from/only, or a head noun: not a button."""
    # Placeholders and the punctuation around them are not the label's last word ("Run failed: {label}").
    stripped = _PLACEHOLDER.sub(" ", english)
    words = [w.strip(".,:;!?\"'()") for w in stripped.split()]
    words = [w.lower() for w in words if w]
    if not words:
        return False
    last = words[-1]
    # "-ed" is a participle ("failed", "refused"); "-eed" is not ("need", "speed").
    if is_participle(last):
        return True
    if last in _STATUS_END:
        return True
    # A head noun counts only behind a modifier-noun lead (see _MODIFIER_LEADS); a lone noun is a label of its own.
    if last in _NOUN_HEADS:
        # "Install log: {path}", "Download size: {size}": a name followed by its data is a caption, never a button.
        if stripped.rstrip().endswith(":"):
            return True
        lead = words[0] if len(words) > 1 else ""
        if last == "key":
            return lead in _KEY_NAME_LEADS
        return lead in _MODIFIER_LEADS or lead in _HEAD_EXTRA_LEADS.get(last, ())
    return False
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")


def label_infinitive(english: str, value: str, locale: str) -> list[Finding]:
    """label.infinitive (soft): an es, fr, it or pt button label with no infinitive in it.

    A label is English of one to three words, starting with an action verb,
    without sentence punctuation. The value passes when any of its words
    ends like an infinitive ("Tout effacer" passes); an imperative such as
    "Guarda" or "Enregistrez" is reported for review.
    """
    # The infinitive convention is per language, so fr-CA and es-419 follow fr and es (WS27 shared reduction).
    pattern = _INFINITIVE.get(language_of(locale))
    # Only the four languages whose UI convention is the infinitive.
    if pattern is None:
        return []
    words = english.strip().split()
    # Not a short action label: a sentence, a long phrase, or no leading verb.
    if not 1 <= len(words) <= 3 or _SENTENCE_END.search(english) or words[0].lower() not in _LABEL_VERBS:
        return []
    # A status or noun-phrase label is judged by no infinitive rule (see _is_status_or_noun_label).
    if _is_status_or_noun_label(english):
        return []
    value_words = [w.lower() for w in _WORD.findall(value)]
    # A value with no words (symbols only) is someone else's finding.
    if not value_words or any(pattern.search(w) for w in value_words):
        return []
    return [finding("label.infinitive", f"button label {value!r} has no infinitive ({locale} UI convention)")]
