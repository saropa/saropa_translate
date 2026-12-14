"""The ``page_build`` section of the site config: the texts and tables the page build needs that are not locale data.

Why a section of its own: ``hub.site.config.SiteConfig`` holds locale metadata (segments, RTL, labels). The page build
also needs four things that are site copy or site tables, and the rule is that no site copy lives in code:

* the English language names (the switcher's dimmed subtitle and the legal notice name the language in English),
* the brand terms (a text made only of them is correct English in every language, so it counts as translated),
* the two chrome notices injected into localized pages (the legal "English version is binding" notice and the
  features "English content" note),
* the sitemap tables (which pages are localized, the English-only entries and their dates, dated page globs).

The section lives at ``site.generators.page_build`` in the project's ``config.yaml`` (``cfg.generator('page_build')``);
``parse`` validates it and ``sample_page_build()`` returns the real saropa.com values, so the migration file and the
tests share one source.

Shape (every path is relative to the project folder)::

    "page_build": {
      "hreflang_aliases": {"en-US": "en", "pt-BR": "pt"},   # locale -> region-free alias (same URL)
      "language_names": {"de": "German", ...},              # English names; also the switcher subtitle
      "brand_terms": ["Saropa", ...],                       # English-by-design words
      "legal_disclaimer": {"stem": "legal", "message": "... {language} ... {english_link} ... {contact_link}",
                           "english_link_text": "English-language version", "contact_email": "legal@saropa.com",
                           "insert_before_class": "legal-policy-tabs__bar", "container_id": "legal-policy-tabs"},
      "features_note": {"stem": "features", "text": "English content", "link_prefix": "/articles/"},
      "sitemap": {"output": "wwwroot/sitemap-pages.xml", "localized_stems": [...], "news_stem": "news",
                  "english_only": [["/compare/", "2026-10-15"], ...],
                  "page_globs": [{"glob": "developers/*/changelog/**/index.html", "skip_marker": "dev-changelog__fallback"}]}
    }
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from hub.site.config import SiteConfig, SiteConfigError, _rel, _text_list, _text_map

# The generator name of the section in ``site.generators``.
PAGE_BUILD = "page_build"
# Allowed keys per level; any other key is refused so a typo cannot silently turn a notice off.
_KEYS = ("hreflang_aliases", "language_names", "brand_terms", "legal_disclaimer", "features_note", "sitemap")
_LEGAL_KEYS = ("stem", "message", "english_link_text", "contact_email", "insert_before_class", "container_id")
_NOTE_KEYS = ("stem", "text", "link_prefix")
_SITEMAP_KEYS = ("output", "localized_stems", "news_stem", "english_only", "page_globs")
_GLOB_KEYS = ("glob", "skip_marker")
# Placeholders the legal message must carry: without the English link the notice would not say which version binds.
LEGAL_PLACEHOLDERS = ("{language}", "{english_link}", "{contact_link}")


@dataclass(frozen=True)
class LegalDisclaimer:
    """The notice on a non-source legal page: machine translated, only the English version is binding."""

    stem: str
    message: str
    english_link_text: str
    contact_email: str
    insert_before_class: str
    container_id: str


@dataclass(frozen=True)
class FeaturesNote:
    """The note after a link that leads to an English-only page (article bodies are not translated)."""

    stem: str
    text: str
    link_prefix: str


@dataclass(frozen=True)
class SitemapSpec:
    """What the sitemap lists besides the ready locales' pages."""

    output: str
    localized_stems: tuple[str, ...]
    news_stem: str
    english_only: tuple[tuple[str, str], ...]
    page_globs: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class PageBuild:
    """The validated ``page_build`` section. Immutable: a build reads it, never changes it."""

    hreflang_aliases: Mapping[str, str] = field(default_factory=dict)
    language_names: Mapping[str, str] = field(default_factory=dict)
    brand_terms: tuple[str, ...] = ()
    legal: LegalDisclaimer | None = None
    features_note: FeaturesNote | None = None
    sitemap: SitemapSpec | None = None


