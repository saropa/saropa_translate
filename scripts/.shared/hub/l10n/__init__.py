"""The hub's own UI strings: catalogs, locale resolution and ``t()`` (WS21, owner ruling R29).

Every user-facing string of the hub's CLI and library goes through
``t("area.key", name=value)``; no hard-coded UI text. Catalogs live in
``locales/<locale>/<area>.json`` (see ``catalog``), English is the source
and the per-key fallback, and the locale comes from the explicit argument,
the user setting (C15), ``SAROPA_TRANSLATE_LOCALE``, then the OS (see
``resolve``). Languages are never fixed in code: the locales are the
folders that exist.
"""
from __future__ import annotations

from .catalog import DEFAULT_ROOT, CatalogError, Problem, available_locales, load_locale
from .localizer import (
    MISSING_IN_ENGLISH,
    MISSING_IN_LOCALE,
    MISSING_PARAM,
    ORPHAN,
    REJECTED,
    Localizer,
    MissingKey,
    MissingKeyReport,
    compare_catalogs,
    configure,
    get_localizer,
    hard_findings,
    placeholders,
    substitute,
    t,
)
from .picker import language_picker
from .resolve import (
    ENGLISH,
    ENV_VAR,
    match_catalog,
    normalize,
    os_locale,
    requested_locale,
)

__all__ = [
    "DEFAULT_ROOT", "ENGLISH", "ENV_VAR", "MISSING_IN_ENGLISH", "MISSING_IN_LOCALE", "MISSING_PARAM",
    "ORPHAN", "REJECTED", "CatalogError", "Localizer", "MissingKey", "MissingKeyReport", "Problem",
    "available_locales", "compare_catalogs", "configure", "get_localizer", "hard_findings",
    "language_picker", "load_locale", "match_catalog", "normalize", "os_locale", "placeholders", "requested_locale",
    "substitute", "t",
]
