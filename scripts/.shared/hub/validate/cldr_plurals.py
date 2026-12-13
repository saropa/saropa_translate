"""CLDR plural categories per target locale (plan 3.7 item 3, WS03 tasks 4-5).

Source: CLDR 49 (``unicode-org/cldr`` tag ``release-49``),
``common/supplemental/plurals.xml`` (cardinal) and ``ordinals.xml``
(ordinal), read on 2026-11-29. The CLDR files are not committed (a new asset
needs the owner's permission); only the category names are copied here.
The WS03 plan's "Open items found" lists every difference from the earlier
benchmark table (``scripts/.shared/bench/icu.py``), which WS15 task 5 uses.

The 19 later targets (bg, ca, cs, da, el, et, fi, hr, hu, lt, lv, ms, nb,
ro, sk, sl, sr, sv, ta) were added on 2026-12-10 from the CLDR data already
on the owner's PC, nothing downloaded: CLDR 47 as compiled into Node.js
25.2.1's ICU 77.1 (``Intl.PluralRules(...).resolvedOptions().pluralCategories``
and ``select`` for counts 0-1000 and whole millions, cardinal and ordinal),
checked against CLDR 38.1 in Windows 11's ``icu.dll`` (ICU 68.2,
``uplrules_openForType``) and, for cardinals, the rules of package:intl
0.20.3 (``FLUTTER_RULE`` below). The three agree on every category of those
19 languages. CLDR 49 itself is not on the PC, so a 48/49 change for them
(as Vietnamese had) is not reflected; ``hub/tests/test_intl_plural_rules.py``
still compares the Flutter rules and the cardinal rows with the installed
intl. ``CLDR_VERSIONS`` records, per locale, which CLDR release its rows
came from (the one place to read or update it).

Only category names matter to the validator: which branches a translated
``plural`` (cardinal) or ``selectordinal`` (ordinal) must have. The rules
that map numbers to categories are runtime behavior and stay in ICU.

License: the category tables below are derived from CLDR data, which is
distributed under the Unicode License v3. Its notice follows, as that license
requires it to travel with copies of the data.
"""
from __future__ import annotations

import functools
from collections.abc import Sequence
from dataclasses import dataclass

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


# Cardinal categories (``plural``) for every target language, plus English
# for reference and pt-PT, which CLDR lists separately from pt.
# hub/tests/test_locale_list_sync.py fails when an offered locale has no row.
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
    # The 19 later targets (source: module text). cs, sk and lt "many" is
    # for fractions only; ca "many" for whole millions (OPTIONAL_CARDINAL).
    "bg": _cats("one other"),
    "ca": _cats("one many other"),
    "cs": _cats("one few many other"),
    "da": _cats("one other"),
    "el": _cats("one other"),
    "et": _cats("one other"),
    "fi": _cats("one other"),
    "hr": _cats("one few other"),
    "hu": _cats("one other"),
    "lt": _cats("one few many other"),
    "lv": _cats("zero one other"),
    "ms": _cats("other"),
    "nb": _cats("one other"),
    "ro": _cats("one few other"),
    "sk": _cats("one few many other"),
    "sl": _cats("one two few other"),
    "sr": _cats("one few other"),
    "sv": _cats("one other"),
    "ta": _cats("one other"),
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
    # The 19 later targets (source: module text; CLDR 47 and 38.1 agree).
    "bg": _cats("other"),
    "ca": _cats("one two few other"),
    "cs": _cats("other"),
    "da": _cats("other"),
    "el": _cats("other"),
    "et": _cats("other"),
    "fi": _cats("other"),
    "hr": _cats("other"),
    "hu": _cats("one other"),
    "lt": _cats("other"),
    "lv": _cats("other"),
    "ms": _cats("one other"),
    "nb": _cats("other"),
    "ro": _cats("one other"),
    "sk": _cats("other"),
    "sl": _cats("other"),
    "sr": _cats("other"),
    "sv": _cats("one other"),
    "ta": _cats("other"),
}


