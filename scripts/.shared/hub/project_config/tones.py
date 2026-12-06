"""The tone (``register``) of every target language, as a screen shows and fills it.

``schema.register_rule`` decides the tone of one string; this module reads
the settings as written (the tool's copy or the project's file, a plain dict)
and says, per listed language, which tone is in force and where it comes
from, so no language silently gets no tone line in its prompt.

Fix: a project could list ``ar``, ``ur``, ``he`` and ``es-MX`` with no tone
at all and nothing on screen said so; the screen offered only Formal,
Informal or Not set and showed hand-written tones as Not set. The view below
sends every language's tone in force (hand-written text included, never
rewritten) and the default tone each language would get, and ``fill`` gives
the languages that have none their default in one change.

Tone changes only reach the prompt of texts translated later: no level row
is written, so nothing is marked out of date and nothing is translated again
until a person starts a run.
"""
from __future__ import annotations

from collections.abc import Mapping

from hub.locale_tags import fold, language_of

from .schema import RegisterRule, language_register

# The two tones a screen offers by name; any other text is the project's own wording ("custom").
FORMAL = "formal"
INFORMAL = "informal"
TONES = (FORMAL, INFORMAL)

# The tone a language gets when the project chose none (Fill Missing Tones, and the picker's
# "(default)" mark): the usual register of app and website text in that language. Languages whose
# everyday interface text addresses the reader informally are listed; every other language,
# including one this table does not know, defaults to formal, the safer choice for interface text.
_INFORMAL_LANGUAGES = frozenset({
    "ca", "da", "es", "et", "fi", "fil", "he", "id", "it", "ms", "nb", "nl", "pt", "sv", "sw",
})

# Longest tone a screen or the CLI may store: hand-written tones run to a few sentences (one rule per
# audience), and the text goes into every prompt of the language.
MAX_TONE = 600


def default_tone(tag: str) -> str:
    """The tone *tag* gets when the project chose none: by its language, formal when unknown."""
    return INFORMAL if language_of(tag) in _INFORMAL_LANGUAGES else FORMAL


def valid_tone(text: str) -> bool:
    """True for a tone that may be stored: one printable line, not empty, at most MAX_TONE characters."""
    # A line break or control character would break the prompt's one "Register:" line.
    return bool(text) and len(text) <= MAX_TONE and text.isprintable()


def rules_of(raw: object) -> tuple[str | None, tuple[RegisterRule, ...]]:
    """``(plain register, rules)`` of a settings dict's ``register`` value, read as the schema reads it.

    The settings were checked before they reached here; an entry that is not
    a rule (hand-edited damage) is skipped, so the view still answers.
    """
    # The plain form is one tone for every text; it is never a list of rules.
    if isinstance(raw, str):
        return raw, ()
    rules = []
    for item in raw if isinstance(raw, list) else []:
        # Damaged entries are the settings check's to report; the view reads what it can.
        if not isinstance(item, Mapping) or not isinstance(item.get("value"), str):
            continue
        locales = item.get("locales")
        rules.append(RegisterRule(item["value"], item.get("key"), item.get("resource"),
                                  tuple(str(x) for x in locales) if isinstance(locales, list) else ()))
    return None, tuple(rules)


def own_rule(raw: object, tag: str) -> str | None:
    """The value of the rule a screen wrote for *tag* alone (``{value, locales: [tag]}``), else None."""
    for item in raw if isinstance(raw, list) else []:
        # A screen writes exactly value plus one locale; anything else is hand-written and never edited here.
        if (isinstance(item, Mapping) and set(item) == {"value", "locales"} and isinstance(item["locales"], list)
                and len(item["locales"]) == 1 and fold(str(item["locales"][0])) == fold(tag)):
            return item["value"]
    return None


def _is_own(rule: RegisterRule, tag: str) -> bool:
    """True for a rule of the screen's shape for *tag* alone (no key or resource, one locale): the one set-register replaces."""
    return (rule.key is None and rule.resource is None and len(rule.locales) == 1
            and fold(rule.locales[0]) == fold(tag))


def _some_texts(rules: tuple[RegisterRule, ...], tag: str) -> int:
    """How many rules set the tone of only some texts (a key or resource scope) of language *tag*."""
    base = language_of(tag)
    wanted = {fold(tag), base}
    # A rule with no language scope covers every language; else it must name the tag or its base.
    return sum(1 for r in rules if (r.key is not None or r.resource is not None)
               and (not r.locales or wanted & {fold(x) for x in r.locales}))


def languages_view(data: Mapping) -> dict[str, dict]:
    """Per listed language: the tone in force, where it comes from, its own pick and its default.

    ``{tag: {value, source, from, own, hand, default, some_texts}}``: *source*
    is ``own``, ``base``, ``project`` or ``none``; *from* names the base tag a
    regional language takes its tone from; *own* is the tone a screen set for
    this language alone; *hand* is true when the tone in force is a
    hand-written rule shared with other languages, which a screen shows but
    never rewrites; *some_texts* counts rules for only some of its texts;
    *unset* and *unset_from* are *source* and *from* as they would be
    without the language's own pick.
    """
    raw = data.get("register")
    plain, rules = rules_of(raw)
    out: dict[str, dict] = {}
    for tag in data.get("locales", []) if isinstance(data.get("locales"), list) else []:
        rule, source = language_register(rules, plain, str(tag))
        value = rule.value if rule is not None else plain
        own = own_rule(raw, tag)
        # The base tag as the rule spells it, so the screen can name the language the tone comes from.
        came = next((x for x in rule.locales if fold(x) == language_of(tag)), None) if source == "base" and rule else None
        # What the language falls back to without its own pick, so the screen names that choice
        # ("Same as Spanish", "Same as project", "Not set") before the person picks it.
        rest = tuple(r for r in rules if not _is_own(r, str(tag)))
        back_rule, back = language_register(rest, plain, str(tag))
        back_from = (next((x for x in back_rule.locales if fold(x) == language_of(tag)), None)
                     if back == "base" and back_rule else None)
        out[str(tag)] = {"value": value, "source": source, "from": came, "own": own,
                         "unset": back, "unset_from": back_from,
                         # In force by a language rule the screen did not write (several languages, hand-edited).
                         "hand": source == "own" and own is None,
                         "default": default_tone(str(tag)), "some_texts": _some_texts(rules, str(tag))}
    return out


def missing(data: Mapping) -> dict[str, str]:
    """The listed languages that have no tone, each with the default it would get (Fill Missing Tones).

    A regional language whose base language is listed is left out: the base
    gets its tone in the same fill and the region inherits it.
    """
    view = languages_view(data)
    listed = {fold(tag) for tag in view}
    out: dict[str, str] = {}
    for tag, row in view.items():
        # A language with a tone of any kind (own, inherited, project-wide) is not missing.
        if row["source"] != "none":
            continue
        # The region inherits from its listed base once the base is filled.
        if language_of(tag) != fold(tag) and language_of(tag) in listed:
            continue
        out[tag] = row["default"]
    return out
