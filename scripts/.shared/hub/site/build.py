"""Localized pages from the English pages and the TM files (port of saropa.com's ``i18n_generate.py``).

Two outputs, two strategies, as on the site:

* a localized page (``<wwwroot>/<seg>/<stem>.html``) is GENERATED from the English page through a full BeautifulSoup
  round trip (reformatting is fine, it is a build artifact). It gets translated text, ``<html lang dir>``, a
  self-canonical, the hreflang cluster of the PUBLISHED languages, ``og:locale``, links rewritten to the same
  language, re-anchored relative URLs and the language switcher;
* the English page is hand-maintained, so it gets MINIMAL, marker-delimited string insertions (the reciprocal
  hreflang alternates and the switcher): tiny, idempotent diffs.

No translation happens here. Each language's TM is read as it is; a text with no entry, or whose markup tokens do
not match the English, stays English (links and styling intact). That makes the build safe to run any time.

Public API (pure: nothing prints, every outcome is a returned object):

* ``build_pages`` builds the pages of the chosen languages and stems and returns a ``BuildResult``;
* ``gate`` (from ``hub.site.coverage``) says which languages ship and, for the others, how far they are and what to do;
* ``build_sitemap`` writes the pages sitemap for the published languages;
* the helpers below (``localize_page``, ``build_switcher_html``, ``inject_switcher``, ``rebuild_head_links``,
  ``usable_translation``, ``translator``, ``load_tm``, ``write_text`` ...) are public because the generators of the
  emergency, article, carousel and feed pages (``hub.site.generators``) need exactly the same behavior.

Publish gate: with ``locales=None`` the build ships the languages that clear ``cfg.min_publish_coverage``; naming
languages builds them even below the bar and reports it (a person asked). A language that is ready is never dropped
from the switcher or the hreflang cluster, whichever subset a run builds.

Not ported: the site wrote a markdown copy of each page (``modules.reader.markdown_sync``) and held an i18n lock;
both belong to other parts of the hub.
"""
from __future__ import annotations

import copy
import html as _html
import json
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag

from hub.site import coverage, page_config, page_io, seo
from hub.site.config import SiteConfig
from hub.site.coverage import GateReport, LocaleGate, gate, load_tm, tm_file
from hub.site.extract import _MIRROR_ATTRS, _PH_TOKEN_RE, iter_attr_units, iter_text_units, serialize_block
from hub.site.keys import make_key
from hub.site.page_config import PageBuild, parse as parse_page_build, sample_page_build
from hub.site.page_io import (UNCHANGED, WOULD_WRITE, WRITTEN, Notice, WriteFailed, read_text, write_text)

# Idempotency markers: insertions into the English pages are wrapped so a re-run replaces them cleanly.
_ALTS_OPEN, _ALTS_CLOSE = "<!--i18n-alts-->", "<!--/i18n-alts-->"
_SW_OPEN, _SW_CLOSE = "<!--i18n-switcher-->", "<!--/i18n-switcher-->"

# Placeholder parser for block re-injection: ``[[a]]`` / ``[[/a]]`` with the slash and the index letter captured.
_PH_PARSE_RE = re.compile(r"\[\[(/?)([a-z])\]\]")
# A URL is anchored when it starts with "/" (site root), "#", "//" or "scheme:"; anything else is document-relative.
_ANCHORED_URL_RE = re.compile(r"^(?:/|#|//|[a-zA-Z][a-zA-Z0-9+.\-]*:)")
# Asset folders re-pointed at RUNTIME by the site's CDN switcher: on locale pages they are anchored at the site root
# ("/scripts/app/...") instead of "../scripts/app/...", so the browser loads them directly and never races the
# script that upgrades them to the CDN on window.load (lazy images in view on a #fragment visit were 404).
_RUNTIME_MANAGED_PREFIXES = ("scripts/app/", "articles/", "emergency/")
# JSON-LD fields that hold copy; everything else (ids, URLs, enums, numbers) passes through verbatim.
_JSONLD_COPY_FIELDS = frozenset({"name", "text", "description", "headline"})
# Chrome the switcher attaches to: the floating action bar and the button the switcher is placed before.
_FAB_ROW_CLASS = "fab-row"
_DYSLEXIA_ID = "dyslexiaToggle"
_FORMAT_FIELD_RE = re.compile(r"\{([a-zA-Z_]\w*)\}")


# --- result objects -------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class PageStats:
    """What one localized page kept in English, by reason."""

    kept_english: int = 0                   # texts whose TM value was rejected (markup tokens differ)
    broken_keys: tuple[str, ...] = ()       # the keys of those texts, to find and repair them
    missing: int = 0                        # texts with no TM entry at all


@dataclass(frozen=True)
class PageResult:
    """One localized page of a run."""

    locale: str
    stem: str
    path: Path
    status: str                             # written | unchanged | would_write
    stats: PageStats = PageStats()


@dataclass(frozen=True)
class FileResult:
    """One English page or switcher-only page touched by the marker insertions."""

    path: Path
    status: str
    kind: str                               # "source" or "switcher_only"
    stem: str | None = None


