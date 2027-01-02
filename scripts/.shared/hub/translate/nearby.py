"""Nearby texts sent with a string as reference only (owner choice, issue 4 of the prompt review).

Why: each string went to the model alone, so the same word drifted between
the texts of one screen ("Retry" here, "Try again" there) and a short label
had no context at all. With this on, a request carries a few texts from the
same screen (same key prefix) with their finished translations in the target
language. The prompt marks them as reference only (``hub.prompts.builder``)
and the ladder refuses an answer that copies them (``reference_echo``).

Key names are never sent (plan 4.2): the prefix only picks the neighbors.

Only trusted translations are used: a level of ``translated`` or approved
(never ``failed``, ``outdated``, ``blocked`` or ``missing``), no hard check
failing, no warning from the checks (a doubtful value), not a value a
reviewer rejected (known bad), not a string that is parked, not stale (the
English changed since), not a copy of the English. Translations written
earlier in the same run are added as the run goes (``Pool.offer``).

Bounded: at most ``MAX_REFERENCES`` per string, each side at most
``MAX_CHARS`` characters, ``MAX_TOTAL_CHARS`` in all, plain text only (no
placeholder, tag, ICU or line break, so a reference never shows the model
an element in a form other than the one it must copy). The ladder drops the
block when it alone would make ``num_ctx`` grow.

The on/off choice is the project setting ``nearby_texts`` (default on),
changed from the extension's project settings (catalog row C12).
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

# The project setting and its default, one literal each (C15 field, catalog row C12).
SETTING = "nearby_texts"
DEFAULT = True
# At most this many nearby texts go with one string.
MAX_REFERENCES = 3
# A second try shows up to this many, looked for this far before and after the text in its file.
WIDE_REFERENCES = 5
WIDE_WINDOW = 25
# A nearby text (English or translation) longer than this is not used: long texts cost prompt room
# and say little about the wording of a short label.
MAX_CHARS = 120
# All nearby texts of one string together, both sides, at most this many characters.
MAX_TOTAL_CHARS = 480
# A screen prefix shorter than this groups unrelated texts ("ok", "a"), so such keys get no neighbors.
MIN_PREFIX = 3
# Levels whose value is a finished translation (C12). failed, outdated, blocked and missing never are.
USABLE_LEVELS = ("translated", "blind_approved", "native_approved")
# Characters of placeholders, tags, ICU, escapes and line breaks: a text holding one is not used.
_NOT_PLAIN = re.compile(r"[{}<>%$\\\n\r\t]")
# Key separators of dotted, snake and kebab names ("weather.title", "weather_title").
_SEPARATOR = re.compile(r"[._:/\-]")
# The first word of a camelCase or PascalCase key ("weatherTitle" -> "weather").
_CAMEL_HEAD = re.compile(r"[A-Z]?[a-z0-9]+")

Reference = tuple[str, str]


def enabled(project_settings: Mapping[str, object] | None) -> bool:
    """True unless the project's settings turn nearby texts off with the boolean False.

    Default on (owner choice). Only an explicit ``false`` turns it off, so a
    missing or damaged settings file keeps the default.
    """
    if not project_settings:
        return DEFAULT
    return project_settings.get(SETTING, DEFAULT) is not False


def screen_prefix(key: str) -> str | None:
    """The screen a key belongs to by its name, case-folded; None when it names none.

    The first part of a separated key ("weather.title", "weather_title") or
    the first word of a camelCase one ("weatherTitle"): the naming the
    projects use (jupiter-tablet: ``weatherTitle``, ``weatherTryAgain``). A
    prefix shorter than ``MIN_PREFIX`` is not a screen.
    """
    head = _SEPARATOR.split(key, 1)[0] if _SEPARATOR.search(key) else ""
    # No separator: the camelCase head; a key that starts with no letter run has none.
    if not head:
        match = _CAMEL_HEAD.match(key)
        head = match.group() if match else ""
    head = head.casefold()
    return head if len(head) >= MIN_PREFIX else None


def plain(text: str | None) -> bool:
    """True when *text* is short plain text a reference may show (no element, no line break)."""
    return bool(text and text.strip()) and len(text) <= MAX_CHARS and not _NOT_PLAIN.search(text)


@dataclass
class Pool:
    """The trusted translations of a project a run may show as nearby texts.

    *doubtful* is asked once per candidate value, lazily, before it is first
    shown: True keeps it out (a warning from the checks). Lazy because
    checking every value of a large project at plan time would cost more
    than the whole plan; only the few chosen neighbors are checked.
    """

    doubtful: Callable[[str, str, str, str], bool] | None = None
    # Key order of each resource (its English file order), so "nearby" means close in the file.
    _order: dict[str, dict[str, int]] = field(default_factory=dict)
    # Keys per (resource name, screen prefix), in file order.
    _members: dict[tuple[str, str], list[str]] = field(default_factory=dict)
    # Keys per resource in file order, built when a second try first looks past its own screen.
    _in_order: dict[str, list[str]] = field(default_factory=dict)
    # English per (resource name, key).
    _english: dict[tuple[str, str], str] = field(default_factory=dict)
    # Trusted translation per (resource name, locale, key).
    _good: dict[tuple[str, str, str], str] = field(default_factory=dict)
    # Values already judged by *doubtful*: True when kept out.
    _judged: dict[tuple[str, str, str], bool] = field(default_factory=dict)
    # Values written in this run: already passed every check of the ladder and the write path.
    _fresh: set[tuple[str, str, str]] = field(default_factory=set)

    def add_key(self, resource_name: str, key: str, english: str) -> None:
        """Record a key of the English file, in file order (the first sighting fixes its place)."""
        order = self._order.setdefault(resource_name, {})
        # One place per key, whatever locale's row named it first.
        if key in order:
            return
        order[key] = len(order)
        self._in_order.pop(resource_name, None)
        self._english[(resource_name, key)] = english
        prefix = screen_prefix(key)
        # A key with no screen prefix is never anyone's neighbor.
        if prefix is not None:
            self._members.setdefault((resource_name, prefix), []).append(key)

    def offer(self, resource_name: str, locale: str, key: str, value: str | None, *, fresh: bool = False) -> None:
        """Keep *value* as the trusted translation of the key when it may be shown (module doc rules).

        *fresh* marks a value written in this run: it passed every check
        already, so it is not judged again.
        """
        english = self._english.get((resource_name, key))
        slot = (resource_name, locale, key)
        # Not plain text, or a copy of the English: never a reference; an older trusted value goes too.
        if english is None or not plain(english) or not plain(value) or value.strip() == english.strip():
            self._good.pop(slot, None)
            return
        self._good[slot] = value
        self._judged.pop(slot, None)
        if fresh:
            self._fresh.add(slot)
        else:
            self._fresh.discard(slot)

    def references(self, resource_name: str, key: str, locale: str, *, wide: bool = False) -> tuple[Reference, ...]:
        """Up to ``MAX_REFERENCES`` (English, translation) pairs of the key's screen, nearest in the file first.

        *wide* (a second try, ``second_tries``) allows ``WIDE_REFERENCES`` pairs and fills the places the
        screen leaves free with the nearest texts of the same file, so a lone text gets context too.
        """
        prefix = screen_prefix(key)
        order = self._order.get(resource_name, {})
        # No screen, or a key the English file does not hold: sent alone, as before.
        if key not in order or (prefix is None and not wide):
            return ()
        here = order[key]
        members = self._members.get((resource_name, prefix), [])
        # Nearest first; at equal distance the earlier text first, so the choice is stable.
        ranked = sorted((k for k in members if k != key), key=lambda k: (abs(order[k] - here), order[k]))
        # The screen's own texts stay first; the file's nearest others follow (bounded, so a large file costs little).
        if wide:
            if resource_name not in self._in_order:
                self._in_order[resource_name] = sorted(order, key=order.__getitem__)
            near = self._in_order[resource_name][max(0, here - WIDE_WINDOW):here + WIDE_WINDOW + 1]
            screen = {key, *ranked}
            ranked += sorted((k for k in near if k not in screen), key=lambda k: (abs(order[k] - here), order[k]))
        most = WIDE_REFERENCES if wide else MAX_REFERENCES
        out: list[Reference] = []
        total = 0
        for other in ranked:
            if len(out) >= most:
                break
            value = self._good.get((resource_name, locale, other))
            if value is None or not self._trusted(resource_name, locale, other, value):
                continue
            english = self._english[(resource_name, other)]
            size = len(english) + len(value)
            # The total bound: a pair that would pass it is skipped, a shorter one further away may still fit.
            if total + size > MAX_TOTAL_CHARS:
                continue
            out.append((english, value))
            total += size
        return tuple(out)

    def _trusted(self, resource_name: str, locale: str, key: str, value: str) -> bool:
        """False when the checks warn about the value (doubtful); judged once per value."""
        slot = (resource_name, locale, key)
        # A value this run wrote passed the ladder and the write path; nothing to judge.
        if self.doubtful is None or slot in self._fresh:
            return True
        if slot not in self._judged:
            self._judged[slot] = bool(self.doubtful(resource_name, locale, key, value))
        return not self._judged[slot]


def from_rows(rows: Iterable, *, known_bad: Callable[[object], Iterable[str]] | None = None,
              parked: Iterable[tuple[str, str, str]] = (),
              doubtful: Callable[[str, str, str, str], bool] | None = None) -> Pool:
    """A pool from C12 level rows (``hub.audit.levels.Row``).

    *known_bad* gives the rejected values of a row's string id; *parked* the
    ``(resource path, key, locale)`` of parked strings. A row is offered only
    when its level is usable, no hard check fails, its English is not newer
    than its translation, its value is not known bad and it is not parked.
    """
    rows = list(rows)
    pool = Pool(doubtful=doubtful)
    parked = set(parked)
    # Keys first, in row order (the adapters read the English file in order), so distances are file distances.
    for row in rows:
        pool.add_key(row.resource_name, row.key, row.english)
    for row in rows:
        # Unfinished, failing or stale translations are never shown as the way to say something.
        if row.value is None or row.level not in USABLE_LEVELS or row.findings or row.source_changed:
            continue
        # A string that is parked is in question; its stored value is not a model to follow.
        if (row.resource, row.key, row.locale) in parked:
            continue
        # A value a reviewer rejected must never be shown as an example.
        if known_bad is not None and row.value in set(known_bad(row.sid)):
            continue
        pool.offer(row.resource_name, row.locale, row.key, row.value)
    return pool
