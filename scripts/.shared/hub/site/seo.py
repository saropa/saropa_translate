"""URLs, head links and the sitemap of the localized pages (port of the SEO half of saropa.com's ``i18n_generate.py``,
of ``i18n_config.english_url/locale_url`` and of ``sitemap_pages.py``).

The rules kept from the site, because search engines hold the site to them:

* every localized page is its own canonical (never the English page);
* the hreflang cluster of a page lists the source locale (twice: ``x-default`` and its own tag, plus its region-free
  alias) and every PUBLISHED locale with its own URL, and nothing else: no phantom alternates for a language that
  has no page;
* ``og:locale``, ``og:url`` and the JSON-LD ``inLanguage`` follow the page's own locale;
* the sitemap lists a locale's URLs only when the locale is published, and each variant lists all its siblings.

Pure functions over a ``SiteConfig`` and a ``PageBuild``; nothing here reads the TM or prints.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from bs4 import BeautifulSoup

from hub.site import page_io
from hub.site.config import SiteConfig
from hub.site.page_config import PageBuild, SitemapSpec


# --- URLs -----------------------------------------------------------------------------------------------------

def english_url(cfg: SiteConfig, stem: str) -> str:
    """Absolute source-locale URL of a page; the index page is the site root."""
    path = cfg.pages[stem]
    return cfg.site_base if path == "" else f"{cfg.site_base}/{path}"


def locale_url(cfg: SiteConfig, tag: str, stem: str) -> str:
    """Absolute localized URL: index -> ``<base>/<seg>/`` (served by index.html), others ``<base>/<seg>/<path>``."""
    seg = cfg.path_segment(tag)
    path = cfg.pages[stem]
    return f"{cfg.site_base}/{seg}/" if path == "" else f"{cfg.site_base}/{seg}/{path}"


def local_href(cfg: SiteConfig, tag: str, stem: str) -> str:
    """Root-relative localized link of a page (index -> ``/<seg>/``): works on localhost and on the live site."""
    seg = cfg.path_segment(tag)
    path = cfg.pages[stem]
    return f"/{seg}/" if path == "" else f"/{seg}/{path}"


def local_english_href(cfg: SiteConfig, stem: str) -> str:
    """Root-relative source-locale link of a page (index -> ``/``).

    Root-relative on purpose: the visible switcher links must resolve on both localhost and production; an absolute
    origin sent local testers to the live site, which does not have their pages yet. Only head links stay absolute.
    """
    path = cfg.pages[stem]
    return "/" if path == "" else f"/{path}"


def path_to_stem(cfg: SiteConfig) -> dict[str, str]:
    """Root-relative source paths that map back to a page stem, so internal links can be rewritten to the same locale.

    Anything not here (legal stubs, article pages, fragments) stays as it is. A folder page matches with and without
    its trailing slash; a flat page also matches ``.html`` and a trailing slash.
    """
    out: dict[str, str] = {}
    for stem, path in cfg.pages.items():
        if path == "":
            out["/"] = stem
            out["/index.html"] = stem
        elif path.endswith("/"):
            out[f"/{path}"] = stem
            out[f"/{path.rstrip('/')}"] = stem
        else:
            out[f"/{path}"] = stem
            out[f"/{path}/"] = stem
            out[f"/{path}.html"] = stem
    return out


def source_file(root: Path, cfg: SiteConfig, stem: str) -> Path:
    """The English page file of a stem (a folder page is ``<folder>/index.html``)."""
    path = cfg.pages[stem]
    base = Path(root) / cfg.wwwroot
    return base / path.rstrip("/") / "index.html" if path.endswith("/") else base / f"{stem}.html"


def output_file(root: Path, cfg: SiteConfig, tag: str, stem: str) -> Path:
    """Where a localized page is written: ``<wwwroot>/<seg>/<stem>.html`` or ``<seg>/<folder>/index.html``."""
    seg = cfg.path_segment(tag)
    path = cfg.pages[stem]
    base = Path(root) / cfg.wwwroot / seg
    return base / path.rstrip("/") / "index.html" if path.endswith("/") else base / f"{stem}.html"


def locale_depth(cfg: SiteConfig, stem: str) -> int:
    """Directory levels a localized page sits below its locale folder, beyond the one the locale folder itself adds."""
    path = cfg.pages[stem]
    if not path.endswith("/"):
        return 0
    # "features/" -> 0 extra; "features/emergency/" -> 1 extra.
    return path.rstrip("/").count("/")


# --- head -----------------------------------------------------------------------------------------------------

def hreflang_cluster(cfg: SiteConfig, pb: PageBuild, stem: str, available: Iterable[str]) -> list[tuple[str, str]]:
    """``(hreflang, url)`` pairs of a page: x-default, the source locale, its alias, then each published locale + alias.

    The region-free alias of a locale (en-US -> en, pt-BR -> pt) points at the same URL so a reader of a sibling
    region (en-AU, pt-PT) lands on the page that exists instead of x-default.
    """
    en = english_url(cfg, stem)
    cluster = [("x-default", en), (cfg.source_locale, en)]
    alias = pb.hreflang_aliases.get(cfg.source_locale)
    if alias is not None:
        cluster.append((alias, en))
    for tag in available:
        url = locale_url(cfg, tag, stem)
        cluster.append((tag, url))
        alias = pb.hreflang_aliases.get(tag)
        if alias is not None:
            cluster.append((alias, url))
    return cluster


def rebuild_head_links(soup: BeautifulSoup, cfg: SiteConfig, pb: PageBuild, stem: str, available: list[str],
                       self_url: str) -> None:
    """Set the self-canonical and the full hreflang cluster on a localized page (replaces any alternates it had)."""
    head = soup.head
    # A fragment without a head has nowhere to put links.
    if head is None:
        return
    for link in head.find_all("link", rel=lambda v: v and "canonical" in v):
        link["href"] = self_url
    # The source page may carry alternates (the marked block); the cluster is rebuilt from the published set.
    for link in head.find_all("link", attrs={"hreflang": True}):
        link.decompose()
    for code, url in hreflang_cluster(cfg, pb, stem, available):
        tag = soup.new_tag("link", rel="alternate", href=url)
        tag["hreflang"] = code
        head.append(tag)


def set_og_and_inlanguage(soup: BeautifulSoup, cfg: SiteConfig, tag: str, self_url: str) -> None:
    """Localize ``og:locale``, ``og:url`` and the JSON-LD ``inLanguage`` of a page.

    ``og:url`` must be the page's own URL: left alone, every localized page advertised the English page and social
    crawlers consolidated the locale signals onto it.
    """
    meta = soup.find("meta", attrs={"property": "og:locale"})
    if meta is not None:
        meta["content"] = cfg.og_locale(tag)
    og_url = soup.find("meta", attrs={"property": "og:url"})
    if og_url is not None:
        og_url["content"] = self_url
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if script.string and "inLanguage" in script.string:
            # A function replacement, so a locale tag can never be read as a group reference.
            fixed = re.sub(r'("inLanguage"\s*:\s*")[^"]*(")', lambda m: m.group(1) + tag + m.group(2), script.string)
            script.string.replace_with(fixed)


def set_lang_dir(soup: BeautifulSoup, cfg: SiteConfig, tag: str) -> None:
    """``<html lang>`` and ``dir``: right-to-left locales get ``dir="rtl"`` so the page's RTL style layer applies."""
    if soup.html is not None:
        soup.html["lang"] = tag
        soup.html["dir"] = "rtl" if cfg.is_rtl(tag) else "ltr"


