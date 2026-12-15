"""The ``site`` block of a project's config: everything site-specific the build needs, as data.

Why config and not code: the site's page list, switcher texts, URL segments and
generator inputs belong to saropa.com, not to the hub. They live in the
project's ``config.yaml`` (``"site": {...}``), so a second website needs a
config, not a code change. The block is validated here; the build modules take
a ``SiteConfig`` and never read raw JSON.

Shape (every path is relative to the project folder; no absolute path, no ``..``)::

    "site": {
      "wwwroot": "wwwroot",                       # where the English pages live and localized pages are written
      "site_base": "https://saropa.com",          # canonical origin for canonical, hreflang and sitemap
      "source_locale": "en-US", "source_og_locale": "en_US", "uk_locale": "en-GB",
      "catalog_dir": "scripts/modules/i18n/i18n_data/catalogs",   # <stem>.en.json files
      "tm_dir": "scripts/modules/i18n/i18n_data/tm",              # <tag>.json files
      "pages": {"index": "", "about": "about", "features": "features/"},   # stem -> served path
      "generated_stems": ["emergency-generated", "articles-generated", "articles-preview"],
      "extra_catalogs": ["features-carousel"],    # catalogs with no page stem
      "scope": {"default_exclude": ["articles-generated"]},      # (d) catalogs a run skips unless asked
      "hard_excluded": ["terms", "privacy", "gdpr", "copyright"],
      "switcher_only": {"pages": ["404.html"], "prefixes": ["developers/*/changelog/"]},
      "rtl": ["ar", "fa", "he", "ur"],
      "path_segments": {"pt-BR": "pt-br"},        # default: the tag in lower case
      "og_locales": {"de": "de_DE"},              # default: the tag with "_" for "-"
      "endonyms": {"de": "Deutsch"},
      "switcher_labels": {"de": {"nav": "Sprache", "change": "Sprache ändern", "fab": "Übersetzen"}},
      "switcher_labels_en": {"nav": "Language", "change": "Change language", "fab": "Translate"},
      "min_publish_coverage": 0.90,               # a language ships only at this coverage
      "generators": {"emergency": {...}, "articles": {...}, "previews": {...}, "carousel": {...}, "feed": {...}}
    }

``generators`` entries are free-form objects owned by ``hub.site.generators``
and ``hub.site.sources``; each of those modules validates its own entry, so two
modules never edit the same validator.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath

# Keys of the block; any other key is refused so a typo cannot silently turn a setting off.
KEYS = ("wwwroot", "site_base", "source_locale", "source_og_locale", "uk_locale", "catalog_dir", "tm_dir",
        "pages", "generated_stems", "extra_catalogs", "scope", "hard_excluded", "switcher_only", "rtl",
        "path_segments", "og_locales", "endonyms", "switcher_labels", "switcher_labels_en",
        "min_publish_coverage", "generators")
SCOPE_KEYS = ("default_exclude",)
SWITCHER_ONLY_KEYS = ("pages", "prefixes")
# Keys of one switcher label entry: the landmark noun, the button action and the floating-button word.
LABEL_KEYS = ("nav", "change", "fab")
# The coverage bar when the config does not set one (the site's own value is 0.90).
DEFAULT_MIN_COVERAGE = 0.90


class SiteConfigError(ValueError):
    """The ``site`` block is unusable; ``problems`` lists every reason, each naming its key."""

    def __init__(self, problems: list[str]) -> None:
        """Keep every problem so a screen can show them all at once, not one per attempt."""
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class SiteConfig:
    """The validated ``site`` block. Immutable: a build reads it, never changes it."""

    wwwroot: str
    site_base: str
    source_locale: str
    source_og_locale: str
    uk_locale: str
    catalog_dir: str
    tm_dir: str
    pages: Mapping[str, str]
    generated_stems: tuple[str, ...]
    extra_catalogs: tuple[str, ...]
    default_exclude: tuple[str, ...]
    hard_excluded: frozenset[str]
    switcher_only_pages: tuple[str, ...]
    switcher_only_prefixes: tuple[str, ...]
    rtl: frozenset[str]
    path_segments: Mapping[str, str]
    og_locales: Mapping[str, str]
    endonyms: Mapping[str, str]
    switcher_labels: Mapping[str, Mapping[str, str]]
    switcher_labels_en: Mapping[str, str]
    min_publish_coverage: float
    generators: Mapping[str, Mapping]
    # Convenience: every stem that has a catalog (pages, generated stems, extra catalogs), in that order.
    all_stems: tuple[str, ...] = field(default=())

    # --- locale metadata: one place, so the page build, the sitemap and the switcher agree -------------------

    def path_segment(self, tag: str) -> str:
        """URL segment of a locale: the config's mapping, else the tag in lower case (pt-BR -> pt-br)."""
        return self.path_segments.get(tag, tag.lower())

    def og_locale(self, tag: str) -> str:
        """``og:locale`` (language_TERRITORY) of a locale; the source locale uses ``source_og_locale``."""
        if tag == self.source_locale:
            return self.source_og_locale
        return self.og_locales.get(tag, tag.replace("-", "_"))

    def is_rtl(self, tag: str) -> bool:
        """True when the locale renders right-to-left (the page gets ``dir="rtl"``)."""
        return tag in self.rtl

    def labels_for(self, tag: str) -> Mapping[str, str]:
        """Curated switcher labels of a locale; English when the locale has none, so a gap degrades, never breaks."""
        return self.switcher_labels.get(tag, self.switcher_labels_en)

    def generator(self, name: str) -> Mapping:
        """The free-form entry of one generator or source (empty when the config has none)."""
        return self.generators.get(name, {})