@dataclass
class BuildResult:
    """Everything a run did and everything a person must know about it."""

    dry_run: bool
    gate: GateReport
    built_locales: tuple[str, ...] = ()
    forced_locales: tuple[str, ...] = ()    # built below the coverage bar because they were asked for by name
    skipped: tuple[LocaleGate, ...] = ()    # started languages not built because they are below the bar
    published: tuple[str, ...] = ()         # the languages in every switcher and hreflang cluster of this run
    pages: list[PageResult] = field(default_factory=list)
    sources: list[FileResult] = field(default_factory=list)
    warnings: list[Notice] = field(default_factory=list)
    problems: list[Notice] = field(default_factory=list)

    def _paths(self, status: str) -> list[Path]:
        """Paths of every output (pages and English pages) with the given status."""
        return [item.path for item in (*self.pages, *self.sources) if item.status == status]

    @property
    def touched(self) -> list[Path]:
        """Files this run wrote (empty on a dry run): the list to commit, by explicit path."""
        return self._paths(WRITTEN)

    @property
    def would_touch(self) -> list[Path]:
        """Files a dry run would write; empty after a real run."""
        return self._paths(WOULD_WRITE)

    @property
    def unchanged(self) -> int:
        """How many outputs already had exactly the right bytes."""
        return len(self._paths(UNCHANGED))

    def by_locale(self) -> dict[str, dict[str, int]]:
        """Per language: pages written, unchanged and would-write, and texts kept in English."""
        out: dict[str, dict[str, int]] = {}
        for page in self.pages:
            row = out.setdefault(page.locale, {WRITTEN: 0, UNCHANGED: 0, WOULD_WRITE: 0, "kept_english": 0, "missing": 0})
            row[page.status] += 1
            row["kept_english"] += page.stats.kept_english
            row["missing"] += page.stats.missing
        return out


@dataclass(frozen=True)
class SitemapResult:
    """The outcome of ``build_sitemap``."""

    path: Path | None
    status: str                             # written | unchanged | would_write | not_built
    blocks: int = 0
    locales: tuple[str, ...] = ()
    problems: tuple[Notice, ...] = ()
    warnings: tuple[Notice, ...] = ()


# --- translation lookups (shared with the generated-page generators) ---------------------------------------------

def _format_fields(text: str) -> set[str]:
    """The ``{name}`` format-field names in a text."""
    return {m.group(1) for m in _FORMAT_FIELD_RE.finditer(text)}


def usable_translation(english: str, tm: Mapping[str, str]) -> str | None:
    """The TM entry for *english*, or None when absent or when its ``{name}`` fields no longer match.

    MT can turn ``{label}`` into a translated word; such a value would print a broken placeholder, so it counts as
    missing and the caller keeps English.
    """
    translated = tm.get(make_key(english))
    if translated is None:
        return None
    fields = _format_fields(english)
    if fields and fields != _format_fields(translated):
        return None
    return translated


def translator(tm: Mapping[str, str]) -> Callable[[str], str]:
    """A one-argument ``t(english) -> translated`` bound to a TM; unknown or mangled texts stay English."""
    return lambda english: usable_translation(english, tm) or english


# --- text and attribute units ---------------------------------------------------------------------------------

def same_tokens(english: str, value: str) -> bool:
    """True when a value carries exactly the English ``[[x]]`` tokens (a stray one would show as literal text)."""
    return Counter(_PH_TOKEN_RE.findall(english)) == Counter(_PH_TOKEN_RE.findall(value))


def _ph_spacing(text: str) -> dict[tuple[str, str], tuple[bool, bool]]:
    """Map each ``[[x]]`` / ``[[/x]]`` token to whether whitespace flanked it."""
    spacing: dict[tuple[str, str], tuple[bool, bool]] = {}
    for m in _PH_PARSE_RE.finditer(text):
        before = m.start() > 0 and text[m.start() - 1].isspace()
        after = m.end() < len(text) and text[m.end()].isspace()
        spacing[(m.group(1), m.group(2))] = (before, after)
    return spacing


def _restore_ph_spacing(english: str, value: str) -> str:
    """Re-add spaces MT dropped around placeholders.

    MT returns ``guide[[a]](linked below)[[/a]]for details``: the tokens survive but the flanking spaces do not, so
    re-injection would glue the words around an inline element together. Only spaces the English had are restored;
    existing spacing is never removed.
    """
    spacing = _ph_spacing(english)
    out = ""
    pos = 0
    for m in _PH_PARSE_RE.finditer(value):
        before, after = spacing.get((m.group(1), m.group(2)), (False, False))
        out += value[pos:m.start()]
        if before and out and not out[-1].isspace():
            out += " "
        out += m.group(0)
        pos = m.end()
        if after and value[pos:pos + 1] and not value[pos].isspace():
            out += " "
    return out + value[pos:]


