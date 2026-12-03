"""Schema of ``.saropa-translate/config.yaml`` (hub plan section 11; WS07 tasks 1 and 3).

File format: JSON for now. PyYAML is a new dependency that needs the
owner's permission (WS07 task 1); JSON is valid YAML, so the same file keeps
working once a YAML reader is approved. ``config.yaml`` is looked up first,
then ``config.json``.

Fields (``schema`` and ``resources`` are required)::

    {"schema": "project-config.v1",
     "name": "saropa_kykto",                 # default: the registry name or folder name
     "locales": ["de", "fr"],                # targets for every resource
     "resources": [{"name": "app", "adapter": "arb",
                    "source": "lib/l10n/app_en.arb", "pattern": "lib/l10n/app_{file_tag}.arb",
                    "locales": ["de"],       # optional: narrows the project list
                    "profile": "arb"}],      # optional: WS02 span profile override
     "parity_exceptions": [{"key": "plural_*", "resource": "app",
                            "approved_on": "2026-11-01", "reason": "..."}],
     "identical_allowed": [{"key": "brand_name", "locales": ["de"]}],
     "dnt_terms": ["Saropa"],
     "english_only": [{"key": "demo.*"}],      # stays English; the missing-key gate skips it
     "register": "informal",                 # or a list of rules, below
     "language_names": {"pt": "Brazilian Portuguese"},      # optional
     "english_variants": {"keep_us_keys": ["brand_*"],      # optional (WS24)
                          "protected_phrases": ["Labor Day"],
                          "enabled": true}}

Why the rules:

* ``parity_exceptions`` need an ``approved_on`` date: allowed span
  differences come from config the owner approved, never from heuristics
  (hub plan 3.8), and the date says when.
* ``english_only`` lists keys that are meant to stay English, so
  ``catalog_check --fail-on-missing`` does not ask for them. It is separate
  from ``identical_allowed``, which is about a value that is present.
* Unknown top-level keys are refused, because a typo (``parity_exception``)
  would silently turn an approved exception off. Keys the hub plan names for
  later phases are accepted unchecked (``RESERVED_KEYS``).
* ``register`` is one text for every string, or a list of
  ``{"value": ..., "locales": [...], "key": "child_*", "resource": ...}``
  entries (all but ``value`` optional; ``key`` as in ``fnmatch``). The last
  matching entry wins, so general entries go first; a string no entry
  matches gets no register line.
* ``language_names`` is the English language name the prompt uses for a
  locale tag (exact tag, any case), where the default does not say which
  variant the project means.
* ``english_variants`` (WS24) tunes the rule-made English locales
  (en-GB, en-AU, en-NZ, en-IE, en-CA): listing one of them in ``locales``
  is enough to get it from rules. ``keep_us_keys`` are key patterns that
  stay US (proper nouns), ``protected_phrases`` are names no rule may
  respell, and ``enabled: false`` hands those locales back to the engines.
* Resource keys besides ``name``, ``adapter``, ``locales`` and ``profile``
  go to the adapter as they are; the adapter (contract C4) validates them.
"""
from __future__ import annotations

import datetime as _dt
import fnmatch
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.project_config._io import JsonFileError, read_object
from hub.spans.profiles import PROFILES as _SPAN_PROFILES

SCHEMA = "project-config.v1"
CONFIG_DIR = ".saropa-translate"
CONFIG_NAMES = ("config.yaml", "config.json")
# Top-level keys this version validates.
KNOWN_KEYS = ("schema", "name", "locales", "resources", "parity_exceptions", "identical_allowed",
              "dnt_terms", "register", "language_names", "english_variants",
              "english_only")
# Keys of the ``english_variants`` object (WS24); others are refused as typos.
ENGLISH_VARIANT_KEYS = ("keep_us_keys", "protected_phrases", "enabled")
# Keys the hub plan names for later phases (sections 8.3 and 11): accepted
# and kept in ``extra`` without checks, so a config written for a later
# phase still loads now.
RESERVED_KEYS = ("corruption", "engines", "placeholder_modes", "plural_rules", "stability",
                 "coverage", "glossary", "context")
