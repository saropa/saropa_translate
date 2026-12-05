"""The ``t()`` helper: catalog lookup, English fallback per key, missing-key report (WS21 task 1).

``Localizer.t(key, **params)`` returns the value for the resolved locale,
or the English value when the locale lacks the key or its value fails the
hard C2 validators (placeholder parity among them), or the key itself when
English lacks it too. Each fallback is recorded in ``Localizer.report``, so
a run can list what needs translating without failing the user's command.

Placeholders are ``{name}``, the form the hub's span parser and validators
handle. Substitution is by name only, never ``str.format``: a catalog value
cannot reach attributes or format specs of the parameters.
"""
from __future__ import annotations

import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub.validate import HARD, ValidateContext, validate

from .catalog import Problem, available_locales, load_locale
from .resolve import ENGLISH, match_catalog, requested_locale

# Span profile for the hub's own JSON catalogs: plain JSON with ``{name}``
# braces and no ICU, the same kinds as the generic profile.
PROFILE = "generic"
# A placeholder: a brace pair around one identifier. Other braces are text.
_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

# Report reasons, one place for each literal.
MISSING_IN_LOCALE = "missing_in_locale"
MISSING_IN_ENGLISH = "missing_in_english"
REJECTED = "rejected_by_validator"
MISSING_PARAM = "missing_param"
ORPHAN = "not_in_english"


@dataclass(frozen=True, order=True)
class MissingKey:
    """One key that could not be shown as intended.

    Fields:
        locale: the locale that was asked for.
        key: the catalog key.
        reason: one of the reason constants of this module.
        detail: check ids for a rejected value, the parameter name for a
            missing parameter, else empty.
    """

    locale: str
    key: str
    reason: str
    detail: str = ""


@dataclass
class MissingKeyReport:
    """Every fallback seen by one localizer, plus the catalog problems found while loading."""

    missing: set[MissingKey] = field(default_factory=set)
    problems: list[Problem] = field(default_factory=list)

    def as_dict(self) -> dict:
        """JSON-ready, sorted, so two runs over the same catalogs give the same report."""
        return {
            "missing": [vars(m) for m in sorted(self.missing)],
            "problems": [vars(p) for p in sorted(self.problems, key=lambda p: (p.locale, p.area, p.message))],
        }


def placeholders(text: str) -> list[str]:
    """The ``{name}`` placeholder names in *text*, in order, repeats kept."""
    return _PLACEHOLDER.findall(text)


def substitute(text: str, params: Mapping[str, object]) -> tuple[str, list[str]]:
    """Fill ``{name}`` placeholders from *params*; return the text and the names left unfilled.

    An unfilled placeholder stays as ``{name}`` in the output, so a caller's
    mistake shows up in the message instead of raising in front of the user.
    """
    unfilled: list[str] = []

    def fill(match: re.Match) -> str:
        """Replace one placeholder, or keep it and note the name when no parameter has it."""
        name = match.group(1)
        if name in params:
            return str(params[name])
        unfilled.append(name)
        return match.group(0)

    return _PLACEHOLDER.sub(fill, text), unfilled


def hard_findings(english: str, value: str, locale: str) -> str:
    """Comma-joined, sorted ids of the hard C2 findings for one value; empty when it may be shown."""
    found = validate(english, value, ValidateContext(locale, PROFILE))
    return ",".join(sorted({f.check_id for f in found if f.severity == HARD}))


