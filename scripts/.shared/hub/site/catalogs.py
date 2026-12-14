"""Catalog files on disk and the per-catalog scope (port of ``i18n_audit.gather_catalogs``, the site's
``_save_catalog`` and its ``_DEFAULT_STEMS`` rule).

A catalog is ``{key: english}`` for one page stem, stored as ``<catalog_dir>/<stem>.en.json``. This module is a pure
API over the project folder: nothing here prints, prompts or runs a process.

Bytes. The site writes ``json.dumps(catalog, ensure_ascii=False, indent=2, sort_keys=True)`` with no final newline
(its own Windows text mode turned each ``\\n`` into ``\\r\\n``, so the files in a Windows working tree are CRLF and
the ones in a Linux checkout LF; git stores LF, ``.gitattributes`` says ``eol=lf``). The hub reproduces exactly the
same text and controls the line ending itself, never the platform: an existing file keeps its own ending (CRLF when
every line break in it is CRLF, else LF), a new file gets LF. A file whose text is the same apart from the line
ending is "unchanged" and is not rewritten, so a refresh never shows a whole-file diff for an ending alone.

Scope. ``resolve_scope`` mirrors the site's default (every catalog except ``scope.default_exclude``, which is
``articles-generated``: 12,000+ article segments that make a run too large to start by accident), lets a run add
(``include``), drop (``exclude``), name exactly (``only``) or take everything (``include_all``), and refuses the
hard-excluded redirect pages with a plain error.
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from hub.site import sources
from hub.site.config import SiteConfig
from hub.site.extract import extract_catalog
from hub.site.sources import SiteExtractError

# The catalog file suffix: ``<stem>.en.json``.
CATALOG_SUFFIX = ".en.json"


# --- paths ---------------------------------------------------------------------------------------------------

def catalog_path(root: Path, cfg: SiteConfig, stem: str) -> Path:
    """Where the catalog of *stem* lives: ``<catalog_dir>/<stem>.en.json``."""
    return Path(root) / cfg.catalog_dir / f"{stem}{CATALOG_SUFFIX}"


def source_path(root: Path, cfg: SiteConfig, stem: str) -> Path:
    """The English page file of an HTML stem.

    A page served from a folder (its path ends in ``/``, e.g. ``features/``) lives at ``<wwwroot>/<folder>/index.html``
    so the clean folder URL serves without a redirect; every other stem is the flat ``<wwwroot>/<stem>.html``.
    """
    page = cfg.pages[stem]
    base = Path(root) / cfg.wwwroot
    if page.endswith("/"):
        return base / page.rstrip("/") / "index.html"
    return base / f"{stem}.html"


# --- scope ---------------------------------------------------------------------------------------------------

def _check_named(cfg: SiteConfig, names: Iterable[str]) -> list[str]:
    """The names as a list, each refused when hard-excluded or not a catalog of this site."""
    out: list[str] = []
    for name in names:
        # Hard-excluded first: those pages are not in the site's list, so the plainer "unknown" would mislead.
        if name in cfg.hard_excluded:
            raise SiteExtractError("site_extract.hard_excluded", stem=name)
        if name not in cfg.all_stems:
            raise SiteExtractError("site_extract.unknown_stem", stem=name, valid=", ".join(sorted(cfg.all_stems)))
        out.append(name)
    return out


def resolve_scope(cfg: SiteConfig, include: Iterable[str] | None = None, exclude: Iterable[str] | None = None,
                  only: Iterable[str] | None = None, include_all: bool = False) -> list[str]:
    """The sorted catalogs a run covers.

    Default: every catalog except ``cfg.default_exclude``. ``include_all`` keeps those too, ``include`` adds named
    ones, ``only`` replaces the whole selection, ``exclude`` removes after that. The carousel has no page of its own
    (the browser renders it on its ``page_stem`` page), so a selection holding that page also holds the carousel,
    as the site does; ``exclude`` still removes it. Raises ``SiteExtractError`` for a hard-excluded or unknown name
    and when nothing is left.
    """
    # Names are checked before any selection logic so a refused name fails the same way in every mode.
    inc = _check_named(cfg, include or [])
    exc = _check_named(cfg, exclude or [])
    if only is not None:
        chosen = set(_check_named(cfg, only))
    else:
        chosen = set(cfg.all_stems)
        # The default leaves out the catalogs too big to run by accident; asking for all keeps them.
        if not include_all:
            chosen -= set(cfg.default_exclude)
        chosen |= set(inc)
    # The carousel rides with the page that shows it (only when a carousel source is configured).
    carousel = cfg.generator(sources.CAROUSEL)
    if carousel and carousel.get("stem") in cfg.all_stems and carousel.get("page_stem", "index") in chosen:
        chosen.add(carousel["stem"])
    chosen -= set(exc)
    if not chosen:
        raise SiteExtractError("site_extract.scope_empty")
    return sorted(chosen)


# --- extraction ----------------------------------------------------------------------------------------------

def extract_stem(root: Path, cfg: SiteConfig, stem: str) -> dict[str, str]:
    """The catalog of one stem, read from its page or its data source."""
    name = sources.source_name_for_stem(cfg, stem)
    # A stem filled from data uses its source; any other stem must be a page of the site.
    if name is not None:
        return sources.extract_source(root, cfg, name)
    if stem in cfg.hard_excluded:
        raise SiteExtractError("site_extract.hard_excluded", stem=stem)
    if stem not in cfg.pages:
        # A generated or extra catalog without its generators entry cannot be built; anything else is unknown.
        if stem in cfg.all_stems:
            raise SiteExtractError("site_extract.no_generator", stem=stem)
        raise SiteExtractError("site_extract.unknown_stem", stem=stem, valid=", ".join(sorted(cfg.all_stems)))
    page = source_path(root, cfg, stem)
    if not page.is_file():
        raise SiteExtractError("site_extract.page_missing", stem=stem, path=page)
    return extract_catalog(page)


def extract_all(root: Path, cfg: SiteConfig, stems: Iterable[str]) -> dict[str, dict[str, str]]:
    """``{stem: {key: english}}`` for *stems* (read only; nothing is written)."""
    return {stem: extract_stem(root, cfg, stem) for stem in stems}


# --- bytes ---------------------------------------------------------------------------------------------------

def render_text(catalog: Mapping[str, str]) -> str:
    """The catalog as the site writes it: sorted keys, two-space indent, raw UTF-8, no final newline, LF breaks."""
    return json.dumps(dict(catalog), ensure_ascii=False, indent=2, sort_keys=True)


def _uses_crlf(data: bytes) -> bool:
    """True when the file has line breaks and every one is CRLF (a mixed file is treated as LF)."""
    return b"\n" in data and data.count(b"\r\n") == data.count(b"\n")


def render_bytes(catalog: Mapping[str, str], existing: bytes | None = None) -> bytes:
    """The bytes to store: the site's text with the line ending of *existing* (CRLF kept, else LF)."""
    text = render_text(catalog)
    if existing is not None and _uses_crlf(existing):
        text = text.replace("\n", "\r\n")
    return text.encode("utf-8")


