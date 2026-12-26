"""Regional varieties of every language (WS27): defaults, base choice and which tags the engines skip.

A project lists a bare language (``pt``) plus region tags (``pt-PT``). The
bare catalog is written in the language's *base* variety (``pt-BR`` unless
the project picks another); a region tag in the base's script is then
derived from the base instead of translated. This module decides, per
resource, what each listed tag is:

* ``variety_made``: derived from the base (rules, glossary, optional adapt);
* ``same_as_base``: the region tag equal to the base (``pt-BR`` when the
  base is ``pt-BR``): never translated, it would duplicate the bare catalog;
* ``script_variety``: a tag written in another script than the base
  (``zh-TW`` against ``zh-CN``): always translated by the engines (owner
  decision D1), vocabulary rules only;
* ``None``: an ordinary engine target (no bare tag in that resource, a
  region with no known variety, or another language).

The defaults (base per language, known varieties) live in
``varieties.json`` beside this file, the one place they are written. The
module reads a parsed :class:`hub.project_config.ProjectConfig` duck-typed
and does not import the schema, so the schema can import it for validation
without an import cycle.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from hub.adapters import base as _adapter_base
from hub.locale_tags import fold, is_traditional_chinese, language_of, region_of

DATA_PATH = Path(__file__).with_name("varieties.json")
SCHEMA = "varieties.v1"

# What a listed tag is in one resource (module docstring).
VARIETY_MADE = "variety_made"
SAME_AS_BASE = "same_as_base"
SCRIPT_VARIETY = "script_variety"

# How a region file is filled (Design 7): every text (``full``) or only the texts that differ
# from the base (``base``: the app falls back to the base language for a missing text). The
# words live in hub.adapters.base, beside each adapter's ``variety_fallback_default``.
FALLBACK_FULL = _adapter_base.VARIETY_FALLBACK_FULL
FALLBACK_BASE = _adapter_base.VARIETY_FALLBACK_BASE
FALLBACKS = (FALLBACK_FULL, FALLBACK_BASE)

# English is the source language: its varieties follow WS24 (no bare tag in ``locales``).
ENGLISH = "en"


class VarietiesDataError(ValueError):
    """``varieties.json`` is damaged; nothing can be decided without it."""


@dataclass(frozen=True)
class Language:
    """One language row of ``varieties.json``: its default base and every known variety, canonical spelling."""

    code: str
    default_base: str
    varieties: tuple[str, ...]
    # The variety names the old projconf picker offered for the bare tag (moved here from
    # ``projconf.VARIETIES`` in task 12, so the table is the one place); empty for English.
    offered_names: tuple[str, ...] = ()

    def canonical(self, tag: str) -> str | None:
        """The table's spelling of *tag* (``pt_pt`` -> ``pt-PT``) when it is a known variety, else None."""
        want = fold(tag)
        return next((v for v in self.varieties if fold(v) == want), None)

    def allowed_bases(self) -> tuple[str, ...]:
        """Varieties written in the bare tag's own script, the only ones a base may be.

        The script check judges the bare catalog by the bare tag
        (``is_traditional_chinese("zh")`` is False), so a Traditional base
        would fail that check on every bare value (Design 1). Only Chinese
        has varieties in two scripts today; for the rest every variety is
        allowed.
        """
        bare_traditional = is_traditional_chinese(self.code)
        return tuple(v for v in self.varieties if is_traditional_chinese(v) == bare_traditional)


def display_name(tag: str) -> str | None:
    """The screen name ``varieties.json`` gives *tag* (the rule-made English tags, which no prompt table names)."""
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    row = (data.get("languages") or {}).get(language_of(tag)) or {}
    return next((name for known, name in (row.get("display_names") or {}).items() if fold(known) == fold(tag)), None)


