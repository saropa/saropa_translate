"""Schema of ``.saropa/translate/config.yaml`` (hub plan section 11; WS07 tasks 1 and 3).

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
                          "enabled": true},
     "varieties": {"pt": {"base": "pt-BR",            # optional (WS27), per language
                          "adapt": false, "enabled": true,
                          "keep_base_keys": ["brand_*"], "protected_phrases": [],
                          "written_in": "pt-BR"}},
     "after_run": [{"name": "Upload translations",         # optional (UI plan 9.6)
                    "command": ["python", "scripts/upload.py"],  # or one command line (text)
                    "irreversible": true,                  # uploads or cannot be undone
                    "note": "...", "exit_codes": {"2": "Lock held"}},
                   {"name": "Check keys", "script": "tools/check_keys.py",  # a project script (18b)
                    "args": ["--strict"], "cwd": "tools", "requires_python": ">=3.10",
                    "when": "check"}],                     # after | before | before_commit | check | manual
     "gates": {"literals": {"include": ["lib/**/*.dart"], "exclude": ["lib/data/"]},   # optional (hub.gates)
               "cdn_urls": {"files": ["scripts/**/*.py", "lib/**/*.dart"],
                            "patterns": ["pub-[0-9a-f]+\\.r2\\.dev"]}},
     "context": {"description": "A contact manager for small teams",   # optional: sent in every
                 "audience": "Office staff, not technical"}}           # translation request
    A resource may also set ``"variety_fallback": "full" | "base"`` (WS27).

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
  matches gets no register line. A regional tag (``es-MX``) also takes the
  entries of its base language (``es``) until an entry names the tag itself.
* ``language_names`` is the English language name the prompt uses for a
  locale tag (exact tag, any case), where the default does not say which
  variant the project means.
* ``english_variants`` (WS24) tunes the rule-made English locales
  (en-GB, en-AU, en-NZ, en-IE, en-CA): listing one of them in ``locales``
  is enough to get it from rules. ``keep_us_keys`` are key patterns that
  stay US (proper nouns), ``protected_phrases`` are names no rule may
  respell, and ``enabled: false`` hands those locales back to the engines.
* ``varieties`` (WS27) sets, per language with regional varieties
  (``hub/variants/varieties.json``), the ``base`` variety the bare tag is
  written in (default from that file; only varieties in the bare tag's own
  script), ``adapt`` (model pass, off by default), ``enabled`` (false hands
  the language's region tags back to the engines), ``keep_base_keys``,
  ``protected_phrases`` and ``written_in`` (the variety of bare values
  written before WS27; not for ``en``). ``varieties.en`` is the same
  setting as ``english_variants`` (``keep_base_keys`` is ``keep_us_keys``),
  so writing both is refused. A bare tag whose ``file_tags`` entry names a
  region fixes that language's base by its file name.
* A resource's ``variety_fallback`` says how its region files are filled:
  ``full`` (every text) or ``base`` (only texts that differ; the app falls
  back to the base language). Absent means the adapter's default, ``full``.
* ``after_run`` (UI plan 9.6) lists the project's own steps after a
  translation run: a unique ``name``, a ``command`` (a list of arguments
  run without a shell, or one command line run by the platform shell), in
  the project folder. ``irreversible`` marks a step that uploads or cannot
  be undone (a manual run then confirms inline); ``note`` is what the step
  card says about it; ``exit_codes`` words the step's own exit codes. The
  file only lists steps: a step never runs until the owner enables it on
  this PC (``hub.after_run.steps``), because a settings file is not proof
  of the owner's consent.
* Project scripts (work item 18b) are steps with ``script`` (a Python file
  inside the project) instead of ``command``, optional ``args`` and
  ``requires_python`` (``>=3.10``); the Python that runs them is chosen on
  this PC, not in the file, because an install folder differs per PC. Any
  step may set ``cwd`` (a folder inside the project) and ``when``:
  ``after`` (default), ``before`` a translation run, ``check``, or
  ``manual`` (on demand only).
* ``gates`` tunes the project gates (``hub.gates``): ``literals`` (``include`` globs of the Dart files to scan,
  ``exclude`` path tokens or globs to skip) and ``cdn_urls`` (``files`` globs and ``patterns``, regular expressions
  matching the public host). Absent keys use each gate's defaults; unknown blocks and keys are refused.
* ``context`` describes the product (``description``) and who uses it
  (``audience``), so every translation request says what the text is for
  instead of "a software product". Both are optional plain text on one line
  (a line break would end the prompt line early); absent keeps the generic
  wording. The screen suggests a description from the project's own files
  (``hub.project_config.describe``) and the person accepts or edits it.
* Resource keys besides ``name``, ``adapter``, ``locales``, ``profile``,
  ``variety_fallback`` and ``locales_fixed`` go to the adapter as they are; the adapter (contract
  C4) validates them.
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
from hub.project_folder import PROJECT_FOLDER, project_folder
from hub.spans.profiles import PROFILES as _SPAN_PROFILES
from hub.variants import varieties as _varieties

SCHEMA = "project-config.v1"
# The hub's folder inside a project; defined once in hub.project_folder.
CONFIG_DIR = PROJECT_FOLDER
CONFIG_NAMES = ("config.yaml", "config.json")
# Top-level keys this version validates.
KNOWN_KEYS = ("schema", "name", "locales", "resources", "parity_exceptions", "identical_allowed",
              "dnt_terms", "register", "language_names", "english_variants",
              "english_only", "varieties", "after_run", "context", "echo_key_patterns", "locale_lists",
              # English texts (not keys) that may stay the same: ``{"universal": [...], "by_locale": {"de": [...]}}``.
              "identical_allowed_values",
              # Where the project gates (hub.gates) look: ``{"literals": {...}, "cdn_urls": {...}}``, see ``GATE_SETTINGS``.
              "gates")
# The blocks of ``gates`` and the keys each takes (all optional lists of text); anything else is refused as a typo.
# ``literals``: ``include`` globs of the Dart files to scan, ``exclude`` path tokens or globs to skip.
# ``cdn_urls``: ``files`` globs to scan and ``patterns`` (regular expressions) that match the public host.
GATE_SETTINGS = {"literals": ("include", "exclude"), "cdn_urls": ("files", "patterns")}
# Keys of the ``identical_allowed_values`` object; others are refused as typos.
IDENTICAL_VALUES_KEYS = ("universal", "by_locale")
# Keys of the ``english_variants`` object (WS24); others are refused as typos.
ENGLISH_VARIANT_KEYS = ("keep_us_keys", "protected_phrases", "enabled")
# Keys of one language's ``varieties`` object (WS27); others are refused as typos.
VARIETY_KEYS = ("base", "adapt", "enabled", "keep_base_keys", "protected_phrases", "written_in")
# Formats of the project files that list its locales (``locale_lists``); each is read and written by
# ``hub.write.locale_register``, the one place that knows them.
LOCALE_LIST_FORMATS = ("py_dict", "dart_locale_list", "android_locale_config", "ios_localizations", "quoted_list")
# Keys of one ``locale_lists`` entry; others are refused as typos.
LOCALE_LIST_KEYS = ("file", "format", "name", "tier")
# The tiers a list entry may have. Not a setting and not advertised: hub.write.locale_detect sets it when a project
# keeps a PRIMARY and a SECONDARY table; an entry whose tier is primary never takes a language the tool adds.
LOCALE_TIERS = ("primary", "secondary")
# Keys of one ``after_run`` step (UI plan 9.6; ``when`` .. ``requires_python`` are the project scripts of
# work item 18b); others are refused as typos.
AFTER_RUN_KEYS = ("name", "command", "irreversible", "note", "exit_codes",
                  "when", "script", "args", "cwd", "requires_python")
# When a project script is offered to run by itself (work item 18b). Every script can also run on demand;
# "manual" means only on demand. "after" is the default, so a step written before 18b keeps its meaning.
STEP_WHEN = ("after", "before", "before_commit", "check", "manual")
# A version requirement such as ">=3.10", "3.12" (that version or newer) or ">=3.10,<3.14".
_PYTHON_SPEC = re.compile(r"\s*(?:(>=|<=|==|!=|>|<)\s*)?\d{1,2}(?:\.\d{1,3}){0,2}\s*")
# Longest step name and note: a name is a card title, a note a few sentences on the card.
_MAX_STEP_NAME = 80
_MAX_STEP_NOTE = 2000
# Keys the hub plan names for later phases (sections 8.3 and 11): accepted
# and kept in ``extra`` without checks, so a config written for a later
# phase still loads now.
# ``context`` left this list once the app description and audience were read (it is in KNOWN_KEYS).
# ``site``: a website's page build; hub.site.config validates it, the schema only carries it in ``extra``.
RESERVED_KEYS = ("corruption", "engines", "placeholder_modes", "plural_rules", "stability",
                 "coverage", "glossary", "site",
                 # The tool's copy only: the removable parts the person removed (projconf ``_mark_removals``).
                 "removed_keys")
# Keys of the ``context`` object (app description and audience); others are refused as typos.
CONTEXT_KEYS = ("description", "audience")
# Longest description and audience: each goes into every request, so a long one costs tokens on every text.
MAX_DESCRIPTION = 500
MAX_AUDIENCE = 200
# Keys of one entry of the list form of ``register``; others are refused as typos.
REGISTER_RULE_KEYS = ("value", "locales", "key", "resource")
# Resource keys WS07 reads itself; the rest belong to the adapter.
# ``variety_fallback`` (WS27) is the hub's, not the adapter's, so it is kept out of ``cfg``.
# ``locales_fixed`` marks a language list chosen for that set alone (a folder of regional files): adding a
# language to the project never appends it to such a set (``projconf add-locales``).
RESOURCE_KEYS = ("name", "adapter", "locales", "profile", "variety_fallback", "locales_fixed")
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
    # WS27: "full" or "base"; None means the adapter's default (hub.variants.varieties.variety_fallback).
    variety_fallback: str | None = None
    # True when the language list belongs to this set alone, so new project languages are not added to it.
    locales_fixed: bool = False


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
class IdenticalValues:
    """English texts (values, not keys) that may stay the same in a language.

    Why a second list beside ``identical_allowed``: a project that was set up with a list of allowed VALUES
    ("OK", "GPS", a brand name) has no key patterns to give. ``universal`` texts are allowed in every
    language; ``by_locale`` texts only in the language named. Compared on the English text with the outer
    whitespace removed, as the project they came from did.
    """

    universal: frozenset[str] = frozenset()
    by_locale: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def allows(self, locale: str, english: str) -> bool:
        """True when *english* may stay the same in *locale* (exact language tag, case and ``-``/``_`` ignored)."""
        text = english.strip()
        # An empty text is never "listed": it would match every blank value.
        if not text:
            return False
        if text in self.universal:
            return True
        wanted = _fold(locale)
        # A text allowed for one language says nothing about another (a regional tag is its own language here).
        return any(text in texts for tag, texts in self.by_locale.items() if _fold(tag) == wanted)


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


def register_rule(rules: tuple[RegisterRule, ...], resource: str, key: str,
                  locale: str) -> tuple[RegisterRule, str] | None:
    """The rule that sets the register of one string, with how it reached *locale*; None when none does.

    The last matching rule wins (later entries are the more specific
    overrides). How: ``own`` (the rule names *locale*), ``base`` (it names the
    base language of a regional *locale*) or ``project`` (no language scope).

    Fix: ``es-MX`` got no tone at all while the project set one for ``es``,
    because a rule matched only its exact tag. A regional tag now inherits
    its base language's rules, but only while no rule names the regional tag
    itself for this string: an override written for the region always wins.
    """
    base = _fold(locale).split("-")[0]
    # Only a regional tag has a base to inherit from; a bare tag is its own base.
    inherit = base != _fold(locale) and not any(r.locales and r.matches(resource, key, locale) for r in rules)
    for rule in reversed(rules):
        if rule.matches(resource, key, locale):
            return rule, ("own" if rule.locales else "project")
        # The base language's rule stands in for the region only when the region has none of its own.
        if inherit and rule.locales and rule.matches(resource, key, base):
            return rule, "base"
    return None


def language_register(rules: tuple[RegisterRule, ...], plain: str | None,
                      locale: str) -> tuple[RegisterRule | None, str]:
    """The rule that sets the tone of *locale* as a whole, and where it comes from.

    Where: ``own``, ``base`` or ``project`` as in :func:`register_rule`, or
    ``project`` with no rule when only the plain *plain* register applies, or
    ``none``. Only rules with no key or resource scope count: those decide the
    tone of every text of the language. Rules for some texts are reported
    apart (``hub.project_config.tones``), so a screen can show them without
    calling them the language's tone.
    """
    wide = tuple(r for r in rules if r.key is None and r.resource is None)
    found = register_rule(wide, "", "", locale)
    # No rule at all: the plain register is the project-wide tone, else there is none.
    if found is None:
        return None, ("project" if plain else "none")
    return found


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
class VarietySettings:
    """One language's ``varieties`` block (WS27), as written; absent values mean the default.

    ``base`` is the canonical variety tag (``pt-BR``) or None for the
    default; ``written_in`` likewise (None: detected, Design 6b).
    """

    language: str
    base: str | None = None
    adapt: bool = False
    enabled: bool = True
    keep_base_keys: tuple[str, ...] = ()
    protected_phrases: tuple[str, ...] = ()
    written_in: str | None = None

    def keeps_base(self, key: str) -> bool:
        """True when *key* matches a ``keep_base_keys`` pattern (the text never differs from the base)."""
        return any(fnmatch.fnmatchcase(key, p) for p in self.keep_base_keys)


@dataclass(frozen=True)
class AfterRunStep:
    """One of the project's own steps after a translation run (UI plan 9.6).

    ``command`` is a tuple of arguments (run without a shell) or one command
    line (run by the platform shell). ``exit_codes`` maps an exit code to the
    step's own words for it. Listing a step here never runs it: the owner
    enables it on this PC first (``hub.after_run.steps``).
    """

    name: str
    # None for a project script (``script`` set): its command is built at run time from the Python chosen on this PC.
    command: str | tuple[str, ...] | None
    irreversible: bool = False
    note: str = ""
    exit_codes: Mapping[int, str] = field(default_factory=dict)
    # Work item 18b: when the step is offered to run by itself (``STEP_WHEN``); every step also runs on demand.
    when: str = "after"
    # A Python file inside the project (relative path), run by the Python chosen on this PC, with ``args``.
    script: str | None = None
    args: tuple[str, ...] = ()
    # The working folder, relative to the project folder; "" is the project folder itself.
    cwd: str = ""
    # The Python version the script needs (``>=3.10``); checked before it runs, with the fix said plainly.
    requires_python: str = ""


@dataclass(frozen=True)
class LocaleListFile:
    """One project file that lists the project's locales and that the tool keeps in step (owner ruling: the hub
    registers a new language there before it writes any translation file for it).

    *format* names how the list is written (``LOCALE_LIST_FORMATS``). *name* is the variable or list the entry
    is in, for the formats that have several (``PRIMARY_LANGUAGES``). *tier* is ``primary`` for a table the tool
    never adds to (the project keeps a separate secondary table); empty or ``secondary`` takes every new language.

    Normally the hub finds these entries itself (``hub.write.locale_detect``); an explicit ``locale_lists`` block
    in the project's settings overrides that. It is optional and not something users are asked to write.
    """

    file: str
    format: str
    name: str = ""
    tier: str = ""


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
    # WS27: the ``varieties`` blocks the project wrote, by lower-case language code. Languages
    # without a block use the defaults (hub.variants.varieties).
    varieties: Mapping[str, VarietySettings] = field(default_factory=dict)
    # UI plan 9.6: the project's own steps after a translation run, in run order.
    after_run: tuple[AfterRunStep, ...] = ()
    # ``context``: what the product is and who uses it, sent in every translation request; "" when not set.
    app_description: str = ""
    app_audience: str = ""
    # ``echo_key_patterns``: full-match key patterns whose English echo is correct in a Latin-script language;
    # None means the hub default (``hub.validate.passthrough.ECHO_KEY_PATTERNS``, the one place it is written).
    echo_key_patterns: tuple[str, ...] | None = None
    # ``locale_lists``: optional explicit override of the project's language list files (normally detected from the
    # project's own files); kept in step by ``hub.write.locale_register``.
    locale_lists: tuple[LocaleListFile, ...] = ()
    # True for an explicit empty ``locale_lists``: the tool keeps no language list in this project and looks for none.
    locale_lists_none: bool = False
    # ``gates``: block name -> key -> the project's own lists (see ``GATE_SETTINGS``); absent blocks use the gate's defaults.
    gates: Mapping[str, Mapping[str, tuple[str, ...]]] = field(default_factory=dict)
    # ``identical_allowed_values``: English texts that may stay the same (by value, where ``identical_allowed`` is by key).
    identical_values: IdenticalValues = field(default_factory=IdenticalValues)

    def english_only_ok(self, resource: str, key: str, locale: str) -> bool:
        """True when this key may be absent from the locale file (it stays English on purpose)."""
        return any(i.matches(resource, key, locale) for i in self.english_only)

    def register_for(self, resource: str, key: str, locale: str) -> str | None:
        """The register of one string: the last matching rule, else the plain ``register``.

        A regional tag (``es-MX``) also takes the rules written for its base
        language (``es``) while no rule names the tag itself for this string.
        """
        rule = register_rule(self.register_rules, resource, key, locale)
        return rule[0].value if rule else self.register

    def language_register(self, locale: str) -> tuple[str | None, str]:
        """The tone of *locale* as a whole and where it comes from (see :func:`language_register`)."""
        found = language_register(self.register_rules, self.register, locale)
        return (found[0].value if found[0] else self.register), found[1]

    def language_name(self, locale: str) -> str | None:
        """The project's own name for *locale*, or None to use the hub's table."""
        # Exact tag only: a name for "pt" must not rename "pt-PT".
        return next((n for tag, n in self.language_names.items() if _fold(tag) == _fold(locale)), None)

    def parity_exception(self, resource: str, key: str, locale: str) -> bool:
        """True when an approved exception covers this key (sets ``ValidateContext.parity_exception``)."""
        return any(p.matches(resource, key, locale) for p in self.parity_exceptions)

    def identical_listed(self, resource: str, key: str, locale: str, english: str | None = None) -> bool:
        """True when an ``identical_allowed`` entry covers this key, or the English *english* is a listed value.

        The value list (``identical_allowed_values``) is asked only when the caller has the English text at hand;
        a caller without it keeps the key-only answer it always had.
        """
        if any(i.matches(resource, key, locale) for i in self.identical_allowed):
            return True
        return english is not None and self.identical_values.allows(locale, english)

    def identical_ok(self, resource: str, key: str, locale: str, english: str | None = None) -> bool:
        """True when this key's value may equal English.

        Either a listed ``identical_allowed`` entry, or an echoed capital-city or landmark name: a key of
        an echo class (``hub.validate.passthrough.ECHO_KEY_PATTERNS``) in a Latin-script language keeps its
        English name (A1). Non-Latin languages never get the echo; the English-shape test is not applied here
        (no English at hand), so the run and the write gate share this one answer by key and language.
        """
        # Imported late: hub.validate pulls in the span parser, which this module must not load at import time.
        from hub.validate.passthrough import ECHO_KEY_PATTERNS, echo_ok  # noqa: PLC0415

        # Fix: the patterns were fixed in shared code (capitalCity...); a project's own list now applies here.
        patterns = self.echo_key_patterns if self.echo_key_patterns is not None else ECHO_KEY_PATTERNS
        return self.identical_listed(resource, key, locale, english) or echo_ok(key, locale, patterns=patterns)


def config_path(project_root: Path) -> Path | None:
    """The project's config file (first of ``CONFIG_NAMES`` that exists), or None."""
    # Moves a folder from the old location first.
    folder = project_folder(project_root)
    for name in CONFIG_NAMES:
        path = folder / name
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
    variety_blocks = _varieties_block(data.get("varieties", {}), resources, problems)
    english = variety_blocks.get(_varieties.ENGLISH)
    if english is not None:
        # varieties.en and english_variants are one setting written two ways; both would conflict.
        if "english_variants" in data:
            problems.append("varieties.en: english_variants is also set; keep one of them")
        # Read as the WS24 setting, so every English-variant reader keeps working unchanged.
        variants = EnglishVariants(english.keep_base_keys, english.protected_phrases, english.enabled)
    after_run = _after_run(data.get("after_run", []), problems)
    description, audience = _context(data.get("context", {}), problems)
    echo_patterns = _echo_patterns(data.get("echo_key_patterns"), problems)
    lists = _locale_lists(data.get("locale_lists", []), problems)
    gate_settings = _gates(data.get("gates", {}), problems)
    values = _identical_values(data.get("identical_allowed_values", {}), problems)
    if problems:
        raise ConfigError(problems, label)
    extra = {k: v for k, v in data.items() if k in RESERVED_KEYS}
    return ProjectConfig(name=name, locales=tuple(locales), resources=tuple(resources),
                         parity_exceptions=tuple(parity), identical_allowed=tuple(identical),
                         dnt_terms=tuple(dnt), register=register, extra=extra, english_variants=variants,
                         register_rules=tuple(rules), language_names=names,
                         english_only=tuple(english_only), varieties=variety_blocks,
                         after_run=tuple(after_run), app_description=description, app_audience=audience,
                         echo_key_patterns=echo_patterns, locale_lists=tuple(lists), locale_lists_none=data.get("locale_lists") == [], identical_values=values,
                         gates=gate_settings)