# Keys of one entry of the list form of ``register``; others are refused as typos.
REGISTER_RULE_KEYS = ("value", "locales", "key", "resource")
# Resource keys WS07 reads itself; the rest belong to the adapter.
RESOURCE_KEYS = ("name", "adapter", "locales", "profile")
# The languages a screen offers to add (``projconf show``: ``available``), tag to
# English name. Here so a person picks from a list and never types a tag. The
# prompt has its own table (``hub.prompts.languages``): it names scripts for a
# model, these are names for a person.
# One entry per hub.locale_tags.TARGET_LOCALES tag, no more (a test holds them equal). ko-KR is not
# listed: it is Korean with a region, shown as "Korean" through hub.prompts.languages. The WS27
# region varieties (es-419 ... zh-HK) are listed because a project ships them as their own files.
LANGUAGE_NAMES = {
    "ar": "Arabic", "bg": "Bulgarian", "bn": "Bangla", "ca": "Catalan", "cs": "Czech",
    "da": "Danish", "de": "German", "el": "Greek", "es": "Spanish",
    "es-419": "Spanish (Latin America)", "es-ES": "Spanish (Spain)", "es-MX": "Spanish (Mexico)",
    "et": "Estonian", "fa": "Persian", "fi": "Finnish", "fil": "Filipino", "fr": "French",
    "fr-CA": "French (Canada)", "fr-FR": "French (France)", "he": "Hebrew",
    "hi": "Hindi", "hr": "Croatian", "hu": "Hungarian", "id": "Indonesian", "it": "Italian",
    "ja": "Japanese", "ko": "Korean", "lt": "Lithuanian", "lv": "Latvian", "ms": "Malay",
    "nb": "Norwegian Bokmal", "nl": "Dutch", "pl": "Polish", "pt": "Portuguese",
    "pt-BR": "Portuguese (Brazil)", "pt-PT": "Portuguese (Portugal)", "ro": "Romanian", "ru": "Russian", "sk": "Slovak",
    "sl": "Slovenian", "sr": "Serbian", "sv": "Swedish", "sw": "Swahili", "ta": "Tamil",
    "th": "Thai", "tr": "Turkish", "uk": "Ukrainian", "ur": "Urdu", "vi": "Vietnamese",
    "zh": "Chinese", "zh-CN": "Chinese (Simplified, China)",
    "zh-HK": "Chinese (Traditional, Hong Kong)", "zh-TW": "Chinese (Traditional)",
}
# A locale tag as the hub writes it: language, then optional subtags.
LOCALE_TAG = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
# Project and resource names: file stems and C5 identifiers.
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class ConfigError(ValueError):
    """The config cannot be used; ``problems`` lists every reason found.

    Each problem is ``"<where>: <what>"`` with *where* a JSON-path-like
    location (``resources[1].adapter``), never an absolute file path.
    """

    def __init__(self, problems: list[str], label: str = "config") -> None:
        """Keep the full list and build a message that shows all of it."""
        self.problems = list(problems)
        self.label = label
        super().__init__(f"{label}: " + "; ".join(self.problems))


@dataclass(frozen=True)
class Resource:
    """One catalog set of the project.

    ``cfg`` is the mapping handed to the adapter's ``discover``: every key
    of the resource except WS07's own, with ``locales`` filled in.
    """

    name: str
    adapter: str
    locales: tuple[str, ...]
    cfg: Mapping
    profile: str | None = None


@dataclass(frozen=True)
class ParityException:
    """An owner-approved key pattern whose span counts may differ (plan 3.8).

    ``key`` is a shell-style pattern (``fnmatch``, case-sensitive);
    ``resource`` limits it to one resource when set; ``locales`` to some
    locales when not empty.
    """

    key: str
    approved_on: _dt.date
    resource: str | None = None
    locales: tuple[str, ...] = ()
    reason: str = ""

    def matches(self, resource: str, key: str, locale: str) -> bool:
        """True when this exception covers *key* of *resource* in *locale*."""
        # A resource-scoped exception says nothing about other resources.
        if self.resource is not None and self.resource != resource:
            return False
        # A locale-scoped exception says nothing about other locales.
        if self.locales and locale not in self.locales:
            return False
        return fnmatch.fnmatchcase(key, self.key)


