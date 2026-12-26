"""US English to regional English respelling by fixed rules (WS24 task 1).

The rules are data (``english_rules.json``), adapted from the Saropa contacts
project's ``english_spelling_rules.py`` at the owner's request. They live in
JSON, not in this file, because the repository's US spelling gate scans
``.py`` and ``.md`` files and the tables are regional spellings by design.

How a value is respelled: the word maps below become one rule set per
locale (``hub.variants.rules.build_rule_set``), and the language-neutral
engine in ``rules.py`` (WS27 task 5) applies it. That engine parses the
value with the hub's one placeholder parser (``hub.spans``, contract C1),
edits only the translatable runs (ICU branch bodies branch by branch) and
keeps every span byte for byte. What stays English-specific here:

* the rule file's shape (``-or``/``-our`` stems times suffixes, word groups
  per family, per-locale keep lists);
* the ``-ize`` -> ``-ise`` swap for the UK family, passed to the engine as a
  transform run after the word rows, with its stop list (``size``,
  ``prize``, ...);
* protected phrases (the rule file's list), which the engine adds to the
  caller's ``protected_phrases`` and ``dnt_terms`` so an official US name
  such as a holiday or an agency keeps its US spelling.

Correctness over coverage: ambiguous words (tire, check, program, practice,
license, meter) are absent from the tables on purpose, so a variant never
gets a wrong word; it keeps the US word instead, which the app shows anyway.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import rules as _engine

RULES_PATH = Path(__file__).resolve().with_name("english_rules.json")
SCHEMA = "english-variants.v1"
# stem + i|y + z + an -ize ending; the lazy stem lets the ending be the
# longest that still reaches the word end.
_IZE_RE = re.compile(r"\b([A-Za-z]+?)(i|y)(z)(e|es|ed|ing|er|ers|ation|ations|ational)\b", re.IGNORECASE)


# One error type per failure for every language: callers catching english.RulesError or
# english.VariantError also catch the engine's, because they are the same classes.
RulesError = _engine.RulesError
VariantError = _engine.VariantError


@dataclass(frozen=True)
class Rules:
    """The loaded rule file.

    Fields:
        locales: canonical tag (``en-GB``) to rule family (``uk``, ``ca``).
        word_maps: canonical tag to its full lower-case US -> regional map.
        ize_locales: canonical tags that convert ``-ize`` to ``-ise``.
        ize_stoplist: lower-case words whose ``z`` every family keeps.
        protected_phrases: phrases no locale respells (case-sensitive).
    """

    locales: Mapping[str, str]
    word_maps: Mapping[str, Mapping[str, str]]
    ize_locales: frozenset[str]
    ize_stoplist: frozenset[str]
    protected_phrases: tuple[str, ...]
    _sets: dict = field(default_factory=dict, repr=False, compare=False, hash=False)

    def rule_set(self, tag: str) -> _engine.RuleSet:
        """The engine rule set of canonical *tag*: its word map as rows, plus the -ize swap for the UK family.

        Built once per tag and checked by the engine's loader guards (no
        self-growing row, no chain), so English obeys the same "apply twice
        equals apply once" bar as every other language.
        """
        # Built once per process; the rule file is read-only data.
        if tag not in self._sets:
            rows = [_engine.Row(tag, us, regional) for us, regional in sorted(self.word_maps[tag].items())]
            # Canadian keeps -ize; only the families in ize_to_ise get the swap.
            transforms = (self._ize,) if tag in self.ize_locales else ()
            self._sets[tag] = _engine.build_rule_set(tag, rows, protected_phrases=self.protected_phrases,
                                                     transforms=transforms)
        return self._sets[tag]

    def _ize(self, text: str) -> str:
        """Every -ize/-yze word in *text* swapped to -ise/-yse unless it is on the stop list."""

        def ize(m: re.Match[str]) -> str:
            """One -ize/-yze word swapped, its z case kept."""
            # Stop-listed words (size, prize, seize) keep their z in every family.
            if m.group(0).lower() in self.ize_stoplist:
                return m.group(0)
            stem, vowel, z, tail = m.groups()
            return f"{stem}{vowel}{'S' if z.isupper() else 's'}{tail}"

        return _IZE_RE.sub(ize, text)

    def canonical(self, tag: str) -> str | None:
        """The rule file's spelling of *tag* (``en_gb`` and ``EN-GB`` both give ``en-GB``), or None."""
        want = tag.replace("_", "-").lower()
        for known in self.locales:
            # Locale tags are case-insensitive (BCP 47); config files vary.
            if known.lower() == want:
                return known
        return None


def _need(data: Mapping, key: str, kind: type, where: str = "rules"):
    """``data[key]`` checked against *kind*; RulesError names the field."""
    value = data.get(key)
    if not isinstance(value, kind):
        raise RulesError(f"{where}.{key}: must be a {kind.__name__}")
    return value


def _str_map(raw: object, where: str) -> dict[str, str]:
    """A ``{text: text}`` mapping with lower-case keys."""
    if not isinstance(raw, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in raw.items()):
        raise RulesError(f"{where}: must map text to text")
    return {k.lower(): v for k, v in raw.items()}


