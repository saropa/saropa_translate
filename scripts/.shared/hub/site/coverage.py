"""The publish gate: how much of the pages each language has translated, in words (port of the page-relevant parts of
saropa.com's ``i18n_audit.py``: ``started_locales``, ``ready_locales``, ``compute_gaps`` and ``LocaleGap``).

The rule the site holds itself to, kept exactly: a language ships only when its coverage reaches
``cfg.min_publish_coverage`` (0.90 on saropa.com). Coverage is the words of English texts that have a correct
translation divided by all words of the page texts. What counts and what does not:

* a text with a translation in the language's TM file counts;
* a text with no TM entry (missing) does not;
* a text the made-by file labels ``english`` (the engine kept English) is a FAILED fallback and does not count,
  because it ships English under a foreign ``lang``; the one exception is a text made only of brand terms and symbols,
  which is correct in every language and counts (brand-only);
* the pool is the page texts only (the HTML pages), not the carousel or generated catalogs: those degrade to English
  without breaking a finished page, so they must not block it.

``gate`` returns a ``GateReport`` of plain-words results, not a bool: for every language how far it is, how many words
are missing, and what to do next.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub.adapters import html_tm
from hub.l10n import t
from hub.site.config import SiteConfig
from hub.site.extract import extract_catalog
from hub.site.page_config import PageBuild
from hub.site.page_io import Notice
from hub.site.seo import source_file
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Words of an English text: whitespace-separated pieces (the site's measure).
_WORD = re.compile(r"\S+")
# A BCP 47-looking TM file name; sidecars (``de.prov.json``) have a dot and never match.
_TAG = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
# Inline markup tokens and format fields are not words of copy.
_TOKEN = re.compile(r"\[\[/?[a-z]\]\]|\{[a-zA-Z_]\w*\}")


def words(text: str) -> int:
    """Word count of an English text (whitespace-separated pieces)."""
    return len(_WORD.findall(text))


# --- files ----------------------------------------------------------------------------------------------------

def tm_rel(cfg: SiteConfig, tag: str) -> str:
    """Project-relative path of a language's TM file: ``<tm_dir>/<tag>.json``."""
    return f"{cfg.tm_dir}/{tag}.json"


def tm_file(root: Path, cfg: SiteConfig, tag: str) -> Path:
    """Absolute path of a language's TM file."""
    return Path(root) / tm_rel(cfg, tag)


def _read_json_object(path: Path) -> dict:
    """A JSON object from a file; ``ValueError`` when it is not one. The caller adds the file name to the message."""
    # The file path is passed to loads so a bad-JSON error names the file too (the read already does).
    data = safe_read.loads(safe_read.read_bytes(path, "coverage._read_json_object").decode("utf-8-sig"), "coverage._read_json_object", path)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


def load_tm(root: Path, cfg: SiteConfig, tag: str, problems: list[Notice] | None = None) -> dict[str, str]:
    """The TM of a language, ``{key: translation}``; empty when it has no file or the file cannot be read.

    An unreadable file is recorded in *problems* (when given) so the person is told, instead of the language quietly
    building as all English. Non-text values are skipped: only text can be shown on a page.
    """
    path = tm_file(root, cfg, tag)
    if not path.is_file():
        return {}
    try:
        data = _read_json_object(path)
    except (OSError, ValueError) as exc:
        if problems is not None:
            problems.append(Notice("site_build.tm_unreadable", {"locale": tag, "path": path, "reason": str(exc)}, path, tag))
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)}


def english_keys(root: Path, cfg: SiteConfig, tag: str) -> set[str]:
    """Keys the language's made-by file records as kept English (the site's ``english`` label, any shape).

    ``html_tm.is_english_fallback`` judges the decoded record, so one label, a per-sentence list and the tool's own
    object record are all understood. No made-by file (or an unreadable one) means nothing was recorded.
    """
    path = Path(root) / html_tm.provenance_path(tm_rel(cfg, tag))
    if not path.is_file():
        return set()
    try:
        data = _read_json_object(path)
    except (OSError, ValueError):
        return set()
    return {key for key, record in data.items() if html_tm.is_english_fallback(record)}