# Which CLDR release each locale's rows (CARDINAL, ORDINAL and the tables below) were read from. The older
# rows are CLDR 49's plurals.xml and ordinals.xml; the 19 later targets are CLDR 47, as compiled into the
# ICU 77.1 of Node.js 25.2.1 (see the module text). Kept here, once, so a guard or a person can tell which
# rows to re-read when a newer CLDR changes a language; test_intl_plural_rules names it when intl disagrees.
#
# Checked 2026-12-13 against CLDR 49's plurals.xml and ordinals.xml (release-49 tag): every CLDR 49 row
# (categories, covers and the example numbers below) matches. One CLDR 47 row differs from CLDR 49:
# Bulgarian ordinals, which CLDR 49 splits into one, two, few and other (CLDR 47 and 48: other only).
# It stays at CLDR 47 with the other later targets: moving it would make every Bulgarian ordinal need three
# more forms, which an ICU built on CLDR 47 or 48 (such as Node.js 25.2.1's ICU 77.1) never selects. Move the
# later targets to CLDR 49 together, and "bg" with them, once the runtimes the projects use carry CLDR 49.
CLDR_RELEASE = "49"
LATER_CLDR_RELEASE = "47"
LATER_TARGETS: frozenset[str] = _cats("bg ca cs da el et fi hr hu lt lv ms nb ro sk sl sr sv ta")
CLDR_VERSIONS: dict[str, str] = {tag: LATER_CLDR_RELEASE if tag in LATER_TARGETS else CLDR_RELEASE
                                 for tag in CARDINAL}


def cldr_version(locale: str) -> str | None:
    """The CLDR release *locale*'s plural rows came from ("49", "47"), or None for a locale without rows."""
    return _lookup(CLDR_VERSIONS, locale)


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
    # The later targets: every finite integer category (source: module text).
    "bg": {"one": frozenset({1})}, "ca": {"one": frozenset({1})},
    "cs": {"one": frozenset({1}), "few": frozenset({2, 3, 4})}, "da": {"one": frozenset({1})},
    "el": {"one": frozenset({1})}, "et": {"one": frozenset({1})}, "fi": {"one": frozenset({1})},
    "hu": {"one": frozenset({1})}, "nb": {"one": frozenset({1})}, "ro": {"one": frozenset({1})},
    "sk": {"one": frozenset({1}), "few": frozenset({2, 3, 4})}, "sv": {"one": frozenset({1})},
    "ta": {"one": frozenset({1})},
}
ORDINAL_COVER: dict[str, dict[str, frozenset[int]]] = {
    "bn": {"two": frozenset({2, 3}), "few": frozenset({4}), "many": frozenset({6})},
    "fil": {"one": frozenset({1})}, "fr": {"one": frozenset({1})},
    "hi": {"one": frozenset({1}), "two": frozenset({2, 3}), "few": frozenset({4}), "many": frozenset({6})},
    "it": {"many": frozenset({8, 11, 80, 800})}, "vi": {"one": frozenset({1})},
    # The later targets (source: module text).
    "ca": {"one": frozenset({1, 3}), "two": frozenset({2}), "few": frozenset({4})},
    "hu": {"one": frozenset({1, 5})}, "ms": {"one": frozenset({1})}, "ro": {"one": frozenset({1})},
}