@lru_cache(maxsize=1)
def table() -> Mapping[str, Language]:
    """Every language of ``varieties.json``, by lower-case language code; read once per process."""
    try:
        data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise VarietiesDataError(f"cannot read {DATA_PATH.name}: {exc}") from exc
    # A different schema may mean different field meanings: refuse rather than guess.
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise VarietiesDataError(f"{DATA_PATH.name}: schema must be {SCHEMA!r}")
    out: dict[str, Language] = {}
    for code, row in (data.get("languages") or {}).items():
        # Each row is checked here so a typo in the data fails loudly, not as a silent default.
        if not isinstance(row, dict) or not isinstance(row.get("varieties"), list):
            raise VarietiesDataError(f"{DATA_PATH.name}: languages.{code} needs a varieties list")
        varieties = tuple(row["varieties"])
        base = row.get("default_base")
        if base not in varieties or any(language_of(v) != code for v in varieties):
            raise VarietiesDataError(f"{DATA_PATH.name}: languages.{code} has a bad default_base or variety")
        names = row.get("offered_names", [])
        # Names are prompt text: a list of non-empty strings, or the row is refused (no silent default).
        if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
            raise VarietiesDataError(f"{DATA_PATH.name}: languages.{code}.offered_names must list names")
        out[code] = Language(code, base, varieties, tuple(names))
    return out


def language(code: str) -> Language | None:
    """The row of language *code* (any case), or None when the language has no varieties."""
    return table().get(fold(code))


def known_variety(tag: str) -> tuple[Language, str] | None:
    """``(language row, canonical tag)`` when *tag* folds to a variety in the table, else None."""
    row = language(language_of(tag))
    canonical = row.canonical(tag) if row else None
    return (row, canonical) if canonical else None


def all_variety_tags(include_english: bool = False) -> tuple[str, ...]:
    """Every variety tag in the table; English's only when asked (they are not engine targets)."""
    return tuple(v for code, row in table().items() if include_english or code != ENGLISH
                 for v in row.varieties)


def _is_bare(tag: str) -> bool:
    """True for a tag that is only a language subtag (``pt``, ``PT``)."""
    return fold(tag) == language_of(tag)


def file_tag_bases(resources: Iterable) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """Bases fixed by file names: ``{language: (variety tag, resource name)}`` plus conflict problems.

    A bare tag whose ``file_tags`` entry names a region (``file_tags: {pt:
    pt_BR}``) means the bare catalog *is* that variety on disk, so the file
    name fixes the base (Design 1). Two resources naming different regions
    for one bare tag cannot share one base: each such pair is a problem
    naming both. Regions that are not known varieties (``pt_AO``) fix nothing.
    """
    found: dict[str, tuple[str, str]] = {}
    problems: list[str] = []
    for res in resources:
        tags = res.cfg.get("file_tags") or {}
        # A malformed file_tags is the adapter's error to report; nothing to read here.
        if not isinstance(tags, Mapping):
            continue
        for hub_tag in res.locales:
            file_tag = tags.get(hub_tag)
            # Only a bare tag written to a region-named file fixes a base.
            if not _is_bare(hub_tag) or not isinstance(file_tag, str) or region_of(file_tag) is None:
                continue
            known = known_variety(file_tag)
            if known is None or known[0].code == ENGLISH:
                continue
            lang, variety = known[0].code, known[1]
            earlier = found.get(lang)
            # One base per language per project: a second region for the same bare tag is refused.
            if earlier and earlier[0] != variety:
                problems.append(f"resources.{res.name}.file_tags.{hub_tag}: names {variety}, but resource "
                                f"{earlier[1]!r} names {earlier[0]} for the same {lang}; one base per language, "
                                f"so give both files the same region")
                continue
            found.setdefault(lang, (variety, res.name))
    return found, problems


def base_for(config, code: str) -> str | None:
    """The base variety of language *code* in *config*; None when the language has no varieties.

    Order: the project's ``varieties.<code>.base``, then the region a file
    name fixes (:func:`file_tag_bases`), then the default from
    ``varieties.json``. English's base is always its source (``en-US``).
    """
    row = language(code)
    if row is None:
        return None
    settings = getattr(config, "varieties", {}).get(row.code)
    # An explicit pick wins; the schema already refused one that disagrees with a file name.
    if settings is not None and settings.base:
        return settings.base
    fixed, _problems = file_tag_bases(config.resources)
    if row.code in fixed:
        return fixed[row.code][0]
    return row.default_base


