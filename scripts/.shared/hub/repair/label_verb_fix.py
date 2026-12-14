"""Put a French button label into the infinitive (``restore_label_infinitive``).

Why it exists: ``label.infinitive`` flags a French button label that holds no infinitive. Two fixed facts of
French are mechanical: a second-person-plural imperative at the start (``Gardez {count}``) is the infinitive of
the same verb (``Garder {count}``), and ``Mise à jour`` at the start is ``Mettre à jour``. The wording lives in
the per-language table of ``rule_tables.json``: only words listed there are changed, so an irregular verb is never
turned into a form that does not exist, and a language without a table gets no repair.

An English label that is a status ("Update available", "Check failed") is not a button and is left alone. The
check cannot see a wrong verb, so the result is always marked for review.
"""
from __future__ import annotations

import re

from hub.validate import ValidateContext
from hub.validate.format import is_participle

from . import rule_common
from .fixes import NO_SAFE_FIX, Fix, NoFix

# repair.v1 kind of this rule.
LABEL_INFINITIVE = "restore_label_infinitive"

# The first word of a label: letters only, so a quote or a placeholder before it means "not a plain label start".
_FIRST_WORD = re.compile(r"^[^\W\d_]+", re.UNICODE)


def infinitive_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """*value* with its leading imperative as the infinitive; NoFix when no table entry fits."""
    table = rule_common.tables()["label_infinitive"].get(rule_common.base_language(ctx.locale))
    if not table:
        raise NoFix(NO_SAFE_FIX)
    words = english.split()
    last = words[-1].strip(".:!?…").lower() if words else ""
    # A status ("Check failed", "Update available") is a message, not an action label.
    # Fix: the participle test is the check's own (``is_participle``); the repair had a copy without the
    # length limit, so the two disagreed on short words.
    if last in table["status_words"] or is_participle(last):
        raise NoFix(NO_SAFE_FIX)
    # A phrase first ("Mise à jour de l'" before "Mise à jour "), so the longer one wins.
    for old, new in table["phrases"]:
        if value.startswith(old):
            return rule_common.diff_fix(LABEL_INFINITIVE, value, new + value[len(old):])
    match = _FIRST_WORD.match(value)
    infinitive = table["words"].get(match.group(0).lower()) if match else None
    if infinitive is None:
        raise NoFix(NO_SAFE_FIX)
    # Keep the label's own capital letter: "Gardez" gives "Garder", "gardez" gives "garder".
    if match.group(0)[:1].isupper():
        infinitive = infinitive[0].upper() + infinitive[1:]
    return rule_common.diff_fix(LABEL_INFINITIVE, value, infinitive + value[match.end():])