def _identical_values(raw: object, problems: list[str]) -> IdenticalValues:
    """The optional ``identical_allowed_values``; problems are appended, never raised.

    Strict like the other lists: a typo in ``by_locale`` or a list holding a non-text entry is refused, so a
    mistake never silently allows (or stops allowing) a text.
    """
    where = "identical_allowed_values"
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object")
        return IdenticalValues()
    for key in raw:
        if key not in IDENTICAL_VALUES_KEYS:
            problems.append(f"{where}.{key}: unknown key")
    universal = frozenset(_text_list(raw.get("universal", []), f"{where}.universal", problems))
    by_locale: dict[str, frozenset[str]] = {}
    scoped = raw.get("by_locale", {})
    if not isinstance(scoped, dict):
        problems.append(f"{where}.by_locale: must map locale tags to lists of text")
        return IdenticalValues(universal)
    for tag, texts in scoped.items():
        if not isinstance(tag, str) or not LOCALE_TAG.match(tag):
            problems.append(f"{where}.by_locale.{tag}: needs a locale tag")
            continue
        by_locale[tag] = frozenset(_text_list(texts, f"{where}.by_locale.{tag}", problems))
    return IdenticalValues(universal, by_locale)


def _gates(raw: object, problems: list[str]) -> dict[str, dict[str, tuple[str, ...]]]:
    """The optional ``gates`` object; problems are appended, never raised.

    Strict like ``locale_lists``: a typo (``includes``) would silently scan the defaults, so an unknown block or
    key is refused. File globs stay inside the project, and every pattern must compile, so a bad one fails here
    and not on the first file it is tried on.
    """
    where = "gates"
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object")
        return {}
    out: dict[str, dict[str, tuple[str, ...]]] = {}
    for block, body in raw.items():
        if block not in GATE_SETTINGS:
            problems.append(f"{where}.{block}: unknown gate; one of {', '.join(GATE_SETTINGS)}")
            continue
        if not isinstance(body, dict):
            problems.append(f"{where}.{block}: must be an object")
            continue
        keys: dict[str, tuple[str, ...]] = {}
        for key, value in body.items():
            here = f"{where}.{block}.{key}"
            if key not in GATE_SETTINGS[block]:
                problems.append(f"{here}: unknown key; one of {', '.join(GATE_SETTINGS[block])}")
                continue
            found = _text_list(value, here, problems)
            for i, item in enumerate(found):
                # Globs are read from the project folder; an absolute or parent path would scan elsewhere.
                if key in ("include", "files") and (item.startswith(("/", "\\")) or ".." in item.replace("\\", "/").split("/")
                                                    or re.match(r"^[A-Za-z]:", item)):
                    problems.append(f"{here}[{i}]: {item!r} must be a path inside the project")
                if key == "patterns":
                    try:
                        re.compile(item)
                    except re.error as exc:
                        problems.append(f"{here}[{i}]: {item!r} is not a valid regular expression ({exc})")
            keys[key] = tuple(found)
        out[block] = keys
    return out