def sample_page_build() -> dict:
    """The real saropa.com ``site.generators.page_build`` value (one source for the test and the migration file)."""
    names = {
        "de": "German", "es": "Spanish", "pt-BR": "Portuguese (Brazil)", "fr": "French", "hi": "Hindi",
        "id": "Indonesian", "ja": "Japanese", "tr": "Turkish", "it": "Italian", "ko": "Korean",
        "zh-Hans": "Chinese (Simplified)", "ru": "Russian", "vi": "Vietnamese", "ar": "Arabic",
        "fa": "Persian (Farsi)", "he": "Hebrew", "ur": "Urdu", "pl": "Polish", "th": "Thai", "bn": "Bengali",
        "uk": "Ukrainian", "fil": "Filipino", "sw": "Swahili",
    }
    brands = [
        "The Intelligent Address Book", "Intelligent Address Book", "Saropa Contacts", "Saropa Lints", "Saropa",
        "Google Play Store", "Google Play", "App Store", "Google", "YouTube", "WhatsApp", "Instagram", "Facebook",
        "LinkedIn", "Telegram", "Twitter", "Android", "Apple", "Gmail", "TikTok", "Signal", "iOS", "Flutter",
        "Medium", "Isar", "Dart", "Supabase", "Mac", "vCard", "Windows", "iPhone", "Bluesky", "pub.dev", "GitHub",
        "Microsoft", "VS Code",
    ]
    stems = ["index", "about", "contact", "faq", "legal", "news", "features", "emergency", "privacy-security",
             "data-quality", "merge-dedup", "profiles-details", "groups-families", "import-sync", "today-daily",
             "notifications-reminders", "communication", "search-discovery", "culture-personality", "world-data",
             "notes-timelines", "avatars-photos", "content-discovery", "screens-layouts", "tabs-menus",
             "gestures-shortcuts", "personalization", "integrations"]
    english_only = [
        ["/compare/", "2026-10-15"], ["/compare/best-contacts-apps-2026/", "2026-08-06"],
        ["/compare/saropa-vs-google-contacts/", "2026-08-06"], ["/compare/saropa-vs-iphone-contacts/", "2026-08-06"],
        ["/compare/saropa-vs-samsung-contacts/", "2026-08-06"], ["/conduct", "2026-03-20"],
        ["/developers/", "2026-08-05"], ["/developers/saropa-lints/", "2026-12-01"],
        ["/developers/saropa-utils/", "2026-12-01"], ["/engineering/", "2026-08-05"],
        ["/features/iphone-duo-support/", "2026-11-14"], ["/features/mac-support/", "2026-11-16"],
        ["/features/tablet-support/", "2026-11-16"], ["/organizations/", "2026-11-24"], ["/press", "2026-08-05"],
        ["/pro/", "2026-09-16"], ["/release-notes", "2026-10-15"], ["/transparency/", "2026-04-19"],
        ["/transparency/2026-q1.html", "2026-04-19"], ["/updated/", "2026-11-25"],
    ]
    return {
        "hreflang_aliases": {"en-US": "en", "pt-BR": "pt"},
        "language_names": names,
        "brand_terms": brands,
        "legal_disclaimer": {
            "stem": "legal",
            "message": ("Saropa Pty Ltd is domiciled in Australia and this page is machine translated into "
                        "{language}. While it is a viable representation of your and Saropa's legal rights under "
                        "various legislations, only the {english_link} is binding. For more information please "
                        "contact {contact_link}."),
            "english_link_text": "English-language version",
            "contact_email": "legal@saropa.com",
            "insert_before_class": "legal-policy-tabs__bar",
            "container_id": "legal-policy-tabs",
        },
        "features_note": {"stem": "features", "text": "English content", "link_prefix": "/articles/"},
        "sitemap": {
            "output": "wwwroot/sitemap-pages.xml",
            "localized_stems": stems,
            "news_stem": "news",
            "english_only": english_only,
            "page_globs": [{"glob": "developers/*/changelog/**/index.html", "skip_marker": "dev-changelog__fallback"}],
        },
    }


def _only_keys(raw: Mapping, allowed: tuple[str, ...], where: str, problems: list[str]) -> None:
    """Refuse every key outside *allowed* so a typo is reported, not ignored."""
    for key in raw:
        if key not in allowed:
            problems.append(f"{where}.{key}: unknown key; one of {', '.join(allowed)}")


def _text(raw: Mapping, key: str, where: str, problems: list[str]) -> str:
    """A required non-empty text of an object; a problem is appended when it is not."""
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{where}.{key}: must be non-empty text")
        return ""
    return value


def _legal(raw: object, cfg: SiteConfig, problems: list[str]) -> LegalDisclaimer | None:
    """Validate the legal notice entry; None when the entry is absent (the notice is then off)."""
    if raw is None:
        return None
    where = f"site.generators.{PAGE_BUILD}.legal_disclaimer"
    if not isinstance(raw, Mapping):
        problems.append(f"{where}: must be an object")
        return None
    _only_keys(raw, _LEGAL_KEYS, where, problems)
    stem = _text(raw, "stem", where, problems)
    if stem and stem not in cfg.pages:
        problems.append(f"{where}.stem: {stem!r} is not a page of the site")
    message = _text(raw, "message", where, problems)
    # The notice's whole point is to name the binding version, so a message without its link is refused.
    for token in LEGAL_PLACEHOLDERS:
        if message and token not in message:
            problems.append(f"{where}.message: must contain {token}")
    return LegalDisclaimer(
        stem=stem, message=message, english_link_text=_text(raw, "english_link_text", where, problems),
        contact_email=_text(raw, "contact_email", where, problems),
        insert_before_class=_text(raw, "insert_before_class", where, problems),
        container_id=_text(raw, "container_id", where, problems))


