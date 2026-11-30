"""Sample numbers and sample values for the live preview (contract C-D render, WOW 5).

Numbers come from the language's own plural rules (``hub.validate.cldr_plurals``
example lists, read only; that module belongs to another package), so the
preview never shows a count that reads oddly in the language (WOW plan 5,
"Risks"). Values for named placeholders come from a short word list; a name
the list does not know is shown as written, never guessed.
"""
from __future__ import annotations

import re

from hub.validate import cldr_plurals

# CLDR keeps no integer example for a category used only for fractions
# (Polish, Russian and Ukrainian "other"). Their rules list "1.5" among the
# decimal examples, so that is shown rather than a number of another form.
_FRACTION_SAMPLE = "1.5"

# A language the tables do not know: one plain number per category, so the
# value's own forms still render. Not a CLDR claim; the reply lists no form
# as missing for such a language (nothing can be required of it).
_UNKNOWN_LOCALE = {"zero": "0", "one": "1", "two": "2", "few": "3", "many": "11", "other": "7"}

# Name fragments and the value shown for them. Checked in order, on the
# lowercased name split at "_", "." and camel-case humps, so "userName" and
# "user_name" both match "name". Numbers are plain digits; the preview never
# formats numbers by language (the app does that at run time).
_WORDS: tuple[tuple[frozenset[str], str], ...] = (
    (frozenset({"name", "user", "person", "contact", "author", "owner", "sender"}), "Alex"),
    (frozenset({"count", "n", "num", "number", "total", "amount", "qty", "quantity", "items", "size"}), "12"),
    (frozenset({"email", "mail"}), "alex@example.com"),
    (frozenset({"url", "link", "site", "domain", "host"}), "example.com"),
    (frozenset({"file", "filename"}), "notes.txt"),
    (frozenset({"path", "folder", "dir", "directory"}), "Documents"),
    (frozenset({"project", "app", "workspace"}), "My App"),
    (frozenset({"date", "day"}), "Mar 3"),
    (frozenset({"time"}), "9:30 AM"),
    (frozenset({"version"}), "2.1"),
    (frozenset({"percent", "pct", "percentage"}), "75"),
    (frozenset({"language", "lang"}), "German"),
)

# Splits "userName", "user_name" and "user.name" into their words.
_HUMPS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")


def value_for(name: str) -> str | None:
    """The tool's sample for placeholder *name*, or None when the word list does not know it."""
    words = {w.lower() for part in re.split(r"[_.\s]+", name) for w in _HUMPS.findall(part)}
    for fragments, sample in _WORDS:
        # Any shared word is enough: "fileCount" is a count, matched before "file" by list order.
        if words & fragments:
            return sample
    return None


def _expand(examples: str) -> list[str]:
    """CLDR sample list ("0, 2~16, 100") as numbers in order, ranges spelled out."""
    out: list[str] = []
    for part in examples.split(","):
        part = part.strip()
        # "a~b" is a CLDR range of integers; everything else is one sample.
        if "~" in part:
            low, high = part.split("~", 1)
            if low.isdigit() and high.isdigit():
                out.extend(str(n) for n in range(int(low), int(high) + 1))
                continue
        if part:
            out.append(part)
    return out


def number_for(locale: str, category: str, taken: frozenset[str], ordinal: bool = False) -> str | None:
    """A count that selects *category* in *locale*, not one of the exact ``=N`` numbers in *taken*.

    None when every example number is taken by an exact selector: the form can
    never show for a whole number, so the preview leaves it out (German ``one``
    next to ``=1``). Zero is avoided unless it is the only choice or the
    category is ``zero``: "0 contacts" reads as an edge case, "2 contacts" as
    the plain plural.
    """
    known = cldr_plurals.categories(locale, ordinal)
    # A language outside the tables gets the plain fallback numbers.
    if known is None:
        sample = _UNKNOWN_LOCALE.get(category)
        return sample if sample is not None and sample not in taken else None
    text = cldr_plurals.examples(locale, category, ordinal)
    # examples() prints ranges with "-"; put CLDR's "~" back before expanding.
    candidates = [n for n in _expand(text.replace("-", "~"))] if text else []
    # A category the language uses with no integer example is a fraction form.
    if not candidates:
        return _FRACTION_SAMPLE if category in known and _FRACTION_SAMPLE not in taken else None
    free = [n for n in candidates if n not in taken]
    if not free:
        return None
    # Prefer a non-zero count for every category except zero itself.
    if category != "zero":
        for n in free:
            if n != "0":
                return n
    return free[0]


def fallback_categories(locale: str, ordinal: bool, written: list[str]) -> list[str]:
    """Categories to preview: the language's own, or for an unknown language the ones written plus "other"."""
    known = cldr_plurals.categories(locale, ordinal)
    names = set(known) if known is not None else (set(written) & cldr_plurals.ALL_CATEGORIES) | {"other"}
    return [c for c in cldr_plurals.ORDER if c in names]