def enabled(config, code: str) -> bool:
    """False when the project handed language *code*'s region tags back to the engines."""
    row = language(code)
    if row is None:
        return False
    # English keeps its WS24 switch; varieties.en is read into english_variants by the schema.
    if row.code == ENGLISH:
        return bool(config.english_variants.enabled)
    settings = getattr(config, "varieties", {}).get(row.code)
    return True if settings is None else bool(settings.enabled)


def active(config, code: str) -> bool:
    """True when WS27 derivation, stamping, engine skip and base prompt names are on for *code*.

    Activation gate (kept by task 9): nothing changes for a project until it
    writes a ``varieties.<lang>`` block with an explicit ``base`` (the
    owner's own statement of what the bare catalog is), and the language is
    not handed back to the engines (``enabled: false``). Every WS27 behavior
    reads this one switch, so the engines skip base-covered tags
    (:func:`engine_skip_pairs`), prompts name the base (:func:`prompt_name`)
    and ``variants`` derives and adopts for exactly the same languages: the
    engines and ``variants`` never take turns on one text. English never
    takes this path (WS24 keeps it).
    """
    row = language(code)
    # Languages without varieties, and English (WS24), are never derived here.
    if row is None or row.code == ENGLISH:
        return False
    settings = getattr(config, "varieties", {}).get(row.code)
    # No block, or a block without an explicit base: the default is not yet the owner's statement.
    if settings is None or not settings.base:
        return False
    return bool(settings.enabled)


def bare_tag(resource, code: str) -> str | None:
    """The bare tag of language *code* as *resource* lists it (``pt``, ``PT``), or None when absent."""
    return next((t for t in resource.locales if _is_bare(t) and language_of(t) == fold(code)), None)


def classify(config, resource, tag: str) -> str | None:
    """What *tag* is in *resource* (module docstring kinds), ignoring the ``enabled`` switch.

    Decided per resource: a region tag is base-covered only when the same
    resource also lists the bare tag (Design 1), so a resource with
    ``pt-PT`` and no ``pt`` keeps engine translation for it.
    """
    code = language_of(tag)
    row = language(code)
    # Bare tags, languages without varieties and English (WS24 path) are never classified here.
    if row is None or row.code == ENGLISH or _is_bare(tag):
        return None
    # Without its bare tag in this resource a region tag is an ordinary engine target.
    if not any(_is_bare(t) and language_of(t) == code for t in resource.locales):
        return None
    base = base_for(config, code)
    # Another script than the base: translated by the engines (D1), even for unknown spellings (zh-Hant).
    if is_traditional_chinese(tag) != is_traditional_chinese(base):
        return SCRIPT_VARIETY
    canonical = row.canonical(tag)
    # A region with no variety of its own (pt-AO) stays an engine target.
    if canonical is None:
        return None
    return SAME_AS_BASE if canonical == base else VARIETY_MADE


def _english_rule_tags(config, resource) -> list[str]:
    """The WS24 rule-made English tags of *resource*, when English variants are on."""
    # Imported here: english.py loads its rule file and span parser, which the schema's import of
    # this module does not need.
    from hub.variants import english  # noqa: PLC0415

    if not config.english_variants.enabled:
        return []
    return [t for t in resource.locales if english.is_rule_locale(t)]


def derived_locales(config) -> tuple[tuple[str, str], ...]:
    """Every base-covered ``(resource name, tag)`` pair: the tags the engines must skip.

    Base-covered is variety-made plus same-as-base, of languages not handed
    back to the engines (``enabled: false``), plus WS24's rule-made English
    tags. Script-variety tags are never in it, so the engines always
    translate zh-TW and zh-HK (D1). Config order, resource by resource.
    """
    out: list[tuple[str, str]] = []
    for res in config.resources:
        for tag in _english_rule_tags(config, res):
            out.append((res.name, tag))
        for tag in res.locales:
            kind = classify(config, res, tag)
            # Only the two base-covered kinds, and only for a language still made from its base.
            if kind in (VARIETY_MADE, SAME_AS_BASE) and enabled(config, language_of(tag)):
                out.append((res.name, tag))
    return tuple(out)