def _note(raw: object, cfg: SiteConfig, problems: list[str]) -> FeaturesNote | None:
    """Validate the English-content note entry; None when absent (the note is then off)."""
    if raw is None:
        return None
    where = f"site.generators.{PAGE_BUILD}.features_note"
    if not isinstance(raw, Mapping):
        problems.append(f"{where}: must be an object")
        return None
    _only_keys(raw, _NOTE_KEYS, where, problems)
    stem = _text(raw, "stem", where, problems)
    if stem and stem not in cfg.pages:
        problems.append(f"{where}.stem: {stem!r} is not a page of the site")
    return FeaturesNote(stem=stem, text=_text(raw, "text", where, problems),
                        link_prefix=_text(raw, "link_prefix", where, problems))


def _sitemap(raw: object, cfg: SiteConfig, problems: list[str]) -> SitemapSpec | None:
    """Validate the sitemap entry; None when absent (building a sitemap then reports it as not set up)."""
    if raw is None:
        return None
    where = f"site.generators.{PAGE_BUILD}.sitemap"
    if not isinstance(raw, Mapping):
        problems.append(f"{where}: must be an object")
        return None
    _only_keys(raw, _SITEMAP_KEYS, where, problems)
    output = _rel(raw.get("output"), f"{where}.output", problems)
    stems = _text_list(raw.get("localized_stems", []), f"{where}.localized_stems", problems)
    for stem in stems:
        if stem not in cfg.pages:
            problems.append(f"{where}.localized_stems: {stem!r} is not a page of the site")
    news = raw.get("news_stem", "")
    if not isinstance(news, str):
        problems.append(f"{where}.news_stem: must be text")
        news = ""
    only: list[tuple[str, str]] = []
    for i, entry in enumerate(raw.get("english_only", [])):
        # Each entry is [path under the origin, default lastmod date].
        if (not isinstance(entry, (list, tuple)) or len(entry) != 2
                or not all(isinstance(x, str) and x for x in entry) or not entry[0].startswith("/")):
            problems.append(f"{where}.english_only[{i}]: must be [\"/path\", \"YYYY-MM-DD\"]")
            continue
        only.append((entry[0], entry[1]))
    globs: list[tuple[str, str]] = []
    for i, entry in enumerate(raw.get("page_globs", [])):
        if not isinstance(entry, Mapping) or not isinstance(entry.get("glob"), str) or not entry.get("glob"):
            problems.append(f"{where}.page_globs[{i}]: must be an object with a glob")
            continue
        _only_keys(entry, _GLOB_KEYS, f"{where}.page_globs[{i}]", problems)
        globs.append((entry["glob"], str(entry.get("skip_marker", ""))))
    return SitemapSpec(output=output, localized_stems=stems, news_stem=news, english_only=tuple(only),
                       page_globs=tuple(globs))


def parse(cfg: SiteConfig) -> PageBuild:
    """Validate ``cfg.generator('page_build')``; raises ``SiteConfigError`` listing every problem.

    An absent section is a valid, empty build: no aliases, no notices, no sitemap tables. Localized pages still build;
    the notices and the sitemap simply have nothing to say until the config provides them.
    """
    raw = cfg.generator(PAGE_BUILD)
    problems: list[str] = []
    where = f"site.generators.{PAGE_BUILD}"
    _only_keys(raw, _KEYS, where, problems)
    aliases = _text_map(raw.get("hreflang_aliases", {}), f"{where}.hreflang_aliases", problems)
    names = _text_map(raw.get("language_names", {}), f"{where}.language_names", problems)
    brands = _text_list(raw.get("brand_terms", []), f"{where}.brand_terms", problems)
    legal = _legal(raw.get("legal_disclaimer"), cfg, problems)
    note = _note(raw.get("features_note"), cfg, problems)
    sitemap = _sitemap(raw.get("sitemap"), cfg, problems)
    if problems:
        raise SiteConfigError(problems)
    # Longest first so "Saropa Contacts" is removed before the bare "Saropa" (same rule as the site's glossary).
    ordered = tuple(sorted(dict.fromkeys(brands), key=len, reverse=True))
    return PageBuild(hreflang_aliases=aliases, language_names=names, brand_terms=ordered, legal=legal,
                     features_note=note, sitemap=sitemap)
