"""How each language writes ordinal numbers, per CLDR ordinal category, for translation prompts.

The category names (``one``, ``few``, ...) come from ``cldr_plurals.ORDINAL``
and tell a model which ``selectordinal`` branches to write, not what to write
in them. This table adds the written form (French ``1er``, ``2e``). It is
prompt wording only: no validator reads it.

Source of every entry: the CLDR rule-based number format (RBNF) ordinal
rulesets inside the ICU that ships with Windows 11,
``C:\\Windows\\System32\\icu.dll`` (ICU 68.2, CLDR 38.1), resource
``ICUDATA-rbnf`` / ``<language>`` / ``RBNFRules`` / ``OrdinalRules``, read on
2026-11-29. Each form names the ruleset it was read from. That data is older
than the CLDR 49 category tables, so a new entry or a change is checked
against both.

A second source settles four more languages: the CLDR 49 RBNF files
(``common/rbnf/<language>.xml`` at the ``release-49`` tag of
github.com/unicode-org/cldr), read 2026-12-13 (``SOURCE_CLDR49``):
``bn``, ``ru``, ``uk`` and ``ur``. Their entries say so where they are listed.

Five more carry the spelling in common use, with no CLDR rule behind it
(``CONVENTION``): ``de``, ``pl`` and ``tr`` write a period after the digits
(``1.``), ``fa`` adds ``م`` (``1م``), and ``fil`` writes ``ika-`` and the
digits. The owner ruled on 2026-12-13 that there are no native speakers to
ask, so the usual form is used and fixed when a report shows it wrong.

A locale has no entry, and its prompt keeps the older wording, when no
written form helps a model:

* ``sw``: the ordinal word agrees with the noun's class (``wa``, ``ya``,
  ``la`` ...), so no single form is right;
* ``bg``, ``cs``, ``da``, ``el``, ``et``, ``fi``, ``hr``, ``hu``, ``lt``,
  ``lv``, ``nb``, ``sk``, ``sl``, ``sr``, ``ta`` (read 2026-12-10): the same,
  their ``%digits-ordinal`` is the root default ``=#,##0=.``, as German's;
* ``ms``: its rules write 1 as the fixed text ``No. 1`` (not a form with a
  place for the number) and the rest as ``ke-{n}``;
* ``ro``: its rules write every number ``{n}a``, which does not follow the
  ``one``/``other`` split CLDR gives Romanian ordinals;
* ``ar``, ``he``: digits are written bare (both sources say so too), which
  is the spelling but gives a model nothing to add.

For the same reason the Hindi feminine form of ``other`` is left out: the
data spells it with a candrabindu where current spelling uses an anusvara.
CLDR 49's Russian ``%digits-ordinal-plural`` is left out too: it writes a
Latin ``e`` after the hyphen where Russian uses the Cyrillic ``е``.

License (WS19 task 1 review): the written forms are derived from CLDR and ICU data, both
distributed under the Unicode License v3. Its full notice is in ``cldr_plurals.py``, which
this module imports and which ships beside it in every copy, so the notice travels with
this data as that license requires.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import cldr_plurals

# Where every ruleset named below was read from (see the module text).
SOURCE = "ICU 68.2 / CLDR 38.1 RBNF OrdinalRules (Windows 11 icu.dll), read 2026-11-29"
# Languages whose entry is the spelling in common use, not read from a source (owner ruling 2026-12-13: no native
# speakers to ask; fix on a report). Their ruleset names say which CLDR ruleset would hold the form.
CONVENTION: frozenset[str] = frozenset({"de", "fa", "fil", "pl", "tr"})
# Where the bn, ru, uk and ur rulesets were read from (see the module text).
SOURCE_CLDR49 = "CLDR 49 common/rbnf/<language>.xml (release-49 tag), read 2026-12-13"


@dataclass(frozen=True)
class Written:
    """One written form of an ordinal.

    Fields:
        pattern: the form with ``{n}`` where the number goes (``{n}er``).
        ruleset: the RBNF ruleset it was read from, within ``SOURCE``.
        variant: when to use it ("feminine"); empty for the usual form.
    """

    pattern: str
    ruleset: str
    variant: str = ""


@dataclass(frozen=True)
class Ordinal:
    """The written forms of one ordinal category in one language.

    Fields:
        sample: a number of that category, used to show the forms.
        forms: the usual form first, then the gender, number or case variants.
    """

    sample: int
    forms: tuple[Written, ...]


def _plain(pattern: str, ruleset: str = "%digits-ordinal") -> tuple[Written, ...]:
    """The forms of a language with a single spelling and no variants."""
    return (Written(pattern, ruleset),)


def _gendered(masculine: str, feminine: str) -> tuple[Written, ...]:
    """Masculine as the usual form (it is what the plain ruleset points to), feminine as its variant."""
    return (Written(masculine, "%digits-ordinal-masculine"),
            Written(feminine, "%digits-ordinal-feminine", "feminine"))


def _slavic(masculine: str, neuter: str, feminine: str) -> tuple[Written, ...]:
    """Russian and Ukrainian: the masculine ending as the usual form, then the neuter and feminine ones."""
    return (Written("{n}" + masculine, "%digits-ordinal-masculine"),
            Written("{n}" + neuter, "%digits-ordinal-neuter", "neuter"),
            Written("{n}" + feminine, "%digits-ordinal-feminine", "feminine"))


def _same(forms: tuple[Written, ...], **samples: int) -> dict[str, Ordinal]:
    """Entry for a language whose categories are all written alike; *samples* gives each one's number."""
    return {category: Ordinal(number, forms) for category, number in samples.items()}