def _build_block_nodes(value: str, elements: list[Tag]) -> list | None:
    """Parse *value* into child nodes, or None when the placeholders are broken.

    Recursive descent over ``[[x]]...[[/x]]``. Each open token reuses ``elements[idx]`` (cleared, refilled with its
    parsed inner nodes, detached for re-append); a token that is unbalanced, out of order, indexed past the elements
    or used twice returns None, and so does a dropped tag (every inline element must be used exactly once), so the
    caller falls back to English cleanly.
    """
    tokens: list[tuple[str, object]] = []
    pos = 0
    for m in _PH_PARSE_RE.finditer(value):
        if m.start() > pos:
            tokens.append(("text", value[pos:m.start()]))
        tokens.append(("close" if m.group(1) else "open", ord(m.group(2)) - ord("a")))
        pos = m.end()
    if pos < len(value):
        tokens.append(("text", value[pos:]))

    used: set[int] = set()
    cursor = 0

    def parse(stop: int | None) -> list | None:
        """Parse tokens until the close token of *stop* (or the end for the top level)."""
        nonlocal cursor
        out: list = []
        while cursor < len(tokens):
            kind, data = tokens[cursor]
            if kind == "text":
                if data:
                    out.append(NavigableString(data))
                cursor += 1
            elif kind == "open":
                idx = data
                if idx >= len(elements) or idx in used:
                    return None
                used.add(idx)
                cursor += 1
                inner = parse(idx)
                if inner is None:
                    return None
                # parse(idx) stops AT the matching close token; consume it here.
                if cursor >= len(tokens) or tokens[cursor] != ("close", idx):
                    return None
                cursor += 1
                element = elements[idx]
                element.clear()
                for child in inner:
                    element.append(child)
                out.append(element.extract())
            else:
                # A close token that is not the one this level waits for is out of order.
                if data != stop:
                    return None
                return out
        return out if stop is None else None

    result = parse(None)
    if result is None or len(used) != len(elements):
        return None
    return result


def _reinject_block(block: Tag, value: str) -> bool:
    """Replace a block's content with *value*, re-applying its inline tags; False (block untouched) when broken.

    Plain translated text would silently drop links and styling, so a value whose placeholders no longer match the
    source nesting leaves the English block as it is.
    """
    english, elements = serialize_block(block)
    spaced = _restore_ph_spacing(english, value)
    # Parse into COPIES: the parser empties and detaches elements as it goes, so a failure part-way would
    # otherwise gut the English block.
    nodes = _build_block_nodes(spaced, [copy.copy(element) for element in elements])
    if nodes is None:
        return False
    block.clear()
    for node in nodes:
        block.append(node)
    return True


def _apply_text_unit(unit: tuple, value: str) -> bool:
    """Apply one text unit; False (node untouched) when its markup tokens are broken."""
    node, _key, english, lead, trail = unit
    # A de-fraggable block carries inline tags that must be re-injected.
    if not isinstance(node, NavigableString):
        return _reinject_block(node, value)
    if not same_tokens(english, value):
        return False
    node.replace_with(lead + value + trail)
    return True


def _apply_text_units(soup: BeautifulSoup, tm: Mapping[str, str], broken: list[str]) -> tuple[set[int], int]:
    """Translate text units; returns ids of the elements left in English and the count of texts with no TM entry."""
    kept: set[int] = set()
    missing = 0
    # Snapshot BEFORE mutating: a lazy generator would re-see the freshly injected translated nodes.
    for unit in list(iter_text_units(soup)):
        node, key = unit[0], unit[1]
        if key not in tm:
            missing += 1
            continue
        if _apply_text_unit(unit, tm[key]):
            continue
        broken.append(key)
        # A loose string has no descendants; its parent is what shows the text.
        holders = [node.parent] if isinstance(node, NavigableString) else [node, *node.find_all(True)]
        kept.update(id(tag) for tag in holders)
    return kept, missing


def _apply_attr_units(units: list[tuple], tm: Mapping[str, str], broken: list[str]) -> int:
    """Translate attribute units, rejecting values with stray placeholders; returns the count with no TM entry."""
    missing = 0
    for tag, attr, key, english in units:
        if key not in tm:
            missing += 1
            continue
        if same_tokens(english, tm[key]):
            tag[attr] = tm[key]
        else:
            broken.append(key)
    return missing


def apply_translations(soup: BeautifulSoup, tm: Mapping[str, str]) -> PageStats:
    """Swap each translatable unit for its translation; English stays on a miss or a broken value.

    Returns what stayed English and why. A ``data-text`` mirror overlays the visible text, so it must stay English
    wherever that text did; other attributes translate independently.
    """
    broken: list[str] = []
    kept, missing = _apply_text_units(soup, tm, broken)
    units = [u for u in iter_attr_units(soup) if not (u[1] in _MIRROR_ATTRS and id(u[0]) in kept)]
    missing += _apply_attr_units(units, tm, broken)
    return PageStats(kept_english=len(broken), broken_keys=tuple(broken), missing=missing)


# --- links and URLs -------------------------------------------------------------------------------------------

def rewrite_internal_links(soup: BeautifulSoup, cfg: SiteConfig, tag: str, mapping: Mapping[str, str] | None = None) -> None:
    """Point same-site links at the matching localized URL where one exists; query and hash survive untouched."""
    mapping = seo.path_to_stem(cfg) if mapping is None else mapping
    for a in soup.find_all("a", href=True):
        href = a["href"]
        m = re.match(r"^([^?#]*)([?#].*)?$", href)
        stem = mapping.get(m.group(1))
        if stem is not None:
            a["href"] = seo.local_href(cfg, tag, stem) + (m.group(2) or "")