@dataclass(frozen=True)
class IdenticalAllowed:
    """A key pattern whose value may equal English (brand names, codes)."""

    key: str
    resource: str | None = None
    locales: tuple[str, ...] = ()

    def matches(self, resource: str, key: str, locale: str) -> bool:
        """Same scoping rules as :meth:`ParityException.matches`."""
        # Resource and locale scope narrow the pattern as for parity exceptions.
        if self.resource is not None and self.resource != resource:
            return False
        if self.locales and locale not in self.locales:
            return False
        return fnmatch.fnmatchcase(key, self.key)


def _fold(tag: str) -> str:
    """A locale tag for comparison: case and ``-``/``_`` do not matter."""
    return tag.replace("_", "-").lower()


@dataclass(frozen=True)
class RegisterRule:
    """One entry of the list form of ``register``; an absent scope matches everything."""

    value: str
    key: str | None = None
    resource: str | None = None
    locales: tuple[str, ...] = ()

    def matches(self, resource: str, key: str, locale: str) -> bool:
        """True when every scope the entry names covers this string."""
        # A resource-scoped entry says nothing about other resources.
        if self.resource is not None and self.resource != resource:
            return False
        # A locale-scoped entry says nothing about other locales.
        if self.locales and _fold(locale) not in (_fold(t) for t in self.locales):
            return False
        return self.key is None or fnmatch.fnmatchcase(key, self.key)


@dataclass(frozen=True)
class EnglishVariants:
    """Settings of the rule-made English locales (WS24).

    ``keep_us_keys`` are shell-style key patterns (``fnmatch``,
    case-sensitive) whose value stays US in every variant;
    ``protected_phrases`` are case-sensitive phrases no rule respells;
    ``enabled`` False means no locale is rule-made.
    """

    keep_us_keys: tuple[str, ...] = ()
    protected_phrases: tuple[str, ...] = ()
    enabled: bool = True

    def keeps_us(self, key: str) -> bool:
        """True when *key* matches a ``keep_us_keys`` pattern."""
        return any(fnmatch.fnmatchcase(key, p) for p in self.keep_us_keys)


@dataclass(frozen=True)
class ProjectConfig:
    """A validated project config."""

    name: str
    locales: tuple[str, ...]
    resources: tuple[Resource, ...]
    parity_exceptions: tuple[ParityException, ...] = ()
    identical_allowed: tuple[IdenticalAllowed, ...] = ()
    dnt_terms: tuple[str, ...] = ()
    register: str | None = None
    extra: Mapping = field(default_factory=dict)
    english_variants: EnglishVariants = field(default_factory=EnglishVariants)
    # List form of ``register``; ``register`` is None when these are used.
    register_rules: tuple[RegisterRule, ...] = ()
    language_names: Mapping[str, str] = field(default_factory=dict)
    # Same entry shape and scoping as identical_allowed (key pattern, resource, locales).
    english_only: tuple[IdenticalAllowed, ...] = ()

    def english_only_ok(self, resource: str, key: str, locale: str) -> bool:
        """True when this key may be absent from the locale file (it stays English on purpose)."""
        return any(i.matches(resource, key, locale) for i in self.english_only)

    def register_for(self, resource: str, key: str, locale: str) -> str | None:
        """The register of one string: the last matching rule, else the plain ``register``."""
        # Reversed: later entries are the more specific overrides.
        for rule in reversed(self.register_rules):
            if rule.matches(resource, key, locale):
                return rule.value
        return self.register

    def language_name(self, locale: str) -> str | None:
        """The project's own name for *locale*, or None to use the hub's table."""
        # Exact tag only: a name for "pt" must not rename "pt-PT".
        return next((n for tag, n in self.language_names.items() if _fold(tag) == _fold(locale)), None)

    def parity_exception(self, resource: str, key: str, locale: str) -> bool:
        """True when an approved exception covers this key (sets ``ValidateContext.parity_exception``)."""
        return any(p.matches(resource, key, locale) for p in self.parity_exceptions)

    def identical_ok(self, resource: str, key: str, locale: str) -> bool:
        """True when this key's value may equal English."""
        return any(i.matches(resource, key, locale) for i in self.identical_allowed)


def config_path(project_root: Path) -> Path | None:
    """The project's config file (first of ``CONFIG_NAMES`` that exists), or None."""
    for name in CONFIG_NAMES:
        path = Path(project_root) / CONFIG_DIR / name
        # First existing name wins; a second file is ignored, not merged.
        if path.is_file():
            return path
    return None