def _locale_lists(raw: object, problems: list[str]) -> list[LocaleListFile]:
    """The optional ``locale_lists``; problems are appended, never raised.

    Strict like ``after_run``: an entry names a file the tool will write into, so a typo or a path that leaves
    the project is refused instead of read as something else.
    """
    where = "locale_lists"
    if not isinstance(raw, list):
        problems.append(f"{where}: must be a list of files")
        return []
    out: list[LocaleListFile] = []
    for i, item in enumerate(raw):
        here = f"{where}[{i}]"
        if not isinstance(item, dict):
            problems.append(f"{here}: must be an object")
            continue
        for key in item:
            if key not in LOCALE_LIST_KEYS:
                problems.append(f"{here}.{key}: unknown key; one of {', '.join(LOCALE_LIST_KEYS)}")
        path = _relative_inside(item.get("file"), f"{here}.file", problems, allow_empty=False)
        fmt = item.get("format")
        if fmt not in LOCALE_LIST_FORMATS:
            problems.append(f"{here}.format: one of {', '.join(LOCALE_LIST_FORMATS)}")
            fmt = None
        name = item.get("name", "")
        if not isinstance(name, str):
            problems.append(f"{here}.name: must be text")
            name = None
        tier = item.get("tier", "")
        if tier and tier not in LOCALE_TIERS:
            problems.append(f"{here}.tier: one of {', '.join(LOCALE_TIERS)}")
            tier = None
        # Only a complete entry is kept, so a half-valid one is never written into.
        if path is not None and fmt is not None and name is not None and tier is not None:
            out.append(LocaleListFile(path, fmt, name.strip(), tier))
    return out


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
        fallback = item.get("variety_fallback")
        # WS27 Design 7: only the two fill modes exist; a typo must not silently become "full".
        if fallback is not None and fallback not in _varieties.FALLBACKS:
            problems.append(f"{where}.variety_fallback: must be one of {', '.join(_varieties.FALLBACKS)}, "
                            f"got {fallback!r}")
            fallback = None
        fixed = item.get("locales_fixed", False)
        # A non-boolean flag would be read as "true" by truthiness and silently freeze the list.
        if not isinstance(fixed, bool):
            problems.append(f"{where}.locales_fixed: must be true or false, got {fixed!r}")
            fixed = False
        # Only a fully valid resource is kept, so later checks see real names.
        if name is None or adapter not in adapters.NAMES:
            continue
        cfg = {k: v for k, v in item.items() if k not in RESOURCE_KEYS}
        cfg["locales"] = list(locales)
        out.append(Resource(name=name, adapter=adapter, locales=tuple(locales), cfg=cfg, profile=profile,
                            variety_fallback=fallback, locales_fixed=fixed))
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


