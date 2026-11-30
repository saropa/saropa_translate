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

A locale has no entry, and its prompt keeps the older wording, when that
source does not settle its spelling:

* ``de``, ``fa``, ``he``, ``pl``, ``ru``, ``sw``, ``tr``, ``uk``: the ICU
  has no ordinal rules for the language;
* ``bn``, ``ur``: the ICU falls back to the English rules;
* ``ar``: its rules are a copy of the root default ("digits and a period");
* ``fil``: the data writes ``ika2``, without the hyphen Filipino spelling
  puts between ``ika`` and digits, so it is not passed on to a model.

For the same reason the Hindi feminine form of ``other`` is left out: the
data spells it with a candrabindu where current spelling uses an anusvara.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import cldr_plurals

# Where every ruleset named below was read from (see the module text).
SOURCE = "ICU 68.2 / CLDR 38.1 RBNF OrdinalRules (Windows 11 icu.dll), read 2026-11-29"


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
