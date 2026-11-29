"""Pick the UI locale for the hub's own messages (WS21 task 1).

Order, first non-empty source wins (WS21 proposal table):

1. an explicit locale the caller passes (a command-line flag, a test);
2. the user setting (C15 ``settings.ui_locale``; WS07 provides the settings
   code, so until then the caller passes the value in);
3. the ``SAROPA_TRANSLATE_LOCALE`` environment variable;
4. the operating system's UI locale.

The winning tag is then matched to the catalogs that exist: exact tag first,
then its base language, else English. A source that names a locale without
a catalog does not fall through to the next source: a user who picked a
language gets English, not a language from another source they did not pick.
"""
from __future__ import annotations

import locale as _locale
import os
import re
import sys
from collections.abc import Iterable, Mapping

# The environment variable that overrides the OS locale (one place for the literal).
ENV_VAR = "SAROPA_TRANSLATE_LOCALE"
# The fallback catalog: every key exists in English first (R29).
ENGLISH = "en"
# OS values that name no language; treated as "not set" so the next rule applies.
_NO_LANGUAGE = frozenset({"c", "posix", "c.utf-8", "c.utf8"})
# A BCP 47-like tag after normalization: language, then optional script and
# region subtags. Anything else is not a locale and is ignored.
_TAG = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
# Languages whose base tag must not stand in for a regional or script tag:
# a bare ``zh`` catalog is Simplified, and showing it for ``zh-TW`` is the
# Traditional-to-Simplified mapping the configuration check flags (WS06).
_NO_BASE_FALLBACK = frozenset({"zh"})


def normalize(tag: str | None) -> str | None:
    """Turn an OS or user locale value into a hub tag (``fr_FR.UTF-8`` to ``fr-FR``).

    Returns None for empty values, ``C``/``POSIX`` and anything that is not a
    locale tag, so the caller moves on to the next source.
    """
    # None and blank strings mean "not set" in every source.
    if not tag or not tag.strip():
        return None
    value = tag.strip()
    # C and POSIX are "no language" on Linux, not English by choice.
    if value.lower() in _NO_LANGUAGE:
        return None
    # Drop the codeset (".UTF-8") and modifier ("@euro"); the hub tags carry neither.
    value = value.split(".", 1)[0].split("@", 1)[0].replace("_", "-")
    parts = value.split("-")
    # Language subtag lowercase; a 2-letter region uppercase; a 4-letter
    # script title case (zh-Hant). Matches the catalog folder names.
    out = [parts[0].lower()]
    for part in parts[1:]:
        if len(part) == 2:
            out.append(part.upper())
        elif len(part) == 4:
            out.append(part.title())
        else:
            out.append(part)
    result = "-".join(out)
    # Windows-style names ("French_France") and junk are not tags.
    return result if _TAG.match(result) else None


def os_locale() -> str | None:
    """The operating system's UI locale as a hub tag, or None when unknown.

    On Windows the display language comes from ``GetUserDefaultUILanguage``
    (LOCAL-VERIFY: needs the owner's PC), because ``locale.getlocale()``
    there returns names such as ``French_France`` that are not tags.
    Elsewhere the POSIX variables in their priority order are read, then
    ``locale.getlocale()``.
    """
    # Windows: the UI language id, mapped through the stdlib table.
    if sys.platform == "win32":
        found = _windows_ui_locale()
        if found:
            return found
    # POSIX priority: LC_ALL overrides LC_MESSAGES overrides LANG.
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        found = normalize(os.environ.get(name))
        if found:
            return found
    # Last resort: what the C library reports for the process.
    try:
        return normalize(_locale.getlocale()[0])
    except (ValueError, TypeError):
        # getlocale raises ValueError on some unparsable settings; that is "unknown".
        return None


def _windows_ui_locale() -> str | None:
    """Windows UI language id to a tag through ``locale.windows_locale`` (LOCAL-VERIFY)."""
    try:
        import ctypes  # Windows-only call below; imported here so POSIX never loads it.

        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        # No windll (not Windows) or the call failed: let the caller try the next source.
        return None
    return normalize(_locale.windows_locale.get(lang_id))


def requested_locale(explicit: str | None = None, settings_locale: str | None = None,
                     environ: Mapping[str, str] | None = None,
                     system_locale: str | None = None, *, read_os: bool = True) -> str | None:
    """The first non-empty source in the order of this module's docstring, normalized.

    ``environ`` defaults to ``os.environ``. ``system_locale`` replaces the OS
    lookup (tests pass it so they never depend on the machine); with
    ``read_os`` False and no ``system_locale`` the OS is not consulted.
    """
    env = os.environ if environ is None else environ
    for candidate in (explicit, settings_locale, env.get(ENV_VAR)):
        found = normalize(candidate)
        # First source that names a locale wins.
        if found:
            return found
    # The OS is the last source; tests inject it instead of reading the machine.
    if system_locale is not None:
        return normalize(system_locale)
    return os_locale() if read_os else None


def match_catalog(tag: str | None, available: Iterable[str]) -> str:
    """The catalog locale to use for *tag*: exact, then base language, else English.

    Matching ignores case, so ``fr-fr`` finds the ``fr-FR`` folder.
    """
    # No request at all: English.
    if not tag:
        return ENGLISH
    by_lower = {name.lower(): name for name in available}
    # Exact folder first (pt-BR before pt).
    if tag.lower() in by_lower:
        return by_lower[tag.lower()]
    base = tag.split("-", 1)[0].lower()
    # Base language next (fr-CA uses fr), except where the base would show
    # the wrong script (see _NO_BASE_FALLBACK).
    if base not in _NO_BASE_FALLBACK and base in by_lower:
        return by_lower[base]
    return ENGLISH