def known_tags(cfg: SiteConfig, pb: PageBuild) -> set[str]:
    """The language tags the site knows (named, labeled or given a segment), source locale excluded.

    A TM file for any other name (a baseline file, a sidecar) is not a language and never counts as started.
    """
    tags = {*pb.language_names, *cfg.endonyms, *cfg.switcher_labels, *cfg.path_segments, *cfg.og_locales, cfg.uk_locale}
    tags.discard(cfg.source_locale)
    return tags


def started_locales(root: Path, cfg: SiteConfig, pb: PageBuild) -> list[str]:
    """Languages that have a TM file, sorted. A language with none has not been started, so it is not "behind"."""
    folder = Path(root) / cfg.tm_dir
    if not folder.is_dir():
        return []
    known = known_tags(cfg, pb)
    out = []
    for path in folder.glob("*.json"):
        # ``de.prov.json`` has a dot in its stem; a language file has none.
        if _TAG.match(path.stem) and (not known or path.stem in known) and path.stem != cfg.source_locale:
            out.append(path.stem)
    return sorted(out)


# --- the pool -------------------------------------------------------------------------------------------------

def page_pool(root: Path, cfg: SiteConfig, stems: Iterable[str] | None = None,
              problems: list[Notice] | None = None) -> dict[str, str]:
    """``{key: english}`` of the page texts of *stems* (default: every page), read live from the English pages.

    Read live, not from the stored catalogs, so a page edited since the last refresh is counted as it is now. A page
    that cannot be read is recorded in *problems* and left out; the pool then covers less, which the caller reports.
    """
    pool: dict[str, str] = {}
    for stem in (list(cfg.pages) if stems is None else stems):
        page = source_file(root, cfg, stem)
        try:
            pool.update(extract_catalog(page))
        except (OSError, UnicodeDecodeError) as exc:
            if problems is not None:
                problems.append(Notice("site_build.page_unreadable", {"stem": stem, "path": page, "reason": str(exc)}, page, None, stem))
    return pool


def is_brand_only(english: str, brand_terms: Iterable[str]) -> bool:
    """True when the text is only brand terms, markup tokens and symbols: it is correct English in every language.

    Same test as the site's translate stage: remove each brand term (whole word, case-sensitive, longest first), the
    markup tokens and the format fields; if no letter is left there is nothing to translate.
    """
    rest = _TOKEN.sub("", english)
    for term in brand_terms:
        rest = re.sub(rf"(?<!\w){re.escape(term)}(?!\w)", "", rest)
    return not any(ch.isalpha() for ch in rest)


# --- coverage -------------------------------------------------------------------------------------------------

@dataclass
class LocaleGap:
    """One language's coverage of the page texts, in words."""

    locale: str
    total: int                       # words in the pool
    done: int = 0                    # words with a translation (any engine, reviewed or not)
    brand: int = 0                   # words of brand-only texts kept English by design (counted as ready)
    failed_items: list[tuple[str, str]] = field(default_factory=list)    # kept English though translatable
    missing_items: list[tuple[str, str]] = field(default_factory=list)   # no TM entry at all

    @property
    def failed(self) -> int:
        """Words of the texts the engine kept in English although they hold real words."""
        return sum(words(eng) for _k, eng in self.failed_items)

    @property
    def missing(self) -> int:
        """Words of the texts with no TM entry."""
        return sum(words(eng) for _k, eng in self.missing_items)

    @property
    def ship_ready(self) -> int:
        """Words with a correct output: translated plus brand-only. Failed and missing do not count."""
        return self.done + self.brand

    @property
    def ratio(self) -> float:
        """ship_ready / total; 0 for an empty pool (nothing is admitted on no evidence)."""
        return self.ship_ready / self.total if self.total else 0.0


def compute_gaps(root: Path, cfg: SiteConfig, pb: PageBuild, pool: Mapping[str, str], locales: Iterable[str],
                 problems: list[Notice] | None = None) -> list[LocaleGap]:
    """Compare the English pool with each language's TM and made-by file; read only, in the order given."""
    total = sum(words(eng) for eng in pool.values())
    gaps = []
    for tag in locales:
        tm = load_tm(root, cfg, tag, problems)
        kept_english = english_keys(root, cfg, tag)
        gap = LocaleGap(locale=tag, total=total)
        for key, english in pool.items():
            n = words(english)
            if key not in tm:
                gap.missing_items.append((key, english))
            elif key in kept_english:
                # Kept English: only a brand-only text is correct that way.
                if is_brand_only(english, pb.brand_terms):
                    gap.brand += n
                else:
                    gap.failed_items.append((key, english))
            else:
                gap.done += n
        gaps.append(gap)
    return gaps