def load(project_root: Path, default_name: str | None = None, *, fallback: Path | None = None) -> ProjectConfig:
    """Read and validate the config of the project at *project_root*.

    *default_name* (the registry name) is used when the file has no
    ``name``; without either, the folder name is used.
    """
    path = config_path(project_root)
    label = f"{CONFIG_DIR}/config"
    # The project's own file wins; without one, the hub-side copy (*fallback*) is read.
    kept_in_hub = path is None and fallback is not None and Path(fallback).is_file()
    if kept_in_hub:
        path = Path(fallback)
    # No config: the project has not been set up for the hub.
    if path is None:
        raise ConfigError([f"no {CONFIG_DIR}/config.yaml or config.json"], label)
    label = f"project_configs/{path.name}" if kept_in_hub else f"{CONFIG_DIR}/{path.name}"
    try:
        data = read_object(path, label=label)
    except JsonFileError as exc:
        raise ConfigError([str(exc).split(": ", 1)[-1]], label) from exc
    assert data is not None  # config_path only returns existing files
    return parse(data, default_name or Path(project_root).resolve().name, label=label)


def parse(data: Mapping, default_name: str, *, label: str = "config") -> ProjectConfig:
    """Validate a parsed config object; raises ConfigError with every problem."""
    problems: list[str] = []
    # Version gate first: a different schema may mean different field meanings.
    if data.get("schema") != SCHEMA:
        problems.append(f"schema: must be {SCHEMA!r}, got {data.get('schema')!r}")
    for key in data:
        # Typos must not silently disable a setting.
        if key not in KNOWN_KEYS and key not in RESERVED_KEYS:
            problems.append(f"{key}: unknown key")
    name = data.get("name", default_name)
    if not isinstance(name, str) or not NAME.match(name):
        problems.append(f"name: must be letters, digits, '_', '.', '-', got {name!r}")
    locales = _locales(data.get("locales", []), "locales", problems)
    resources = _resources(data.get("resources"), locales, problems)
    resource_names = {r.name for r in resources}
    parity = _parity(data.get("parity_exceptions", []), resource_names, problems)
    identical = _identical(data.get("identical_allowed", []), resource_names, problems)
    # Keys the missing-key gate must not ask for; parsed like identical_allowed.
    english_only = _identical(data.get("english_only", []), resource_names, problems, "english_only")
    dnt = _text_list(data.get("dnt_terms", []), "dnt_terms", problems)
    register = data.get("register")
    rules: list[RegisterRule] = []
    # Register is free text for now (formal, informal, ...); the prompt workstream defines values.
    if isinstance(register, list):
        rules = _register_rules(register, resource_names, problems)
        register = None
    elif register is not None and (not isinstance(register, str) or not register.strip()):
        problems.append("register: must be non-empty text or a list of rules")
    names = _language_names(data.get("language_names", {}), problems)
    variants = _english_variants(data.get("english_variants", {}), problems)
    if problems:
        raise ConfigError(problems, label)
    extra = {k: v for k, v in data.items() if k in RESERVED_KEYS}
    return ProjectConfig(name=name, locales=tuple(locales), resources=tuple(resources),
                         parity_exceptions=tuple(parity), identical_allowed=tuple(identical),
                         dnt_terms=tuple(dnt), register=register, extra=extra, english_variants=variants,
                         register_rules=tuple(rules), language_names=names,
                         english_only=tuple(english_only))


def _locales(raw: object, where: str, problems: list[str]) -> list[str]:
    """A list of distinct locale tags; problems are appended, never raised."""
    # A bare string would iterate as letters.
    if not isinstance(raw, list):
        problems.append(f"{where}: must be a list of locale tags")
        return []
    out: list[str] = []
    for i, tag in enumerate(raw):
        if not isinstance(tag, str) or not LOCALE_TAG.match(tag):
            problems.append(f"{where}[{i}]: {tag!r} is not a locale tag such as 'de' or 'pt-BR'")
            continue
        # Case-insensitive: Windows paths fold case, so pt-br and pt-BR are one file there.
        if tag.lower() in (t.lower() for t in out):
            problems.append(f"{where}[{i}]: {tag!r} is listed twice")
            continue
        # English is the source, never a target.
        if tag.lower() == "en":
            problems.append(f"{where}[{i}]: 'en' is the source, not a target locale")
            continue
        out.append(tag)
    return out