def reanchor_url(url: str, prefix: str = "../") -> str:
    """Re-anchor a document-relative URL so it resolves from a locale folder.

    *prefix* is the ``../`` run that reaches the site root from the page. Runtime-managed asset folders get an
    absolute ``/`` instead. Already anchored URLs (root, fragment, protocol, scheme) are not touched.
    """
    stripped = url.strip()
    if not stripped or _ANCHORED_URL_RE.match(stripped):
        return url
    if stripped.startswith(_RUNTIME_MANAGED_PREFIXES):
        return "/" + stripped
    return prefix + stripped


def reanchor_srcset(value: str, prefix: str = "../") -> str:
    """Re-anchor every candidate URL of a ``srcset`` / ``imagesrcset`` list."""
    out = []
    for entry in value.split(","):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split(None, 1)
        parts[0] = reanchor_url(parts[0], prefix)
        out.append(" ".join(parts))
    return ", ".join(out)


def reanchor_relative_urls(soup: BeautifulSoup, cfg: SiteConfig, stem: str) -> None:
    """Re-anchor all document-relative asset URLs of a localized page to the site root.

    Runs LAST so it also covers URLs the earlier steps emitted; links already rewritten to ``/<seg>/...`` and the
    absolute head links start with ``/`` or a scheme and are skipped. Depth differs per page nesting level.
    """
    prefix = "../" * (1 + seo.locale_depth(cfg, stem))
    for tag in soup.find_all(True):
        for attr in ("src", "href", "poster"):
            value = tag.get(attr)
            if isinstance(value, str):
                tag[attr] = reanchor_url(value, prefix)
        for attr in ("srcset", "imagesrcset"):
            value = tag.get(attr)
            if isinstance(value, str):
                tag[attr] = reanchor_srcset(value, prefix)


# --- JSON-LD --------------------------------------------------------------------------------------------------

def translate_jsonld(soup: BeautifulSoup, tm: Mapping[str, str]) -> None:
    """Translate copy inside JSON-LD with the page's existing translations (no new MT).

    JSON-LD sits in ``<script>``, a never-translate tag, so FAQ answers and the app description would ship English in
    every language although the same sentences are translated for the body and the meta. Each copy field is re-keyed
    with the hash the body uses; a field with no translation stays English, except a ``SoftwareApplication``
    ``description`` (unique schema text), which reuses the translated meta description. A block that does not parse is
    left verbatim.
    """
    meta = soup.find("meta", attrs={"name": "description"})
    meta_content = (meta.get("content") or "").strip() if isinstance(meta, Tag) else ""
    meta_translation = tm.get(make_key(meta_content)) if meta_content else None

    def translate_string(value: str) -> str | None:
        """The translation of one JSON-LD string with inline tokens removed (JSON-LD is plain text)."""
        translated = tm.get(make_key(value))
        return _PH_TOKEN_RE.sub("", translated) if translated is not None else None

    def walk(node: object, type_hint: str | None) -> None:
        """Replace copy fields in place, carrying the nearest ``@type`` down."""
        if isinstance(node, dict):
            node_type = node.get("@type") if isinstance(node.get("@type"), str) else type_hint
            for name, value in node.items():
                if isinstance(value, str) and name in _JSONLD_COPY_FIELDS:
                    replacement = translate_string(value)
                    if (replacement is None and name == "description" and node_type == "SoftwareApplication"
                            and meta_translation):
                        replacement = meta_translation
                    if replacement:
                        node[name] = replacement
                else:
                    walk(value, node_type)
        elif isinstance(node, list):
            for item in node:
                walk(item, type_hint)

    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if not script.string:
            continue
        try:
            data = json.loads(script.string)
        except (ValueError, TypeError):
            continue  # malformed or templated block: left verbatim
        walk(data, None)
        script.string.replace_with(json.dumps(data, ensure_ascii=False, indent=2))


# --- switcher -------------------------------------------------------------------------------------------------

def build_switcher_html(cfg: SiteConfig, pb: PageBuild, stem: str, current: str, available: Iterable[str]) -> str:
    """The language switcher of the floating action bar: the source language plus every published one.

    The current language carries ``aria-current``; ``hreflang`` on each link reinforces the cluster. The trigger is an
    icon-only round button like the other floating buttons. Links are real anchors, so it works without JavaScript.
    The native name is the label; the English name rides under it as a dimmed subtitle unless it would repeat the
    native one. The accessible names are the curated ones of the page's own language (``cfg.labels_for``): the
    switcher is skipped by the translation walk, so without them a screen-reader user of a localized page would hear
    English for the one control that gets them out.

    Not wrapped in markers: the localized-page path inserts it bare; the English-page path wraps it itself.
    """
    items = []
    for code in [cfg.source_locale, *available]:
        href = seo.local_english_href(cfg, stem) if code == cfg.source_locale else seo.local_href(cfg, code, stem)
        current_attr = ' aria-current="true"' if code == current else ""
        native = cfg.endonyms.get(code, code)
        english = pb.language_names.get(code, "")
        label = f'<span class="locale-switcher__native">{native}</span>'
        if english and english != native:
            label += f'<span class="locale-switcher__english">{english}</span>'
        items.append(f'<li><a hreflang="{code}" href="{href}"{current_attr}>{label}</a></li>')
    labels = cfg.labels_for(current)
    nav_label = labels["nav"]
    fab_label = labels.get("fab", "Translate")
    return (
        f'<nav class="locale-switcher" data-i18n-switcher data-i18n-skip aria-label="{nav_label}">'
        f'<button class="fab-btn locale-switcher__current" aria-haspopup="true" aria-expanded="false" '
        f'aria-label="{fab_label}" title="{nav_label}" data-fab-label="{fab_label}">'
        f'<i class="fa-duotone fa-fw fa-language" aria-hidden="true"></i></button>'
        f'<ul class="locale-switcher__menu">{"".join(items)}</ul></nav>')