# Cardinal categories that ICU reaches only for multiples of a million and
# compact or exponent numbers ("1 million de fichiers"); every count a UI
# string shows below that uses "other". Not required, so es, fr, it and
# pt plurals written without "many" (every older catalog) are not failed
# for it. Recorded in the WS03 plan's "Open items found" for the owner.
OPTIONAL_CARDINAL: dict[str, frozenset[str]] = {
    "es": frozenset({"many"}), "fr": frozenset({"many"}), "it": frozenset({"many"}),
    "pt": frozenset({"many"}), "pt-PT": frozenset({"many"}),
    # Catalan "many" is the same whole-millions rule as Spanish.
    "ca": frozenset({"many"}),
    # Czech, Slovak and Lithuanian "many" is for fractions only ("1,5 souboru"): no whole count
    # ever uses it, so a UI plural without it is complete and must not be failed.
    "cs": frozenset({"many"}), "sk": frozenset({"many"}), "lt": frozenset({"many"}),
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
    # The later targets. Not copied from CLDR's sample lists (not on the PC): each number was
    # checked with Node.js ICU 77.1 (CLDR 47) ``select`` and the FLUTTER_RULE copy on 2026-12-10.
    "bg": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "ca": {"one": "1", "many": "1000000", "other": "0, 2~16, 100, 1000"},
    "cs": {"one": "1", "few": "2~4", "other": "0, 5~19, 100, 1000"},
    "da": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "el": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "et": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "fi": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "hr": {"one": "1, 21, 31, 41, 51", "few": "2~4, 22~24, 32~34", "other": "0, 5~19, 100, 1000"},
    "hu": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "lt": {"one": "1, 21, 31, 41, 51", "few": "2~9, 22~29, 102", "other": "0, 10~20, 30, 40, 50"},
    "lv": {"zero": "0, 10~20, 30, 40, 50", "one": "1, 21, 31, 41, 51", "other": "2~9, 22~29, 102"},
    "nb": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "ro": {"one": "1", "few": "0, 2~16, 101, 1001", "other": "20~35, 100, 1000"},
    "sk": {"one": "1", "few": "2~4", "other": "0, 5~19, 100, 1000"},
    "sl": {"one": "1, 101, 201, 301", "two": "2, 102, 202, 302", "few": "3, 4, 103, 104, 203, 204",
           "other": "0, 5~19, 100, 1000"},
    "sr": {"one": "1, 21, 31, 41, 51", "few": "2~4, 22~24, 32~34", "other": "0, 5~19, 100, 1000"},
    "sv": {"one": "1", "other": "0, 2~16, 100, 1000"},
    "ta": {"one": "1", "other": "0, 2~16, 100, 1000"},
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
    # The later targets with more than "other" (checked as CARDINAL_EXAMPLES' later rows).
    "ca": {"one": "1, 3", "two": "2", "few": "4", "other": "0, 5~19, 100"},
    "hu": {"one": "1, 5", "other": "0, 2~4, 6~17, 100"},
    "ms": {"one": "1", "other": "0, 2~16, 100"},
    "ro": {"one": "1", "other": "0, 2~16, 100"},
    "sv": {"one": "1, 2, 21, 22, 31, 32, 41, 42", "other": "0, 3~17, 100"},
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


# What a Flutter app shows at run time, read from the code that decides it
# (read only, 2026-12-03): flutter_tools ``lib/src/localizations/gen_l10n.dart``
# (``pluralCases`` maps "=0", "=1", "=2" to the ``zero``, ``one``, ``two``
# arguments; the parts are read last to first and the first seen is kept, so
# the later of a pair wins) and package:intl 0.20.2 and 0.20.3 (identical)
# ``Intl.pluralLogic`` and ``lib/src/plural_rules.dart``. pluralLogic returns
# ``zero`` for exactly 0, ``one`` for 1 and ``two`` for 2 when given, then
# asks the locale's rule for the category and falls back: TWO -> two, few,
# other; every other category -> itself, other.
#
# The rule each target locale gets in intl, for whole numbers (the only
# counts UI strings show). The rule names: "one_1" is intl's _af_, _ast_ and
# _da_ rules (one is exactly 1 for whole numbers); "cs" is _cs_rule (cs, sk);
# "bs" is _bs_rule (hr, sr); "lt", "lv", "ro" (_mo_rule) and "sl" are the
# rules of the same names; the 19 later targets were read from intl 0.20.3
# on 2026-12-10 (intl 0.18.1 maps them to the same rules). Mostly CLDR's, with one difference that matters:
# intl gives Vietnamese no "one" at all (``_default_rule``), while CLDR 49
# has one = 0, 1 (CARDINAL above). Lookup as ``_lookup`` (exact tag, then
# language), which matches intl's own (``pt_PT`` has its rule, ``pt_BR`` falls
# to ``pt``). Every entry was checked against intl 0.18.1, 0.20.2 and 0.20.3
# (the same for these locales) on 2026-12-03; ``hub/tests/test_intl_plural_rules.py``
# repeats that check against the newest intl in the pub cache (or the file
# ``SAROPA_TRANSLATE_INTL_PLURAL_RULES`` names) over counts up to a trillion,
# and fails when a later intl changes a rule.
FLUTTER_RULE: dict[str, str] = {
    "ar": "ar", "bn": "one_0_1", "de": "one_1", "en": "one_1", "es": "one_1_many", "fa": "one_0_1",
    "fil": "fil", "fr": "one_0_1_many", "he": "he", "hi": "one_0_1", "id": "other", "it": "one_1_many",
    "ja": "other", "ko": "other", "nl": "one_1", "pl": "pl", "pt": "one_0_1_many", "pt-PT": "one_1_many",
    "ru": "ru", "sw": "one_1", "th": "other", "tr": "one_1", "uk": "ru", "ur": "one_1", "vi": "other",
    "zh": "other",
    # The 19 later targets (intl 0.20.3 pluralRules map; module text).
    "bg": "one_1", "ca": "one_1_many", "cs": "cs", "da": "one_1", "el": "one_1", "et": "one_1",
    "fi": "one_1", "hr": "bs", "hu": "one_1", "lt": "lt", "lv": "lv", "ms": "other", "nb": "one_1",
    "ro": "ro", "sk": "cs", "sl": "sl", "sr": "bs", "sv": "one_1", "ta": "one_1",
}
# Counts tried when asking which text Flutter shows. Every rule above repeats
# every 100 (or is about 0, 1 and 2), so 0-120 reaches each case; a million
# reaches "many" in es, fr, it and pt. Both assumptions are tested over a wide
# spread of counts (test_intl_plural_rules), for this copy and the installed intl.
FLUTTER_SAMPLES: tuple[int, ...] = (*range(0, 121), 1_000_000)
# The pluralLogic argument each "=N" selector fills (gen-l10n ``pluralCases``).
# The same pairs as FLUTTER_TWINS: intl's argument per exact selector (one source, so they cannot drift).
_FLUTTER_ARGUMENT: dict[str, str] = FLUTTER_TWINS
# The arguments pluralLogic tries, in order, for each category.
_FLUTTER_FALLBACK: dict[str, tuple[str, ...]] = {
    "zero": ("zero", "other"), "one": ("one", "other"), "two": ("two", "few", "other"),
    "few": ("few", "other"), "many": ("many", "other"), "other": ("other",),
}


def flutter_category(locale: str, n: int) -> str | None:
    """The category intl's rule gives whole number *n* in *locale*, or None for a locale not in FLUTTER_RULE."""
    rule = _lookup(FLUTTER_RULE, locale)
    # Unknown locale: nothing is assumed about its rule.
    if rule is None:
        return None
    # es, fr, it and pt: whole millions are "many" (intl: i != 0 and i % 1000000 == 0).
    million = n != 0 and n % 1_000_000 == 0
    if rule == "other":
        return "other"
    if rule in ("one_1", "one_1_many"):
        return "one" if n == 1 else "many" if rule.endswith("_many") and million else "other"
    if rule in ("one_0_1", "one_0_1_many"):
        return "one" if n in (0, 1) else "many" if rule.endswith("_many") and million else "other"
    if rule == "he":
        return {1: "one", 2: "two"}.get(n, "other")
    if rule == "fil":
        # intl _ceb_rule: 1, 2, 3, and any number not ending in 4, 6 or 9 (so 0 too).
        return "one" if n in (1, 2, 3) or n % 10 not in (4, 6, 9) else "other"
    if rule == "ar":
        if n in (0, 1, 2):
            return ("zero", "one", "two")[n]
        if 3 <= n % 100 <= 10:
            return "few"
        return "many" if 11 <= n % 100 <= 99 else "other"
    if rule == "cs":
        # intl _cs_rule (Czech, Slovak): its "many" needs visible fraction digits, so whole numbers never get it.
        return "one" if n == 1 else "few" if n in (2, 3, 4) else "other"
    if rule == "sl":
        # intl _sl_rule: by the last two digits, so 101 is "one" and 102 "two".
        return {1: "one", 2: "two", 3: "few", 4: "few"}.get(n % 100, "other")
    if rule == "ro":
        # intl _mo_rule: 0 and every number ending in 01-19 (other than 1 itself) are "few".
        return "one" if n == 1 else "few" if n == 0 or 1 <= n % 100 <= 19 else "other"
    teen = 11 <= n % 100 <= 19
    if rule == "lt":
        # intl _lt_rule: 1, 21 ... "one"; 2-9, 22-29 ... "few"; teens and tens "other"
        # ("many" needs a fraction, so whole numbers never get it).
        return "other" if teen else "one" if n % 10 == 1 else "few" if n % 10 != 0 else "other"
    if rule == "lv":
        # intl _lv_rule: tens and teens are "zero", 1, 21, 31 ... "one".
        return "zero" if n % 10 == 0 or teen else "one" if n % 10 == 1 else "other"
    few = n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14)
    one = n % 10 == 1 and n % 100 != 11
    if rule == "bs":
        # intl _bs_rule (Croatian, Serbian): Russian's one and few, but everything else is "other", not "many".
        return "one" if one else "few" if few else "other"
    if rule == "pl":
        # intl _pl_rule: whole numbers other than 1 and the "few" ones are "many".
        return "one" if n == 1 else "few" if few else "many"
    # Fix: "ru" used to be the silent fallback for any unknown rule name. Only "ru" (Russian and
    # Ukrainian: 1, 21, 31 ... but not 11) reaches here now; a misspelled rule fails loudly.
    if rule != "ru":
        raise ValueError(f"cldr_plurals.FLUTTER_RULE names an unknown rule {rule!r} for {locale!r}")
    return "one" if one else "few" if few else "many"