def _rel(value: object, where: str, problems: list[str]) -> str:
    """A folder or file path inside the project: text, relative, no ``..``; problems are appended."""
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{where}: must be a non-empty relative path")
        return ""
    path = PurePosixPath(value.replace("\\", "/"))
    # An absolute or escaping path would let a config write outside the project.
    if path.is_absolute() or ".." in path.parts or (len(value) > 1 and value[1] == ":"):
        problems.append(f"{where}: must stay inside the project, got {value!r}")
        return ""
    return value


def _text_list(raw: object, where: str, problems: list[str]) -> tuple[str, ...]:
    """A list of non-empty texts; problems are appended."""
    if not isinstance(raw, list) or not all(isinstance(x, str) and x.strip() for x in raw):
        problems.append(f"{where}: must be a list of non-empty text")
        return ()
    return tuple(raw)


def _text_map(raw: object, where: str, problems: list[str]) -> dict[str, str]:
    """An object of text to text; problems are appended."""
    if not isinstance(raw, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in raw.items()):
        problems.append(f"{where}: must be an object of text to text")
        return {}
    return dict(raw)


def _labels(raw: object, where: str, problems: list[str]) -> dict[str, dict[str, str]]:
    """Switcher labels per locale: each entry holds exactly ``nav``, ``change`` and ``fab`` text."""
    if not isinstance(raw, dict):
        problems.append(f"{where}: must be an object of locale to labels")
        return {}
    out: dict[str, dict[str, str]] = {}
    for tag, entry in raw.items():
        if not isinstance(entry, dict) or set(entry) != set(LABEL_KEYS) or not all(isinstance(v, str) for v in entry.values()):
            problems.append(f"{where}.{tag}: must hold text for {', '.join(LABEL_KEYS)}")
            continue
        out[tag] = dict(entry)
    return out