def inject_switcher(soup: BeautifulSoup, cfg: SiteConfig, pb: PageBuild, stem: str, current: str,
                    available: list[str]) -> None:
    """Place the switcher in the floating action bar (before the dyslexia button when present, else last).

    A page with no floating bar (the redirect stub) gets none: there is nothing to attach it to. Any existing
    switcher is removed first so a re-run ends with exactly one.
    """
    fab_row = soup.find("div", class_=_FAB_ROW_CLASS)
    if fab_row is None:
        return
    existing = soup.find("nav", class_="locale-switcher")
    if existing is not None:
        existing.decompose()
    nav = BeautifulSoup(build_switcher_html(cfg, pb, stem, current, available), "html.parser").nav
    dyslexia = fab_row.find(id=_DYSLEXIA_ID)
    if dyslexia is not None:
        dyslexia.insert_before(nav)
    else:
        fab_row.append(nav)


# --- locale-only chrome (the two notices) ------------------------------------------------------------------------

def _same_language(cfg: SiteConfig, tag: str) -> bool:
    """True when *tag* is the source language in another region (en-GB for en-US): its reader is not a foreigner."""
    return tag.lower().split("-")[0] == cfg.source_locale.lower().split("-")[0]


def inject_legal_disclaimer(soup: BeautifulSoup, cfg: SiteConfig, pb: PageBuild, stem: str, tag: str) -> None:
    """Add the binding-English notice to a localized legal page; its text is the configured ``legal_disclaimer``.

    Legal content is machine translated per language, but only the English page is binding. The notice stays English
    on purpose: the statement about which version governs must never itself be a machine-translation artifact. It
    is added at build time to the localized output only (the English page never gets it and the walk never sees it),
    AFTER the link rewrite, so its link to the English page stays English. Layered anchors keep a changed legal page
    from breaking the build: before the tab bar, else at the top of the policy container, ``main`` or ``body``.
    """
    notice = pb.legal
    # The source language itself is the binding one; the notice is for the other languages (en-GB included, as on the site).
    if notice is None or stem != notice.stem or tag == cfg.source_locale:
        return
    language = _html.escape(pb.language_names.get(tag, tag), quote=False)
    english_link = (f'<a href="/{_html.escape(cfg.pages[stem], quote=True)}">'
                    f'{_html.escape(notice.english_link_text, quote=False)}</a>')
    contact = _html.escape(notice.contact_email, quote=False)
    contact_link = f'<a href="mailto:{contact}">{contact}</a>'
    message = (_html.escape(notice.message, quote=False).replace("{language}", language)
               .replace("{english_link}", english_link).replace("{contact_link}", contact_link))
    # role="note" plus an info icon (the icon kit only ships duotone + brands); data-i18n-skip keeps a later extract
    # off the notice.
    markup = ('<aside class="legal-mt-disclaimer" role="note" data-i18n-skip>'
              '<i class="fa-duotone fa-fw fa-circle-info" aria-hidden="true"></i>'
              f'<p class="legal-mt-disclaimer__text">{message}</p></aside>')
    banner = BeautifulSoup(markup, "html.parser").aside
    anchor = soup.find("div", class_=notice.insert_before_class)
    if anchor is not None:
        anchor.insert_before(banner)
        return
    container = soup.find(id=notice.container_id) or soup.find("main") or soup.body
    if container is not None:
        container.insert(0, banner)


def inject_english_content_note(soup: BeautifulSoup, cfg: SiteConfig, pb: PageBuild, stem: str, tag: str,
                               tm: Mapping[str, str]) -> None:
    """Flag links to English-only pages as English, on localized pages of a different language only.

    Article bodies stay English while the link title translates; without the note a reader could take the
    destination for a translated page. The note's text is the configured ``features_note.text``, translated through
    the TM like any text. The source language in another region (en-GB) is not a foreign reader and gets none.
    Only links whose href starts with the configured prefix count: the same link style also points at translated pages.
    """
    note = pb.features_note
    if note is None or stem != note.stem or _same_language(cfg, tag):
        return
    note_text = tm.get(make_key(note.text), note.text)
    for link_div in soup.find_all("div", class_="features-group__landing-link"):
        anchor = link_div.find("a", href=True)
        if anchor is None or not anchor["href"].startswith(note.link_prefix):
            continue
        span = soup.new_tag("span", attrs={"class": "features-group__landing-link-note"})
        span.string = note_text
        # A sibling of the link, not inside it: the note is information, not part of the click target.
        link_div.append(span)