def _echo_patterns(raw: object, problems: list[str]) -> tuple[str, ...] | None:
    """The project's ``echo_key_patterns`` (a list of regular expressions), or None when it sets none.

    Each entry must compile: a bad pattern would otherwise fail at the first key it is tried on.
    """
    if raw is None:
        return None
    found = _text_list(raw, "echo_key_patterns", problems)
    for i, pattern in enumerate(found):
        try:
            re.compile(pattern)
        except re.error as exc:
            problems.append(f"echo_key_patterns[{i}]: {pattern!r} is not a valid regular expression ({exc})")
    return tuple(found)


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


def _varieties_block(raw: object, resources: list[Resource], problems: list[str]) -> dict[str, VarietySettings]:
    """The optional ``varieties`` object (WS27) checked against Design 1; problems are appended, never raised."""
    where = "varieties"
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object of language code to settings")
        return {}
    # Bases fixed by file names, and two resources disagreeing on one (Design 1).
    fixed, conflicts = _varieties.file_tag_bases(resources)
    problems.extend(conflicts)
    out: dict[str, VarietySettings] = {}
    for code, block in raw.items():
        row = _varieties.language(code) if isinstance(code, str) else None
        # Only languages with known varieties can be configured; a typo (pr) must not pass silently.
        if row is None:
            known = ", ".join(sorted(_varieties.table()))
            problems.append(f"{where}.{code}: not a language with regional varieties; one of {known}")
            continue
        here = f"{where}.{code}"
        if not isinstance(block, dict):
            problems.append(f"{here}: must be an object")
            continue
        for key in block:
            # A typo (keep_base_key) would silently drop a setting.
            if key not in VARIETY_KEYS:
                problems.append(f"{here}.{key}: unknown key; one of {', '.join(VARIETY_KEYS)}")
        base = _variety_base(block, row, fixed, resources, here, problems)
        written_in = _variety_written_in(block, row, here, problems)
        adapt = _flag(block, "adapt", False, here, problems)
        enabled = _flag(block, "enabled", True, here, problems)
        keep = _text_list(block.get("keep_base_keys", []), f"{here}.keep_base_keys", problems)
        phrases = _text_list(block.get("protected_phrases", []), f"{here}.protected_phrases", problems)
        out[row.code] = VarietySettings(row.code, base, adapt, enabled, tuple(keep), tuple(phrases), written_in)
    # A file-name base needs no block, but it must still be a base the language allows.
    for code, (variety, res_name) in fixed.items():
        row = _varieties.language(code)
        if row is not None and variety not in row.allowed_bases():
            problems.append(f"resources.{res_name}.file_tags.{code}: names {variety}, which cannot be "
                            f"{code}'s base; one of {', '.join(row.allowed_bases())}")
    _check_listed_beside_file_base(fixed, resources, problems)
    return out


