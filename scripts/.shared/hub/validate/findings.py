"""Contract C2: the finding and context types every hub validator speaks (WS03 task 1).

Validators compare an English source with a translated value and return
``Finding`` objects. They are the only judge of "damaged" in the hub: the
write path (WS09), audit (WS07), the golden corpus (WS04) and benchmark
re-scoring (WS15) all read these types, so the field names and the check
ids below are frozen once merged. A new check gets a new id; an existing id
is never renamed or moved between hard and soft.

Python note: ``Literal`` and ``X | None`` unions need 3.10+; nothing here is
newer than 3.11, so the cloud interpreter (3.13) and the owner's 3.14 agree.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Literal

# Bumped on any change that can turn a value's verdict around. Stored with
# every value (plan 8.1: a validator version change triggers a rescan), so a
# stored verdict always says which rules produced it.
# 2: reordered ICU blocks are accepted
# 3: Simplified characters in Traditional Chinese, Sindhi or Arabic letters in
#    Urdu and known invented phrases are hard findings
# 4: unused plural and ordinal forms are noted (soft icu.categories_extra)
# 5: ARB plurals with "=N" beside its keyword are hard (icu.selector_overlap),
#    and the keyword twin of an "=N" selector is no longer required there
# 6: ARB "=N" texts Flutter also shows for other counts of the language, without
#    the number in them, are hard (icu.exact_form_shared); such an English "=N"
#    may be written as its keyword with the number instead
# 7: broken encoding (encoding.mojibake), chat replies (leak.commentary) and
#    invented code (leak.code) are hard; five soft garble checks ported from
#    the contacts value gate (garble.py)
# 8: a line break typed as backslash and "n" (newline.escaped) and a tag English
#    lacks that is not ASCII markup (tag.invented) are hard;
#    script.foreign_letters judges every language with a known script, not
#    only Urdu
# 9: a stray "**" beside a bold pair the English has is hard (leak.commentary);
#    a joined brand name written spaced ("Duck Duck Go") is no loop.doubled
# 10: an ARB "one" in place of an English "=1" (likewise zero, two) is no lost
#    selector where the language's "=1" alone would be shown for other counts,
#    even with "=0" beside it (French, Portuguese "=0{...} one{{n} ...}")
# 11: an ARB "zero", "one" or "two" text that writes its own number in digits
#    and is shown for other counts of the language (French "one{1 fichier}")
#    is hard (icu.exact_form_shared)
# 12: plural and ordinal rows for 19 more languages (bg ... ta), so their
#    missing forms (icu.categories) and ARB exact forms (icu.exact_form_shared)
#    are judged; before, both were skipped for them
# 13: an ARB "=0" added beside "=1" is no changed selector where the
#    language's "one" serves 0 and 1 (French, Hindi, Bengali)
# 14: a word said twice in a row taking half the text or more (loop.echo) and a
#    word or phrase said three or more times in a row (loop.run) are hard
# 15: a value longer than 4 times English plus 10 characters (length.blowup) is
#    hard; length.ratio stays soft
# 16: a word or phrase said three or more times with spaces (loop.run) is also
#    found in Thai and Indic words that carry vowel signs and other combining marks
# 17: a space the English has beside a [[x]] token that the value lacks (markup.spacing) is
#    hard; native language names and saropa_* names no longer count as foreign letters,
#    wrong script or kept English; acronyms, codes and measurements are never judged as
#    English copies
# 18: a word said twice in a row that the English does not say twice is hard at any weight, also across
#    a line break (loop.adjacent); it replaces the soft loop.doubled for equal neighbors
VALIDATOR_VERSION: str = "18"

Severity = Literal["hard", "soft"]
HARD: Severity = "hard"
SOFT: Severity = "soft"

# Hard check ids (plan 3.10 "Hard findings"; WS03 plan "Check ids"). A hard
# finding blocks a write and moves a stored `translated` value to `failed`
# (contract C12).
HARD_IDS: tuple[str, ...] = (
    "empty", "parity.count", "parity.pair_order", "parity.whitespace_edge",
    "parity.newline_count", "brace.imbalance", "icu.parse", "icu.skeleton",
    "icu.categories", "icu.hash_count", "icu.keyword_translated",
    "residue.mask", "residue.qmark", "leak.prompt", "leak.think_token",
    "dnt.count", "known_bad",
    # Appended last so the order of the older ids in stored verdicts does not change.
    "script.variant", "script.foreign_letters", "invented.phrase",
    "icu.selector_overlap", "icu.exact_form_shared",
    # Ported from the contacts value gate (garble.py); appended for the same reason.
    "encoding.mojibake", "leak.commentary", "leak.code",
    # Engine output a consumer's ARB checks refused (typed "\n", invented tags).
    "newline.escaped", "tag.invented",
    # A model that said a word again (contacts report); new ids, because loop.repeat and
    # loop.doubled stay soft (an id never moves between hard and soft).
    "loop.echo", "loop.run",
    # An extreme blowup (4 x English + 10): length.ratio stays soft, so this is a new id.
    "length.blowup",
    # A space the English has beside a [[x]] token is missing (html_tm): repaired by markup_fix.
    "markup.spacing",
    # A word said twice in a row at any weight (owner ruling): new id, because loop.doubled stays soft
    # (an id never moves between hard and soft); it takes over the equal-neighbor case of loop.doubled.
    "loop.adjacent",
)
# Hard check id -> the validator version that added or last tightened it, so
# ``levels preview --since`` can pick the checks stored values have not met.
# A new or tightened hard check gets the new VALIDATOR_VERSION here; a
# loosened one keeps its entry (nothing can newly fail). A test requires
# every id of HARD_IDS to be listed.
HARD_CHECK_VERSIONS: dict[str, str] = {
    **dict.fromkeys((
        "empty", "parity.count", "parity.pair_order", "parity.whitespace_edge",
        "parity.newline_count", "brace.imbalance", "icu.parse", "icu.skeleton",
        "icu.hash_count", "icu.keyword_translated",
        "residue.mask", "residue.qmark", "leak.prompt", "leak.think_token", "known_bad",
    ), "1"),
    # Tightened in 12: the 19 later languages have plural rows, so their stored values meet it for the first time.
    "icu.categories": "12",
    # A shared do-not-translate term was added while the version was 3.
    "dnt.count": "3",
    "script.variant": "3", "invented.phrase": "3",
    # Tightened in 8: letters of any other known script, in every language with a known script.
    "script.foreign_letters": "8",
    "icu.selector_overlap": "5",
    # Added in 6: stored values it fails show up in "levels preview" for retranslation.
    # Tightened in 11: literal numbers in "zero", "one" and "two" forms.
    # Tightened in 12: the 19 later languages have Flutter plural rules.
    "icu.exact_form_shared": "12",
    # Added in 7 (garble.py): stored values they fail show up in "levels preview" for retranslation.
    "encoding.mojibake": "7", "leak.code": "7",
    # Tightened in 9: a stray "**" is refused even when the English has bold of its own.
    "leak.commentary": "9",
    # Added in 8: stored values with typed line breaks or invented tags show up for retranslation.
    "newline.escaped": "8", "tag.invented": "8",
    # Added in 14: stored loops show up in "levels preview" for repair or retranslation.
    # loop.run tightened in 16: spaced loops of words with combining marks (Thai, Indic) are met for the first time.
    "loop.echo": "14", "loop.run": "16",
    # Added in 15: stored blown-up values show up in "levels preview" for retranslation.
    "length.blowup": "15",
    # Added in 17: stored values with glued words beside a [[x]] token show up for repair.
    "markup.spacing": "17",
    # Added in 18: stored values with a doubled word under half the text show up for retranslation.
    "loop.adjacent": "18",
}
# Soft check ids (plan 4.1 fluency checks): reported and routed to review,
# never blocking.
SOFT_IDS: tuple[str, ...] = (
    "length.ratio", "script.wrong", "english.leftover", "loop.repeat", "label.infinitive",
    # Appended last, like new hard ids, so older ids keep their order.
    "icu.categories_extra",
    # Ported from the contacts value gate (garble.py), appended last like the others.
    "loop.doubled", "label.sentence", "label.alternatives", "english.bracketed", "english.word_kept",
    # Fullwidth punctuation in a language that does not write it; cleared by a rule repair.
    "script.fullwidth_punct",
)
# Check id -> severity. The one place a severity is decided, so a finding
# can never carry a severity that disagrees with its id.
CHECKS: dict[str, Severity] = {**{i: HARD for i in HARD_IDS}, **{i: SOFT for i in SOFT_IDS}}


@dataclass(frozen=True)
class Finding:
    """One defect found in one translated value.

    Fields:
        check_id: stable id from ``CHECKS``; never renamed once merged.
        severity: ``hard`` (blocks a write) or ``soft`` (reported only).
        detail: one line of English naming the span and the counts.
        span_kind: the C1 span kind the finding is about, when there is one.
        expected: the count in English, for count checks.
        actual: the count in the value, for count checks.
        branch: ICU branch path (``("days:other",)``), empty outside ICU.
    """

    check_id: str
    severity: Severity
    detail: str
    span_kind: str | None = None
    expected: int | None = None
    actual: int | None = None
    branch: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Refuse an unknown id or a severity that contradicts the id's registered one."""
        want = CHECKS.get(self.check_id)
        # An unknown id would be invisible to every consumer that filters by id.
        if want is None:
            raise ValueError(f"unknown check id {self.check_id!r}")
        if self.severity != want:
            raise ValueError(f"{self.check_id} is {want}, not {self.severity}")

    def as_dict(self) -> dict:
        """JSON-ready form for audit output and stored verdicts."""
        return {
            "check_id": self.check_id, "severity": self.severity, "detail": self.detail,
            "span_kind": self.span_kind, "expected": self.expected, "actual": self.actual,
            "branch": list(self.branch),
        }