def _resources(raw: object, project_locales: list[str], problems: list[str]) -> list[Resource]:
    """Validated resources; each needs a unique name and a known adapter."""
    # A project with nothing to audit is a config mistake.
    if not isinstance(raw, list) or not raw:
        problems.append("resources: must be a non-empty list")
        return []
    out: list[Resource] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        where = f"resources[{i}]"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be an object")
            continue
        name = item.get("name")
        if not isinstance(name, str) or not NAME.match(name):
            problems.append(f"{where}.name: must be letters, digits, '_', '.', '-', got {name!r}")
            name = None
        elif name in seen:
            problems.append(f"{where}.name: {name!r} is used twice")
        else:
            # Recorded even when the rest of the resource is invalid, so a
            # second resource with the same name is still reported.
            seen.add(name)
        adapter = item.get("adapter")
        # Unknown adapters would fail at audit time with a less clear message.
        if adapter not in adapters.NAMES:
            problems.append(f"{where}.adapter: {adapter!r} is not one of {', '.join(adapters.NAMES)}")
        locales = project_locales
        if "locales" in item:
            locales = _locales(item["locales"], f"{where}.locales", problems)
            stray = [t for t in locales if t not in project_locales]
            # A resource may narrow the project's targets, never add to them.
            if stray:
                problems.append(f"{where}.locales: {', '.join(stray)} not in the project locales")
        # No targets: nothing to audit for this resource.
        if not locales:
            problems.append(f"{where}: no target locales (set the project 'locales')")
        profile = item.get("profile")
        if profile is not None and profile not in _SPAN_PROFILES:
            problems.append(f"{where}.profile: {profile!r} is not a span profile")
        # Only a fully valid resource is kept, so later checks see real names.
        if name is None or adapter not in adapters.NAMES:
            continue
        cfg = {k: v for k, v in item.items() if k not in RESOURCE_KEYS}
        cfg["locales"] = list(locales)
        out.append(Resource(name=name, adapter=adapter, locales=tuple(locales), cfg=cfg, profile=profile))
    return out


def _scope(item: dict, where: str, resources: set[str], problems: list[str]) -> tuple[str | None, tuple]:
    """The optional ``resource`` and ``locales`` scope of an exception entry."""
    resource = item.get("resource")
    # A scope naming no resource would never match and hide the mistake.
    if resource is not None and resource not in resources:
        problems.append(f"{where}.resource: {resource!r} is not a resource name")
    locales: list[str] = []
    if "locales" in item:
        locales = _locales(item["locales"], f"{where}.locales", problems)
    return resource, tuple(locales)


def _key_pattern(item: dict, where: str, problems: list[str]) -> str | None:
    """The required ``key`` pattern of an exception entry."""
    key = item.get("key")
    if not isinstance(key, str) or not key:
        problems.append(f"{where}.key: must be a non-empty key or pattern")
        return None
    return key


def _parity(raw: object, resources: set[str], problems: list[str]) -> list[ParityException]:
    """Parity exceptions; each needs an ISO ``approved_on`` date (plan 3.8)."""
    if not isinstance(raw, list):
        problems.append("parity_exceptions: must be a list")
        return []
    out: list[ParityException] = []
    for i, item in enumerate(raw):
        where = f"parity_exceptions[{i}]"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be an object")
            continue
        key = _key_pattern(item, where, problems)
        resource, locales = _scope(item, where, resources, problems)
        approved = _date(item.get("approved_on"), f"{where}.approved_on", problems)
        reason = item.get("reason", "")
        if not isinstance(reason, str):
            problems.append(f"{where}.reason: must be text")
            reason = ""
        # Kept only when complete, so a half-valid exception never applies.
        if key is not None and approved is not None:
            out.append(ParityException(key, approved, resource, locales, reason))
    return out