def parse_rules(data: Mapping) -> Rules:
    """Build ``Rules`` from the parsed JSON; RulesError on any malformed field."""
    # A different schema may mean different field meanings: refuse, never guess.
    if data.get("schema") != SCHEMA:
        raise RulesError(f"rules.schema: must be {SCHEMA!r}")
    # Checked like any text map, but the keys keep the file's casing (en-GB),
    # which is the canonical spelling reported back to callers.
    _str_map(_need(data, "locales", dict), "rules.locales")
    locales = dict(data["locales"])
    our = _need(data, "our", dict)
    stems = _str_map(_need(our, "stems", dict, "rules.our"), "rules.our.stems")
    suffixes = _need(our, "suffixes", list, "rules.our")
    our_families = set(_need(our, "families", list, "rules.our"))
    groups = _need(data, "groups", list)
    keep = _need(data, "keep_us_words", dict)
    word_maps: dict[str, dict[str, str]] = {}
    for tag, family in locales.items():
        out: dict[str, str] = {}
        # Regular -or/-our family: every suffix on both stems; unused pairs never match.
        if family in our_families:
            out.update({us + s: uk + s for us, uk in stems.items() for s in suffixes})
        for i, group in enumerate(groups):
            where = f"rules.groups[{i}]"
            if not isinstance(group, dict):
                raise RulesError(f"{where}: must be an object")
            # A group applies only to the families it lists (UK-only, Canadian-only, shared).
            if family in _need(group, "families", list, where):
                out.update(_str_map(group.get("words"), f"{where}.words"))
        kept = {w.lower() for w in keep.get(tag, [])}
        # Identity pairs and locale keep-lists (Irish whiskey) are dropped from the map.
        word_maps[tag] = {k: v for k, v in out.items() if k != v.lower() and k not in kept}
    ize = frozenset(t for t, f in locales.items() if f in set(_need(data, "ize_to_ise", list)))
    stop = frozenset(w.lower() for w in _need(data, "ize_stoplist", list))
    phrases = tuple(_need(data, "protected_phrases", list))
    return Rules(locales, word_maps, ize, stop, phrases)


@lru_cache(maxsize=4)
def load_rules(path: Path = RULES_PATH) -> Rules:
    """The rule file at *path*, parsed once per process (read-only data)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        # Loud failure: an unreadable rule file must not mean "no variants".
        raise RulesError(f"cannot read {Path(path).name}: {exc}") from exc
    if not isinstance(data, dict):
        raise RulesError("rules: top level must be an object")
    return parse_rules(data)


def rule_locale(tag: str, rules: Rules | None = None) -> str | None:
    """The canonical rule tag for *tag* when the rules produce that locale, else None."""
    return (rules or load_rules()).canonical(tag)


def is_rule_locale(tag: str, rules: Rules | None = None) -> bool:
    """True when *tag* (any casing, ``-`` or ``_``) is made by these rules, not by an engine.

    WS10 (engine runs) uses this to skip such locales (WS24 open item).
    """
    return rule_locale(tag, rules) is not None


def respell_text(text: str, locale: str, rules: Rules | None = None) -> str:
    """Respell plain prose (no placeholders) from US to *locale*; ValueError for a non-rule locale."""
    rules = rules or load_rules()
    tag = rules.canonical(locale)
    # A caller asking for a locale the rules do not make is a programming error.
    if tag is None:
        raise ValueError(f"{locale!r} is not a rule-made English variant")
    return _engine.apply_text(text, rules.rule_set(tag))


def respell(text: str, locale: str, *, profile: str = "generic", dnt_terms: Sequence[str] = (),
            protected_phrases: Iterable[str] = (), rules: Rules | None = None,
            project: str | None = None) -> str:
    """Respell one catalog value from US English to *locale*, keeping every protected span.

    A thin caller of ``rules.apply_rules`` (WS27 task 5). Raises
    VariantError when the value does not parse under *profile* (an ICU
    message with unbalanced braces): a value the parser cannot read is
    never guessed at (plan 3.7 item 1); ValueError for a non-rule locale.
    """
    rules = rules or load_rules()
    tag = rules.canonical(locale)
    # Same programming-error check as respell_text, before any parsing.
    if tag is None:
        raise ValueError(f"{locale!r} is not a rule-made English variant")
    out = _engine.apply_rules(text, tag, rules.rule_set(tag), profile=profile, dnt_terms=dnt_terms,
                              protected_phrases=protected_phrases, project=project)
    # Fix (owner report): a search list that names both spellings of one word was respelled into the same word
    # twice, which the checks then flagged. Such a text is already right in every variant.
    return text if _merges_items(text, out) else out


def _merges_items(before: str, after: str) -> bool:
    """True when respelling made two different comma-separated items of *before* into the same item."""
    def distinct(text: str) -> int:
        """How many different comma-separated items *text* lists, ignoring case and outer spaces."""
        return len({part.strip().casefold() for part in text.split(",")})

    return distinct(after) < distinct(before)
