"""Generator side of saropa.com's localization: emergency pages, article pages, the carousel and feed JSON.

Port of ``emergency_pages/generator.py`` (the localized half), ``i18n_generate_articles.py``,
``generate_localized_features`` of ``i18n_features.py`` and ``i18n_feed.py``. Pure API: nothing prints and nothing
spawns; each ``generate_*`` returns a ``GenResult`` (files written or unchanged, per-locale counts, kept-English
counts, warnings with their fix, problems with what/why/what to do and the path). Writes are atomic (temp file then
replace) and byte-stable: a file whose bytes already match is left alone, and ``dry_run`` writes nothing but reports
what would change. ``output_root`` redirects every write (reads still come from the project) so a check can compare
the output with a site's files without touching them.

Config. Each generator reads a section of the project config's ``site.generators`` block, validated here. The names
differ from the extraction sections of ``hub.site.sources`` on purpose: that module refuses unknown keys in
``emergency`` and ``articles``, so the page settings live in their own sections and the shared inputs (the articles
folder, the features file, the English-content note, the sentence templates) are READ from the extraction sections,
never repeated. ``sample_sections()`` returns the real saropa.com values::

    "emergency_pages": {                      # localized copies of the English emergency pages
      "folder_pattern": "emergency(-[a-z]{2})?",     # regex of the page folders under wwwroot (landing + countries)
      "min_translated_share": 0.6,                   # below this a copy is noindex and out of hreflang
      "count_placeholder": "248",                    # the number the landing-page strings carry in the TM
      "hreflang_aliases": {"en-US": "en", "pt-BR": "pt"}   # optional; region-free alias per locale
    },
    "article_pages": {                        # localized article pages + reciprocal links on the English ones
      "url_segment": "articles", "switcher_anchor_id": "dyslexiaToggle",
      "hreflang_aliases": {"en-US": "en", "pt-BR": "pt"}   # optional
    },
    "carousel_output": {"output": "data/features.json"},   # per locale: wwwroot/<segment>/<output>
    "feed": {                                 # the /news card feed
      "source": "wwwroot/data/feed.json", "output": "data/feed.json",
      "article_fields": ["title", "subtitle", "intro"], "post_fields": ["title", "postText"]
    }

Read from other sections: ``generators.emergency`` (the English catalog strings: sentence templates with
``{field}`` slots and the known labels), ``generators.articles.articles_dir`` (where the English articles are),
``generators.carousel.features`` / ``fields`` (the carousel data and its translatable fields, walked by the same
function the extractor uses) and ``generators.previews.english_content_note`` (the note the feed needs).

What differs from the site, on purpose (no site code is imported or run):

* Emergency pages. The site renders them from Python templates, calling ``t()`` on each string. Here the English
  page the site already wrote is localized by walking its DOM (as hand-written pages are): every text unit is
  swapped for its TM value; a sentence built from a template with ``{field}`` slots (``In {name}, call {number}``)
  is matched against the catalog's templates and its translation filled with the page's own values; a title,
  heading or breadcrumb that is a name plus a known label ("France Emergency Numbers") gets the label translated.
  Not reproduced: the translated-heading anchor ids, the local-language label spans on service headings, the
  ``index.md`` copies, the redirect stubs, the sitemap and the English-page update (those stay with the site's own
  generator / ``hub.site.seo``).
* Articles. Ported behavior for behavior from ``i18n_generate_articles.py`` (head links, switcher, links, JSON-LD,
  relative URLs, English reciprocal block). The Markdown copy is not written.
* Carousel and feed. Same field walk, same token checks, same JSON layout as the site.
"""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from bs4 import BeautifulSoup, NavigableString, Tag