def _identical(raw: object, resources: set[str], problems: list[str],
               name: str = "identical_allowed") -> list[IdenticalAllowed]:
    """Scoped key patterns of the list *name* (``identical_allowed`` or ``english_only``)."""
    if not isinstance(raw, list):
        problems.append(f"{name}: must be a list")
        return []
    out: list[IdenticalAllowed] = []
    for i, item in enumerate(raw):
        # Problems name the list being read, so the owner edits the right one.
        where = f"{name}[{i}]"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be an object")
            continue
        key = _key_pattern(item, where, problems)
        resource, locales = _scope(item, where, resources, problems)
        # Kept only when the key pattern is valid.
        if key is not None:
            out.append(IdenticalAllowed(key, resource, locales))
    return out


def _date(raw: object, where: str, problems: list[str]) -> _dt.date | None:
    """An ISO ``YYYY-MM-DD`` date, required."""
    # Missing is the case the acceptance test names: no date, no exception.
    if raw is None:
        problems.append(f"{where}: required (the date the owner approved the exception)")
        return None
    if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        problems.append(f"{where}: must be a date written YYYY-MM-DD, got {raw!r}")
        return None
    try:
        return _dt.date.fromisoformat(raw)
    except ValueError:
        problems.append(f"{where}: {raw!r} is not a real date")
        return None


def _text_list(raw: object, where: str, problems: list[str]) -> list[str]:
    """A list of non-empty strings."""
    if not isinstance(raw, list) or not all(isinstance(x, str) and x.strip() for x in raw):
        problems.append(f"{where}: must be a list of non-empty text")
        return []
    return list(raw)


def _register_rules(raw: list, resources: set[str], problems: list[str]) -> list[RegisterRule]:
    """The entries of the list form of ``register``; problems are appended, never raised."""
    # An empty list would read as "no register" while looking configured.
    if not raw:
        problems.append("register: the list of rules is empty")
    out: list[RegisterRule] = []
    for i, item in enumerate(raw):
        where = f"register[{i}]"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be an object")
            continue
        for name in item:
            # A typo (keys, locale) would drop the scope and apply the entry to every string.
            if name not in REGISTER_RULE_KEYS:
                problems.append(f"{where}.{name}: unknown key; one of {', '.join(REGISTER_RULE_KEYS)}")
        value = item.get("value")
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{where}.value: must be non-empty text")
            continue
        key = _key_pattern(item, where, problems) if "key" in item else None
        resource, locales = _scope(item, where, resources, problems)
        # A written but empty scope would silently mean "every locale".
        if item.get("locales") == []:
            problems.append(f"{where}.locales: must name at least one locale")
        out.append(RegisterRule(value, key, resource, locales))
    return out


def _language_names(raw: object, problems: list[str]) -> dict[str, str]:
    """The optional ``language_names`` object: locale tag -> English language name."""
    where = "language_names"
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object of locale tag to language name")
        return {}
    out: dict[str, str] = {}
    seen: set[str] = set()
    for tag, name in raw.items():
        if not LOCALE_TAG.match(tag.replace("_", "-")):
            problems.append(f"{where}: {tag!r} is not a locale tag such as 'de' or 'pt-BR'")
        elif _fold(tag) in seen:
            # Two spellings of one tag: which name applies would depend on order.
            problems.append(f"{where}: {tag!r} is listed twice")
        # One line only: the name goes inside the prompt's first sentence.
        elif not isinstance(name, str) or not name.strip() or "\n" in name or "\r" in name:
            problems.append(f"{where}.{tag}: must be a language name on one line")
        else:
            seen.add(_fold(tag))
            out[tag] = name.strip()
    return out


def _english_variants(raw: object, problems: list[str]) -> EnglishVariants:
    """The optional ``english_variants`` object (WS24); problems are appended, never raised."""
    where = "english_variants"
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object")
        return EnglishVariants()
    for key in raw:
        # A typo (keep_us_key) would silently respell a proper noun.
        if key not in ENGLISH_VARIANT_KEYS:
            problems.append(f"{where}.{key}: unknown key; one of {', '.join(ENGLISH_VARIANT_KEYS)}")
    keep = _text_list(raw.get("keep_us_keys", []), f"{where}.keep_us_keys", problems)
    phrases = _text_list(raw.get("protected_phrases", []), f"{where}.protected_phrases", problems)
    enabled = raw.get("enabled", True)
    # A string "false" would read as true.
    if not isinstance(enabled, bool):
        problems.append(f"{where}.enabled: must be true or false")
        enabled = True
    return EnglishVariants(tuple(keep), tuple(phrases), enabled)