def _variety_base(block: dict, row, fixed: dict, resources: list[Resource], here: str,
                  problems: list[str]) -> str | None:
    """The ``base`` of one block, canonical, or None for the default; problems name the fix."""
    raw = block.get("base")
    if raw is None:
        return None
    canonical = row.canonical(raw) if isinstance(raw, str) else None
    allowed = row.allowed_bases()
    # Only a known variety in the bare tag's own script (zh: zh-CN only; Design 1).
    if canonical is None or canonical not in allowed:
        problems.append(f"{here}.base: {raw!r} is not a base variety of {row.code}; one of {', '.join(allowed)}")
        return None
    # English's base is its source, US English (WS24); another base would need a new source.
    if row.code == _varieties.ENGLISH and canonical != row.default_base:
        problems.append(f"{here}.base: English's base is its source {row.default_base}")
        return None
    on_disk = fixed.get(row.code)
    # A file named for a region already says which variety the bare catalog is.
    if on_disk and on_disk[0] != canonical:
        problems.append(f"{here}.base: {canonical}, but the {row.code} file of resource {on_disk[1]!r} is named "
                        f"for {on_disk[0]}; set base to {on_disk[0]} or rename the file")
        return None
    return canonical


def _variety_written_in(block: dict, row, here: str, problems: list[str]) -> str | None:
    """The ``written_in`` of one block, canonical, or None (detected, Design 6b)."""
    raw = block.get("written_in")
    if raw is None:
        return None
    # English's bare catalog is the source itself: there is nothing written before WS27 to describe.
    if row.code == _varieties.ENGLISH:
        problems.append(f"{here}.written_in: not used for en (English is the source)")
        return None
    canonical = row.canonical(raw) if isinstance(raw, str) else None
    # Any known variety, in either script: old values may be in another script (Design 6b, zh-TW).
    if canonical is None:
        problems.append(f"{here}.written_in: {raw!r} is not a variety of {row.code}; "
                        f"one of {', '.join(row.varieties)}")
    return canonical