def finding(check_id: str, detail: str, *, span_kind: str | None = None,
            expected: int | None = None, actual: int | None = None,
            branch: Sequence[str] = ()) -> Finding:
    """A ``Finding`` whose severity comes from the registry; checks build findings only this way."""
    return Finding(check_id, CHECKS[check_id], detail, span_kind, expected, actual, tuple(branch))


@dataclass(frozen=True)
class ValidateContext:
    """What a validator needs to know besides the two strings.

    Fields:
        locale: target locale tag as the hub uses it (``de``, ``pt-BR``).
        profile: the WS02 span profile name for the catalog format.
        dnt_terms: project do-not-translate terms, added to the shared list.
        parity_exception: True when the key matched a config
            ``parity_exceptions`` pattern (plan 3.8); then span counts may
            differ, every other check still runs.
        known_bad_values: values a reviewer rejected for this string
            (plan 4.3 step 4); seeing one again is a hard finding.
        project: registered project name; selects that project's stored brand layers (accepted terms, switched-off
            defaults) for the parser. None means the tool-wide list only.
    """

    locale: str
    profile: str
    dnt_terms: tuple[str, ...] = ()
    parity_exception: bool = False
    known_bad_values: frozenset[str] = field(default_factory=frozenset)
    project: str | None = None

    def __post_init__(self) -> None:
        """Freeze list arguments, so a context built from JSON or YAML stays hashable."""
        # Callers often pass lists straight from config or a golden record.
        if not isinstance(self.dnt_terms, tuple):
            object.__setattr__(self, "dnt_terms", tuple(self.dnt_terms))
        if not isinstance(self.known_bad_values, frozenset):
            object.__setattr__(self, "known_bad_values", frozenset(self.known_bad_values))


def is_hard_clean(findings: Iterable[Finding]) -> bool:
    """True when no finding is hard: the value may be written (plan 3.9)."""
    return all(f.severity != HARD for f in findings)