def flutter_arguments(selectors: Sequence[str]) -> dict[str, str]:
    """Which selector's text fills each ``Intl.pluralLogic`` argument once gen-l10n has compiled *selectors*.

    gen-l10n reads the parts last to first and keeps the first it sees for an
    argument, so of ``=1`` and ``one`` the later in the message wins. An
    ``=N`` other than 0, 1 and 2 is refused by gen-l10n, so it fills nothing.
    """
    out: dict[str, str] = {}
    for selector in reversed(list(selectors)):
        argument = _FLUTTER_ARGUMENT.get(selector, selector if selector in ALL_CATEGORIES else None)
        if argument is not None and argument not in out:
            out[argument] = selector
    return out


def flutter_shown(locale: str, selectors: Sequence[str], n: int) -> str | None:
    """The selector whose text a Flutter app shows for count *n*; None for an unknown locale or no text at all."""
    args = flutter_arguments(selectors)
    # pluralLogic answers 0, 1 and 2 from their own arguments before the locale's rule.
    for exact, argument in ((0, "zero"), (1, "one"), (2, "two")):
        if n == exact and argument in args:
            return args[argument]
    category = flutter_category(locale, n)
    if category is None:
        return None
    return next((args[a] for a in _FLUTTER_FALLBACK[category] if a in args), None)