def _flag(block: dict, key: str, default: bool, here: str, problems: list[str]) -> bool:
    """A true/false value of one block; a string "false" would read as true, so it is refused."""
    value = block.get(key, default)
    if not isinstance(value, bool):
        problems.append(f"{here}.{key}: must be true or false")
        return default
    return value


def _check_listed_beside_file_base(fixed: dict, resources: list[Resource], problems: list[str]) -> None:
    """Refuse a region tag listed in a resource whose bare file already carries that region's name.

    ``locale_list`` refuses two tags on one file only when their file tags
    fold equal by case, so ``pt`` written to ``pt_BR`` and ``pt-BR`` written
    to ``pt-BR`` would be two files holding one variety (Design 1).
    """
    for code, (variety, _res_name) in fixed.items():
        for res in resources:
            tags = res.cfg.get("file_tags") or {}
            # Only the resources whose own bare file is named for the region.
            if not isinstance(tags, Mapping) or not any(_fold(t) == code and _fold(str(tags.get(t, ""))) == _fold(variety)
                                                        for t in res.locales):
                continue
            clash = next((t for t in res.locales if _fold(t) == _fold(variety)), None)
            if clash:
                problems.append(f"resources.{res.name}.locales: {clash} is listed beside {code}, whose file is "
                                f"already named for {variety}; remove {clash}")


