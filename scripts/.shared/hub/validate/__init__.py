"""Hub validators: compare an English source with a translated value (contract C2, WS03).

The only judge of "damaged" in the hub. The write path (WS09), audit
(WS07), the golden corpus runner (WS04) and benchmark re-scoring (WS15)
call this package; none of them keeps its own placeholder or residue rule.

``validate(english, value, ctx)`` runs every check and returns the
findings; ``is_hard_clean`` says whether the value may be written. One
module per check family: ``format`` (empty, braces, known-bad, typed
backslash-n line breaks, length, labels), ``parity`` (span multiset per
level), ``icu`` with ``cldr_plurals``, ``residue``, ``leaks`` (prompt
wording, control tokens, invented tags), ``brands`` (do-not-translate
count), ``script`` (script share, Simplified characters in Traditional
Chinese, letters of another script, leftover English), ``invented`` (known
invented phrases), ``loops`` and ``garble`` (machine-translation garble
ported from the contacts value gate: broken encoding, chat replies, code,
doubled words, labels turned into sentences or lists, English kept beside
non-Latin text).
``levels`` maps findings onto the C12 quality levels as data.

Rulings that bind every check here: validators never repair (plan 3.9: no
append, no strip); allowed differences come from config
(``parity_exceptions``), never from heuristics (plan 3.8); the D17
thresholds are for the benchmark, not for validators.
"""
from __future__ import annotations

import functools
from collections.abc import Sequence

from hub.spans import IcuBlock, Parsed, SpanParseError, parse
from hub.spans import brand_list
from hub.spans.profiles import FLUTTER_PROFILES as _FLUTTER_PROFILES

from . import format as _format
from . import garble as _garble
from . import icu as _icu
from . import invented as _invented
from . import leaks as _leaks
from . import loops as _loops
from . import parity as _parity
from . import residue as _residue
from . import script as _script
from .findings import (
    CHECKS,
    HARD,
    HARD_CHECK_VERSIONS,
    HARD_IDS,
    SOFT,
    SOFT_IDS,
    VALIDATOR_VERSION,
    Finding,
    ValidateContext,
    finding,
    is_hard_clean,
)

__all__ = [
    "CHECKS",
    "HARD",
    "HARD_CHECK_VERSIONS",
    "HARD_IDS",
    "SOFT",
    "SOFT_IDS",
    "VALIDATOR_VERSION",
    "Finding",
    "ValidateContext",
    "finding",
    "is_hard_clean",
    "validate",
]


# Parses kept for reuse. Fix for slow project checks: every language
# re-parsed the same English text, once per language, and parsing was most
# of the time of a large project's check. Parsed is frozen, so sharing one
# result is safe; the bound keeps memory flat.
_PARSE_CACHE_SIZE = 65536


@functools.lru_cache(maxsize=_PARSE_CACHE_SIZE)
def _parse_cached(text: str, profile: str, dnt_terms: tuple[str, ...], hub_list: str = "",
                  project: str | None = None) -> Parsed:
    """One parse per (text, profile, terms, hub list); a SpanParseError is raised again each time, never cached.

    *hub_list* only keys the cache: the parser reads the tool-wide brand list itself, so a change of that list in a
    long-running process (the background helper) must not be answered from a parse made under the old one.
    """
    return parse(text, profile, dnt_terms, project=project)


def _parse(text: str, ctx: ValidateContext) -> Parsed:
    """Parse with the context's profile, project terms and project brand layers (raises SpanParseError)."""
    # The project's own fingerprint keys the cache: its accepted / switched-off terms change what the parser finds.
    return _parse_cached(text, ctx.profile, ctx.dnt_terms, brand_list.fingerprint(project=ctx.project), ctx.project)


