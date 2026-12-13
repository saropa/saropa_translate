"""The fix and the kind title of every settings note (owner rule: no warning without its fix).

A settings note names a problem; the screen groups notes of one rule into one card, so each rule
needs ONE plain "what to change, in which file" sentence and ONE title for the group. The sentences
live in ``l10n/locales/en/health.json`` under ``health.fix.<rule id>`` (so they are translatable like
every other hub text); this module only looks them up and falls back to a generic sentence, so a rule
added later without a sentence still shows a fix instead of a bare warning.
"""
from __future__ import annotations

from hub.l10n import t

# The two kinds the health check makes itself (not rules in the registry); their titles are texts.
_OWN_TITLES = {
    "settings.manifest_not_listed": "health.title.settings_manifest_not_listed",
    "settings.check_failed": "health.title.settings_check_failed",
    "settings.english_only_translated": "health.title.settings_english_only_translated",
}


def fix_for(rule_id: str) -> str:
    """The one sentence saying what to change and where, for a note of *rule_id*."""
    # The key is built from the rule id on purpose: one sentence per rule, one lookup rule.
    key = f"health.fix.{rule_id}"
    text = t(key)
    # An unknown key comes back as the key itself; the generic sentence is better than a key name.
    return t("health.fix._generic") if text == key else text


def title_for(rule_id: str, summaries: dict[str, str]) -> str:
    """The title of *rule_id*: a plain sentence saying the problem.

    The registry summaries are written for developers ("OLLAMA_HOST not read"), so each rule has its
    own ``health.title.<rule id>`` text; the two kinds the check makes itself keep their own keys.
    """
    key = _OWN_TITLES.get(rule_id) or f"health.title.{rule_id}"
    text = t(key)
    # An unknown key comes back as the key itself: a rule without a title falls back to its summary.
    if text != key:
        return text
    # A rule with no summary either (a test rule) is titled by its id, so the group is never untitled.
    return summaries.get(rule_id) or rule_id


def about_for(rule_id: str) -> str | None:
    """What the problem is, in a sentence or two, or None when the title already says all there is."""
    key = f"health.about.{rule_id}"
    text = t(key)
    return None if text == key else text


def decorate(notes: list[dict], summaries: dict[str, str]) -> list[dict]:
    """Add ``fix`` and ``title`` to every note (in place); returns the same list."""
    for note in notes:
        note["fix"] = fix_for(note["rule_id"])
        note["title"] = title_for(note["rule_id"], summaries)
    return notes