def parse(raw: object) -> SiteConfig:
    """Validate the ``site`` block; raises ``SiteConfigError`` listing every problem."""
    problems: list[str] = []
    if not isinstance(raw, Mapping):
        raise SiteConfigError(["site: must be an object"])
    for key in raw:
        if key not in KEYS:
            problems.append(f"site.{key}: unknown key; one of {', '.join(KEYS)}")
    wwwroot = _rel(raw.get("wwwroot", "wwwroot"), "site.wwwroot", problems)
    catalog_dir = _rel(raw.get("catalog_dir"), "site.catalog_dir", problems)
    tm_dir = _rel(raw.get("tm_dir"), "site.tm_dir", problems)
    base = raw.get("site_base")
    # The canonical origin is written into every canonical link, hreflang and sitemap entry.
    if not isinstance(base, str) or not base.startswith(("https://", "http://")) or base.endswith("/"):
        problems.append("site.site_base: must be an origin such as https://example.com without a trailing slash")
        base = ""
    locales = {}
    for key, default in (("source_locale", "en-US"), ("source_og_locale", "en_US"), ("uk_locale", "en-GB")):
        value = raw.get(key, default)
        if not isinstance(value, str) or not value:
            problems.append(f"site.{key}: must be text")
            value = default
        locales[key] = value
    pages = _text_map(raw.get("pages"), "site.pages", problems)
    if not pages:
        problems.append("site.pages: needs at least one page")
    scope = raw.get("scope", {})
    exclude: tuple[str, ...] = ()
    if not isinstance(scope, dict) or any(k not in SCOPE_KEYS for k in scope):
        problems.append(f"site.scope: an object with only {', '.join(SCOPE_KEYS)}")
    else:
        exclude = _text_list(scope.get("default_exclude", []), "site.scope.default_exclude", problems)
    only = raw.get("switcher_only", {})
    only_pages: tuple[str, ...] = ()
    only_prefixes: tuple[str, ...] = ()
    if not isinstance(only, dict) or any(k not in SWITCHER_ONLY_KEYS for k in only):
        problems.append(f"site.switcher_only: an object with only {', '.join(SWITCHER_ONLY_KEYS)}")
    else:
        only_pages = _text_list(only.get("pages", []), "site.switcher_only.pages", problems)
        only_prefixes = _text_list(only.get("prefixes", []), "site.switcher_only.prefixes", problems)
    generated = _text_list(raw.get("generated_stems", []), "site.generated_stems", problems)
    extra = _text_list(raw.get("extra_catalogs", []), "site.extra_catalogs", problems)
    stems = tuple(dict.fromkeys([*pages, *generated, *extra]))
    # A scope naming a catalog that does not exist would hide the mistake (nothing is ever excluded).
    for name in exclude:
        if name not in stems:
            problems.append(f"site.scope.default_exclude: {name!r} is not a page, generated stem or extra catalog")
    coverage = raw.get("min_publish_coverage", DEFAULT_MIN_COVERAGE)
    # bool is an int in Python; True would read as coverage 1.
    if isinstance(coverage, bool) or not isinstance(coverage, (int, float)) or not 0 < coverage <= 1:
        problems.append("site.min_publish_coverage: must be a number above 0 and at most 1")
        coverage = DEFAULT_MIN_COVERAGE
    generators = raw.get("generators", {})
    if not isinstance(generators, dict) or not all(isinstance(v, dict) for v in generators.values()):
        problems.append("site.generators: must be an object of generator name to object")
        generators = {}
    labels_en = raw.get("switcher_labels_en", {"nav": "Language", "change": "Change language", "fab": "Translate"})
    if not isinstance(labels_en, dict) or set(labels_en) != set(LABEL_KEYS):
        problems.append(f"site.switcher_labels_en: must hold text for {', '.join(LABEL_KEYS)}")
        labels_en = {}
    # Computed before the problem check so a bad entry in any of them is reported with the others.
    hard = frozenset(_text_list(raw.get("hard_excluded", []), "site.hard_excluded", problems))
    rtl = frozenset(_text_list(raw.get("rtl", []), "site.rtl", problems))
    segments = _text_map(raw.get("path_segments", {}), "site.path_segments", problems)
    og = _text_map(raw.get("og_locales", {}), "site.og_locales", problems)
    endonyms = _text_map(raw.get("endonyms", {}), "site.endonyms", problems)
    labels = _labels(raw.get("switcher_labels", {}), "site.switcher_labels", problems)
    if problems:
        raise SiteConfigError(problems)
    return SiteConfig(
        wwwroot=wwwroot, site_base=base, source_locale=locales["source_locale"],
        source_og_locale=locales["source_og_locale"], uk_locale=locales["uk_locale"],
        catalog_dir=catalog_dir, tm_dir=tm_dir, pages=pages, generated_stems=generated, extra_catalogs=extra,
        default_exclude=exclude, hard_excluded=hard,
        switcher_only_pages=only_pages, switcher_only_prefixes=only_prefixes,
        rtl=rtl, path_segments=segments, og_locales=og, endonyms=endonyms, switcher_labels=labels,
        switcher_labels_en=dict(labels_en), min_publish_coverage=float(coverage),
        generators=dict(generators), all_stems=stems)


# The fields a site block cannot do without; no default can be inferred for any of them, so a missing block names them.
REQUIRED_FIELDS = ("site.site_base", "site.catalog_dir", "site.tm_dir", "site.pages")


def has_site(extra: Mapping) -> bool:
    """True when the project declares a ``site`` block. An app project has none, and that is a normal state."""
    return "site" in extra


def from_project(extra: Mapping) -> SiteConfig:
    """The site config of a loaded project (``ProjectConfig.extra``); ``SiteConfigError`` when it has no ``site`` block."""
    if not has_site(extra):
        # Name every field the block needs: "no site block" alone gave the person nothing to add.
        raise SiteConfigError([f"the project config has no site block; add {', '.join(REQUIRED_FIELDS)}"])
    return parse(extra["site"])