def _context(raw: object, problems: list[str]) -> tuple[str, str]:
    """The optional ``context`` object: (description, audience), "" for each one not set.

    Strict like the other blocks: a typo (``desciption``) would silently send
    the generic wording, so an unknown key is refused.
    """
    where = "context"
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object with description and audience")
        return "", ""
    for key in raw:
        if key not in CONTEXT_KEYS:
            problems.append(f"{where}.{key}: unknown key; one of {', '.join(CONTEXT_KEYS)}")
    out: list[str] = []
    for key, limit in (("description", MAX_DESCRIPTION), ("audience", MAX_AUDIENCE)):
        value = raw.get(key, "")
        # Absent and empty both mean "not set": the prompt keeps its generic wording.
        if value == "":
            out.append("")
        # One line only: the text becomes one line of the prompt; a break would read as a new instruction.
        elif not _one_line(value) or len(value.strip()) > limit:
            problems.append(f"{where}.{key}: must be text on one line, at most {limit} characters")
            out.append("")
        else:
            out.append(value.strip())
    return out[0], out[1]


def _one_line(value: object) -> bool:
    """True for non-empty text on one line (a step name, a command line, an exit-code meaning)."""
    return isinstance(value, str) and bool(value.strip()) and "\n" not in value and "\r" not in value