@functools.lru_cache(maxsize=4096)
def flutter_exact_spread(locale: str, selectors: tuple[str, ...]) -> dict[str, tuple[int, ...]]:
    """Each ``=N`` selector whose text Flutter also shows for counts other than N, with those counts.

    Russian ``=1`` alone is shown for 21 and 31 too (it fills the ``one``
    argument, which serves the whole category); French and Bengali ``=1`` is
    shown for 0 unless ``=0`` or ``zero`` is there. Empty for an unknown
    locale and where every ``=N`` text is shown for N alone (German ``=1``,
    Vietnamese ``=1``, Arabic ``=0``). Counts come from FLUTTER_SAMPLES.
    """
    out: dict[str, list[int]] = {}
    for n in FLUTTER_SAMPLES:
        shown = flutter_shown(locale, selectors, n)
        # Only an "=N" text shown for a count other than its own spreads.
        if shown and shown.startswith("=") and shown[1:].isdigit() and int(shown[1:]) != n:
            out.setdefault(shown, []).append(n)
    return {selector: tuple(counts) for selector, counts in out.items()}


# The one count each twin keyword is named for (``one`` for 1): the same pairs as FLUTTER_TWINS.
KEYWORD_COUNTS: dict[str, int] = {name: int(exact[1:]) for exact, name in FLUTTER_TWINS.items()}


@functools.lru_cache(maxsize=4096)
def flutter_keyword_spread(locale: str, selectors: tuple[str, ...]) -> dict[str, tuple[int, ...]]:
    """Each ``zero``, ``one`` or ``two`` text Flutter also shows for counts other than 0, 1 or 2.

    French and Bengali ``one`` is shown for 0 (unless ``=0`` or ``zero`` is
    there), Russian ``one`` for 21 and 31. Empty for an unknown locale and
    where the keyword is shown for its own number alone (German ``one``,
    Arabic ``two``). Counts come from FLUTTER_SAMPLES.
    """
    out: dict[str, list[int]] = {}
    for n in FLUTTER_SAMPLES:
        shown = flutter_shown(locale, selectors, n)
        # Only a keyword text shown for a count other than the one it is named for spreads.
        if shown in KEYWORD_COUNTS and KEYWORD_COUNTS[shown] != n:
            out.setdefault(shown, []).append(n)
    return {selector: tuple(counts) for selector, counts in out.items()}


def flutter_swapped(locale: str, english: Sequence[str], translated: Sequence[str]) -> frozenset[str]:
    """English ``=N`` selectors an ARB translation rightly wrote as their keyword (Russian ``=1`` as ``one``).

    Flutter shows such an ``=N`` text for other counts of the language too
    (``flutter_exact_spread``), so the request asks for the keyword with the
    number in its place; that keyword then stands for the ``=N``, which is not
    a lost frame selector. Each ``=N`` is judged by the language alone, beside
    ``other`` only: judged among every English selector, an English ``=0``
    took the count 0, French ``=1`` then looked exact, and a correct
    ``=0{...} one{{n} chose}`` failed. The one rule the hub validator
    (``icu._selectors``) and the benchmark checks share, so the two cannot drift.
    """
    translated = list(translated)
    # Only an "=N" missing from the translation whose keyword twin is there, and which spreads, is a swap.
    return frozenset(s for s in set(english) - set(translated)
                     if s.startswith("=") and FLUTTER_TWINS.get(s) in translated
                     and flutter_exact_spread(locale, (s, "other")).get(s))