# --- one localized page -----------------------------------------------------------------------------------------

def localize_page(source_html: str, cfg: SiteConfig, pb: PageBuild, stem: str, tag: str, available: list[str],
                  tm: Mapping[str, str]) -> tuple[str, PageStats]:
    """Render one localized page from the English page text; returns the HTML and what stayed English.

    The step order is the site's and matters: translate, rewrite links, set lang/dir, add the two notices (after the
    link rewrite), rebuild the head links, set og and inLanguage, THEN translate the JSON-LD (so the inLanguage edit
    is parsed in, not overwritten), place the switcher, and re-anchor relative URLs last.
    """
    soup = BeautifulSoup(source_html, "html.parser")
    stats = apply_translations(soup, tm)
    rewrite_internal_links(soup, cfg, tag)
    seo.set_lang_dir(soup, cfg, tag)
    inject_legal_disclaimer(soup, cfg, pb, stem, tag)
    inject_english_content_note(soup, cfg, pb, stem, tag, tm)
    self_url = seo.locale_url(cfg, tag, stem)
    seo.rebuild_head_links(soup, cfg, pb, stem, available, self_url)
    seo.set_og_and_inlanguage(soup, cfg, tag, self_url)
    translate_jsonld(soup, tm)
    inject_switcher(soup, cfg, pb, stem, tag, available)
    reanchor_relative_urls(soup, cfg, stem)
    return str(soup), stats


# --- the English pages: minimal, marker-delimited insertions --------------------------------------------------------

def _replace_marked(text: str, open_m: str, close_m: str, payload: str) -> tuple[str, bool]:
    """Replace an existing marked block; returns ``(text, found)``."""
    pat = re.compile(re.escape(open_m) + r".*?" + re.escape(close_m), re.DOTALL)
    if pat.search(text):
        return pat.sub(lambda _m: payload, text), True
    return text, False


def strip_switcher(text: str) -> str:
    """Remove the marked switcher block and the newline plus indent before it (re-insertion adds them back)."""
    return re.sub(r"\n[ \t]*" + re.escape(_SW_OPEN) + r".*?" + re.escape(_SW_CLOSE), "", text, flags=re.DOTALL)


def update_english_text(text: str, cfg: SiteConfig, pb: PageBuild, stem: str, available: list[str]) -> str:
    """The English page text with the reciprocal hreflang alternates and the switcher added; idempotent.

    String-level so the hand-maintained file gets a tiny diff, not a full reformat. The alternates block lists the
    source alias, then each published language with its alias.
    """
    parts: list[str] = []
    alias = pb.hreflang_aliases.get(cfg.source_locale)
    if alias is not None:
        parts.append(f'\n    <link rel="alternate" hreflang="{alias}" href="{seo.english_url(cfg, stem)}" />')
    for tag in available:
        url = seo.locale_url(cfg, tag, stem)
        parts.append(f'\n    <link rel="alternate" hreflang="{tag}" href="{url}" />')
        alias = pb.hreflang_aliases.get(tag)
        if alias is not None:
            parts.append(f'\n    <link rel="alternate" hreflang="{alias}" href="{url}" />')
    alts = _ALTS_OPEN + "".join(parts) + _ALTS_CLOSE
    text, found = _replace_marked(text, _ALTS_OPEN, _ALTS_CLOSE, alts)
    if not found:
        # First run: anchor after the x-default alternate the page already carries.
        anchor = re.search(r'<link rel="alternate" hreflang="x-default"[^>]*>', text)
        if anchor:
            text = text[:anchor.end()] + "\n    " + alts + text[anchor.end():]
    # Drop any prior switcher and re-insert: an in-place replace would strand one that sat elsewhere (it used to
    # live in the masthead).
    text = strip_switcher(text)
    switcher = _SW_OPEN + build_switcher_html(cfg, pb, stem, cfg.source_locale, available) + _SW_CLOSE
    # Before the dyslexia toggle so it joins the preference buttons; a page with no such button gets none.
    anchor = re.search(r'\n([ \t]*)<button\b[^>]*?\bid="' + _DYSLEXIA_ID + '"', text, re.DOTALL)
    if anchor:
        text = text[:anchor.start()] + f"\n{anchor.group(1)}{switcher}" + text[anchor.start():]
    return text


def update_switcher_only_text(text: str, cfg: SiteConfig, pb: PageBuild, available: list[str]) -> str | None:
    """A switcher-only page text with the homepage-pointing switcher injected; None when it has no anchor for it.

    These pages have a floating bar but no translated versions, so every link goes to the homepage of that language
    (the first page of the site's list, the one served at the root).
    """
    home = next((stem for stem, path in cfg.pages.items() if path == ""), None)
    if home is None:
        return None
    text = strip_switcher(text)
    # Collapse the blank lines the removal left between the bar's opening tag and the next button.
    text = re.sub(r'(class="fab-row[^"]*"[^>]*>)(\s*\n(?:[ \t]*\n)+)([ \t]*<button)', r'\1\n\3', text)
    switcher = _SW_OPEN + build_switcher_html(cfg, pb, home, cfg.source_locale, available) + _SW_CLOSE
    anchor = re.search(r'\n([ \t]*)<button\b[^>]*?\bid="' + _DYSLEXIA_ID + '"', text, re.DOTALL)
    if not anchor:
        return None
    return text[:anchor.start()] + f"\n{anchor.group(1)}{switcher}" + text[anchor.start():]


