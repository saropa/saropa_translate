"""CLDR plural categories per target locale (plan 3.7 item 3, WS03 tasks 4-5).

Source: CLDR 49 (``unicode-org/cldr`` tag ``release-49``),
``common/supplemental/plurals.xml`` (cardinal) and ``ordinals.xml``
(ordinal), read on 2026-11-29. The CLDR files are not committed (a new asset
needs the owner's permission); only the category names are copied here.
The WS03 plan's "Open items found" lists every difference from the earlier
benchmark table (``scripts/.shared/bench/icu.py``), which WS15 task 5 uses.

Only category names matter to the validator: which branches a translated
``plural`` (cardinal) or ``selectordinal`` (ordinal) must have. The rules
that map numbers to categories are runtime behavior and stay in ICU.
"""
from __future__ import annotations

# Every CLDR category name. A plural selector outside this set that is not
# ``=N`` is a translated or misspelled keyword (plan 3.7 item 6).
ALL_CATEGORIES: frozenset[str] = frozenset({"zero", "one", "two", "few", "many", "other"})


def _cats(names: str) -> frozenset[str]:
    """Category set from a space-separated list; keeps the tables below one line each."""
    return frozenset(names.split())


# Cardinal categories (``plural``) for the 24 target locales, plus English
# for reference and pt-PT, which CLDR lists separately from pt.
CARDINAL: dict[str, frozenset[str]] = {
    "ar": _cats("zero one two few many other"),
    "bn": _cats("one other"),
    "de": _cats("one other"),
    "en": _cats("one other"),
    "es": _cats("one many other"),
    "fa": _cats("one other"),
    "fil": _cats("one other"),
    "fr": _cats("one many other"),
    "he": _cats("one two other"),
    "hi": _cats("one other"),
    "id": _cats("other"),
    "it": _cats("one many other"),
    "ja": _cats("other"),
    "ko": _cats("other"),
    "nl": _cats("one other"),
    "pl": _cats("one few many other"),
    "pt": _cats("one many other"),
    "pt-PT": _cats("one many other"),
    "ru": _cats("one few many other"),
    "sw": _cats("one other"),
    "th": _cats("other"),
    "tr": _cats("one other"),
    "uk": _cats("one few many other"),
    "ur": _cats("one other"),
    # CLDR 49 added "one" for Vietnamese (CLDR 48 had only "other").
    "vi": _cats("one other"),
    "zh": _cats("other"),
}

# Ordinal categories (``selectordinal``) for the same locales. CLDR 49 has
# no separate pt-PT ordinal rule, so pt-PT falls back to pt.
ORDINAL: dict[str, frozenset[str]] = {
    "ar": _cats("other"),
    "bn": _cats("one two few many other"),
    "de": _cats("other"),
    "en": _cats("one two few other"),
    "es": _cats("one other"),
    "fa": _cats("other"),
    "fil": _cats("one other"),
    "fr": _cats("one other"),
    "he": _cats("other"),
    "hi": _cats("one two few many other"),
    "id": _cats("other"),
    "it": _cats("many other"),
    "ja": _cats("other"),
    "ko": _cats("other"),
    "nl": _cats("other"),
    "pl": _cats("other"),
    "pt": _cats("other"),
    "ru": _cats("other"),
    "sw": _cats("other"),
    "th": _cats("other"),
    "tr": _cats("other"),
    "uk": _cats("few other"),
    "ur": _cats("other"),
    "vi": _cats("one other"),
    "zh": _cats("other"),
}


# Integers each finite category covers, from the ``@integer`` samples of the
# same CLDR 49 rules (a sample list without "~" or "…" is the whole set).
# A translation whose explicit ``=N`` selectors cover every such integer
# does not need the category: German ``=1{...}`` already says what ``one``
# would (``one`` is exactly 1 in German). Only integers are considered:
# counts in UI strings are whole numbers.
CARDINAL_COVER: dict[str, dict[str, frozenset[int]]] = {
    "ar": {"zero": frozenset({0}), "one": frozenset({1}), "two": frozenset({2})},
    "bn": {"one": frozenset({0, 1})}, "de": {"one": frozenset({1})}, "en": {"one": frozenset({1})},
    "es": {"one": frozenset({1})}, "fa": {"one": frozenset({0, 1})}, "fr": {"one": frozenset({0, 1})},
    "he": {"one": frozenset({1}), "two": frozenset({2})}, "hi": {"one": frozenset({0, 1})},
    "it": {"one": frozenset({1})}, "nl": {"one": frozenset({1})}, "pl": {"one": frozenset({1})},
    "pt": {"one": frozenset({0, 1})}, "pt-PT": {"one": frozenset({1})}, "sw": {"one": frozenset({1})},
    "tr": {"one": frozenset({1})}, "ur": {"one": frozenset({1})}, "vi": {"one": frozenset({0, 1})},
}
ORDINAL_COVER: dict[str, dict[str, frozenset[int]]] = {
    "bn": {"two": frozenset({2, 3}), "few": frozenset({4}), "many": frozenset({6})},
    "fil": {"one": frozenset({1})}, "fr": {"one": frozenset({1})},
    "hi": {"one": frozenset({1}), "two": frozenset({2, 3}), "few": frozenset({4}), "many": frozenset({6})},
    "it": {"many": frozenset({8, 11, 80, 800})}, "vi": {"one": frozenset({1})},
}

# Cardinal categories that ICU reaches only for multiples of a million and
# compact or exponent numbers ("1 million de fichiers"); every count a UI
# string shows below that uses "other". Not required, so es, fr, it and
# pt plurals written without "many" (every older catalog) are not failed
# for it. Recorded in the WS03 plan's "Open items found" for the owner.
OPTIONAL_CARDINAL: dict[str, frozenset[str]] = {
    "es": frozenset({"many"}), "fr": frozenset({"many"}), "it": frozenset({"many"}),
    "pt": frozenset({"many"}), "pt-PT": frozenset({"many"}),
}


def _lookup(table: dict, locale: str):
    """Entry for *locale*: exact tag first, then the language subtag; None when absent."""
    tag = locale.replace("_", "-")
    # Exact tag first: pt-PT has its own entries.
    if tag in table:
        return table[tag]
    return table.get(tag.split("-")[0].lower())


def required(locale: str, explicit: frozenset[int], ordinal: bool = False) -> frozenset[str] | None:
    """Categories a translated block must have, given the integers its ``=N`` selectors cover.

    None when the locale is unknown (the caller then checks nothing).
    """
    cats = categories(locale, ordinal)
    # Unknown locale: nothing can be required.
    if cats is None:
        return None
    cover = _lookup(ORDINAL_COVER if ordinal else CARDINAL_COVER, locale) or {}
    optional = frozenset() if ordinal else (_lookup(OPTIONAL_CARDINAL, locale) or frozenset())
    # A category is needed unless optional or fully covered by explicit selectors.
    return frozenset(c for c in cats if c not in optional and not (c in cover and cover[c] <= explicit))


def categories(locale: str, ordinal: bool = False) -> frozenset[str] | None:
    """Categories *locale* uses, or None when the table does not know the locale.

    Lookup: the exact tag (``pt-PT``), then the language subtag (``pt-BR``
    -> ``pt``, ``zh-Hant`` -> ``zh``). Underscores count as hyphens, since
    some catalogs name files ``pt_BR``. None lets the caller skip the
    category check instead of guessing for a locale it cannot judge.
    """
    return _lookup(ORDINAL if ordinal else CARDINAL, locale)
