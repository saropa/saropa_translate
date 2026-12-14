"""``verify_locales`` and the garbage scan, run on each text the project check already read.

The two old scripts overlap the hub validators heavily, so only what they
add is kept, and none of it is counted twice:

* from ``verify_locales``: text identical to English, and a short label
  whose translation looks wrong (``suspicious``). Its ``missing``, ``empty``
  and ``placeholder`` classes are left out: the check's own missing count and
  the validators (``empty``, ``parity.*``) cover them, with the project's
  parity exceptions, which the old comparison ignores. Its ``extra`` keys are
  collected per file by ``catalogs`` (they have no English text, so they are
  not problem rows);
* from the garbage scan: every reason it gives.

A finding is dropped when the validators already reported the same kind for
the same text. What is left is a **warning**, never broken: these are
heuristics, so one false hit must not block a release. The short-label
warnings have a kind of their own and can be dismissed (``health.labels``).

The judging itself stays in the old scripts (``scripts/.shared/i18n``); this
module only calls them and names the kind.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub.locale_tags import language_of
from hub.spans import brand_list

from . import kinds as K
from . import store

# scripts/.shared/i18n holds the old scripts, imported flat (appended so nothing here is shadowed).
I18N = Path(__file__).resolve().parents[2] / "i18n"
if str(I18N) not in sys.path:
    sys.path.append(str(I18N))

import check_locale_garbage as _garbage  # noqa: E402
import verify_locales as _verify  # noqa: E402

# ``found_by`` values of a problem row.
VERIFY = "verify_locales"
GARBAGE_SCAN = "garbage_scan"
# The shipped allow list; only its values and words apply to other projects (as verify_locales --project).
ALLOW_FILE = I18N / "english_allowed.json"
# Files whose change can change a stored verdict.
_RULE_FILES = ("verify_locales.py", "check_locale_garbage.py", "english_allowed.json")


def rules_stamp() -> str:
    """Size and time of the old rules, part of the cache stamp so a changed rule rereads everything."""
    # This module too: it decides the kind a stored finding carries.
    return repr([store.file_signature(I18N / name) for name in _RULE_FILES]
                + [store.file_signature(Path(__file__))])


def _garbage_kind(reason: str) -> str:
    """The contract kind of one garbage-scan reason."""
    # The scan words its reasons by family; the first words name it.
    if reason.startswith("script mismatch"):
        return K.SCRIPT
    if reason.startswith("untranslated Latin"):
        return K.ENGLISH
    return K.GARBAGE


class OldChecks:
    """The two old checks for one project: its allow list, and one memo per run."""

    def __init__(self, dnt_terms, project: str | None = None) -> None:
        """Load the allow list; the project's do-not-translate words stay English on purpose.

        *project* adds the terms the developer accepted for it (stored hub-side), which stay English too.
        """
        allow = _verify.load_allow(ALLOW_FILE)
        self._values = allow["values"]
        # Fix: accepted terms never reached this check, so an accepted brand was reported as untranslated.
        terms = (*dnt_terms, *(brand_list.accepted(project) if project else ()))
        self._words = allow["words"] | {w.lower() for term in terms for w in _verify.WORD.findall(term)}
        # Build copies hold the same texts again; each (language, English, value) is judged once.
        self._memo: dict[tuple[str, str, str], tuple] = {}

    def judge(self, locale: str, english: str, value: str, *, identical_ok: bool) -> list[tuple[str, str, str]]:
        """``(kind, found_by, detail)`` of one translated text; the caller drops kinds already reported."""
        # The old detectors are keyed by language; one shared reduction (WS27).
        language = language_of(locale)
        marker = (language, english, value)
        found = self._memo.get(marker)
        if found is None:
            found = self._memo[marker] = tuple(self._judge(language, english, value))
        # The project allows this key to equal English: the identical hit does not apply.
        if identical_ok and value == english:
            return [f for f in found if f[:2] != (K.ENGLISH, VERIFY)]
        return list(found)

    def _judge(self, language: str, english: str, value: str):
        """Both checks on one text (this runs for every translation, so each test is cheap first)."""
        for reason in _garbage.check_value(language, value, english):
            yield _garbage_kind(reason), GARBAGE_SCAN, reason
        # An empty value is the validators' "empty" check.
        if not value.strip():
            return
        # Same rule as verify_locales' "identical" class.
        if value == english and english.strip().lower() not in self._values \
                and _verify.real_words(english, self._words):
            yield K.ENGLISH, VERIFY, "identical to English"
        suspect = _verify.suspicious(english, value)
        if suspect:
            yield K.SHORT_LABEL, VERIFY, "suspicious short label: " + suspect[1]