def _french(singular_m: str, singular_f: str, plural_m: str, plural_f: str, sample: int) -> Ordinal:
    """One French category: the four gender and number rulesets."""
    return Ordinal(sample, (
        Written("{n}" + singular_m, "%digits-ordinal-masculine"),
        Written("{n}" + singular_f, "%digits-ordinal-feminine", "feminine"),
        Written("{n}" + plural_m, "%digits-ordinal-masculine-plural", "plural"),
        Written("{n}" + plural_f, "%digits-ordinal-feminine-plural", "feminine plural"),
    ))


def _hindi(masculine: str, oblique: str, feminine: str | None, sample: int) -> Ordinal:
    """One Hindi category; *feminine* is None where the source spelling is not used (module text)."""
    forms = [Written("{n}" + masculine, "%digits-ordinal-masculine"),
             Written("{n}" + oblique, "%digits-ordinal-masculine-oblique", "masculine oblique")]
    if feminine:
        forms.append(Written("{n}" + feminine, "%digits-ordinal-feminine", "feminine"))
    return Ordinal(sample, tuple(forms))


def _spanish(sample: int, apocopated: bool = False) -> Ordinal:
    """One Spanish category; *apocopated* adds the short form numbers ending in 1 or 3 take."""
    forms = _gendered("{n}.º", "{n}.ª")
    if apocopated:
        # "1.ᵉʳ piso": only before a masculine singular noun.
        forms += (Written("{n}.ᵉʳ", "%digits-ordinal-masculine-adjective", "before a masculine noun"),)
    return Ordinal(sample, forms)


