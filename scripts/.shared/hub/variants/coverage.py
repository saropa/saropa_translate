"""Which texts the spelling and word rules make, so nothing counts them as work for a model.

One place for the question every count asks: is this language file made by
rules, and would the rules put a value here? A rule-made file is sparse (or a
copy of its base), so a text it lacks is never a text to translate.
"""
from __future__ import annotations

from hub.locale_tags import fold, language_of

from . import english, varieties

# What makes a variant tag (project-check.v1 ``languages[].made_by``).
BY_RULES = "rules"
BY_MODEL = "model"


def english_made(config, tag: str) -> bool:
    """True when *tag* is an English variant the spelling rules make and the project has them on."""
    return bool(config.english_variants.enabled) and english.is_rule_locale(tag)


def made_by_rules(config, resource, tag: str) -> bool:
    """True when the rules, never a model, fill *tag*'s file of *resource*."""
    if english_made(config, tag):
        return True
    # Other languages need the project's explicit base (varieties.active), the same gate the engines skip by.
    kind = varieties.classify(config, resource, tag)
    return kind in (varieties.VARIETY_MADE, varieties.SAME_AS_BASE) and varieties.active(config, language_of(tag))


def engine_skipped(config) -> frozenset:
    """Every ``(resource name, tag)`` pair no model translates: the pairs ``made_by_rules`` answers True for."""
    return frozenset((res.name, tag) for res in config.resources for tag in res.locales
                     if made_by_rules(config, res, tag))


def english_pending(config, resource, tag: str, entry, seen: dict) -> bool:
    """True when the spelling rules would write a value for the English *entry*, which *tag*'s file lacks.

    False when the respelling equals US English (the file holds only the
    differences) or the key is kept in US spelling. *seen* remembers answers
    by text, since five English files ask about the same texts.
    """
    settings = config.english_variants
    # A kept key (a proper noun) is never written.
    if settings.keeps_us(entry.key):
        return False
    profile = resource.profile or entry.profile
    key = ("variant", fold(tag), profile, entry.english)
    if key not in seen:
        try:
            seen[key] = english.respell(entry.english, tag, profile=profile, dnt_terms=config.dnt_terms,
                                        protected_phrases=settings.protected_phrases,
                                        project=config.name) != entry.english
        except english.VariantError:
            # A text the parser cannot read is never written; ``variants`` reports it in its own errors.
            seen[key] = False
    return seen[key]


def made_by(config, tag: str) -> str | None:
    """How a variant tag's file is filled: ``rules``, ``model``, or None for a plain language.

    ``model`` is a regional or script variant with no rules in force (no rule
    table, no base chosen yet, or another script than the base), so the screens
    can say plainly which one it is.
    """
    holding = [res for res in config.resources if tag in res.locales]
    if holding and all(made_by_rules(config, res, tag) for res in holding):
        return BY_RULES
    # Only a tag with a region or script part is a variant at all.
    return BY_MODEL if fold(tag) != language_of(tag) else None
