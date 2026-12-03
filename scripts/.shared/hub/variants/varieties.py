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
        out[code] = Language(code, base, varieties)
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
    """True when WS27 derivation and stamping are on for language *code* in *config*.

    Activation gate (WS27 tasks 7-8, until task 9): the engines do not yet
    skip base-covered tags and do not yet name the base variety in their
    prompts. Deriving region values meanwhile would let ``variants`` and the
    engines fight over the same tag (the engines refill what ``variants``
    prunes), and stamping the default base on bare values would claim a
    variety no prompt asked for. So nothing changes for a project until it
    writes a ``varieties.<lang>`` block with an explicit ``base`` (the owner's
    own statement of what the bare catalog is), and the language is not
    handed back to the engines (``enabled: false``). English never takes this
    path (WS24 keeps it).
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