# Language -> ordinal category -> written forms. Each language here lists
# exactly the categories of ``cldr_plurals.ORDINAL``; regional tags fall back
# to the language.
WRITTEN: dict[str, dict[str, Ordinal]] = {
    "en": {"one": Ordinal(1, _plain("{n}st")), "two": Ordinal(2, _plain("{n}nd")),
           "few": Ordinal(3, _plain("{n}rd")), "other": Ordinal(4, _plain("{n}th"))},
    "es": {"one": _spanish(1, apocopated=True), "other": _spanish(2)},
    "fr": {"one": _french("er", "re", "ers", "res", 1), "other": _french("e", "e", "es", "es", 2)},
    "hi": {"one": _hindi("ला", "ले", "ली", 1), "two": _hindi("रा", "रे", "री", 2),
           "few": _hindi("था", "थे", "थी", 4), "many": _hindi("ठा", "ठे", "ठी", 6),
           "other": _hindi("वाँ", "वें", None, 5)},
    "id": _same(_plain("ke-{n}"), other=2),
    "it": _same(_gendered("{n}º", "{n}ª"), many=8, other=2),
    "ja": _same(_plain("第{n}"), other=2),
    "ko": _same(_plain("{n}번째"), other=2),
    "nl": _same(_plain("{n}e"), other=2),
    "pt": _same(_gendered("{n}º", "{n}ª"), other=2),
    "th": _same(_plain("ที่ {n}"), other=2),
    "vi": _same(_plain("thứ {n}"), one=1, other=2),
    "zh": _same(_plain("第{n}"), other=2),
    # Read 2026-12-10 from the same SOURCE. Catalan masculine ends by category (1r and 3r, 2n,
    # 4t, 5è); the feminine is "a" for every number.
    "ca": {"one": Ordinal(1, _gendered("{n}r", "{n}a")), "two": Ordinal(2, _gendered("{n}n", "{n}a")),
           "few": Ordinal(4, _gendered("{n}t", "{n}a")), "other": Ordinal(5, _gendered("{n}è", "{n}a"))},
    # Swedish %digits-ordinal (= the feminine, neuter and "reale" rulesets) writes ":a" for "one"
    # (1, 2, 21, 22 ...) and ":e" otherwise; the masculine ruleset writes ":e" for every number.
    "sv": {"one": Ordinal(1, (Written("{n}:a", "%digits-ordinal"),
                              Written("{n}:e", "%digits-ordinal-masculine", "masculine"))),
           "other": Ordinal(3, _plain("{n}:e"))},
    # Read 2026-12-13 from SOURCE_CLDR49. Bengali writes one suffix per category
    # (%digits-ordinal: one ম, two য়, few র্থ, many ষ্ঠ, other তম).
    "bn": {"one": Ordinal(1, _plain("{n}ম")), "two": Ordinal(2, _plain("{n}য়")),
           "few": Ordinal(4, _plain("{n}র্থ")), "many": Ordinal(6, _plain("{n}ষ্ঠ")),
           "other": Ordinal(11, _plain("{n}তম"))},
    # Russian has one ordinal category; the ending follows the noun's gender. CLDR 49's plain
    # %digits-ordinal writes bare digits, so the masculine ruleset is the usual form here.
    "ru": _same(_slavic("-й", "-е", "-я"), other=2),
    # Ukrainian: %digits-ordinal is the masculine ruleset; "few" (3, 23, 33 ...) takes -ій, -є, -я.
    "uk": {"few": Ordinal(3, _slavic("-ій", "-є", "-я")), "other": Ordinal(2, _slavic("-ий", "-е", "-а"))},
    # CONVENTION (see the module text): the usual spelling, fixed when a report shows it wrong.
    "de": _same(_plain("{n}."), other=2),
    "pl": _same(_plain("{n}."), other=2),
    "tr": _same(_plain("{n}."), other=2),
    "fa": _same(_plain("{n}م"), other=2),
    "fil": _same(_plain("ika-{n}"), one=1, other=2),
    # Urdu: %digits-ordinal is the masculine ruleset; the oblique and the feminine write ویں.
    "ur": _same((Written("{n}واں", "%digits-ordinal-masculine"),
                 Written("{n}ویں", "%digits-ordinal-masculine-oblique", "masculine oblique"),
                 Written("{n}ویں", "%digits-ordinal-feminine", "feminine")), other=2),
}


def written(locale: str, category: str) -> Ordinal | None:
    """The written forms of *category* in *locale* (``pt-BR`` reads ``pt``), or None without an entry.

    ``=N`` selectors are not categories and have no entry.
    """
    # Same tag fallback as the category tables, so both agree on a locale.
    table = cldr_plurals._lookup(WRITTEN, locale) or {}
    return table.get(category)


def shown(entry: Ordinal, form: Written) -> str:
    """*form* written with the entry's sample number ("1er")."""
    return form.pattern.replace("{n}", str(entry.sample))
