"""Vocabulary post-edit of engine output for script varieties (WS27 task 9; Design 3a, D1).

``zh-TW`` and ``zh-HK`` beside a Simplified ``zh`` are translated by the
engines like any other tag (owner decision D1: no character conversion).
Only vocabulary rows from ``chinese_rules.json`` run over the engine's
answer, after the engine returns and before ``commit_value`` judges and
writes it, so the validator sees the post-edited text. The value keeps the
engine's tier, engine and model; the rows that fired go into ``rule_rows``
and the hash of the tag's whole row set into ``rule_set_hash``.

One function decides for every engine path (``holding.stage`` for
``run`` and ``redo``, ``jobs.JobRunner.commit`` for the daemon) and for the
``variants`` reapply, so the paths cannot disagree. Like every WS27
behavior it is on only for a language whose varieties are active
(``varieties.active``: a ``varieties.zh`` block with an explicit base).
"""
from __future__ import annotations

from dataclasses import dataclass

from hub.locale_tags import language_of

from . import rules as _rules
from . import varieties

# Raised for a broken rule table; engine paths refuse the string instead of writing it unedited.
RulesError = _rules.RulesError

@dataclass(frozen=True)
class PostEdit:
    """The post-edited value and its stamps.

    Fields:
        value: the text after the vocabulary rows (equal to the input when none fired).
        rule_rows: sorted ids of the rows that changed it (empty when none fired).
        rule_set_hash: hash of the tag's whole row set at write time (always set).
        row_ids: every row id of the set now (the reapply compares stored ids with it).
    """

    value: str
    rule_rows: tuple[str, ...]
    rule_set_hash: str
    row_ids: frozenset[str]


def rule_set_for(config, resource, tag: str) -> _rules.RuleSet | None:
    """The vocabulary rule set of script-variety *tag* in *resource*, or None when no post-edit applies.

    None for a tag that is not a script variety here, for a language whose
    varieties are not active, and for a spelling with no rows of its own
    (``zh-Hant``). A broken rule file raises ``RulesError``: an unreadable
    table must never mean "no rules" silently, so callers report it.
    """
    # Only a script variety of a switched-on language is post-edited (gate kept by task 9).
    if resource is None or varieties.classify(config, resource, tag) != varieties.SCRIPT_VARIETY:
        return None
    code = language_of(tag)
    if not varieties.active(config, code):
        return None
    row = varieties.language(code)
    canonical = row.canonical(tag) if row is not None else None
    # zh-Hant and other spellings without a table row have no vocabulary rows.
    if canonical is None:
        return None
    try:
        rules_file = _rules.load_language_rules(code)
    except KeyError:
        # A language with no rule file has nothing to post-edit.
        return None
    # Only targets the file lists post-edit rows for; a tag without rows writes no stamps.
    if canonical not in rules_file.post_edit:
        return None
    return rules_file.rule_set(varieties.base_for(config, code), canonical)


def post_edit(config, resource, tag: str, value: str, *, profile: str = "generic") -> PostEdit | None:
    """*value* (engine output for *tag*) with the tag's vocabulary rows applied, or None when none apply.

    None also when the value does not parse under *profile*: an unreadable
    value is never guessed at, so it goes to ``commit_value`` unchanged and
    without rule stamps (the validator then judges it as it is).
    """
    rule_set = rule_set_for(config, resource, tag)
    # No rows for this tag: the caller writes the engine's text exactly as before.
    if rule_set is None:
        return None
    settings = getattr(config, "varieties", {}).get(language_of(tag))
    phrases = settings.protected_phrases if settings is not None else ()
    try:
        text, fired = _rules.apply_rules_traced(value, rule_set.tag, rule_set, profile=profile,
                                                dnt_terms=config.dnt_terms, protected_phrases=phrases,
                                                project=config.name)
    except _rules.VariantError:
        # A value the span parser cannot read is left to the validator, never edited.
        return None
    return PostEdit(text, fired, rule_set.rule_set_hash, frozenset(rule_set.row_ids))


def resource_named(config, name: str):
    """The config resource called *name*, or None (a WorkItem built before task 9 carries no name)."""
    return next((r for r in config.resources if r.name == name), None)