def validate(english: str, value: str, ctx: ValidateContext) -> list[Finding]:
    """Every finding for *value* as a translation of *english* under *ctx*.

    Pure: no repair, no state, and no I/O beyond reading the invented-phrase
    table once. Hard findings come first in a fixed
    order, then soft ones, so stored verdicts compare between runs.
    Raises ValueError only for an unknown profile name (a caller bug).
    """
    # Nothing else means anything on an empty value.
    if _format.is_empty(english, value):
        return _format.empty(english, value)
    hard: list[Finding] = []
    hard += _format.known_bad(value, ctx)
    hard += _format.braces(english, value)
    en_parsed: Parsed | None = None
    tr_parsed: Parsed | None = None
    try:
        en_parsed = _parse(english, ctx)
    except SpanParseError as exc:
        # A source that does not parse cannot be compared; the value cannot
        # be shown to be safe, so this is hard (plan 3.7 item 1: never guess).
        hard.append(finding("icu.parse", f"English source does not parse: {exc}"))
    if en_parsed is not None:
        try:
            tr_parsed = _parse(value, ctx)
        except SpanParseError as exc:
            # A translated keyword is the precise cause when there is one.
            keyword = _icu.translated_keywords(en_parsed, value)
            hard += keyword or [finding("icu.parse", f"value does not parse: {exc}")]
    if en_parsed is not None and tr_parsed is not None:
        # ICU frames exist only in ICU profiles; elsewhere braces are tokens.
        icu_compare = _icu.compare_blocks if "icu" in _profile_kinds(ctx.profile) else None
        hard += _parity.compare_level(en_parsed.items, tr_parsed.items, ctx, (), icu_compare)
    # Raw strings: a spaced "[[ b ]]" is plain text to the span parser, so only the raw text shows it.
    if "markup_open" in _profile_kinds(ctx.profile):
        hard += _parity.stray_markup(english, value, ctx)
        # Raw strings too: the space beside a token is a gap between runs, which the span multiset never sees.
        hard += _parity.markup_spacing(english, value, ctx)
    # Judged on the value alone: the overlap loses text whatever the English holds.
    if tr_parsed is not None and ctx.profile in _FLUTTER_PROFILES:
        hard += _icu.selector_overlaps(tr_parsed)
        # Likewise on the value alone: an "=N" text Flutter also shows for other counts of the language.
        hard += _icu.exact_spread(tr_parsed, ctx.locale)
    # Raw strings: the span parser reads a typed "\n" as a newline, so only the raw text tells them apart.
    hard += _format.escaped_newlines(english, value)
    hard += _residue.check(english, value)
    hard += _leaks.check(english, value)
    # Raw strings: a non-ASCII tag is plain text to the parser.
    hard += _leaks.invented_tags(english, value)
    # Translatable text only, so protected spans never count as script evidence.
    en_text = _script.run_text(en_parsed) if en_parsed is not None else english
    tr_text = _script.run_text(tr_parsed) if tr_parsed is not None else value
    # Excused against the whole English, which may carry the character inside a span.
    hard += _script.simplified_in_traditional(english, tr_text, ctx.locale)
    hard += _script.urdu_foreign_letters(english, value, ctx.locale)
    # Text runs, so a URL or code span in another script is never evidence; English excuses its own scripts.
    hard += _script.foreign_script_letters(english, tr_text, ctx.locale)
    # Whole value on purpose: some invented phrases are broken placeholder text.
    hard += _invented.check(english, value, ctx.locale)
    # Raw value on purpose: broken characters, chat text and code are damage wherever they sit.
    hard += _garble.mojibake(english, value)
    # Text runs tell a stray "**" from a bold pair; an ICU value repeats a literal English "**" per branch.
    stray = None
    if en_parsed is not None and tr_parsed is not None:
        if not (_garble.BOLD in en_text and (_has_icu(en_parsed) or _has_icu(tr_parsed))):
            stray = (en_text, tr_text)
    hard += _garble.commentary(english, value, stray)
    hard += _garble.code(english, value)
    # Raw lengths: an echoed rule list or a loop is far longer than the source whatever it holds.
    hard += _format.length_blowup(english, value, en_parsed, tr_parsed)
    # A word loop is hard (loop.run); CJK and letter runs stay soft (loop.repeat), sorted apart below.
    loops = _loops.check(english, value)
    hard += loops
    # Word echoes read the text as one run, like the doubled check below, so ICU values are left out.
    # One finding per defect: a three-times loop is already loop.run.
    no_icu = not _has_icu(en_parsed) and not _has_icu(tr_parsed)
    # Spans as line ends: words on two sides of a placeholder or tag are not neighbors.
    split_text = _script.split_text(tr_parsed) if no_icu else ""
    ran = any(f.check_id == "loop.run" for f in loops)
    echoed = _garble.echo(en_text, split_text, ctx.locale, english) if no_icu and not ran else []
    hard += echoed
    # A word said twice in a row at any weight, also across a real line break (loop.adjacent). Spans carry a
    # marker of their own here, so a line break is not mistaken for one. One finding per defect: a loop or an
    # echo already says it.
    adjacent = (_garble.adjacent(en_text, _script.split_text(tr_parsed, _garble.SPAN_MARK), ctx.locale, english)
                if no_icu and not ran and not echoed else [])
    hard += adjacent
    # Soft findings raised inside the structural walk (unused plural forms) are
    # split off here: _order knows hard ids only.
    soft: list[Finding] = [f for f in hard if f.severity == SOFT]
    hard = [f for f in hard if f.severity == HARD]
    soft += _format.length_ratio(english, value)
    soft += _script.wrong_script(tr_text, ctx.locale, en_text, ctx.project, english, value)
    # Raw texts: the mark is judged wherever it sits, also beside a placeholder.
    soft += _script.fullwidth_punct(english, value, ctx.locale)
    soft += _script.english_leftover(en_text, tr_text, ctx.locale, ctx.project, english, value)
    soft += _format.label_infinitive(english, value, ctx.locale)
    # Doubled-word and label shape checks read the text as one run: plural branches joined into it
    # repeat their words ("файл файла файлов") and inflate word counts, so ICU values are left out.
    if no_icu:
        # A loop finding already says it; the doubled check is for the lighter two-times case only.
        if not loops and not echoed and not adjacent:
            soft += _garble.doubled(en_text, split_text, ctx.locale, english)
        soft += _garble.label_sentence(en_text, tr_text, ctx.locale)
        soft += _garble.label_alternatives(en_text, split_text, ctx.locale)
    soft += _garble.bracketed(en_text, tr_text, ctx.project)
    soft += _garble.word_kept(en_text, tr_text, ctx.locale, ctx.dnt_terms)
    return _order(hard) + soft


def _has_icu(parsed: Parsed | None) -> bool:
    """True when *parsed* holds a plural or select block; an unparsed value counts as one (not judged)."""
    if parsed is None:
        return True
    return any(isinstance(item, IcuBlock) for item in parsed.items)


def _profile_kinds(profile: str) -> frozenset[str]:
    """Span kinds of a profile; imported here so an unknown name fails like parse does."""
    from hub.spans.profiles import (
        get_profile,  # noqa: PLC0415 - small helper, avoids a public re-export
    )
    return get_profile(profile).kinds


_HARD_ORDER = {cid: i for i, cid in enumerate(HARD_IDS)}


def _order(findings: Sequence[Finding]) -> list[Finding]:
    """Hard findings sorted by the registry order of their ids; stable within one id."""
    return sorted(findings, key=lambda f: _HARD_ORDER[f.check_id])