from hub.l10n import t
from hub.site import sources
from hub.site.config import SiteConfig
from hub.site.extract import iter_attr_units, iter_text_units, serialize_block
from hub.site.keys import make_key, normalize
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Generator section names owned by this module (see the module docstring for why they differ from the sources').
EMERGENCY_PAGES, ARTICLE_PAGES, CAROUSEL_OUTPUT, FEED = "emergency_pages", "article_pages", "carousel_output", "feed"
SECTION_NAMES = (EMERGENCY_PAGES, ARTICLE_PAGES, CAROUSEL_OUTPUT, FEED)

# The site's region-free hreflang aliases (en-US also answers "en", pt-BR also answers "pt").
DEFAULT_HREFLANG_ALIASES = {"en-US": "en", "pt-BR": "pt"}
DEFAULT_MIN_SHARE = 0.6
DEFAULT_FEED_ARTICLE_FIELDS = ("title", "subtitle", "intro")
DEFAULT_FEED_POST_FIELDS = ("title", "postText")

# Allowed keys per section; any other key is refused so a typo cannot silently drop a setting.
_SECTION_KEYS = {
    EMERGENCY_PAGES: ("folder_pattern", "min_translated_share", "count_placeholder", "hreflang_aliases"),
    ARTICLE_PAGES: ("url_segment", "switcher_anchor_id", "hreflang_aliases"),
    CAROUSEL_OUTPUT: ("output",),
    FEED: ("source", "output", "article_fields", "post_fields"),
}

# Inline placeholder tokens of a de-fragmented block ([[a]] ... [[/a]]).
_PH_TOKEN_RE = re.compile(r"\[\[/?[a-z]\]\]")
_PH_PARSE_RE = re.compile(r"\[\[(/?)([a-z])\]\]")
# A document-relative URL (no leading slash, fragment, scheme) resolves against the page's folder.
_ANCHORED_URL_RE = re.compile(r"^(?:/|#|//|[a-zA-Z][a-zA-Z0-9+.\-]*:)")
# Asset prefixes the site's runtime CDN switcher manages; they are anchored at the root, never made relative.
_RUNTIME_MANAGED_PREFIXES = ("scripts/app/", "articles/", "emergency/")
# JSON-LD fields that hold copy; everything else (ids, urls, enums) passes verbatim.
_JSONLD_COPY_FIELDS = frozenset({"name", "text", "description", "headline"})
_FIELD_RE = re.compile(r"\{([a-zA-Z_]\w*)\}")
_NUMBER_LIKE = re.compile(r"[\d+*#()\-\s./]+")
# Where one sentence ends and the next begins (a stop, then a space, then a capital or digit).
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
# Article attribution markers and the switcher block markers of the English article source files.
_ALTS_OPEN, _ALTS_CLOSE = "<!--i18n-alts-->", "<!--/i18n-alts-->"
_SW_OPEN, _SW_CLOSE = "<!--i18n-switcher-->", "<!--/i18n-switcher-->"


def sample_sections() -> dict[str, dict]:
    """The ``site.generators`` entries of saropa.com for these four generators (one source for the test and the migration)."""
    return {
        EMERGENCY_PAGES: {"folder_pattern": "emergency(-[a-z]{2})?", "min_translated_share": DEFAULT_MIN_SHARE,
                          "count_placeholder": "248", "hreflang_aliases": dict(DEFAULT_HREFLANG_ALIASES)},
        ARTICLE_PAGES: {"url_segment": "articles", "switcher_anchor_id": "dyslexiaToggle",
                        "hreflang_aliases": dict(DEFAULT_HREFLANG_ALIASES)},
        CAROUSEL_OUTPUT: {"output": "data/features.json"},
        FEED: {"source": "wwwroot/data/feed.json", "output": "data/feed.json",
               "article_fields": list(DEFAULT_FEED_ARTICLE_FIELDS), "post_fields": list(DEFAULT_FEED_POST_FIELDS)},
    }


# --- result objects ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Finding:
    """A warning or a problem: a message key with its arguments and the path involved.

    A warning's ``.fix`` says what to do (its catalog entry is ``<key>.fix``); a problem's own sentence already
    holds what failed, why and what to do. Text is built on demand in the active language, so each screen shows
    the same sentence in the card where the person acted.
    """

    key: str
    params: Mapping[str, object] = field(default_factory=dict)
    path: str = ""

    @property
    def text(self) -> str:
        """The sentence in the active language."""
        return t(self.key, **self.params)

    @property
    def fix(self) -> str:
        """The fix sentence of a warning ('' for a problem, whose text already says what to do)."""
        return t(self.key + ".fix", **self.params)


@dataclass
class GenResult:
    """What one generator run did. ``written`` holds the files that changed (or would, on a dry run)."""

    generator: str
    dry_run: bool = False
    written: list[Path] = field(default_factory=list)
    unchanged: list[Path] = field(default_factory=list)
    # Pages (or JSON files) produced per locale, written or not.
    per_locale: dict[str, int] = field(default_factory=dict)
    # Texts left in English per locale because the memory had no usable entry.
    kept_english: dict[str, int] = field(default_factory=dict)
    # Pages marked noindex per locale (emergency only).
    hidden: dict[str, int] = field(default_factory=dict)
    warnings: list[Finding] = field(default_factory=list)
    problems: list[Finding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True when nothing stopped the run (warnings do not)."""
        return not self.problems

    def files_touched(self) -> list[Path]:
        """The files a later commit lists by path: those written (all of them on a real run, would-be on a dry run)."""
        return list(self.written)

    def count(self, bucket: dict[str, int], locale: str, n: int = 1) -> None:
        """Add *n* to a per-locale counter."""
        bucket[locale] = bucket.get(locale, 0) + n


# --- config ----------------------------------------------------------------------------------------------

def _is_rel(value: object) -> bool:
    """True for a non-empty path that stays inside the project."""
    if not isinstance(value, str) or not value.strip():
        return False
    path = PurePosixPath(value.replace("\\", "/"))
    return not (path.is_absolute() or ".." in path.parts or (len(value) > 1 and value[1] == ":"))


def section_problems(cfg: SiteConfig, name: str) -> list[str]:
    """Every problem of one generator section (empty when usable); each names its key."""
    entry = cfg.generator(name)
    where = f"site.generators.{name}"
    if not entry:
        return [f"{where}: missing"]
    problems = [f"{where}.{key}: unknown key; one of {', '.join(_SECTION_KEYS[name])}"
                for key in entry if key not in _SECTION_KEYS[name]]
    aliases = entry.get("hreflang_aliases", {})
    if "hreflang_aliases" in _SECTION_KEYS[name] and (
            not isinstance(aliases, Mapping) or not all(isinstance(k, str) and isinstance(v, str) for k, v in aliases.items())):
        problems.append(f"{where}.hreflang_aliases: must be an object of locale to alias")
    if name == EMERGENCY_PAGES:
        pattern = entry.get("folder_pattern")
        try:
            re.compile(pattern if isinstance(pattern, str) else "")
            if not isinstance(pattern, str) or not pattern:
                problems.append(f"{where}.folder_pattern: must be a regular expression naming the page folders")
        except re.error as exc:
            problems.append(f"{where}.folder_pattern: not a valid regular expression ({exc})")
        share = entry.get("min_translated_share", DEFAULT_MIN_SHARE)
        if isinstance(share, bool) or not isinstance(share, (int, float)) or not 0 <= share <= 1:
            problems.append(f"{where}.min_translated_share: must be a number from 0 to 1")
        count = entry.get("count_placeholder")
        if count is not None and (not isinstance(count, str) or not count.isdigit()):
            problems.append(f"{where}.count_placeholder: must be digits as text")
    elif name == ARTICLE_PAGES:
        if not isinstance(entry.get("url_segment"), str) or not re.fullmatch(r"[A-Za-z0-9_\-]+", entry.get("url_segment", "")):
            problems.append(f"{where}.url_segment: must be one folder name such as articles")
        anchor = entry.get("switcher_anchor_id", "dyslexiaToggle")
        if not isinstance(anchor, str) or not anchor:
            problems.append(f"{where}.switcher_anchor_id: must be the id of the element the switcher goes before")
    elif name == CAROUSEL_OUTPUT:
        if not _is_rel(entry.get("output")):
            problems.append(f"{where}.output: must be a relative path inside the locale folder")
    else:  # FEED
        for key in ("source", "output"):
            if not _is_rel(entry.get(key)):
                problems.append(f"{where}.{key}: must be a relative path")
        for key in ("article_fields", "post_fields"):
            names = entry.get(key, [])
            if not isinstance(names, list) or not names or not all(isinstance(x, str) and x for x in names):
                problems.append(f"{where}.{key}: must be a non-empty list of names")
    return problems


def check_sections(cfg: SiteConfig) -> list[str]:
    """Problems of every generator section the config holds (a missing section is a problem only when it is used)."""
    out: list[str] = []
    for name in SECTION_NAMES:
        if cfg.generator(name):
            out.extend(section_problems(cfg, name))
    return out


def _aliases(entry: Mapping) -> Mapping[str, str]:
    """The hreflang aliases of a section (the site's own when the section sets none)."""
    return entry.get("hreflang_aliases", DEFAULT_HREFLANG_ALIASES)


# --- file system ----------------------------------------------------------------------------------------------

def _p(root: Path, rel: str) -> Path:
    """Absolute path of a project-relative setting."""
    return Path(root) / rel.replace("\\", "/")


class _Run:
    """The shared state of one generator run: where outputs go, the dry-run flag and the result being filled."""

    def __init__(self, root: Path, cfg: SiteConfig, name: str, dry_run: bool, output_root: Path | None) -> None:
        """Remember the roots; *output_root* (when set) receives every write instead of the project."""
        self.root = Path(root)
        self.out_root = Path(output_root) if output_root is not None else self.root
        self.cfg = cfg
        self.dry_run = dry_run
        self.result = GenResult(generator=name, dry_run=dry_run)

    def out(self, rel: str) -> Path:
        """Absolute output path of a project-relative file."""
        return _p(self.out_root, rel)

    def problem(self, key: str, path: object = "", **params: object) -> None:
        """Record a problem; the path is also a parameter so the sentence can name it."""
        self.result.problems.append(Finding(key, {"path": path, **params}, str(path)))

    def warn(self, key: str, path: object = "", **params: object) -> None:
        """Record a warning (its fix is the ``<key>.fix`` sentence)."""
        self.result.warnings.append(Finding(key, {"path": path, **params}, str(path)))

    def write(self, path: Path, data: bytes) -> bool:
        """Write *data* to *path* only when its bytes differ; returns True when it changed (or would, on a dry run).

        Atomic: the bytes go to a temp file in the same folder, then replace the target, so a crash never leaves a
        half-written page. A dry run only compares.
        """
        try:
            existing = path.read_bytes() if path.is_file() else None
            # Keep the file's own line-ending style: a Windows checkout holds some outputs with CRLF (the site's own
            # writer translates newlines), and rewriting them with LF would show every line as changed.
            if existing is not None and b"\r\n" in existing and b"\r\n" not in data:
                data = data.replace(b"\n", b"\r\n")
            if existing == data:
                self.result.unchanged.append(path)
                return False
            if self.dry_run:
                self.result.written.append(path)
                return True
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                os.replace(tmp, path)
            except BaseException:
                # Never leave a stray temp file behind a failed write.
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise
        except OSError as exc:
            self.problem("site_generators.write_failed", path, reason=str(exc))
            return False
        self.result.written.append(path)
        return True


def _load_tm(run: _Run, tag: str) -> dict[str, str] | None:
    """The translation memory of *tag* (``tm/<tag>.json``, key to text); None when unreadable (a problem is recorded).

    A missing file is not an error: the site renders English for every missing key, so a language with no memory
    yields all-English copies and one warning telling what to do.
    """
    path = _p(run.root, run.cfg.tm_dir) / f"{tag}.json"
    if not path.is_file():
        run.warn("site_generators.no_tm", path, locale=tag)  # l10n-ignore: a message key, rendered by t() later
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        run.problem("site_generators.tm_unreadable", path, locale=tag, reason=str(exc))
        return None
    if not isinstance(data, dict):
        run.problem("site_generators.tm_unreadable", path, locale=tag, reason="the top level must be an object")
        return None
    # Only text values are entries; anything else cannot be a translation.
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}


# --- translation memory with sentence templates -----------------------------------------------------------------

def _fields(text: str) -> set[str]:
    """The ``{name}`` slot names of a template."""
    return {m.group(1) for m in _FIELD_RE.finditer(text)}


def same_tokens(english: str, value: str) -> bool:
    """True when *value* carries exactly the English ``[[x]]`` tokens (a stray token would show as literal text)."""
    return Counter(_PH_TOKEN_RE.findall(english)) == Counter(_PH_TOKEN_RE.findall(value))


def _split_template(template: str) -> tuple[list[str], list[str]]:
    """``(literals, field names)`` of a template: ``literals[i]`` precedes field *i*, the last follows the last field."""
    literals: list[str] = []
    names: list[str] = []
    pos = 0
    for m in _FIELD_RE.finditer(template):
        literals.append(template[pos:m.start()])
        names.append(m.group(1))
        pos = m.end()
    literals.append(template[pos:])
    return literals, names


def _match(literals: list[str], text: str) -> Iterator[list[str]]:
    """Every way *text* fits the template's literals; yields the field values in slot order.

    A slot takes at least one character and runs up to the next literal; every occurrence of that literal is tried,
    shortest first, so a sentence like ``a and b and c`` is offered with each split.
    """
    if not text.startswith(literals[0]):
        return

    def rec(i: int, pos: int) -> Iterator[list[str]]:
        last = i == len(literals) - 2
        tail = literals[i + 1]
        if last:
            end = len(text) - len(tail)
            if end > pos and text.endswith(tail):
                yield [text[pos:end]]
            return
        start = pos + 1
        while True:
            idx = text.find(tail, start)
            if idx < 0:
                return
            for rest in rec(i + 1, idx + len(tail)):
                yield [text[pos:idx], *rest]
            start = idx + 1

    if len(literals) >= 2:
        yield from rec(0, len(literals[0]))


class Memory:
    """One locale's lookup: exact TM entries, filled sentence templates, a leading name before a known label.

    ``templates`` are the catalog's English strings with ``{field}`` slots; ``known`` is every catalog English
    string. Both come from the extraction side (``hub.site.sources``) so the generator and the extractor can never
    disagree about what is translatable. With no catalog only exact lookups run.
    """

    def __init__(self, tm: Mapping[str, str], templates: Iterable[str] = (), known: Iterable[str] = (),
                 count_placeholder: str | None = None) -> None:
        """Index the templates (more literal text first, so the most specific wins)."""
        self.tm = tm
        self.count_placeholder = count_placeholder
        self.known_keys = {make_key(s) for s in known}
        self._templates = sorted({s for s in templates if _fields(s)},
                                 key=lambda s: -len(_FIELD_RE.sub("", s).strip()))
        # Longest first so "Emergency Numbers" is tried before a shorter label it ends with.
        self._labels = sorted({normalize(s) for s in known if not _fields(s) and len(s.strip()) >= 3},
                              key=lambda s: -len(s))
        self._cache: dict[tuple[str, bool, bool], str | None] = {}

    def exact(self, english: str) -> str | None:
        """The TM entry of *english*, or None when absent, empty or its ``{slots}`` were damaged in translation."""
        value = self.tm.get(make_key(english))
        if not value:
            return None
        slots = _fields(english)
        if slots and slots != _fields(value):
            return None
        return value

    def is_expected(self, english: str) -> bool:
        """True when the catalog lists *english* (or a template fits it): the site would have asked to translate it."""
        if make_key(english) in self.known_keys:
            return True
        return any(self._template_fits(tpl, english) for tpl in self._templates)

    @staticmethod
    def _template_fits(template: str, text: str) -> bool:
        """Cheap prefilter plus one match attempt: does *text* have the shape of *template*?"""
        literals, _names = _split_template(template)
        if not text.startswith(literals[0]) or not text.endswith(literals[-1]):
            return False
        return next(_match(literals, text), None) is not None

    def resolve(self, text: str, *, composite: bool = False, _depth: int = 0) -> str | None:
        """The translation of *text* by any route, or None when it stays English.

        Routes, in order: the exact TM entry; a sentence template with slots filled from the text (slot values are
        translated too, nested up to four levels); the landing-page number swap; and, only when *composite* is set
        (titles, headings, breadcrumbs, structured-data names), a leading name before a known label.
        """
        # Nested lookups (inside a sentence template) may use join templates, top-level ones may not, so the two
        # must not share a cache slot.
        key = (text, composite, _depth > 0)
        if key in self._cache:
            return self._cache[key]
        found = self.exact(text)
        # In a title, heading or breadcrumb the page is "<name> <label>", built from the label's own entry; a
        # catalog template that happens to fit ("{name} Emergency Numbers") is a different string, so the label wins.
        if found is None and composite:
            found = self._by_label(text)
        if found is None and _depth < 4 and self._templates:
            found = self._by_template(text, _depth)
        if found is None:
            found = self._by_number(text)
        if found is None and composite:
            found = self._by_label(text)
        if found is None and _depth < 2:
            found = self._by_sentences(text, _depth)
        self._cache[key] = found
        return found

    def _by_template(self, text: str, depth: int) -> str | None:
        """Fill a translated sentence template with the slot values found in *text*."""
        for template in self._templates:
            translated = self.exact(template)
            if translated is None:
                continue
            literals, names = _split_template(template)
            if not text.startswith(literals[0]) or not text.endswith(literals[-1]):
                continue
            # A template with almost no wording of its own ("{a} and {b}") would fit any sentence containing the
            # word; it is a join, so every slot must be a number or a text that itself translates.
            is_join = len(re.sub(r"\W", "", "".join(literals))) <= 3 or not re.search(r"[^\W\d_]{4,}", "".join(literals))
            # A join is only used inside a sentence template (depth > 0): at the top level it would rewrite plain
            # English text such as "Child Safety and Support" that the site leaves alone.
            if is_join and depth == 0:
                continue
            for values in _match(literals, text):
                # A slot never spans a sentence boundary: "In {name}, call {clauses}." must not swallow the next
                # sentence of a longer text (that one is translated on its own, see _by_sentences).
                if any(_SENTENCE_BREAK.search(v) for v in values):
                    continue
                resolved: dict[str, str] = {}
                good = True
                for name, value in zip(names, values):
                    got = self.resolve(value, _depth=depth + 1)
                    if got is None:
                        if _NUMBER_LIKE.fullmatch(value) or (not is_join and len(value.split()) <= 4):
                            got = value
                        else:
                            good = False
                            break
                    resolved[name] = got
                if good:
                    return _FIELD_RE.sub(lambda m: resolved.get(m.group(1), m.group(0)), translated)
        return None

    def _by_sentences(self, text: str, depth: int) -> str | None:
        """A text made of several sentences: translate each one that has an entry, leave the others English.

        The site builds such texts from separate ``t()`` calls (a meta description is the answer line plus a fixed
        suffix), so each piece has its own entry while the joined text has none.
        """
        parts = _SENTENCE_BREAK.split(text)
        if len(parts) < 2:
            return None
        out: list[str] = []
        hit = False
        for part in parts:
            got = self.resolve(part, _depth=depth + 1)
            hit = hit or got is not None
            out.append(part if got is None else got)
        return " ".join(out) if hit else None

    def _by_number(self, text: str) -> str | None:
        """Landing-page strings: the TM holds the sentence with the placeholder number; swap the page's real count in."""
        if not self.count_placeholder:
            return None
        for number in dict.fromkeys(re.findall(r"\d{3,}", text)):
            if number == self.count_placeholder:
                continue
            hit = self.exact(text.replace(number, self.count_placeholder))
            if hit is not None and self.count_placeholder in hit:
                return hit.replace(self.count_placeholder, number)
        return None

    def _by_label(self, text: str) -> str | None:
        """``<name> <known label>``: keep the name, translate the label (title, heading, breadcrumb, JSON-LD)."""
        for label in self._labels:
            if len(text) > len(label) + 1 and text.endswith(" " + label):
                translated = self.exact(label)
                if translated is not None:
                    return text[: -len(label)] + translated
        return None


# --- DOM helpers (block re-injection, links, head, JSON-LD) --------------------------------------------------------

def _ph_spacing(text: str) -> dict[tuple[str, str], tuple[bool, bool]]:
    """Map each ``[[x]]`` / ``[[/x]]`` token to whether whitespace flanked it."""
    spacing: dict[tuple[str, str], tuple[bool, bool]] = {}
    for m in _PH_PARSE_RE.finditer(text):
        spacing[(m.group(1), m.group(2))] = (
            m.start() > 0 and text[m.start() - 1].isspace(), m.end() < len(text) and text[m.end()].isspace())
    return spacing


def _restore_ph_spacing(english: str, value: str) -> str:
    """Re-add spaces machine translation dropped around placeholders (only spaces the English had; none removed)."""
    spacing = _ph_spacing(english)
    out, pos = "", 0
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


def build_block_nodes(value: str, elements: list[Tag]) -> list | None:
    """Parse *value* into child nodes re-using the block's inline elements, or None when the placeholders are broken.

    A token that is unbalanced, out of order, indexed past the elements or reused returns None, and so does a
    value that drops an inline element: plain text would silently lose links and styling, so English is safer.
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
                if inner is None or cursor >= len(tokens) or tokens[cursor] != ("close", idx):
                    return None
                cursor += 1
                element = elements[idx]
                element.clear()
                for child in inner:
                    element.append(child)
                out.append(element.extract())
            else:
                if data != stop:
                    return None
                return out
        return out if stop is None else None

    result = parse(None)
    if result is None or len(used) != len(elements):
        return None
    return result


def _reinject_block(block: Tag, value: str) -> bool:
    """Replace a block's content with *value*, re-applying its inline tags; False (block untouched) when broken."""
    text, elements = serialize_block(block)
    # Parse into copies: the parser detaches elements as it goes, so a failure part-way must not gut the block.
    nodes = build_block_nodes(_restore_ph_spacing(text, value), [copy.copy(e) for e in elements])
    if nodes is None:
        return False
    block.clear()
    for node in nodes:
        block.append(node)
    return True


def _set_lang_dir(soup: BeautifulSoup, cfg: SiteConfig, tag: str, *, always_dir: bool = True) -> None:
    """``lang`` and ``dir`` on ``<html>``: the locale and its reading direction.

    Article and hand-written pages always carry ``dir``; the generated emergency pages set it only for a
    right-to-left locale (a left-to-right copy has none, as on the site).
    """
    if soup.html is not None:
        soup.html["lang"] = tag
        if always_dir or cfg.is_rtl(tag):
            soup.html["dir"] = "rtl" if cfg.is_rtl(tag) else "ltr"


def _set_og_and_language(soup: BeautifulSoup, cfg: SiteConfig, tag: str, self_url: str) -> None:
    """og:locale, og:url and the JSON-LD ``inLanguage`` of the page's own locale (og:url used to stay English)."""
    meta = soup.find("meta", attrs={"property": "og:locale"})
    if meta is not None:
        meta["content"] = cfg.og_locale(tag)
    og_url = soup.find("meta", attrs={"property": "og:url"})
    if og_url is not None:
        og_url["content"] = self_url
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if script.string and "inLanguage" in script.string:
            fixed = re.sub(r'("inLanguage"\s*:\s*")[^"]*(")', rf"\g<1>{tag}\g<2>", script.string)
            script.string.replace_with(fixed)


def _hreflang_cluster(cfg: SiteConfig, aliases: Mapping[str, str], english_url: str,
                      locale_url: Callable[[str], str], locales: Iterable[str]) -> list[tuple[str, str]]:
    """The hreflang pairs of one page: x-default and the source locale (plus its alias), then each locale (plus alias)."""
    cluster = [("x-default", english_url), (cfg.source_locale, english_url)]
    primary_alias = aliases.get(cfg.source_locale)
    if primary_alias is not None:
        cluster.append((primary_alias, english_url))
    for loc in locales:
        cluster.append((loc, locale_url(loc)))
        alias = aliases.get(loc)
        if alias is not None:
            cluster.append((alias, locale_url(loc)))
    return cluster


def _rebuild_head_links(soup: BeautifulSoup, self_url: str, cluster: list[tuple[str, str]], *, noindex: bool) -> None:
    """Self canonical, then (listed pages) the full hreflang cluster; a hidden page gets ``noindex`` and no cluster."""
    head = soup.head
    if head is None:
        return
    canonical = None
    for link in head.find_all("link", rel=lambda v: v and "canonical" in v):
        link["href"] = self_url
        canonical = canonical or link
    for link in head.find_all("link", attrs={"hreflang": True}):
        link.decompose()
    if noindex:
        # A copy that is mostly English must not compete with the English page in search results.
        robots = soup.new_tag("meta", attrs={"name": "robots", "content": "noindex,follow"})
        if canonical is not None:
            canonical.insert_after(robots)
        else:
            head.append(robots)
        return
    for code, url in cluster:
        link = soup.new_tag("link", rel="alternate", href=url)
        link["hreflang"] = code
        head.append(link)


def _anchor_url(url: str, prefix: str) -> str:
    """Re-anchor a document-relative URL (see the site's ``_reanchor_url``); runtime-managed prefixes go to the root."""
    stripped = url.strip()
    if not stripped or _ANCHORED_URL_RE.match(stripped):
        return url
    if stripped.startswith(_RUNTIME_MANAGED_PREFIXES):
        return "/" + stripped
    return prefix + stripped


def _anchor_srcset(value: str, prefix: str) -> str:
    """Re-anchor every candidate URL of a ``srcset`` list."""
    out = []
    for entry in value.split(","):
        entry = entry.strip()
        if entry:
            parts = entry.split(None, 1)
            parts[0] = _anchor_url(parts[0], prefix)
            out.append(" ".join(parts))
    return ", ".join(out)


def _reanchor_relative_urls(soup: BeautifulSoup, prefix: str) -> None:
    """Point document-relative asset URLs at the English folder: locale copies sit elsewhere and copy no assets."""
    for tag in soup.find_all(True):
        for attr in ("src", "href", "poster"):
            value = tag.get(attr)
            if isinstance(value, str):
                tag[attr] = _anchor_url(value, prefix)
        for attr in ("srcset", "imagesrcset"):
            value = tag.get(attr)
            if isinstance(value, str):
                tag[attr] = _anchor_srcset(value, prefix)


def _translate_jsonld(soup: BeautifulSoup, mem: Memory, *, composite: bool, inplace: bool = False,
                      url_fix: Callable[[str, str], str] | None = None) -> None:
    """Translate copy fields of JSON-LD with the page's own translations (no new work for the translator).

    A field without a translation stays English. The one exception is a SoftwareApplication ``description``, whose
    text is unique, so it reuses the translated meta description. A block that is not valid JSON is left verbatim.
    *url_fix(key, value)* may rewrite URL strings (the emergency pages point their breadcrumb at the locale).
    With *inplace* only the changed values are substituted in the block's own text, so a hand-laid-out block keeps
    its layout (the generated emergency pages); otherwise the block is re-serialized with the site's two-space
    layout (what the article and hand-written pages have always done).
    """
    meta = soup.find("meta", attrs={"name": "description"})
    meta_content = (meta.get("content") or "").strip() if isinstance(meta, Tag) else ""
    meta_translation = mem.resolve(normalize(meta_content)) if meta_content else None
    # (field name, old value, new value) of every change, for the in-place mode.
    changes: list[tuple[str, str, str]] = []

    def tr(value: str) -> str | None:
        got = mem.resolve(normalize(value), composite=composite)
        # JSON-LD is plain text: strip the inline placeholders block translations carry.
        return _PH_TOKEN_RE.sub("", got) if got is not None else None

    def walk(node: object, type_hint: str | None) -> object:
        if isinstance(node, dict):
            node_type = node.get("@type") if isinstance(node.get("@type"), str) else type_hint
            for name, value in list(node.items()):
                if isinstance(value, str) and name in _JSONLD_COPY_FIELDS:
                    replacement = tr(value)
                    if (replacement is None and name == "description" and node_type == "SoftwareApplication"
                            and meta_translation):
                        replacement = meta_translation
                    if replacement and replacement != value:
                        changes.append((name, value, replacement))
                        node[name] = replacement
                elif isinstance(value, str) and url_fix is not None:
                    fixed = url_fix(name, value)
                    if fixed != value:
                        changes.append((name, value, fixed))
                        node[name] = fixed
                else:
                    node[name] = walk(value, node_type)
        elif isinstance(node, list):
            return [walk(item, type_hint) for item in node]
        return node

    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if not script.string:
            continue
        try:
            data = json.loads(script.string)
        except (ValueError, TypeError):
            continue
        changes.clear()
        walk(data, None)
        if not inplace:
            script.string.replace_with(json.dumps(data, ensure_ascii=False, indent=2))
            continue
        text = str(script.string)
        # The generated pages write their breadcrumb block with ASCII escapes (\\uXXXX) and the rest as real
        # characters; new values follow the block's own habit so unchanged text stays byte-identical.
        ascii_only = isinstance(data, dict) and data.get("@type") == "BreadcrumbList"
        for name, old, new in changes:
            # Only this field's own value is replaced: the same text under another field stays as it was.
            pattern = re.compile(r'("' + re.escape(name) + r'"\s*:\s*)' + re.escape(json.dumps(old, ensure_ascii=False)))
            text = pattern.sub(lambda m, n=new: m.group(1) + json.dumps(n, ensure_ascii=ascii_only), text)
        script.string.replace_with(text)


@dataclass
class _Applied:
    """Counts of one page's translation pass."""

    kept: int = 0
    broken: list[str] = field(default_factory=list)


def _in_chrome(node: object) -> bool:
    """True when a node sits in the page chrome (header, footer, navigation) or in ``<head>``."""
    parents = getattr(node, "parents", None)
    if parents is None:
        return False
    return any(isinstance(p, Tag) and p.name in ("header", "footer", "nav", "head") for p in parents)


def _is_composite_context(node: object) -> bool:
    """True where a name before a label is expected: title, headings, the breadcrumb."""
    holder = node if isinstance(node, Tag) else getattr(node, "parent", None)
    for el in (holder, *(holder.parents if holder is not None else ())):
        if isinstance(el, Tag) and (el.name in ("title", "h1") or "breadcrumb" in (el.get("class") or [])):
            return True
    return False


_NEVER_TRANSLATE_TAGS = frozenset({"script", "style", "code", "pre", "svg", "noscript", "template", "kbd", "samp"})


def _split_block(block: Tag, mem: Memory) -> tuple[int, int]:
    """Translate the loose strings of a block that has no entry as a whole; returns (translated, left English).

    The generated pages build such blocks from several ``t()`` calls (a breadcrumb is a link, a separator and a
    link; a service label is a word plus a local-language span), so each string has its own entry although the
    block does not. Strings inside never-translate tags and opted-out elements are skipped.
    """
    done = left = 0
    for node in list(block.find_all(string=True)):
        if type(node) is not NavigableString:
            continue
        raw = str(node)
        text = normalize(raw)
        if not text or not any(c.isalpha() for c in text):
            continue
        parents = [p for p in node.parents if isinstance(p, Tag)]
        if any(p.name in _NEVER_TRANSLATE_TAGS or p.get("translate") == "no" or p.has_attr("data-i18n-skip")
               for p in parents):
            continue
        value = mem.resolve(text, composite=_is_composite_context(node))
        if value is None or not same_tokens(text, value):
            left += 1 if mem.is_expected(text) else 0
            continue
        # Keep the single space that separated this string from its neighbors.
        node.replace_with((" " if raw[:1].isspace() else "") + value + (" " if raw[-1:].isspace() else ""))
        done += 1
    return done, left


def _apply_translations(soup: BeautifulSoup, mem: Memory, *, expected_only: bool, split_blocks: bool = False,
                        mirror_attrs: tuple[str, ...] = ("data-text",)) -> _Applied:
    """Swap every translatable text and attribute unit for its translation; English stays on a miss.

    A value whose inline tokens differ from the English one is rejected (it would show as literal text), counted
    and reported by key. With *expected_only* a unit counts as kept-English only when the catalog lists it, so data
    text the translator was never asked for (names, tips from a data file) does not inflate the count.
    """
    done = _Applied()
    kept_holders: set[int] = set()

    def counts_as_kept(english: str) -> bool:
        """Whether an untranslated unit should count as kept English."""
        return mem.is_expected(english) if expected_only else True

    # Snapshot first: swapping nodes while walking lazily would let the second pass re-see translated nodes.
    for unit in list(iter_text_units(soup)):
        node, key, english, lead, trail = unit
        is_block = not isinstance(node, NavigableString)
        value = mem.exact(english)
        if value is None and not is_block:
            value = mem.resolve(english, composite=_is_composite_context(node))
        if value is None and is_block and split_blocks:
            # No entry for the whole block: translate its strings one by one (see _split_block).
            _translated, left = _split_block(node, mem)
            done.kept += left
            if _translated == 0:
                kept_holders.update(id(h) for h in [node, *node.find_all(True)])
            continue
        if value is None:
            if counts_as_kept(english):
                done.kept += 1
            holders = [node.parent] if not is_block else [node, *node.find_all(True)]
            kept_holders.update(id(h) for h in holders)
            continue
        if is_block:
            ok = _reinject_block(node, value)
        elif same_tokens(english, value):
            node.replace_with(lead + value + trail)
            ok = True
        else:
            ok = False
        if not ok:
            done.kept += 1
            done.broken.append(key)
            holders = [node.parent] if not is_block else [node, *node.find_all(True)]
            kept_holders.update(id(h) for h in holders)
    for tag, attr, key, english in list(iter_attr_units(soup)):
        # A data-text mirror overlays the visible text, so it stays English wherever that text did.
        if attr in mirror_attrs and id(tag) in kept_holders:
            continue
        composite = tag.name == "meta" and (tag.get("property") in ("og:title",) or tag.get("name") == "twitter:title")
        value = mem.exact(english) or mem.resolve(english, composite=composite)
        if value is None:
            if counts_as_kept(english):
                done.kept += 1
        elif same_tokens(english, value):
            tag[attr] = value
        else:
            done.kept += 1
            done.broken.append(key)
    return done


def _split_href(href: str) -> tuple[str, str]:
    """``(path, suffix)`` of a link: the query/fragment survives a rewrite untouched."""
    m = re.match(r"^([^?#]*)([?#].*)?$", href)
    return (m.group(1), m.group(2) or "") if m else (href, "")


def _page_paths(cfg: SiteConfig) -> dict[str, str]:
    """Served path of every English page the config lists, in the forms a link may take, to its path without slashes."""
    out: dict[str, str] = {}
    for _stem, path in cfg.pages.items():
        if path == "":
            out["/"] = ""
            out["/index.html"] = ""
        elif path.endswith("/"):
            out[f"/{path}"] = path
            out[f"/{path.rstrip('/')}"] = path
        else:
            out[f"/{path}"] = path
            out[f"/{path}/"] = path
            out[f"/{path}.html"] = path
    return out


def _localized_href(seg: str, served: str) -> str:
    """``/seg/`` for the home page, else ``/seg/<served path>``."""
    return f"/{seg}/" if served == "" else f"/{seg}/{served}"


# --- emergency pages ---------------------------------------------------------------------------------------------

def _emergency_catalog(run: _Run, mem_args: dict) -> None:
    """Fill the sentence templates and the known labels from the extraction catalog; warn when it cannot be read."""
    try:
        catalog = sources.extract_emergency(run.root, run.cfg)
    except sources.SiteExtractError as exc:
        run.warn("site_generators.no_templates", "", reason=str(exc))  # l10n-ignore: a message key, rendered by t() later
        return
    values = list(catalog.values())
    mem_args["templates"] = [v for v in values if _fields(v)]
    mem_args["known"] = values


def _emergency_pages(run: _Run, entry: Mapping) -> list[tuple[str, Path]]:
    """``(folder name, English index.html)`` of every emergency page: the folders matching the pattern, sorted."""
    pattern = re.compile(entry["folder_pattern"])
    base = _p(run.root, run.cfg.wwwroot)
    if not base.is_dir():
        return []
    return [(d.name, d / "index.html") for d in sorted(base.iterdir())
            if d.is_dir() and pattern.fullmatch(d.name) and (d / "index.html").is_file()]


def _body_share(units: list[tuple[str, bool]], mem: Memory) -> float:
    """Share of the page's expected (catalog) texts the memory translates; 1.0 when none is expected (the site's rule)."""
    expected = {text for text, _ in units if mem.is_expected(text)}
    if not expected:
        return 1.0
    return sum(1 for text in expected if mem.resolve(text) is not None) / len(expected)


def _page_units(html: str) -> list[tuple[str, bool]]:
    """``(english text, composite)`` of the body text units outside the chrome: what the share is measured on."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for node, _key, text, _lead, _trail in iter_text_units(soup):
        if _in_chrome(node):
            continue
        out.append((text, False))
        # A block's own strings count too: the site asks for each of them separately.
        if isinstance(node, Tag):
            out.extend((normalize(str(s)), False) for s in node.find_all(string=True)
                       if type(s) is NavigableString and any(c.isalpha() for c in str(s)))
    return out


def _emergency_switcher(soup: BeautifulSoup, cfg: SiteConfig, tag: str, locales: list[str], folder: str) -> None:
    """Re-mark the page's own switcher for the page's locale.

    The English page already carries the switcher (with the English language names the config has no copy of), so
    its item labels are kept; the current-language mark, labels and the item list for this run's locales are rebuilt.
    A locale missing from the English switcher gets an endonym-only item.
    """
    nav = soup.find("nav", class_="locale-switcher")
    if nav is None:
        return
    existing: dict[str, Tag] = {a.get("hreflang"): a for a in nav.find_all("a", attrs={"hreflang": True})}
    labels = cfg.labels_for(tag)
    nav["aria-label"] = labels["nav"]
    button = nav.find("button")
    if isinstance(button, Tag):
        button["aria-label"] = labels["fab"]
        button["title"] = labels["nav"]
        button["data-fab-label"] = labels["fab"]
    menu = nav.find("ul", class_="locale-switcher__menu")
    if not isinstance(menu, Tag):
        return
    menu.clear()
    for code in [cfg.source_locale, *locales]:
        href = f"/{folder}/" if code == cfg.source_locale else f"/{cfg.path_segment(code)}/{folder}/"
        li = soup.new_tag("li")
        a = soup.new_tag("a", href=href)
        a["hreflang"] = code
        if code == tag:
            a["aria-current"] = "true"
        old = existing.get(code)
        if old is not None:
            for child in list(old.children):
                a.append(copy.copy(child))
        else:
            span = soup.new_tag("span", attrs={"class": "locale-switcher__native"})
            span.string = cfg.endonyms.get(code, code)
            a.append(span)
        li.append(a)
        menu.append(li)


def generate_emergency(root: Path, cfg: SiteConfig, locales: list[str], *, dry_run: bool = False,
                       output_root: Path | None = None) -> GenResult:
    """Write the localized copies of every English emergency page for each locale.

    Reads ``wwwroot/<folder>/index.html`` (the English pages the site's generator wrote), writes
    ``wwwroot/<segment>/<folder>/index.html``. A copy whose body is translated below ``min_translated_share`` is
    marked noindex and left out of every page's hreflang cluster, as the site does.
    """
    run = _Run(root, cfg, EMERGENCY_PAGES, dry_run, output_root)
    problems = section_problems(cfg, EMERGENCY_PAGES)
    if problems:
        run.problem("site_generators.section_invalid", "", section=EMERGENCY_PAGES, problems="; ".join(problems))
        return run.result
    entry = cfg.generator(EMERGENCY_PAGES)
    pages = _emergency_pages(run, entry)
    if not pages:
        run.warn("site_generators.no_pages", _p(root, cfg.wwwroot), what="emergency")  # l10n-ignore: a message key, rendered by t() later
        return run.result
    mem_args: dict = {"count_placeholder": entry.get("count_placeholder")}
    _emergency_catalog(run, mem_args)
    memories: dict[str, Memory] = {}
    for loc in locales:
        tm = _load_tm(run, loc)
        if tm is not None:
            memories[loc] = Memory(tm, **mem_args)
    usable = [loc for loc in locales if loc in memories]
    min_share = entry.get("min_translated_share", DEFAULT_MIN_SHARE)
    aliases = _aliases(entry)
    base = cfg.site_base
    broken: dict[str, list[str]] = {}
    page_re = re.compile(entry["folder_pattern"])
    # The landing page's structured data writes country codes in capitals (emergency-AF); links never do.
    url_re = re.compile(entry["folder_pattern"], re.IGNORECASE)
    for folder, english_path in pages:
        try:
            html = english_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            run.problem("site_generators.page_unreadable", english_path, reason=str(exc))
            continue
        units = _page_units(html)
        shares = {loc: _body_share(units, memories[loc]) for loc in usable}
        hidden = {loc for loc in usable if shares[loc] < min_share}
        listed = [loc for loc in usable if loc not in hidden]
        for loc in usable:
            mem = memories[loc]
            seg = cfg.path_segment(loc)
            soup = BeautifulSoup(html, "html.parser")
            done = _apply_translations(soup, mem, expected_only=True, split_blocks=True)
            self_url = f"{base}/{seg}/{folder}/"
            _set_lang_dir(soup, cfg, loc, always_dir=False)
            _rewrite_emergency_links(soup, seg, cfg, page_re)
            cluster = _hreflang_cluster(cfg, aliases, f"{base}/{folder}/",
                                        lambda code, f=folder: f"{base}/{cfg.path_segment(code)}/{f}/", listed)
            _rebuild_head_links(soup, self_url, cluster, noindex=loc in hidden)
            _set_og_and_language(soup, cfg, loc, self_url)
            _translate_jsonld(soup, mem, composite=True, inplace=True,
                              url_fix=lambda name, value, s=seg: _jsonld_url(value, name, s, cfg, url_re))
            _emergency_switcher(soup, cfg, loc, usable, folder)
            out = run.out(f"{cfg.wwwroot}/{seg}/{folder}/index.html")
            run.write(out, str(soup).encode("utf-8"))
            run.result.count(run.result.per_locale, loc)
            run.result.count(run.result.kept_english, loc, done.kept)
            if loc in hidden:
                run.result.count(run.result.hidden, loc)
            broken.setdefault(loc, []).extend(done.broken)
    for loc in usable:
        if broken.get(loc):
            run.warn("site_generators.broken_tokens", "", locale=loc, count=len(broken[loc]),  # l10n-ignore: a message key, rendered by t() later
                     keys=", ".join(dict.fromkeys(broken[loc][:5])))
        if run.result.hidden.get(loc):
            run.warn("site_generators.hidden_pages", "", locale=loc, count=run.result.hidden[loc],  # l10n-ignore: a message key, rendered by t() later
                     share=f"{int(min_share * 100)}%")
    return run.result


def _jsonld_url(value: str, name: str, seg: str, cfg: SiteConfig, page_re: re.Pattern) -> str:
    """Point a structured-data URL at the locale copy: the home ``item`` and the generated pages' own URLs."""
    base = cfg.site_base
    if name == "item" and value == base:
        return f"{base}/{seg}"
    if value.startswith(base + "/"):
        path, suffix = _split_href(value[len(base):])
        if page_re.fullmatch(path.strip("/")):
            return f"{base}/{seg}{path}{suffix}"
    return value


def _rewrite_emergency_links(soup: BeautifulSoup, seg: str, cfg: SiteConfig, page_re: re.Pattern) -> None:
    """Point same-site links at the locale copy where one exists.

    Rewritten: the generated emergency pages and their ``index.md`` copies, the site pages the config lists, and
    the breadcrumb's home link. Left alone, as the site leaves them: links in the header and footer chrome.
    """
    pages = _page_paths(cfg)
    for a in soup.find_all("a", href=True):
        path, suffix = _split_href(a["href"])
        in_breadcrumb = any("breadcrumb" in (p.get("class") or []) for p in a.parents if isinstance(p, Tag))
        if not in_breadcrumb and any(isinstance(p, Tag) and p.name in ("header", "footer") for p in a.parents):
            continue
        if path == "/" and in_breadcrumb:
            a["href"] = f"/{seg}" + suffix
            continue
        folder = path.strip("/")
        stripped_md = folder[:-len("/index.md")] if folder.endswith("/index.md") else folder
        if page_re.fullmatch(stripped_md):
            a["href"] = f"/{seg}{path}" + suffix
        elif path in pages and path != "/":
            a["href"] = _localized_href(seg, pages[path]) + suffix


# --- article pages -----------------------------------------------------------------------------------------------

def _article_urls(cfg: SiteConfig, entry: Mapping, slug: str) -> tuple[str, Callable[[str], str]]:
    """``(English URL, locale -> URL)`` of an article: slashless, matching the canonical."""
    segment = entry["url_segment"]
    english = f"{cfg.site_base}/{segment}/{slug}"
    return english, lambda tag: f"{cfg.site_base}/{cfg.path_segment(tag)}/{segment}/{slug}"


def _rewrite_article_links(soup: BeautifulSoup, cfg: SiteConfig, entry: Mapping, tag: str) -> None:
    """Point links at locale variants: the site's pages and sibling articles (prev/next/related)."""
    seg = cfg.path_segment(tag)
    pages = _page_paths(cfg)
    sibling = re.compile(rf"^/{re.escape(entry['url_segment'])}/([^/?#]+)/?$")
    for a in soup.find_all("a", href=True):
        path, suffix = _split_href(a["href"])
        if path in pages:
            a["href"] = _localized_href(seg, pages[path]) + suffix
            continue
        m = sibling.match(path)
        if m:
            a["href"] = f"/{seg}/{entry['url_segment']}/{m.group(1)}" + suffix


def _article_switcher_html(cfg: SiteConfig, entry: Mapping, slug: str, current: str, available: list[str]) -> str:
    """The article locale switcher (a floating menu of real links), labels in the page's own language."""
    labels = cfg.labels_for(current)
    segment = entry["url_segment"]
    parts = [
        f'<div class="fab-translate noPrint" role="navigation" aria-label="{labels["change"]}">'
        f'<button class="fab-btn fab-translate__trigger" aria-label="{labels["nav"]}" aria-expanded="false" '
        f'aria-controls="locale-menu">'
        f'<i class="fa-duotone fa-fw fa-language" aria-hidden="true"></i>'
        f'<span class="fab-label">{labels["nav"]}</span></button>'
        f'<ul id="locale-menu" class="fab-translate__menu" role="menu">'
    ]
    source = cfg.source_locale
    active = ' aria-current="true"' if current == source else ""
    parts.append(f'<li role="none"><a role="menuitem" href="/{segment}/{slug}" hreflang="{source}" lang="{source}"'
                 f'{active}>{cfg.endonyms.get(source, "English")}</a></li>')
    for loc in available:
        active = ' aria-current="true"' if loc == current else ""
        parts.append(f'<li role="none"><a role="menuitem" href="/{cfg.path_segment(loc)}/{segment}/{slug}" '
                     f'hreflang="{loc}" lang="{loc}"{active}>{cfg.endonyms.get(loc, loc)}</a></li>')
    parts.append("</ul></div>")
    return "".join(parts)


def _inject_article_switcher(soup: BeautifulSoup, cfg: SiteConfig, entry: Mapping, slug: str, tag: str,
                             available: list[str]) -> None:
    """Insert the switcher before the anchor element (the dyslexia toggle); a page without it gets none."""
    anchor = soup.find("button", id=entry.get("switcher_anchor_id", "dyslexiaToggle"))
    if anchor is not None:
        anchor.insert_before(BeautifulSoup(_article_switcher_html(cfg, entry, slug, tag, available), "html.parser"))


def generate_articles(root: Path, cfg: SiteConfig, locales: list[str], *, update_source: bool,
                      dry_run: bool = False, output_root: Path | None = None) -> GenResult:
    """Write localized article pages; with *update_source* also add reciprocal hreflang + switcher to the English ones.

    Reads ``<articles_dir>/<slug>/index.html`` (``generators.articles``), writes
    ``wwwroot/<segment>/<url_segment>/<slug>/index.html`` per locale. The English update is string-level and
    idempotent, so a hand-edited file gets a small diff rather than a full re-serialization.
    """
    run = _Run(root, cfg, ARTICLE_PAGES, dry_run, output_root)
    problems = section_problems(cfg, ARTICLE_PAGES)
    if problems:
        run.problem("site_generators.section_invalid", "", section=ARTICLE_PAGES, problems="; ".join(problems))
        return run.result
    entry = cfg.generator(ARTICLE_PAGES)
    try:
        src = sources.section(cfg, sources.ARTICLES)
        articles_dir = _p(root, src["articles_dir"])
        if not articles_dir.is_dir():
            run.problem("site_generators.source_missing", articles_dir, what="the article pages")
            return run.result
        slugs = sources.article_slugs(root, cfg)
    except sources.SiteExtractError as exc:
        run.problem("site_generators.source_section", "", reason=str(exc))
        return run.result
    aliases = _aliases(entry)
    usable: list[str] = []
    memories: dict[str, Memory] = {}
    for loc in locales:
        tm = _load_tm(run, loc)
        if tm is not None:
            memories[loc] = Memory(tm)
            usable.append(loc)
    broken: dict[str, list[str]] = {}
    for slug in slugs:
        index = articles_dir / slug / "index.html"
        try:
            raw = index.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            run.problem("site_generators.page_unreadable", index, reason=str(exc))
            continue
        # Attribution names are shielded from translation before the DOM is walked.
        protected = sources.protect_attributions(_strip_marked(raw))
        english_url, locale_url = _article_urls(cfg, entry, slug)
        for loc in usable:
            soup = BeautifulSoup(protected, "html.parser")
            done = _apply_translations(soup, memories[loc], expected_only=False)
            _rewrite_article_links(soup, cfg, entry, loc)
            _set_lang_dir(soup, cfg, loc)
            self_url = locale_url(loc)
            cluster = _hreflang_cluster(cfg, aliases, english_url, locale_url, usable)
            _rebuild_head_links(soup, self_url, cluster, noindex=False)
            _set_og_and_language(soup, cfg, loc, self_url)
            _translate_jsonld(soup, memories[loc], composite=False)
            _inject_article_switcher(soup, cfg, entry, slug, loc, usable)
            _reanchor_relative_urls(soup, f"/{entry['url_segment']}/{slug}/")
            out = run.out(f"{cfg.wwwroot}/{cfg.path_segment(loc)}/{entry['url_segment']}/{slug}/index.html")
            run.write(out, str(soup).encode("utf-8"))
            run.result.count(run.result.per_locale, loc)
            run.result.count(run.result.kept_english, loc, done.kept)
            broken.setdefault(loc, []).extend(done.broken)
        if update_source:
            _update_english_article(run, entry, index, raw, slug, usable, aliases)
    for loc in usable:
        if broken.get(loc):
            run.warn("site_generators.broken_tokens", "", locale=loc, count=len(broken[loc]),  # l10n-ignore: a message key, rendered by t() later
                     keys=", ".join(dict.fromkeys(broken[loc][:5])))
    return run.result


def _strip_marked(text: str) -> str:
    """The English article without its reciprocal-link blocks (alternates and switcher).

    The localized copies get their own head links and switcher; leaving the English ones in would duplicate the
    switcher and make a re-run differ from the first run (byte-stability), because the English file changes when
    it is updated.
    """
    text = re.sub(re.escape(_ALTS_OPEN) + r".*?" + re.escape(_ALTS_CLOSE), "", text, flags=re.DOTALL)
    return re.sub(r"\n[ \t]*" + re.escape(_SW_OPEN) + r".*?" + re.escape(_SW_CLOSE), "", text, flags=re.DOTALL)


def _update_english_article(run: _Run, entry: Mapping, index: Path, text: str, slug: str, available: list[str],
                            aliases: Mapping[str, str]) -> None:
    """Add reciprocal hreflang alternates and the switcher to an English article file (string-level, idempotent).

    The alternates live between ``<!--i18n-alts-->`` markers (inserted after the x-default link the first time);
    the switcher between ``<!--i18n-switcher-->`` markers, re-inserted before the anchor button so a re-run never
    stacks a second copy. The file is written back through the run so dry-run and byte-stability apply.
    """
    cfg = run.cfg
    english_url, locale_url = _article_urls(cfg, entry, slug)
    original = text
    parts: list[str] = []
    primary_alias = aliases.get(cfg.source_locale)
    if primary_alias is not None:
        parts.append(f'\n    <link rel="alternate" hreflang="{primary_alias}" href="{english_url}" />')
    for loc in available:
        parts.append(f'\n    <link rel="alternate" hreflang="{loc}" href="{locale_url(loc)}" />')
        alias = aliases.get(loc)
        if alias is not None:
            parts.append(f'\n    <link rel="alternate" hreflang="{alias}" href="{locale_url(loc)}" />')
    alts = _ALTS_OPEN + "".join(parts) + _ALTS_CLOSE
    pattern = re.compile(re.escape(_ALTS_OPEN) + r".*?" + re.escape(_ALTS_CLOSE), re.DOTALL)
    if pattern.search(text):
        text = pattern.sub(lambda _m: alts, text)
    else:
        anchor = re.search(r'<link rel="alternate" hreflang="x-default"[^>]*>', text)
        if anchor:
            text = text[:anchor.end()] + "\n    " + alts + text[anchor.end():]
    # Remove the old switcher block and the newline + indent before it, so a re-run adds no blank line.
    text = re.sub(r"\n[ \t]*" + re.escape(_SW_OPEN) + r".*?" + re.escape(_SW_CLOSE), "", text, flags=re.DOTALL)
    switcher = _SW_OPEN + _article_switcher_html(cfg, entry, slug, cfg.source_locale, available) + _SW_CLOSE
    anchor_id = re.escape(entry.get("switcher_anchor_id", "dyslexiaToggle"))
    anchor = re.search(r'\n([ \t]*)<button\b[^>]*?\bid="' + anchor_id + '"', text, re.DOTALL)
    if anchor:
        text = text[:anchor.start()] + f"\n{anchor.group(1)}{switcher}" + text[anchor.start():]
    if text != original:
        run.write(run.out(str(index.relative_to(run.root)).replace("\\", "/")), text.encode("utf-8"))
        run.result.count(run.result.per_locale, cfg.source_locale)
    else:
        run.result.unchanged.append(index)


# --- JSON files: carousel and feed --------------------------------------------------------------------------------

def _json_bytes(data: object) -> bytes:
    """The site's JSON layout: two-space indent, real characters, one trailing newline."""
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _read_json_file(run: _Run, path: Path, what: str) -> object | None:
    """A JSON file's data, or None with a problem recorded (unreadable) / a warning (absent)."""
    if not path.is_file():
        run.warn("site_generators.source_absent", path, what=what)  # l10n-ignore: a message key, rendered by t() later
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        run.problem("site_generators.source_unreadable", path, reason=str(exc), what=what)
        return None


def _localize_carousel_value(value: str, tm: Mapping[str, str], report: Callable[[str], None]) -> str:
    """The translation of one carousel field (English on a miss), inline tags re-applied from the ``[[a]]`` markers."""
    text = sources.carousel_text(value)
    root = BeautifulSoup(f"<x>{value}</x>", "html.parser").x
    elements = serialize_block(root)[1] if root is not None else []
    key = make_key(text)
    translated = tm.get(key)
    if translated is None:
        return value
    nodes = build_block_nodes(translated, elements)
    if nodes is None:
        report(key)
        return value
    return "".join(str(node) for node in nodes)


def generate_carousel(root: Path, cfg: SiteConfig, locales: list[str], *, dry_run: bool = False,
                      output_root: Path | None = None) -> GenResult:
    """Write ``wwwroot/<segment>/<output>`` for each locale: the features data with every copy field translated.

    The data file and its field list come from ``generators.carousel`` (the same walk the extractor uses). A locale
    with no entries still gets a full English copy, which the carousel loader prefers over the root file.
    """
    run = _Run(root, cfg, CAROUSEL_OUTPUT, dry_run, output_root)
    problems = section_problems(cfg, CAROUSEL_OUTPUT)
    if problems:
        run.problem("site_generators.section_invalid", "", section=CAROUSEL_OUTPUT, problems="; ".join(problems))
        return run.result
    output = cfg.generator(CAROUSEL_OUTPUT)["output"]
    try:
        src = sources.section(cfg, sources.CAROUSEL)
    except sources.SiteExtractError as exc:
        run.problem("site_generators.source_section", "", reason=str(exc))
        return run.result
    path = _p(root, src["features"])
    if _read_json_file(run, path, "the carousel data") is None:
        return run.result
    fields = sources._carousel_fields(src)
    for loc in locales:
        tm = _load_tm(run, loc)
        if tm is None:
            continue
        # Fresh data per locale: the walk edits it in place.
        data = safe_read.read_json(path, "generators.generate_carousel", encoding="utf-8")
        if not isinstance(data, list):
            run.problem("site_generators.source_shape", path, reason="the features data must be a list of sections")
            return run.result
        broken: list[str] = []
        kept = [0]

        def swap(value: str, tm=tm, broken=broken, kept=kept) -> str:
            """Localize one field and count the ones left English."""
            out = _localize_carousel_value(value, tm, broken.append)
            if out == value and not same_text_translated(value, tm):
                kept[0] += 1
            return out

        _walk_edit(data, fields, swap)
        run.write(run.out(f"{cfg.wwwroot}/{cfg.path_segment(loc)}/{output}"), _json_bytes(data))
        run.result.count(run.result.per_locale, loc)
        run.result.count(run.result.kept_english, loc, kept[0])
        if broken:
            run.warn("site_generators.broken_tokens", path, locale=loc, count=len(broken),  # l10n-ignore: a message key, rendered by t() later
                     keys=", ".join(dict.fromkeys(broken[:5])))
    return run.result


def same_text_translated(value: str, tm: Mapping[str, str]) -> bool:
    """True when the memory holds an entry for the carousel field (a field that merely equals its English is not 'kept')."""
    return make_key(sources.carousel_text(value)) in tm


def _walk_edit(data: list, fields: Mapping[str, tuple[str, ...]], fn: Callable[[str], str]) -> None:
    """Replace every translatable string field in place (section, then its features, then its screenshots).

    The same fields in the same order as ``hub.site.sources._walk_carousel``, which only reads; extract and
    generate therefore cannot disagree about which fields are copy.
    """
    def apply(obj: dict, names: tuple[str, ...]) -> None:
        for name in names:
            value = obj.get(name)
            if isinstance(value, str) and value.strip():
                obj[name] = fn(value)

    for sec in data:
        if not isinstance(sec, dict):
            continue
        apply(sec, fields["section"])
        for feature in sec.get("features", []):
            if isinstance(feature, dict):
                apply(feature, fields["feature"])
        for shot in sec.get("screenshots", []):
            if isinstance(shot, dict):
                apply(shot, fields["screenshot"])


def generate_feed(root: Path, cfg: SiteConfig, locales: list[str], *, dry_run: bool = False,
                  output_root: Path | None = None) -> GenResult:
    """Write ``wwwroot/<segment>/<output>`` for each locale: the news feed with item copy translated.

    Article items translate the article fields, post items the post fields; dates, slugs, tags, images and URLs
    pass through. ``meta.i18n.englishContent`` (the note shown beside an English article preview) is present only
    when the memory holds a clean translation of the note and the locale is not English: the client uses its
    presence as the gate, so it must never fall back to English.
    """
    run = _Run(root, cfg, FEED, dry_run, output_root)
    problems = section_problems(cfg, FEED)
    if problems:
        run.problem("site_generators.section_invalid", "", section=FEED, problems="; ".join(problems))
        return run.result
    entry = cfg.generator(FEED)
    path = _p(root, entry["source"])
    if _read_json_file(run, path, "the news feed") is None:
        return run.result
    note = cfg.generator(sources.PREVIEWS).get("english_content_note", sources.DEFAULT_ENGLISH_NOTE)
    article_fields, post_fields = tuple(entry["article_fields"]), tuple(entry["post_fields"])
    for loc in locales:
        tm = _load_tm(run, loc)
        if tm is None:
            continue
        data = safe_read.read_json(path, "generators.generate_feed", encoding="utf-8")
        if not isinstance(data, dict):
            run.problem("site_generators.source_shape", path, reason="the feed must be an object with items")
            return run.result
        broken: list[str] = []
        kept = [0]
        unknown: list[str] = []

        def swap(value: str, tm=tm, broken=broken, kept=kept) -> str:
            """The TM value of one field, English on a miss or on mismatched tokens."""
            got = tm.get(make_key(value))
            if got is None:
                kept[0] += 1
                return value
            if not same_tokens(value, got):
                broken.append(make_key(value))
                kept[0] += 1
                return value
            return got

        items = data.get("items", [])
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            kind = item.get("type")
            names = article_fields if kind == "article" else post_fields if kind == "post" else None
            if names is None:
                if kind is not None:
                    unknown.append(str(kind))
                continue
            for name in names:
                value = item.get(name)
                if isinstance(value, str) and value.strip():
                    item[name] = swap(value)
        meta = data.setdefault("meta", {})
        if meta.get("contentHash"):
            meta["sourceHash"] = meta["contentHash"]
        # Any en-* locale is excluded: the reader already reads English, and the en-GB identity memory would make
        # the note look translated.
        if loc.split("-", 1)[0] != "en":
            translated = tm.get(make_key(note))
            if translated and same_tokens(note, translated):
                meta["i18n"] = {"englishContent": translated}
            elif translated:
                broken.append(make_key(note))
        run.write(run.out(f"{cfg.wwwroot}/{cfg.path_segment(loc)}/{entry['output']}"), _json_bytes(data))
        run.result.count(run.result.per_locale, loc)
        run.result.count(run.result.kept_english, loc, kept[0])
        if broken:
            run.warn("site_generators.broken_tokens", path, locale=loc, count=len(broken),  # l10n-ignore: a message key, rendered by t() later
                     keys=", ".join(dict.fromkeys(broken[:5])))
        if unknown:
            run.warn("site_generators.feed_unknown_type", path, count=len(unknown), types=", ".join(sorted(set(unknown))))  # l10n-ignore: a message key, rendered by t() later
    return run.result
