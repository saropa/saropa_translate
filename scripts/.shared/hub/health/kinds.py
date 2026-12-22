"""Problem kinds of ``project-check.v1``: which validator check lands in which kind.

The screens group problems by a short list of plain kinds (contract
``docs/contracts/project-check.v1.md``, "Kinds"), not by the validator's
check ids, which are too many and too technical for a person. This module is
the one place that mapping lives, so the Problems tab, the release blockers
and the change note can never disagree about what a check means.
"""
from __future__ import annotations

import hashlib

from hub.validate import CHECKS, HARD, HARD_IDS, SOFT_IDS

# Fixed kind ids, in the contract's order (groups and rows sort by it).
PLACEHOLDER = "placeholder_changed"
PLURAL = "plural_broken"
MARKUP = "markup_broken"
ENGLISH = "english_left"
GARBAGE = "garbage"
# A kind of its own, so thousands of these warnings are one group that can be dismissed together.
SHORT_LABEL = "short_label"
# The id its "It's fine" and known-list entries carry; not a validator check (see ``health.labels``).
LABEL_CHECK = "label.suspicious"
BRAND = "brand_changed"
SCRIPT = "script_wrong"
# The English changed while the translation did not (``health.outdated``, error type A10).
OUTDATED = "outdated"
# The id its "It's fine" entries carry; not a validator check (see ``health.labels``).
OUTDATED_CHECK = "text.outdated"
MISSING = "missing"
UNUSED = "unused"
KIND_ORDER: tuple[str, ...] = (PLACEHOLDER, PLURAL, MARKUP, ENGLISH, GARBAGE, SHORT_LABEL, BRAND, SCRIPT,
                              OUTDATED, MISSING, UNUSED)
# Old-check kinds that carry a check id of their own, so "It's fine" can record them (``health.labels``).
OWN_CHECKS = {SHORT_LABEL: LABEL_CHECK, OUTDATED: OUTDATED_CHECK}

# Row and group severities, in the contract's order.
BROKEN = "broken"
WARNING = "warning"
SEVERITY_ORDER: tuple[str, ...] = (BROKEN, WARNING, MISSING, UNUSED)

# Check id -> kind for every check whose kind does not depend on the span.
# parity.count is decided by its span kind (see kind_of), so it is not here.
_BY_CHECK: dict[str, str] = {
    "brace.imbalance": PLACEHOLDER,
    "icu.parse": PLURAL, "icu.skeleton": PLURAL, "icu.categories": PLURAL, "icu.hash_count": PLURAL,
    "icu.keyword_translated": PLURAL, "icu.categories_extra": PLURAL, "icu.selector_overlap": PLURAL,
    "icu.exact_form_shared": PLURAL,
    "parity.pair_order": MARKUP, "parity.whitespace_edge": MARKUP, "parity.newline_count": MARKUP,
    # A typed backslash-n is a broken line break, so it sits with the other line-break check.
    "newline.escaped": MARKUP,
    # Words glued beside a [[x]] token are damaged markup spacing.
    "markup.spacing": MARKUP,
    # A tag the engine made up is damaged output, like a leaked prompt.
    "tag.invented": GARBAGE,
    "english.leftover": ENGLISH,
    "empty": GARBAGE, "residue.mask": GARBAGE, "residue.qmark": GARBAGE, "leak.prompt": GARBAGE,
    "leak.think_token": GARBAGE, "invented.phrase": GARBAGE, "known_bad": GARBAGE, "loop.repeat": GARBAGE,
    # The two hard loop checks sit with the soft one they were split from.
    "loop.echo": GARBAGE, "loop.run": GARBAGE, "loop.adjacent": GARBAGE,
    "length.ratio": GARBAGE, "length.blowup": GARBAGE, "label.infinitive": GARBAGE,
    "dnt.count": BRAND,
    "script.variant": SCRIPT, "script.foreign_letters": SCRIPT, "script.wrong": SCRIPT,
    "script.fullwidth_punct": SCRIPT,
    # Garble checks ported from the contacts value gate (validate/garble.py): damage is "garbage",
    # English kept in the value is "english_left", so the Problems tab groups them with their kin.
    "encoding.mojibake": GARBAGE, "leak.commentary": GARBAGE, "leak.code": GARBAGE, "loop.doubled": GARBAGE,
    "label.sentence": GARBAGE, "label.alternatives": GARBAGE,
    "english.bracketed": ENGLISH, "english.word_kept": ENGLISH,
}
PARITY_COUNT = "parity.count"
# Span kinds whose lost or extra copies are markup rather than placeholders
# (contract: markup_*, html_*, md_*, code, codicon, command_uri, url, email, domain).
_MARKUP_PREFIXES = ("markup_", "html_", "md_")
_MARKUP_SPANS = frozenset({"code", "codicon", "command_uri", "url", "email", "domain"})
_BRAND_SPAN = "dnt"
# The separator of the problem id recipe (U+001F, a character no key or path holds).
ID_SEPARATOR = "\x1f"
ID_PREFIX = "p-"
ID_HEX = 16
# Every check in registry order: hard ones first, then soft, as the validator returns them.
_CHECK_ORDER = {cid: i for i, cid in enumerate(HARD_IDS + SOFT_IDS)}


def kind_of(check_id: str, span_kind: str | None) -> str:
    """The contract kind of one validator finding.

    ``parity.count`` covers every protected span, so its kind follows the
    span: brand names are ``brand_changed``, tags and links are
    ``markup_broken``, and everything else (``{name}``, ``%s``, ICU parts, or
    no span named) is a placeholder.
    """
    if check_id == PARITY_COUNT:
        # Brand and markup spans have kinds of their own; the rest are placeholders.
        if span_kind == _BRAND_SPAN:
            return BRAND
        if span_kind and (span_kind.startswith(_MARKUP_PREFIXES) or span_kind in _MARKUP_SPANS):
            return MARKUP
        return PLACEHOLDER
    # A check added to the validator later still lands somewhere visible
    # instead of vanishing; the kinds test fails until it is mapped on purpose.
    return _BY_CHECK.get(check_id, GARBAGE)


def mapped_checks() -> frozenset[str]:
    """Every check id this module maps on purpose (the kinds test compares it with the registry)."""
    return frozenset(_BY_CHECK) | {PARITY_COUNT}


def severity_of(check_id: str) -> str:
    """``broken`` for a hard check, ``warning`` for a soft one (the validator decides which)."""
    return BROKEN if CHECKS.get(check_id) == HARD else WARNING


def check_rank(check_id: str) -> int:
    """Registry position of a check, so a row lists its checks in a stable order."""
    # Unknown ids sort last rather than fail: the order is cosmetic.
    return _CHECK_ORDER.get(check_id, len(_CHECK_ORDER))


def problem_id(resource: str, key: str, locale: str, kind: str) -> str:
    """``p-`` plus 16 hex of SHA-256 over the four parts joined by U+001F (contract recipe).

    Stable while the text keeps that problem, so ``repair`` and the screens
    can refer to one row across checks.
    """
    joined = ID_SEPARATOR.join((resource, key, locale, kind))
    return ID_PREFIX + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:ID_HEX]