def _after_run(raw: object, problems: list[str]) -> list[AfterRunStep]:
    """The optional ``after_run`` list (UI plan 9.6); problems are appended, never raised.

    Strict on purpose: these entries become commands that run on the PC, so a
    typo must be refused rather than read as something else.
    """
    where = "after_run"
    if not isinstance(raw, list):
        problems.append(f"{where}: must be a list of steps")
        return []
    out: list[AfterRunStep] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        here = f"{where}[{i}]"
        if not isinstance(item, dict):
            problems.append(f"{here}: must be an object")
            continue
        for key in item:
            # A typo (irreversable) would silently drop the inline confirm of an upload.
            if key not in AFTER_RUN_KEYS:
                problems.append(f"{here}.{key}: unknown key; one of {', '.join(AFTER_RUN_KEYS)}")
        name = item.get("name")
        if not _one_line(name) or len(name) > _MAX_STEP_NAME:
            problems.append(f"{here}.name: must be text on one line, at most {_MAX_STEP_NAME} characters")
            name = None
        elif name.strip().casefold() in seen:
            # The owner's enabling on this PC is kept by step name, so two steps must never share one.
            problems.append(f"{here}.name: {name!r} is used twice")
            name = None
        else:
            name = name.strip()
            seen.add(name.casefold())
        script = _step_script(item, here, problems)
        command = None
        # A step is either a command or a project script, never both: two would leave unclear what runs.
        if "script" in item:
            if "command" in item:
                problems.append(f"{here}: give either command or script, not both")
                script = None
        else:
            command = _step_command(item.get("command"), f"{here}.command", problems)
            # args and requires_python only mean something for a Python script the tool starts.
            for key in ("args", "requires_python"):
                if key in item and "script" not in item:
                    problems.append(f"{here}.{key}: only for a step with script")
        args = _step_args(item.get("args", []), f"{here}.args", problems)
        cwd = _relative_inside(item.get("cwd", ""), f"{here}.cwd", problems, allow_empty=True)
        when = item.get("when", "after")
        # An unknown word would make the step run at an unexpected time, or never; refused like a typo'd key.
        if when not in STEP_WHEN:
            problems.append(f"{here}.when: one of {', '.join(STEP_WHEN)}")
            when = None
        requires = _python_spec(item.get("requires_python", ""), f"{here}.requires_python", problems)
        irreversible = _flag(item, "irreversible", False, here, problems)
        note = item.get("note", "")
        # A note is shown as is on the step card; a very long one is a mistake, not a description.
        if not isinstance(note, str) or len(note) > _MAX_STEP_NOTE:
            problems.append(f"{here}.note: must be text, at most {_MAX_STEP_NOTE} characters")
            note = ""
        codes = _exit_codes(item.get("exit_codes", {}), f"{here}.exit_codes", problems)
        # Only a complete step is kept, so a half-valid one can never be enabled or run.
        complete = (command is not None or script is not None) and None not in (cwd, when, requires, args)
        if name is not None and complete:
            out.append(AfterRunStep(name, command, irreversible, note.strip(), codes, when=when, script=script,
                                    args=args, cwd=cwd, requires_python=requires))
    return out


def _step_script(item: dict, where: str, problems: list[str]) -> str | None:
    """A project script's file (``script``), or None when the step has none or it is refused."""
    if "script" not in item:
        return None
    path = _relative_inside(item["script"], f"{where}.script", problems, allow_empty=False)
    # Only Python files: the tool starts them with the Python chosen on this PC, and checks its version.
    if path is not None and not path.lower().endswith((".py", ".pyw")):
        problems.append(f"{where}.script: must be a Python file (.py)")
        return None
    return path


def _relative_inside(raw: object, where: str, problems: list[str], *, allow_empty: bool) -> str | None:
    """A path relative to the project folder that stays inside it, with forward slashes; None when refused.

    Inside only: the settings travel with the project, so a path out of it
    (``..``, a drive, an absolute path) would point the step at another
    folder on this PC.
    """
    if raw == "" and allow_empty:
        return ""
    if not _one_line(raw):
        problems.append(f"{where}: must be a path on one line, relative to the project folder")
        return None
    text = raw.strip().replace("\\", "/")
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if Path(raw.strip()).is_absolute() or text.startswith("/") or re.match(r"^[A-Za-z]:", text) or ".." in parts:
        problems.append(f"{where}: must stay inside the project folder (no drive, no leading slash, no ..)")
        return None
    joined = "/".join(parts)
    if not joined and not allow_empty:
        problems.append(f"{where}: must name a file inside the project folder")
        return None
    return joined


def _step_args(raw: object, where: str, problems: list[str]) -> tuple[str, ...] | None:
    """A project script's arguments: a list of text, one line each (an empty list is none)."""
    # One line each, like a command list: a line break could hide a second command where a shell reads it.
    if isinstance(raw, list) and all(isinstance(a, str) and "\n" not in a and "\r" not in a for a in raw):
        return tuple(raw)
    problems.append(f"{where}: must be a list of arguments (text, one line each)")
    return None


def _python_spec(raw: object, where: str, problems: list[str]) -> str | None:
    """``requires_python``: "" (any), or comma-separated clauses such as ``>=3.10`` or ``3.12``."""
    if raw == "":
        return ""
    if isinstance(raw, str) and raw.strip() and all(_PYTHON_SPEC.fullmatch(part) for part in raw.split(",")):
        return ",".join(part.strip() for part in raw.split(","))
    problems.append(f"{where}: a Python version such as '>=3.10', '3.12' or '>=3.10,<3.14'")
    return None


def _step_command(raw: object, where: str, problems: list[str]) -> str | tuple[str, ...] | None:
    """A step's command: one command line, or a non-empty list of arguments."""
    # One line only: a line break would hide a second command after the one a screen shows.
    if _one_line(raw):
        return raw.strip()
    if isinstance(raw, list) and raw and all(_one_line(arg) for arg in raw):
        return tuple(raw)
    problems.append(f"{where}: must be one command line, or a list of arguments (text, one line each)")
    return None


def _exit_codes(raw: object, where: str, problems: list[str]) -> dict[int, str]:
    """``{"2": "Another upload holds the lock"}``: a step's own words for its exit codes."""
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object of exit code to its meaning")
        return {}
    out: dict[int, str] = {}
    for code, meaning in raw.items():
        # JSON keys are text, so the code is written as digits (a minus for the rare negative code).
        if not isinstance(code, str) or not re.fullmatch(r"-?\d{1,10}", code.strip()):
            problems.append(f"{where}: {code!r} is not an exit code such as '2'")
        elif not _one_line(meaning):
            problems.append(f"{where}.{code}: must be text on one line")
        else:
            out[int(code)] = meaning.strip()
    return out