def flutter_twin_is_exact(locale: str, name: str, explicit: frozenset[int]) -> bool:
    """True when, in Flutter, the keyword form *name* is shown only for counts the block's ``=N`` forms name.

    ``Intl.pluralLogic`` answers 0, 1 and 2 from the ``zero``, ``one`` and
    ``two`` arguments first, then gives every other count of the locale's
    category to the same argument. So in Russian ``one`` also serves 21 and
    31, and in French 0 as well as 1: there the keyword text is the one that
    reads right for those counts, and an ``=1`` text in its place would be
    shown for them. Read from intl's own rules (FLUTTER_RULE), so Vietnamese
    ``one``, which intl never picks, is exact. False for an unknown locale
    (nothing is assumed).
    """
    # Unknown locale: whether the keyword covers more than N cannot be known.
    if flutter_category(locale, 0) is None:
        return False
    # Exact only when every count the rule gives this category is one the block names with "=N".
    return all(n in explicit for n in FLUTTER_SAMPLES if flutter_category(locale, n) == name)


def flutter_zero_one(locale: str) -> bool:
    """True when, in Flutter, the ``one`` text serves exactly 0 and 1 (French, Portuguese, Hindi, Bengali, Persian).

    In these languages an ``=0`` beside ``=1`` names every count ``one`` serves,
    so each of the two texts is shown for its own number alone. False where
    ``one`` serves further counts (Russian 21, Filipino 2) or does not serve 0.
    """
    # Both halves: "one" reaches 0, and nothing beyond 0 and 1.
    return flutter_category(locale, 0) == "one" and flutter_twin_is_exact(locale, "one", frozenset({0, 1}))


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


def listed_forms(locale: str, english: list[str], ordinal: bool = False,
                 flutter: bool = False) -> list[str] | None:
    """Selectors a translated plural block should have: English ``=N`` ones, then each needed category.

    For prompts, so the model is told the target language's forms instead of
    copying the English ones. None when the locale is not in the table (the
    caller then keeps its "every selector" wording). *flutter* as in
    ``required``: needed since Latvian, whose "zero" category (0, 10-20, 30 ...)
    is not covered by ``=0``, so outside Flutter both are listed, while
    gen-l10n keeps only one of ``=0`` and ``zero`` in a block.
    """
    exact = [s for s in english if s.startswith("=")]
    needed = required(locale, frozenset(int(s[1:]) for s in exact if s[1:].isdigit()), ordinal, flutter)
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


@dataclass(frozen=True)
class LocaleChecks:
    """Which plural checks the hub runs for one locale, read from the tables in this module.

    Fields:
        plural: ``plural`` blocks are checked for the locale's cardinal categories (CARDINAL row).
        ordinal: ``selectordinal`` blocks are checked for its ordinal categories (ORDINAL row).
        flutter: ARB plurals get the Flutter run-time checks (doubled ``=1``/``one``, exact-form
            spread), which need the locale's intl rule (FLUTTER_RULE row).
        ordinal_wording: prompts say how ordinals are written (``ordinal_forms.WRITTEN`` row).
            Prompt wording only, not a check; reported so a screen can say why it is absent.
    """

    plural: bool
    ordinal: bool
    flutter: bool
    ordinal_wording: bool


def locale_checks(locale: str) -> LocaleChecks:
    """The plural checks *locale* gets (``pt-BR`` reads ``pt``), derived from the tables themselves.

    The one place a screen (Setup > Languages) or a test asks "is this language validated?": a
    False field means that check is skipped for the locale, since every check answers None and
    checks nothing for a locale without a row. Never raises, for any tag.
    """
    # Imported here: ordinal_forms imports this module, so a top-level import would be circular.
    from . import ordinal_forms  # noqa: PLC0415
    return LocaleChecks(
        plural=categories(locale) is not None,
        ordinal=categories(locale, ordinal=True) is not None,
        flutter=_lookup(FLUTTER_RULE, locale) is not None,
        ordinal_wording=_lookup(ordinal_forms.WRITTEN, locale) is not None,
    )
