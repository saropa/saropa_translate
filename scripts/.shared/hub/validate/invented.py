"""Sentences NLLB invented and shipped (``invented.phrase``, hard).

Ported from ``i18n/bad_translations.py``. The phrase table stays where it is,
``i18n/invented_phrases.json``, so there is one list for the old detector and
the hub. A value containing a phrase of its language (any case) is rejected
unless the English matches that phrase's ``en_excuse`` regex; an empty
``en_excuse`` never excuses.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from hub.locale_tags import language_of

from .findings import Finding, finding
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# scripts/.shared/hub/validate/invented.py -> scripts/.shared/i18n/.
PHRASES_PATH = Path(__file__).resolve().parents[2] / "i18n" / "invented_phrases.json"


@lru_cache(maxsize=1)
def _table() -> dict[str, tuple[tuple[str, re.Pattern[str] | None], ...]]:
    """Language -> (lower-cased phrase, compiled excuse or None), read once.

    A missing or damaged file raises: a validator that silently dropped a
    check would pass damage under the current VALIDATOR_VERSION.
    """
    data = safe_read.read_json(PHRASES_PATH, "invented._table", encoding="utf-8")["phrases"]
    return {
        language: tuple(
            (item["phrase"].lower(), re.compile(item["en_excuse"], re.I) if item.get("en_excuse") else None)
            for item in items
        )
        for language, items in data.items()
    }


def check(english: str, value: str, locale: str) -> list[Finding]:
    """invented.phrase: the first known invention in *value* that English does not justify."""
    # The table is keyed by language subtag, so es-MX uses the es phrases (one shared reduction, WS27).
    language = language_of(locale)
    low = value.lower()
    for phrase, excuse in _table().get(language, ()):
        # Excused when the English really talks about the same thing.
        if phrase in low and not (excuse and excuse.search(english)):
            return [finding("invented.phrase", f"invented phrase for {locale}: {phrase!r}", actual=1)]
    return []