def switcher_only_pages(root: Path, cfg: SiteConfig) -> list[str]:
    """Wwwroot-relative switcher-only pages: the listed pages plus every ``index.html`` under the listed prefixes.

    The prefixes hold generated subtrees that grow, so a hand-kept list would go stale; ``**/`` also matches zero
    folders, so a prefix's own index counts. Sorted, so runs are stable.
    """
    base = Path(root) / cfg.wwwroot
    pages = set(cfg.switcher_only_pages)
    for prefix in cfg.switcher_only_prefixes:
        for page in base.glob(prefix + "**/index.html"):
            pages.add(page.relative_to(base).as_posix())
    return sorted(pages)


# --- the build ------------------------------------------------------------------------------------------------

def order_locales(cfg: SiteConfig, tags: Iterable[str]) -> list[str]:
    """Languages in switcher order: the UK variant first (it groups with English), then the rest sorted."""
    unique = set(tags)
    first = [cfg.uk_locale] if cfg.uk_locale in unique else []
    return first + sorted(unique - set(first))


def build_pages(root: Path, cfg: SiteConfig, locales: Iterable[str] | None, stems: Iterable[str] | None, *,
                update_source: bool, dry_run: bool = False, force: bool = False,
                on_page: Callable[[str, str], None] | None = None) -> BuildResult:
    """Build localized pages; returns a ``BuildResult`` (nothing is printed, a dry run writes nothing).

    *locales*: ``None`` builds every language that clears ``cfg.min_publish_coverage``. A list builds exactly those,
    even below the bar (a person asked): each such language is reported in ``forced_locales`` with how far it is. A
    named language that has no TM file at all would be an English page under a foreign ``lang``; it is refused with a
    problem unless *force* is True.
    *stems*: the pages to build (``None`` = all pages of ``cfg.pages``).
    *update_source*: also add the reciprocal alternates and the switcher to the English pages and the switcher-only
    pages. Every published language is listed there, whichever subset this run builds.
    *on_page(stem, locale)* fires after each file (the source locale for an English page) to drive a progress bar.

    Raises ``SiteConfigError`` when the ``page_build`` section is invalid; everything else comes back in the result.
    """
    root = Path(root)
    pb = parse_page_build(cfg)
    result = BuildResult(dry_run=dry_run, gate=GateReport(cfg.min_publish_coverage, ()))
    requested = None if locales is None else list(dict.fromkeys(locales))
    stem_list: list[str] = []
    for stem in (sorted(cfg.pages) if stems is None else list(dict.fromkeys(stems))):
        if stem in cfg.pages:
            stem_list.append(stem)
        else:
            result.problems.append(Notice("site_build.unknown_stem", {"stem": stem, "valid": ", ".join(sorted(cfg.pages))}, stem=stem))

    # The gate reads the whole page pool (every page, not only the requested ones): coverage is a property of the
    # language, so a one-page run must not make a language look finished.
    read_problems: list[Notice] = []
    pool = coverage.page_pool(root, cfg, problems=read_problems)
    started = coverage.started_locales(root, cfg, pb)
    judged = list(dict.fromkeys([*started, *(requested or [])]))
    report = gate(root, cfg, judged, pb=pb, pool=pool)
    result.gate = report
    result.problems.extend(report.problems)
    shipping = order_locales(cfg, report.shipping)
    result.skipped = tuple(g for g in report.locales if g.started and not g.ships and (requested is None or g.locale not in requested))

    # Which languages this run builds.
    if requested is None:
        build_set = list(shipping)
    else:
        build_set = []
        for tag in requested:
            verdict = report.verdict(tag)
            if verdict is not None and not verdict.started and not force:
                result.problems.append(Notice("site_build.not_started_refused", {"locale": tag, "path": tm_file(root, cfg, tag)},
                                              tm_file(root, cfg, tag), tag))
                continue
            build_set.append(tag)
            if verdict is not None and not verdict.ships:
                result.forced_locales += (tag,)
                result.warnings.append(Notice("site_build.forced_below_bar", {"locale": tag, "percent": int(verdict.ratio * 100),
                                                                              "bar": round(cfg.min_publish_coverage * 100),
                                                                              "detail": verdict.message}, locale=tag))
    # The cluster lists every ready language plus any forced one that now has a page; a ready language is never dropped.
    published = order_locales(cfg, [*shipping, *build_set]) if (build_set or shipping) else []
    result.built_locales = tuple(build_set)
    result.published = tuple(published)
    if not build_set:
        # Nothing to build: the English pages are left alone (stripping the switcher would drop what is ready).
        if requested is None:
            result.warnings.append(Notice("site_build.nothing_ships", {"bar": round(cfg.min_publish_coverage * 100)}))
        return result

    for tag in dict.fromkeys([cfg.source_locale, *published]):
        if tag not in cfg.endonyms:
            result.warnings.append(Notice("site_build.endonym_missing", {"locale": tag}, locale=tag))

    sources: dict[str, str] = {}
    for stem in stem_list:
        page = seo.source_file(root, cfg, stem)
        try:
            sources[stem] = read_text(page)
        except (OSError, UnicodeDecodeError) as exc:
            reason = "missing" if isinstance(exc, FileNotFoundError) else str(exc)
            result.problems.append(Notice("site_build.page_unreadable", {"stem": stem, "path": page, "reason": reason}, page, None, stem))

    # With update_source the localized pages are made from the English text AS IT WILL BE after the marker insertions.
    # Made from the text before them, the first run's pages would lack the marker comments the English page carries
    # from then on, and the second run would rewrite every page for that alone (the site had this two-run settle).
    inputs = ({stem: update_english_text(text, cfg, pb, stem, published) for stem, text in sources.items()}
              if update_source else sources)
    for tag in build_set:
        tm_problems: list[Notice] = []
        tm = load_tm(root, cfg, tag, tm_problems)
        result.problems.extend(tm_problems)
        for stem, source_html in inputs.items():
            out = seo.output_file(root, cfg, tag, stem)
            html, stats = localize_page(source_html, cfg, pb, stem, tag, published, tm)
            try:
                status = write_text(out, html, dry_run=dry_run, locale=tag, stem=stem)
            except WriteFailed as exc:
                result.problems.append(exc.notice)
                continue
            result.pages.append(PageResult(tag, stem, out, status, stats))
            if stats.kept_english:
                result.warnings.append(Notice("site_build.broken_markup", {"locale": tag, "stem": stem, "count": stats.kept_english},
                                              out, tag, stem))
            if on_page is not None:
                on_page(stem, tag)

    if update_source:
        _update_sources(root, cfg, pb, inputs, result, dry_run, on_page)
    return result