def engine_skip_pairs(config) -> tuple[tuple[str, str], ...]:
    """The ``(resource name, tag)`` pairs the engines skip for WS27 (task 9; Design 3).

    :func:`derived_locales` without the English tags (callers keep passing
    WS24's own list as before) and only for :func:`active` languages: a
    project without a ``varieties.<lang>`` block with an explicit ``base``
    keeps engine translation for every region tag, exactly as before WS27.
    Script-variety tags (``zh-TW``, ``zh-HK``) are never in it (D1). Without
    this skip a key that ``variants`` pruned from an "only differences" file
    (level ``missing``) would be translated again by the next run.
    """
    out: list[tuple[str, str]] = []
    for res in config.resources:
        for tag in res.locales:
            kind = classify(config, res, tag)
            # Base-covered kinds of a language whose varieties are switched on, nothing else.
            if kind in (VARIETY_MADE, SAME_AS_BASE) and active(config, language_of(tag)):
                out.append((res.name, tag))
    return tuple(out)


def prompt_name(config, locale: str) -> str | None:
    """The language name a prompt uses for *locale* (task 9; Design 3), or None for the hub's table.

    The bare tag of an :func:`active` language is always asked for its base
    variety by name ("Brazilian Portuguese"), so the engines write exactly
    the variety ``commit_value`` stamps; a ``language_names`` entry on that
    bare tag is ignored (an old variety pick such as "European Portuguese
    and Canadian French" would ask one catalog for two varieties). Every
    other tag keeps the project's ``language_names`` entry, as before.
    """
    code = language_of(locale)
    # Only a bare tag of a switched-on language changes; region tags and other languages keep their names.
    if _is_bare(locale) and active(config, code):
        # Imported here: the prompt tables are not needed by the schema's import of this module.
        from hub.prompts import languages as _languages  # noqa: PLC0415

        base = base_for(config, code)
        # A base with no row in the name table (none today) falls back to the project's name.
        if base in _languages.ENGLISH_NAMES:
            return _languages.ENGLISH_NAMES[base]
    return config.language_name(locale)


# ---- written-in variety of existing bare values (Design 6b) -------------------------------------

# Detection results (Design 6b). ``other:<tag>`` is OTHER_PREFIX plus the variety the evidence names.
WRITTEN_MATCH = "match"
WRITTEN_MIXED = "mixed"
WRITTEN_NONE = "none"
OTHER_PREFIX = "other:"
# Where the evidence came from, for projconf show and the screen's evidence line.
SOURCE_NAME = "language_names"
SOURCE_MARKERS = "markers"
SOURCE_SCRIPT = "script"
# Script names projconf's old variety ticks wrote for Chinese (hub.prompts.languages rows ``zh`` and
# ``zh-Hant``): they name a script, and these are the varieties they meant.
_SCRIPT_NAME_TAGS: Mapping[str, str] = {"zh": "zh-CN", "zh-Hant": "zh-TW"}
# How projconf joined two ticked varieties into one prompt name (" and "): a mixed catalog.
_NAME_JOIN = " and "


@dataclass(frozen=True)
class WrittenIn:
    """What the bare catalog's unstamped values look written in (Design 6b), read only.

    Fields:
        result: ``match``, ``other:<tag>``, ``mixed`` or ``none``.
        evidence: per variety tag, how many marker words (or values, for
            Chinese script) point at it.
        source: ``language_names``, ``markers``, ``script`` or None (no evidence).
        name: the ``language_names`` entry that decided it, when one did.
    """

    result: str
    evidence: Mapping[str, int]
    source: str | None = None
    name: str | None = None

    @property
    def other(self) -> str | None:
        """The variety an ``other:<tag>`` result names, else None."""
        return self.result[len(OTHER_PREFIX):] if self.result.startswith(OTHER_PREFIX) else None


def _name_tags(row: Language) -> dict[str, str]:
    """Lower-case English prompt name -> variety tag, for the names a ``language_names`` entry may hold."""
    # Imported here: the prompt tables are not needed by the schema's import of this module.
    from hub.prompts.languages import ENGLISH_NAMES  # noqa: PLC0415

    out = {ENGLISH_NAMES[v].lower(): v for v in row.varieties if v in ENGLISH_NAMES}
    for script_row, tag in _SCRIPT_NAME_TAGS.items():
        # Only the language's own script rows (Chinese) name one of its varieties.
        if tag in row.varieties and script_row in ENGLISH_NAMES:
            out.setdefault(ENGLISH_NAMES[script_row].lower(), tag)
    return out