# --- sitemap ----------------------------------------------------------------------------------------------------

# A <url> block's <loc> + <lastmod> pair, to keep the curated dates of the current file.
_URL_LASTMOD_RE = re.compile(r"<url>\s*<loc>([^<]+)</loc>.*?<lastmod>([^<]+)</lastmod>", re.DOTALL)
_CANONICAL_RE = re.compile(r'<link rel="canonical" href="([^"]+)"')
_MODIFIED_RE = re.compile(r'"dateModified":\s*"(\d{4}-\d{2}-\d{2})"')


def _alternates(cfg: SiteConfig, pb: PageBuild, stem: str, locales: Iterable[str]) -> list[str]:
    """The xhtml:link lines inside every variant of a page: source, x-default, alias, then each published locale.

    The same block goes into every variant (Google needs the confirmation both ways), so it is built once.
    """
    en = xml_escape(english_url(cfg, stem))
    lines = [f'    <xhtml:link rel="alternate" hreflang="{cfg.source_locale}" href="{en}"/>',
             f'    <xhtml:link rel="alternate" hreflang="x-default" href="{en}"/>']
    alias = pb.hreflang_aliases.get(cfg.source_locale)
    if alias is not None:
        lines.append(f'    <xhtml:link rel="alternate" hreflang="{alias}" href="{en}"/>')
    for tag in locales:
        url = xml_escape(locale_url(cfg, tag, stem))
        lines.append(f'    <xhtml:link rel="alternate" hreflang="{tag}" href="{url}"/>')
        alias = pb.hreflang_aliases.get(tag)
        if alias is not None:
            lines.append(f'    <xhtml:link rel="alternate" hreflang="{alias}" href="{url}"/>')
    return lines


