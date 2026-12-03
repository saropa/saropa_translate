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

License: the category tables below are derived from CLDR data, which is
distributed under the Unicode License v3. Its notice follows, as that license
requires it to travel with copies of the data.
"""
from __future__ import annotations

# Tag folding and the language reduction live in one place (WS27 Design 11).
from hub.locale_tags import fold, language_of

# The Unicode License v3 asks that this copyright and permission notice appear
# with all copies of the Data Files; the tables in this module are such a copy.
#
# UNICODE LICENSE V3
#
# COPYRIGHT AND PERMISSION NOTICE
#
# Copyright © 1991-2026 Unicode, Inc.
#
# NOTICE TO USER: Carefully read the following legal agreement. BY
# DOWNLOADING, INSTALLING, COPYING OR OTHERWISE USING DATA FILES, AND/OR
# SOFTWARE, YOU UNEQUIVOCALLY ACCEPT, AND AGREE TO BE BOUND BY, ALL OF THE
# TERMS AND CONDITIONS OF THIS AGREEMENT. IF YOU DO NOT AGREE, DO NOT
# DOWNLOAD, INSTALL, COPY, DISTRIBUTE OR USE THE DATA FILES OR SOFTWARE.
#
# Permission is hereby granted, free of charge, to any person obtaining a
# copy of data files and any associated documentation (the "Data Files") or
# software and any associated documentation (the "Software") to deal in the
# Data Files or Software without restriction, including without limitation
# the rights to use, copy, modify, merge, publish, distribute, and/or sell
# copies of the Data Files or Software, and to permit persons to whom the
# Data Files or Software are furnished to do so, provided that either (a)
# this copyright and permission notice appear with all copies of the Data
# Files or Software, or (b) this copyright and permission notice appear in
# associated Documentation.
#
# THE DATA FILES AND SOFTWARE ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
# KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
# MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF
# THIRD PARTY RIGHTS.
#
# IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS INCLUDED IN THIS NOTICE
# BE LIABLE FOR ANY CLAIM, OR ANY SPECIAL INDIRECT OR CONSEQUENTIAL DAMAGES,
# OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS,
# WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
# ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THE DATA
# FILES OR SOFTWARE.
#
# Except as contained in this notice, the name of a copyright holder shall
# not be used in advertising or otherwise to promote the sale, use or other
# dealings in these Data Files or Software without prior written
# authorization of the copyright holder.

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


# Integer examples per category, from the ``@integer`` sample lists of the
# same CLDR 49 rules (plan 3.7 item 3: the prompt for a form English lacks
# says which counts use it, "this form is used for 2-4, 22-24, ..."). "~"
# is CLDR's range mark; ``examples`` prints it as "-". Only integer samples
# are kept (UI counts are whole numbers), so a category used only for
# fractions (Polish, Russian and Ukrainian "other") has none, and the
# prompt then names no numbers rather than wrong ones. Locales with only
# "other" need no entry: nothing is ever added for them. Recorded from the
# CLDR sample lists, not computed; the WS10 pilot checklist (bugs/human)
# compares them with plurals.xml once on the owner's PC.
CARDINAL_EXAMPLES: dict[str, dict[str, str]] = {
    "ar": {"zero": "0", "one": "1", "two": "2", "few": "3~10, 103~110, 1003", "many": "11~26, 111, 1011",
           "other": "100~102, 200~202, 300~302"},
    "bn": {"one": "0, 1", "other": "2~17, 100, 1000"},
    "de": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "en": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "es": {"one": "1", "many": "1000000", "other": "0, 2~16, 100, 1000"},
    "fa": {"one": "0, 1", "other": "2~17, 100, 1000"},
    "fil": {"one": "0~3, 5, 7, 8, 10~13, 15, 17, 18", "other": "4, 6, 9, 14, 16, 19, 24, 26"},
    "fr": {"one": "0, 1", "many": "1000000", "other": "2~17, 100, 1000"},
    "he": {"one": "1", "two": "2", "other": "0, 3~17, 100, 1000"},
    "hi": {"one": "0, 1", "other": "2~17, 100, 1000"},
    "it": {"one": "1", "many": "1000000", "other": "0, 2~16, 100, 1000"},
    "nl": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "pl": {"one": "1", "few": "2~4, 22~24, 32~34, 42~44", "many": "0, 5~19, 100, 1000"},
    "pt": {"one": "0, 1", "many": "1000000", "other": "2~17, 100, 1000"},
    "pt-PT": {"one": "1", "many": "1000000", "other": "0, 2~16, 100, 1000"},
    "ru": {"one": "1, 21, 31, 41, 51", "few": "2~4, 22~24, 32~34", "many": "0, 5~19, 100, 1000"},
    "sw": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "tr": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "uk": {"one": "1, 21, 31, 41, 51", "few": "2~4, 22~24, 32~34", "many": "0, 5~19, 100, 1000"},
    "ur": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "vi": {"one": "0, 1", "other": "2~17, 100, 1000"},
}
ORDINAL_EXAMPLES: dict[str, dict[str, str]] = {
    "bn": {"one": "1, 5, 7~10", "two": "2, 3", "few": "4", "many": "6", "other": "0, 11~24, 100"},
    "en": {"one": "1, 21, 31, 41", "two": "2, 22, 32, 42", "few": "3, 23, 33, 43", "other": "0, 4~18, 100"},
    "fil": {"one": "1", "other": "0, 2~16, 100"},
    "fr": {"one": "1", "other": "0, 2~16, 100"},
    "hi": {"one": "1", "two": "2, 3", "few": "4", "many": "6", "other": "0, 5, 7~20, 100"},
    "it": {"many": "8, 11, 80, 800", "other": "0~7, 9, 10, 12~17, 100"},
    "uk": {"few": "3, 23, 33, 43", "other": "0~2, 4~16, 100"},
    "vi": {"one": "1", "other": "0, 2~16, 100"},
}


def examples(locale: str, category: str, ordinal: bool = False) -> str | None:
    """Counts that use *category* in *locale* ("2-4, 22-24, 32-34"), or None when no integer sample is kept."""
    table = _lookup(ORDINAL_EXAMPLES if ordinal else CARDINAL_EXAMPLES, locale) or {}
    sample = table.get(category)
    return sample.replace("~", "-") if sample else None


def _lookup(table: dict, locale: str):
    """Entry for *locale*: exact tag first, then the language subtag; None when absent.

    Fix (WS27 Design 11): the exact match was case-sensitive, so ``pt-pt`` and
    ``pt_PT`` missed the pt-PT row and got bare pt's rules (which differ: pt-PT
    has no "one" for 0). Tags are now compared folded; exact-first is kept.
    """
    tag = fold(locale)
    # Exact tag first, in any case or separator: pt-PT has its own entries.
    exact = next((value for key, value in table.items() if fold(key) == tag), None)
    if exact is not None:
        return exact
    return table.get(language_of(locale))


# Flutter gen-l10n compiles each "=N" selector below and its keyword into the
# same argument of ``Intl.pluralLogic``, so a plural block holding both keeps
# only the later one ("plural part ... is overridden by a later plural part").
FLUTTER_TWINS: dict[str, str] = {"=0": "zero", "=1": "one", "=2": "two"}


def required(locale: str, explicit: frozenset[int], ordinal: bool = False,
             flutter: bool = False) -> frozenset[str] | None:
    """Categories a translated block must have, given the integers its ``=N`` selectors cover.

    With *flutter* (ARB plurals) an ``=0``, ``=1`` or ``=2`` selector already
    is its keyword form, so that category is never required beside it.
    None when the locale is unknown (the caller then checks nothing).
    """
    cats = categories(locale, ordinal)
    # Unknown locale: nothing can be required.
    if cats is None:
        return None
    cover = _lookup(ORDINAL_COVER if ordinal else CARDINAL_COVER, locale) or {}
    optional = frozenset() if ordinal else (_lookup(OPTIONAL_CARDINAL, locale) or frozenset())
    # Asking for the twin as well would demand a block Flutter silently cuts in half.
    if flutter and not ordinal:
        optional = optional | {name for exact, name in FLUTTER_TWINS.items() if int(exact[1:]) in explicit}
    # A category is needed unless optional or fully covered by explicit selectors.
    return frozenset(c for c in cats if c not in optional and not (c in cover and cover[c] <= explicit))


# CLDR's usual category order, for lists a person or a model reads.
ORDER = ("zero", "one", "two", "few", "many", "other")


def listed_forms(locale: str, english: list[str], ordinal: bool = False) -> list[str] | None:
    """Selectors a translated plural block should have: English ``=N`` ones, then each needed category.

    For prompts, so the model is told the target language's forms instead of
    copying the English ones. None when the locale is not in the table (the
    caller then keeps its "every selector" wording).
    """
    exact = [s for s in english if s.startswith("=")]
    needed = required(locale, frozenset(int(s[1:]) for s in exact if s[1:].isdigit()), ordinal)
    if needed is None:
        return None
    return exact + [c for c in ORDER if c in needed]


def categories(locale: str, ordinal: bool = False) -> frozenset[str] | None:
    """Categories *locale* uses, or None when the table does not know the locale.

    Lookup: the exact tag (``pt-PT``), then the language subtag (``pt-BR``
    -> ``pt``, ``zh-Hant`` -> ``zh``). Underscores count as hyphens, since
    some catalogs name files ``pt_BR``. None lets the caller skip the
    category check instead of guessing for a locale it cannot judge.
    """
    return _lookup(ORDINAL if ordinal else CARDINAL, locale)
