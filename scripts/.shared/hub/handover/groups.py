"""Which problems go into a brief for an AI tool, grouped, and how a group is cut into parts.

The plan ("Brief for AI Tool", ``plans/non_native_fix_flow.md`` section d) hands to an AI tool only what a
developer who cannot read the language has no other way to fix:

* a text a fixed rule can repair is left out (the rule fixes it with a backup and Undo, no AI needed);
* a text on the known-problems list is left out (a person already ruled on it);
* texts that are only missing or unused have no wrong value to correct and are not problems of this kind.

One brief holds one language and one group, at most :data:`CAP` texts, so each brief is small enough for
an AI tool's context and carries one set of rules (a brief with mixed rules gets mixed results).

Pure functions on the rows of ``hub.problems_export`` (no file is read or written here).
"""
from __future__ import annotations

from dataclasses import dataclass

from hub.health import kinds as K

# Group ids, in the order the screen lists them. They are the values of ``--group`` and the ``group`` field.
BRAND_NAMES = "brand_names"
PLACEHOLDERS = "placeholders"
UNTRANSLATED = "untranslated"
WRONG_SCRIPT = "wrong_script"
LABELS_LENGTHS = "labels_lengths"
GROUPS: tuple[str, ...] = (BRAND_NAMES, PLACEHOLDERS, UNTRANSLATED, WRONG_SCRIPT, LABELS_LENGTHS)

# Most texts in one brief; a larger group is split into parts (owner ruling, plan decision 6).
CAP = 40

# Kind of a row -> group. Markup sits with placeholders: both are "keep this token as the English has it".
_BY_KIND = {K.BRAND: BRAND_NAMES, K.PLACEHOLDER: PLACEHOLDERS, K.MARKUP: PLACEHOLDERS,
            K.ENGLISH: UNTRANSLATED, K.SCRIPT: WRONG_SCRIPT, K.SHORT_LABEL: LABELS_LENGTHS}
# Garbage checks that are about the shape of a label or the length of a text; the other garbage checks (loops,
# leaked prompts, invented tags) have a repair or a revert of their own and are not a language judgment.
_LABEL_LENGTH_CHECKS = frozenset({"label.infinitive", "label.sentence", "label.alternatives", "length.ratio",
                                  "length.blowup"})


@dataclass(frozen=True)
class Part:
    """One brief to make: a language, a group and its slice of the group's texts."""

    group: str
    locale: str
    part: int
    parts: int
    rows: tuple[dict, ...]
    # Texts of the whole group in this language, over all parts (the screen says "40 of 95").
    items_in_group: int


def group_of(row: dict) -> str | None:
    """The group of a problem *row*, or None when no brief covers it."""
    # Missing and unused texts have no wrong value to correct.
    if row["severity"] not in (K.BROKEN, K.WARNING):
        return None
    kind = row["kind"]
    if kind in _BY_KIND:
        return _BY_KIND[kind]
    # Garbage is split by its checks: only the label and length checks need a language judgment.
    if kind == K.GARBAGE:
        checks = set(row["checks"])
        # Every check of the row must be one of them, so a row that also has a loop check goes to its repair.
        if checks and checks <= _LABEL_LENGTH_CHECKS:
            return LABELS_LENGTHS
    return None


def select(rows: list[dict], repaired: set[str]) -> tuple[dict[tuple[str, str], list[dict]], int]:
    """``({(locale, group): rows}, fixable_by_rule)`` from the check's *rows*.

    *repaired* holds the problem ids a rule can fix. Those rows are counted, as texts (one per file, key and
    language), and left out of every brief. A known row is neither counted nor listed.
    """
    grouped: dict[tuple[str, str], list[dict]] = {}
    fixable: set[tuple[str, str, str]] = set()
    for row in rows:
        # A person already ruled on a known problem; it is not offered again.
        if row["known"]:
            continue
        if row["id"] in repaired:
            fixable.add((row["file"], row["locale"], row["key"]))
            continue
        group = group_of(row)
        if group is not None:
            grouped.setdefault((row["locale"], group), []).append(row)
    for items in grouped.values():
        # File then key: a brief reads in file order, and the same rows always give the same parts.
        items.sort(key=lambda r: (r["file"], r["key"], r["id"]))
    return grouped, len(fixable)


def split(grouped: dict[tuple[str, str], list[dict]]) -> list[Part]:
    """Every brief of *grouped*: per language, in group order, each group cut into parts of at most CAP texts."""
    order = {g: i for i, g in enumerate(GROUPS)}
    parts: list[Part] = []
    for (locale, group) in sorted(grouped, key=lambda k: (k[0], order[k[1]])):
        rows = grouped[(locale, group)]
        count = -(-len(rows) // CAP)
        for number in range(count):
            parts.append(Part(group, locale, number + 1, count, tuple(rows[number * CAP:(number + 1) * CAP]),
                              len(rows)))
    return parts