def _url_block(loc: str, lastmod: str, alternates: Iterable[str] = ()) -> str:
    """One ``<url>`` block; no alternates means an entry that has no localized siblings."""
    return "\n".join(["  <url>", f"    <loc>{xml_escape(loc)}</loc>", f"    <lastmod>{lastmod}</lastmod>",
                      *alternates, "  </url>"])


def _existing_lastmods(path: Path) -> dict[str, str]:
    """URL -> lastmod of the current sitemap, so curated dates survive a rebuild; empty when unreadable."""
    try:
        text = page_io.read_text(path)
    except (OSError, UnicodeDecodeError):
        return {}
    return {loc.strip(): lastmod.strip() for loc, lastmod in _URL_LASTMOD_RE.findall(text)}


def _globbed_entries(root: Path, cfg: SiteConfig, spec: SitemapSpec) -> list[tuple[str, str]]:
    """``(path under the origin, lastmod or "")`` of generated pages found by the configured globs, sorted.

    Read from the written pages, not from their sources: the sitemap stays offline and matches what is on disk, and a
    removed page drops out on its own. A page carrying the skip marker (a thin fallback page) is left out, as is a
    page whose canonical is not on this site (it is not generator output).
    """
    base = Path(root) / cfg.wwwroot
    found: set[tuple[str, str]] = set()
    for pattern, marker in spec.page_globs:
        for page in base.glob(pattern):
            try:
                text = page_io.read_text(page)
            except (OSError, UnicodeDecodeError):
                continue
            canonical, modified = _CANONICAL_RE.search(text), _MODIFIED_RE.search(text)
            if (marker and marker in text) or not canonical or not canonical.group(1).startswith(cfg.site_base):
                continue
            found.add((canonical.group(1)[len(cfg.site_base):], modified.group(1) if modified else ""))
    return sorted(found)


def render_sitemap(root: Path, cfg: SiteConfig, pb: PageBuild, locales: Iterable[str], *,
                   news_lastmod: str | None = None, today: str | None = None,
                   sitemap_path: Path | None = None) -> tuple[str, int]:
    """``(xml text, block count)`` of the pages sitemap for the published *locales* (sorted, so diffs stay stable).

    Raises ``ValueError`` when the config has no sitemap section (the caller turns that into a plain problem).
    """
    spec = pb.sitemap
    if spec is None:
        raise ValueError("no sitemap section")
    today = today or date.today().isoformat()
    path = sitemap_path or Path(root) / spec.output
    existing = _existing_lastmods(path)
    ready = tuple(sorted(set(locales)))

    def kept(url: str) -> str:
        """The recorded date of a URL, else today (a new URL is dated by the run that adds it)."""
        return existing.get(url, today)

    def news(url: str) -> str:
        """Every news variant tracks the newest article date so crawlers see one freshness across the languages."""
        return news_lastmod or kept(url)

    blocks: list[str] = []
    for stem in spec.localized_stems:
        alternates = _alternates(cfg, pb, stem, ready)
        # The source page leads so the file reads root-down.
        urls = [english_url(cfg, stem), *(locale_url(cfg, tag, stem) for tag in ready)]
        dated: Callable[[str], str] = news if stem == spec.news_stem else kept
        blocks += [_url_block(url, dated(url), alternates) for url in urls]
    # English-only entries: curated dates are kept, the config's date seeds a new one.
    for rel, default in spec.english_only:
        url = f"{cfg.site_base}{rel}"
        blocks.append(_url_block(url, existing.get(url, default)))
    for rel, lastmod in _globbed_entries(root, cfg, spec):
        url = f"{cfg.site_base}{rel}"
        # An undated page keeps the date it already had (first build: today).
        blocks.append(_url_block(url, lastmod or existing.get(url, today)))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
           '        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "\n".join(blocks) + "\n</urlset>\n")
    return xml, len(blocks)