@dataclass(frozen=True)
class LocaleGate:
    """The verdict for one language: how far it is, whether it ships, and the plain sentence saying what to do."""

    locale: str
    started: bool            # has a TM file
    total_words: int
    ready_words: int
    missing_words: int
    failed_words: int
    ratio: float
    bar: float
    ships: bool
    short_by_words: int      # words still needed to reach the bar (0 when it ships)
    message: str             # plain words: where it stands, and the next step

    @property
    def percent(self) -> int:
        """Whole percent, never 100 while real work remains (same honesty rule as the site's audit)."""
        pct = int(self.ratio * 100)
        return 99 if pct >= 100 and (self.missing_words or self.failed_words) else pct


@dataclass(frozen=True)
class GateReport:
    """The verdicts of a gate run, plus the problems met while reading (an unreadable page or TM file)."""

    bar: float
    locales: tuple[LocaleGate, ...]
    problems: tuple[Notice, ...] = ()

    @property
    def shipping(self) -> tuple[str, ...]:
        """Languages that clear the bar, in the order asked."""
        return tuple(g.locale for g in self.locales if g.ships)

    def verdict(self, tag: str) -> LocaleGate | None:
        """The verdict of one language, or None when it was not part of the run."""
        return next((g for g in self.locales if g.locale == tag), None)


def _verdict(gap: LocaleGap, started: bool, bar: float) -> LocaleGate:
    """Turn one language's counts into its plain-words verdict."""
    # Floating division is compared directly with the bar; 90 of 100 words is exactly 0.90 and ships.
    ships = bool(gap.total) and started and gap.ratio >= bar
    # Words still needed: the bar's share of all words, rounded up (the epsilon absorbs float noise such as 7.000000000000001).
    need = 0 if ships else max(0, math.ceil(bar * gap.total - 1e-9) - gap.ship_ready)
    pct = int(gap.ratio * 100)
    params = {"locale": gap.locale, "percent": pct, "bar": round(bar * 100), "missing": gap.missing,
              "failed": gap.failed, "short": need}
    if ships:
        key = "site_build.gate_ships"
    elif not started:
        key = "site_build.gate_not_started"
    elif not gap.total:
        key = "site_build.gate_empty_pool"
    elif gap.failed and not gap.missing:
        key = "site_build.gate_below_failed"
    else:
        key = "site_build.gate_below"
    return LocaleGate(locale=gap.locale, started=started, total_words=gap.total, ready_words=gap.ship_ready,
                      missing_words=gap.missing, failed_words=gap.failed, ratio=gap.ratio, bar=bar, ships=ships,
                      short_by_words=need, message=t(key, **params))


def gate(root: Path, cfg: SiteConfig, locales: Iterable[str] | None = None, *, pb: PageBuild | None = None,
         pool: Mapping[str, str] | None = None) -> GateReport:
    """Per-language coverage and whether each ships; read only, runs no engine.

    ``locales=None`` judges every started language (those with a TM file). Naming a language judges it whether or
    not it has a file; a language with no file reports "not started" and never ships. *pb* and *pool* let a caller
    that already has them (the build) avoid reading the pages twice.
    """
    from hub.site import page_config

    pb = pb or page_config.parse(cfg)
    problems: list[Notice] = []
    tags = started_locales(root, cfg, pb) if locales is None else list(dict.fromkeys(locales))
    pool = page_pool(root, cfg, problems=problems) if pool is None else pool
    gaps = compute_gaps(root, cfg, pb, pool, tags, problems)
    verdicts = tuple(_verdict(g, tm_file(root, cfg, g.locale).is_file(), cfg.min_publish_coverage) for g in gaps)
    return GateReport(bar=cfg.min_publish_coverage, locales=verdicts, problems=tuple(problems))
