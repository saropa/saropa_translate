"""The two adapt-only checks of WS27 (task 10; Design 4): an adaptation must stay an adaptation.

The model "adapt to variety" pass edits a base text into a regional variety.
Besides the full validator (placeholders, ICU, script, plurals), which
``commit_value`` runs on every write, two checks judge only adapt answers:

* ``adapt.retranslation``: the answer must share most of its words with the
  base text. A model that translated the English again (or rewrote the
  text) produces an answer whose words mostly differ from the base; that is
  refused, and the rule-made value is kept.
* ``adapt.glossary``: every glossary term the project fixed for the target
  variety, for an English term present in the source, must appear in the
  answer.
* ``adapt.rules_dropped`` (a guard beside the two): an answer equal to the
  base while the rule-made draft differs from it undid every safe word rule.
  Accepting it would prune or overwrite the rule value, and the next
  rules-only run would write it back: the two layers would take turns.

These ids are not C2 check ids (``hub.validate.findings.CHECKS``): they never
judge a stored value, only an answer before it is written, so they do not
belong in the frozen registry or in stored verdicts. Read only, no model.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

RETRANSLATION = "adapt.retranslation"
GLOSSARY = "adapt.glossary"
RULES_DROPPED = "adapt.rules_dropped"
# The share of words an answer must keep from the base text (one named constant, Design 4). A regional
# edit changes a few words of a sentence; a retranslation changes most of them.
OVERLAP_FLOOR = 0.5
# Below this many words in the base text the share says nothing (one changed word of two is 50%),
# so a short text is judged by the full validator and the glossary check only.
OVERLAP_MIN_WORDS = 4
_WORD = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class AdaptProblem:
    """Why one adapt answer was refused: the check id and one plain line."""

    check_id: str
    detail: str


def _words(text: str) -> list[str]:
    """Lower-case word tokens of *text* (letters and digits in any script)."""
    return [w.lower() for w in _WORD.findall(text or "")]


def word_overlap(base_text: str, answer: str) -> float:
    """Share of the base text's words the answer keeps (multiset, 0.0 to 1.0).

    Counted against the longer of the two texts, so an answer that keeps
    every base word but adds a long new sentence is not called an edit.
    """
    base, got = Counter(_words(base_text)), Counter(_words(answer))
    longest = max(sum(base.values()), sum(got.values()))
    # Two texts without words (only placeholders or punctuation) cannot differ in wording.
    if longest == 0:
        return 1.0
    return sum((base & got).values()) / longest


def check_retranslation(base_text: str, answer: str) -> AdaptProblem | None:
    """``adapt.retranslation`` when the answer keeps too few of the base's words, else None."""
    # A short base gives no evidence either way (see OVERLAP_MIN_WORDS).
    if len(_words(base_text)) < OVERLAP_MIN_WORDS:
        return None
    share = word_overlap(base_text, answer)
    if share < OVERLAP_FLOOR:
        return AdaptProblem(RETRANSLATION, f"the answer keeps {share:.0%} of the base text's words "
                                           f"(at least {OVERLAP_FLOOR:.0%} needed); it reads as a new translation")
    return None


def check_glossary(answer: str, required_terms: Sequence[str]) -> AdaptProblem | None:
    """``adapt.glossary`` naming every required variety term missing from the answer, else None."""
    lowered = (answer or "").casefold()
    # Case-insensitive, as the rule layer's glossary rows keep the text's own case.
    missing = [term for term in required_terms if term and term.casefold() not in lowered]
    if missing:
        return AdaptProblem(GLOSSARY, "missing required terms: " + ", ".join(missing))
    return None


def check_rules_kept(base_text: str, draft: str, answer: str) -> AdaptProblem | None:
    """``adapt.rules_dropped`` when the answer is the base although the rules changed it, else None."""
    # Only a full revert is refused: a model may still refine one rule word among several.
    if answer == base_text and draft != base_text:
        return AdaptProblem(RULES_DROPPED, "the answer undid every word rule and returned the base text")
    return None


def check(base_text: str, answer: str, required_terms: Sequence[str] = (), *,
          draft: str | None = None) -> list[AdaptProblem]:
    """Every adapt check; an empty list means the answer may go on to the write path."""
    found = [check_retranslation(base_text, answer), check_glossary(answer, required_terms),
             # Without a draft (a caller judging a bare answer) there are no rule edits to keep.
             check_rules_kept(base_text, draft, answer) if draft is not None else None]
    return [p for p in found if p is not None]