def _decide(base: str, evidence: Mapping[str, int], source: str) -> WrittenIn:
    """``match`` / ``other`` / ``mixed`` / ``none`` from per-variety counts (Design 6b)."""
    hits = {tag: n for tag, n in evidence.items() if n > 0}
    # No marker at all: no evidence either way.
    if not hits:
        return WrittenIn(WRITTEN_NONE, dict(evidence), None)
    others = {tag: n for tag, n in hits.items() if tag != base}
    # Evidence for the base and none against it.
    if not others:
        return WrittenIn(WRITTEN_MATCH, dict(evidence), source)
    # Evidence for the base and for another variety: the user must say which.
    if base in hits:
        return WrittenIn(WRITTEN_MIXED, dict(evidence), source)
    # Only other varieties: the strongest one (ties keep table order, max() returns the first).
    strongest = max(others, key=lambda tag: others[tag])
    return WrittenIn(OTHER_PREFIX + strongest, dict(evidence), source)


def _marker_words(code: str, base: str) -> dict[str, frozenset[str]]:
    """Lower-case marker word -> the varieties it marks, from the language's own rule table (one place).

    A word is evidence only when it cannot also be the base's word: a word
    shared by the base and another variety, a stop-listed word, and the
    target side of a one-direction pair (es-419 "archivo" is also es-ES
    "archivo" = archive) are left out.
    """
    from . import rules as _rules  # noqa: PLC0415 - the rule loader, needed only for detection

    try:
        table_rules = _rules.load_language_rules(code)
    except (KeyError, _rules.RulesError):
        # No usable table: no marker words, so detection says "none".
        return {}
    owners: dict[str, set[str]] = {}
    for pair in table_rules.pairs:
        for tag, word in pair.words.items():
            # A one-direction pair's other side also exists in the only_from variety: not a marker.
            if pair.only_from and tag not in pair.only_from:
                continue
            owners.setdefault(word.lower(), set()).add(tag)
    out: dict[str, frozenset[str]] = {}
    for word, tags in owners.items():
        # Ambiguous words (stop list) and words the base shares with another variety say nothing.
        if word in table_rules.stoplist or (base in tags and len(tags) > 1):
            continue
        out[word] = frozenset(tags)
    return out