def _read_catalog(path: Path) -> tuple[dict[str, str], bytes] | None:
    """``(catalog, raw bytes)`` of a stored file, or None when there is none; unreadable raises a plain error."""
    if not path.is_file():
        return None
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise SiteExtractError("site_extract.catalog_unreadable", path=path, reason=str(exc)) from exc
    if not isinstance(data, dict):
        raise SiteExtractError("site_extract.catalog_unreadable", path=path, reason="not a JSON object")
    return data, raw


def read_catalog(root: Path, cfg: SiteConfig, stem: str) -> dict[str, str] | None:
    """The stored catalog of *stem*, or None when its file does not exist."""
    found = _read_catalog(catalog_path(root, cfg, stem))
    return None if found is None else found[0]


# --- plan, write, refresh ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class CatalogPlan:
    """What a refresh would do (or did) for one catalog."""

    stem: str
    path: Path
    count: int                      # segments in the freshly extracted catalog
    added: tuple[str, ...]          # keys new on disk
    removed: tuple[str, ...]        # keys the stored file has and the page no longer does
    exists: bool                    # the file is already on disk
    changed: bool                   # the stored text differs (line ending alone does not count)
    skipped_empty: bool = False     # an empty extraction would erase a non-empty file: not written
    written: bool = field(default=False)


def _plan_one(root: Path, cfg: SiteConfig, stem: str, catalog: Mapping[str, str]) -> CatalogPlan:
    """Compare one fresh catalog with the stored file."""
    path = catalog_path(root, cfg, stem)
    stored = _read_catalog(path)
    old_keys = set(stored[0]) if stored else set()
    new_keys = set(catalog)
    if stored is None:
        changed = True
    else:
        # Compared on LF text: a file differing only in line ending is the same catalog.
        changed = stored[1].decode("utf-8-sig").replace("\r\n", "\n") != render_text(catalog)
    # A run that found nothing (input missing, page emptied) must not blank a catalog that has content.
    skipped = changed and not catalog and bool(old_keys)
    return CatalogPlan(stem=stem, path=path, count=len(catalog), added=tuple(sorted(new_keys - old_keys)),
                       removed=tuple(sorted(old_keys - new_keys)), exists=stored is not None,
                       changed=changed and not skipped, skipped_empty=skipped)


def plan(root: Path, cfg: SiteConfig, stems: Iterable[str],
         catalogs: Mapping[str, Mapping[str, str]] | None = None) -> list[CatalogPlan]:
    """Dry run: per stem the count, added and removed keys, writing nothing.

    Pass *catalogs* (from ``extract_all``) to reuse an extraction already done.
    """
    stems = list(stems)
    fresh = catalogs if catalogs is not None else extract_all(root, cfg, stems)
    return [_plan_one(root, cfg, stem, fresh[stem]) for stem in stems]


def write_catalog(root: Path, cfg: SiteConfig, stem: str, catalog: Mapping[str, str]) -> tuple[Path, bool]:
    """Write one catalog; returns ``(path, changed)``. Nothing is written when the text is already there.

    The file is replaced atomically (written beside, then renamed) so an interrupted run never leaves half a
    catalog, and the line ending of an existing file is kept.
    """
    path = catalog_path(root, cfg, stem)
    stored = _read_catalog(path)
    if stored is not None and stored[1].decode("utf-8-sig").replace("\r\n", "\n") == render_text(catalog):
        return path, False
    data = render_bytes(catalog, stored[1] if stored else None)
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, not text mode: the platform must not translate line endings.
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except OSError as exc:
        raise SiteExtractError("site_extract.catalog_write_failed", path=path, reason=str(exc)) from exc
    return path, True


def refresh(root: Path, cfg: SiteConfig, stems: Iterable[str],
            catalogs: Mapping[str, Mapping[str, str]] | None = None) -> list[CatalogPlan]:
    """Extract and rewrite only the catalogs that changed; returns one plan per stem, ``written`` set on those written.

    An empty extraction never replaces a non-empty file (see ``CatalogPlan.skipped_empty``).
    """
    stems = list(stems)
    fresh = catalogs if catalogs is not None else extract_all(root, cfg, stems)
    out: list[CatalogPlan] = []
    for item in plan(root, cfg, stems, fresh):
        written = False
        if item.changed:
            _path, written = write_catalog(root, cfg, item.stem, fresh[item.stem])
        out.append(replace(item, written=written))
    return out