def _update_sources(root: Path, cfg: SiteConfig, pb: PageBuild, updated: Mapping[str, str],
                    result: BuildResult, dry_run: bool, on_page: Callable[[str, str], None] | None) -> None:
    """Write the English pages (already carrying the alternates and switcher) and inject the switcher-only pages."""
    published = list(result.published)
    for stem, text in updated.items():
        path = seo.source_file(root, cfg, stem)
        try:
            status = write_text(path, text, dry_run=dry_run, stem=stem)
        except WriteFailed as exc:
            result.problems.append(exc.notice)
            continue
        result.sources.append(FileResult(path, status, "source", stem))
        if on_page is not None:
            on_page(stem, cfg.source_locale)
    base = Path(root) / cfg.wwwroot
    for rel in switcher_only_pages(root, cfg):
        path = base / rel
        try:
            text = read_text(path)
        except FileNotFoundError:
            # A listed page that does not exist is skipped: it may be generated later.
            continue
        except (OSError, UnicodeDecodeError) as exc:
            result.problems.append(Notice("site_build.page_unreadable", {"stem": rel, "path": path, "reason": str(exc)}, path))
            continue
        new_text = update_switcher_only_text(text, cfg, pb, published)
        if new_text is None:
            result.warnings.append(Notice("site_build.switcher_anchor_missing", {"path": path}, path))
            continue
        try:
            status = write_text(path, new_text, dry_run=dry_run)
        except WriteFailed as exc:
            result.problems.append(exc.notice)
            continue
        result.sources.append(FileResult(path, status, "switcher_only"))


def build_sitemap(root: Path, cfg: SiteConfig, locales: Iterable[str] | None = None, *, dry_run: bool = False,
                  news_lastmod: str | None = None, today: str | None = None) -> SitemapResult:
    """Write the pages sitemap with hreflang alternates for the READY languages only.

    *locales* ``None`` uses the languages that clear the publish bar; pass a list to list exactly those (for a run
    that just built them). English-only entries keep their recorded dates, so a rebuild changes nothing it does not
    have to. ``today`` dates URLs new to the file (inject it for a deterministic run).
    """
    root = Path(root)
    pb = parse_page_build(cfg)
    if pb.sitemap is None:
        return SitemapResult(None, "not_built", problems=(Notice("site_build.sitemap_not_configured"),))
    report = gate(root, cfg, None, pb=pb) if locales is None else None
    tags = list(locales) if locales is not None else list(report.shipping)
    problems = tuple(report.problems) if report is not None else ()
    path = root / pb.sitemap.output
    xml, blocks = seo.render_sitemap(root, cfg, pb, tags, news_lastmod=news_lastmod, today=today, sitemap_path=path)
    try:
        status = write_text(path, xml, dry_run=dry_run)
    except WriteFailed as exc:
        return SitemapResult(path, "not_built", blocks, tuple(sorted(set(tags))), problems + (exc.notice,))
    return SitemapResult(path, status, blocks, tuple(sorted(set(tags))), problems)


__all__ = [
    "BuildResult", "FileResult", "GateReport", "LocaleGate", "PageResult", "PageStats", "SitemapResult",
    "apply_translations", "build_pages", "build_sitemap", "build_switcher_html", "gate", "inject_switcher",
    "load_tm", "localize_page", "order_locales", "reanchor_relative_urls", "rewrite_internal_links",
    "sample_page_build", "same_tokens", "switcher_only_pages", "translate_jsonld", "translator", "update_english_text",
    "update_switcher_only_text", "usable_translation", "write_text",
]