def _unstamped_bare_values(project, code: str) -> list[str]:
    """Every bare-catalog value of language *code* whose newest provenance record has no ``variety``."""
    from hub import adapters  # noqa: PLC0415
    from hub.memory import provenance as prov  # noqa: PLC0415

    values: list[str] = []
    seen_locales: dict[str, dict] = {}
    for res in project.config.resources:
        bare = bare_tag(res, code)
        # A resource without the bare tag has no bare catalog of this language.
        if bare is None:
            continue
        if bare not in seen_locales:
            seen_locales[bare] = prov.latest_by_key(project.root, bare)
        newest = seen_locales[bare]
        adapter = adapters.get(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        sources = [r for r in refs if r.is_source]
        for ref in refs:
            # Only the bare tag's own files.
            if ref.is_source or ref.locale != bare:
                continue
            for source in sources:
                try:
                    entries = adapter.read(project.root, ref, source)
                except _adapter_base.AdapterError:
                    # A missing or unreadable file holds no evidence.
                    continue
                for entry in entries:
                    rec = newest.get((ref.path, entry.key))
                    # Stamped values say their own variety; only unstamped ones need detection.
                    if entry.value is not None and (rec is None or "variety" not in rec):
                        values.append(entry.value)
    return values


def detect_written_in(project, code: str) -> WrittenIn:
    """Which variety the bare catalog's unstamped values look written in (Design 6b); read only, no model.

    Order: the bare tag's ``language_names`` entry when it names exactly
    one variety (an " and " join is ``mixed``); for Chinese the share of
    Simplified-only against Traditional-only characters; otherwise marker
    words from the language's rule table, whole words, stop list applied.
    """
    row = language(code)
    # English is the source and never has a written-in variety; unknown languages have none.
    if row is None or row.code == ENGLISH:
        return WrittenIn(WRITTEN_NONE, {})
    base = base_for(project.config, row.code)
    name = next((n for t, n in project.config.language_names.items() if fold(t) == row.code), None)
    if name:
        names = _name_tags(row)
        # Two joined names: the old ticks asked one catalog to be two varieties at once.
        if _NAME_JOIN in name and all(p.strip().lower() in names for p in name.split(_NAME_JOIN)):
            tags = [names[p.strip().lower()] for p in name.split(_NAME_JOIN)]
            return WrittenIn(WRITTEN_MIXED, {t: 1 for t in tags}, SOURCE_NAME, name)
        tag = names.get(name.strip().lower())
        # A name that is one known variety decides it; a hand-written name falls through to the text.
        if tag is not None:
            return WrittenIn(WRITTEN_MATCH if tag == base else OTHER_PREFIX + tag, {tag: 1}, SOURCE_NAME, name)
    values = _unstamped_bare_values(project, row.code)
    if row.code == "zh":
        from hub.validate.script import is_simplified_only, is_traditional_only  # noqa: PLC0415

        simplified = sum(1 for v in values if any(is_simplified_only(c) for c in v))
        traditional = sum(1 for v in values if any(is_traditional_only(c) for c in v))
        # zh's base is always zh-CN (Design 1); Traditional text is the zh-TW family.
        return _decide(base, {"zh-CN": simplified, "zh-TW": traditional}, SOURCE_SCRIPT)
    markers = _marker_words(row.code, base)
    counts = {tag: 0 for tag in row.varieties}
    # No marker words: every count stays 0 and the result is "none".
    if markers:
        pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(markers, key=len, reverse=True))
                             + r")(?!\w)", re.IGNORECASE)
        for value in values:
            for hit in pattern.finditer(value):
                for tag in markers.get(hit.group(0).lower(), ()):
                    counts[tag] += 1
    return _decide(base, counts, SOURCE_MARKERS)


def written_in(config, code: str, detection: WrittenIn) -> str | None:
    """The variety unstamped bare values count as written in, or None when the user must say (Design 6b).

    The project's ``written_in`` wins. Without it, ``match`` and ``none``
    default to the base (``none`` is the one assumption left: no regional
    words found); ``other`` and ``mixed`` have no default, so those values
    are not current until the user picks.
    """
    row = language(code)
    if row is None:
        return None
    settings = getattr(config, "varieties", {}).get(row.code)
    # An explicit choice is the user's word; detection only fills its absence.
    if settings is not None and settings.written_in:
        return settings.written_in
    if detection.result in (WRITTEN_MATCH, WRITTEN_NONE):
        return base_for(config, row.code)
    return None


def variety_fallback(resource) -> str:
    """How *resource*'s region files are filled: its own ``variety_fallback``, else its adapter's default.

    Every adapter defaults to ``full`` (Design 7): no format's runtime
    fallback to the base language is proven in code, and a full file is
    correct in every format.
    """
    own = getattr(resource, "variety_fallback", None)
    if own:
        return own
    # Imported here so this module stays importable by the schema without loading every adapter.
    from hub import adapters  # noqa: PLC0415

    # Every adapter carries the attribute (pinned by test_adapters_protocol); read it directly.
    return adapters.get(resource.adapter).variety_fallback_default


def base_covers_missing(config, resource, tag: str) -> bool:
    """True when a text missing from *tag*'s file in *resource* is not a gap (WS27 task 11; Design 11).

    An "only differences" region file (``variety_fallback: base``) of an
    active language holds only the texts that differ from the base; the
    app shows the base for the rest. A missing text there is covered when
    the base has a value, and a missing base value is counted once, on the
    bare tag; so coverage and Issues never count it on the region tag. In a
    full file a missing text stays missing.
    """
    code = language_of(tag)
    # Same gate as every other WS27 behavior: nothing changes without an explicit base.
    if not active(config, code):
        return False
    if classify(config, resource, tag) not in (VARIETY_MADE, SAME_AS_BASE):
        return False
    return variety_fallback(resource) == FALLBACK_BASE