class Localizer:
    """Lookup for one locale with English fallback per key.

    Catalogs load once, at construction. A translated value is validated
    the first time it is used, against its English source, with the C2
    validators; a value with any hard finding is never shown.
    """

    def __init__(self, root: Path | None = None, locale: str | None = None, *,
                 settings_locale: str | None = None, environ: Mapping[str, str] | None = None,
                 system_locale: str | None = None, read_os: bool = True) -> None:
        """Resolve the locale (see ``resolve``) and load English plus that locale."""
        self.root = root
        requested = requested_locale(locale, settings_locale, environ, system_locale, read_os=read_os)
        self.locale = match_catalog(requested, available_locales(root))
        self.report = MissingKeyReport()
        self._english, problems = load_locale(ENGLISH, root)
        self.report.problems.extend(problems)
        # English needs no second load or validation.
        if self.locale == ENGLISH:
            self._values: dict[str, str] = {}
        else:
            self._values, problems = load_locale(self.locale, root)
            self.report.problems.extend(problems)
        # Validation verdicts per key, filled on first use; the lock keeps the
        # cache and report consistent when the daemon serves several threads.
        self._checked: dict[str, bool] = {}
        self._lock = threading.Lock()

    def t(self, key: str, **params: object) -> str:
        """The message for *key* in this locale, placeholders filled from *params*."""
        text = self._lookup(key)
        out, unfilled = substitute(text, params)
        # A placeholder without a parameter is a caller bug: report it, show the token.
        for name in unfilled:
            self._note(MissingKey(self.locale, key, MISSING_PARAM, name))
        return out

    def has(self, key: str) -> bool:
        """True when English holds *key*. Records nothing in the missing-key report.

        For callers that probe whether an optional sentence exists (a check id that
        may or may not have one): t() on an absent key notes it as missing in English,
        which would fill the report with keys nobody meant to ship.
        """
        return key in self._english

    def literal(self, key: str) -> str:
        """The message for *key* in this locale as written: placeholders are left as they are, never filled.

        For sentences that name a placeholder as an example ("A placeholder such as {name} ..."): t() with no
        parameters records each such token as a missing parameter, a false entry in the missing-key report.
        """
        return self._lookup(key)

    def _lookup(self, key: str) -> str:
        """Pick the raw text for *key*: translation if usable, else English, else the key."""
        english = self._english.get(key)
        # English is the source of truth; a key without it is shown as the key.
        if english is None:
            self._note(MissingKey(self.locale, key, MISSING_IN_ENGLISH))
            return key
        if self.locale == ENGLISH:
            return english
        value = self._values.get(key)
        # Not translated yet: English for this key only.
        if value is None:
            self._note(MissingKey(self.locale, key, MISSING_IN_LOCALE))
            return english
        if not self._usable(key, english, value):
            return english
        return value

    def _usable(self, key: str, english: str, value: str) -> bool:
        """True when the translated value has no hard C2 finding; rejections are reported once."""
        with self._lock:
            cached = self._checked.get(key)
        if cached is not None:
            return cached
        ids = hard_findings(english, value, self.locale)
        ok = not ids
        # A damaged value (dropped or renamed placeholder, empty, ...) is never shown.
        if not ok:
            self._note(MissingKey(self.locale, key, REJECTED, ids))
        with self._lock:
            self._checked[key] = ok
        return ok

    def _note(self, item: MissingKey) -> None:
        """Add one entry to the report (a set, so repeated calls add nothing)."""
        with self._lock:
            self.report.missing.add(item)


def compare_catalogs(locale: str, root: Path | None = None) -> MissingKeyReport:
    """Static missing-key report for one locale against English: what ``t()`` would fall back on.

    Lists English keys without a translation, translations whose key is not
    in English (orphans), translations the hard validators reject, and the
    load problems of both locales. Nothing is written.
    """
    english, problems = load_locale(ENGLISH, root)
    report = MissingKeyReport(problems=list(problems))
    # English compared with itself has nothing missing; skip the second load.
    if locale == ENGLISH:
        return report
    # A locale without its own folder loads empty, so every key is reported missing.
    values, problems = load_locale(locale, root)
    report.problems.extend(problems)
    for key in sorted(english):
        if key not in values:
            report.missing.add(MissingKey(locale, key, MISSING_IN_LOCALE))
            continue
        ids = hard_findings(english[key], values[key], locale)
        # Same rule as t(): any hard finding means the value is never shown.
        if ids:
            report.missing.add(MissingKey(locale, key, REJECTED, ids))
    for key in sorted(set(values) - set(english)):
        report.missing.add(MissingKey(locale, key, ORPHAN))
    return report


# Process-wide default, created on first use so importing hub.l10n reads no files.
_default: Localizer | None = None
_default_lock = threading.Lock()


def configure(root: Path | None = None, locale: str | None = None, *,
              settings_locale: str | None = None) -> Localizer:
    """Replace the default localizer (call once the settings are read, or after a language change)."""
    global _default
    with _default_lock:
        _default = Localizer(root, locale, settings_locale=settings_locale)
        return _default


def get_localizer() -> Localizer:
    """The default localizer, built from the environment and the OS on first use."""
    global _default
    with _default_lock:
        if _default is None:
            _default = Localizer()
        return _default


def t(key: str, **params: object) -> str:
    """The message for *key* in the default localizer (see ``Localizer.t``)."""
    return get_localizer().t(key, **params)
