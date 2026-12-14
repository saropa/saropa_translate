"""Data extractors for the generated catalogs (port of saropa.com's ``i18n_extract_{emergency,articles,previews}.py``
and the carousel half of ``i18n_features.py``).

These catalogs have no English HTML page to walk: their text comes from JSON, from Python data tables or from
generated article pages. Each extractor reads its inputs from ``cfg.generator('<name>')`` (the project config's
``site.generators`` block), validated here, so a second site needs a config and no code change. Keys come from
``hub.site.keys.make_key`` only.

Config sections (every path is relative to the project folder; no absolute path, no ``..``). Every section needs
``stem``, the catalog it fills (it must be one of the site's ``generated_stems`` or ``extra_catalogs``). The real
saropa.com values are returned by ``sample_sections()`` below, so the test and the migration file share one source::

    "emergency": {                       # emergency pages built from Python templates
      "stem": "emergency-generated",
      "template_strings": {"file": "scripts/modules/i18n/i18n_extract_emergency.py", "name": "TEMPLATE_STRINGS"},
      "type_meta": {"file": "scripts/modules/emergency_pages/slugs.py", "name": "TYPE_META"},
      "callouts": {"file": "scripts/modules/emergency_pages/page_extras.py", "name": "SECTION_CALLOUTS"},
      "reader_strings": {"file": "scripts/modules/reader/reader_config.py",
                         "names": ["LABEL_UPDATED", "LABEL_VIEW_MD", "LABEL_COPY_MD"], "maps": ["CLIENT_STRINGS"]}
    },
    "articles": {                        # generated article pages: <articles_dir>/<slug>/index.html
      "stem": "articles-generated", "articles_dir": "wwwroot/articles"
    },
    "previews": {                        # title/subtitle of the scraped list + intro of the listing
      "stem": "articles-preview", "scraped": "wwwroot/data/articles-scraped.json",
      "listing": "wwwroot/data/articles.json", "fields": ["title", "subtitle"],
      "english_content_note": "English content"
    },
    "carousel": {                        # homepage feature carousel, rendered by JS from features.json
      "stem": "features-carousel", "features": "wwwroot/data/features.json", "page_stem": "index"
      # optional "fields": {"section": [...], "feature": [...], "screenshot": [...]}; defaults below
    }

Python data tables are read with ``ast.literal_eval`` on the assigned value, never imported and never run: the
site's code is not executed and needs no ``sys.path``. A setting may point at a ``.json`` file instead (a list, or
an object, written out in full), which is how the data moves into the project's own files later. Values must be
plain data (text, numbers, lists, tuples, objects); anything computed stops with a plain error.

Behavior kept from the site: ``emergency`` country names are NOT here (they come from CLDR, not machine
translation); ``previews`` always holds the "English content" note, even when every input file is missing (the
locale note under related reading must never fall back to nothing); the ``carousel`` catalog is only extracted for
a run that includes its ``page_stem`` page (see ``hub.site.catalogs.resolve_scope``). Differences, each stricter
than the site and on purpose: a missing ``scraped`` file or ``articles_dir`` stops with a plain error instead of
silently producing an empty catalog (an empty catalog would erase the stored one); a missing ``listing`` or
``features`` file still gives no intros / no carousel strings, as the site does (they are build outputs that may not
exist yet).
"""
from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path, PurePosixPath

from bs4 import BeautifulSoup, NavigableString, Tag

from hub.l10n import t
from hub.site.config import SiteConfig
from hub.site.extract import has_letters, iter_attr_units, iter_text_units, serialize_block
from hub.site.keys import make_key
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Generator names this module owns in ``site.generators`` (the page generators and the feed belong to generators.py).
EMERGENCY, ARTICLES, PREVIEWS, CAROUSEL = "emergency", "articles", "previews", "carousel"
SOURCE_NAMES = (EMERGENCY, ARTICLES, PREVIEWS, CAROUSEL)

# The note under related reading that tells a reader the article body is English-only.
DEFAULT_ENGLISH_NOTE = "English content"
# Preview fields read from the scraped article list; ``intro`` exists only in the listing file.
DEFAULT_PREVIEW_FIELDS = ("title", "subtitle")
# The carousel's translatable fields per object level (structural fields such as ids and image paths are not copy).
DEFAULT_CAROUSEL_FIELDS = {"section": ("title", "intro"), "feature": ("title", "card_title", "description"),
                           "screenshot": ("alt", "description")}

# Allowed keys per section; any other key is refused so a typo cannot silently drop an input.
_SECTION_KEYS = {
    EMERGENCY: ("stem", "template_strings", "type_meta", "callouts", "reader_strings"),
    ARTICLES: ("stem", "articles_dir"),
    PREVIEWS: ("stem", "scraped", "listing", "fields", "english_content_note"),
    CAROUSEL: ("stem", "features", "page_stem", "fields"),
}


class SiteExtractError(Exception):
    """A site build step cannot go on. Carries the message key and its arguments; the text is built on demand.

    Raised instead of printing so each screen (CLI, dashboard, extension) shows the same plain sentence in the
    card where the person acted, with the paths it names clickable.
    """

    def __init__(self, key: str, **params: object) -> None:
        """Keep the key and arguments; the sentence is rendered by ``str()`` in the active language."""
        super().__init__(key)
        self.key = key
        self.params = params

    def __str__(self) -> str:
        """The plain-words sentence: what failed, why, and what to do."""
        return t(self.key, **self.params)


def sample_sections() -> dict[str, dict]:
    """The ``site.generators`` entries of saropa.com for these four sources (one source for the test and the migration)."""
    return {
        EMERGENCY: {
            "stem": "emergency-generated",
            "template_strings": {"file": "scripts/modules/i18n/i18n_extract_emergency.py", "name": "TEMPLATE_STRINGS"},
            "type_meta": {"file": "scripts/modules/emergency_pages/slugs.py", "name": "TYPE_META"},
            "callouts": {"file": "scripts/modules/emergency_pages/page_extras.py", "name": "SECTION_CALLOUTS"},
            "reader_strings": {"file": "scripts/modules/reader/reader_config.py",
                               "names": ["LABEL_UPDATED", "LABEL_VIEW_MD", "LABEL_COPY_MD"],
                               "maps": ["CLIENT_STRINGS"]},
        },
        ARTICLES: {"stem": "articles-generated", "articles_dir": "wwwroot/articles"},
        PREVIEWS: {"stem": "articles-preview", "scraped": "wwwroot/data/articles-scraped.json",
                   "listing": "wwwroot/data/articles.json", "fields": list(DEFAULT_PREVIEW_FIELDS),
                   "english_content_note": DEFAULT_ENGLISH_NOTE},
        CAROUSEL: {"stem": "features-carousel", "features": "wwwroot/data/features.json", "page_stem": "index"},
    }


# --- section validation ------------------------------------------------------------------------------------

def _is_rel(value: object) -> bool:
    """True for a non-empty path that stays inside the project (no drive, no leading slash, no ``..``)."""
    if not isinstance(value, str) or not value.strip():
        return False
    path = PurePosixPath(value.replace("\\", "/"))
    # An absolute or escaping path would let a config read outside the project.
    return not (path.is_absolute() or ".." in path.parts or (len(value) > 1 and value[1] == ":"))


def _check_literal_spec(spec: object, where: str, problems: list[str], *, multi: bool = False) -> None:
    """Validate a ``{file, name}`` data pointer (or ``{file, names, maps}`` when *multi*); append problems."""
    if not isinstance(spec, Mapping):
        problems.append(f"{where}: must be an object with a file")
        return
    allowed = ("file", "names", "maps") if multi else ("file", "name")
    for key in spec:
        if key not in allowed:
            problems.append(f"{where}.{key}: unknown key; one of {', '.join(allowed)}")
    if not _is_rel(spec.get("file")):
        problems.append(f"{where}.file: must be a relative path inside the project")
        return
    is_json = str(spec["file"]).lower().endswith(".json")
    if multi:
        for key in ("names", "maps"):
            value = spec.get(key, [])
            if not isinstance(value, list) or not all(isinstance(x, str) and x for x in value):
                problems.append(f"{where}.{key}: must be a list of names")
        # A python file with nothing to read is a config mistake, not an empty list.
        if not is_json and not (spec.get("names") or spec.get("maps")):
            problems.append(f"{where}: give names and/or maps to read from {spec['file']}")
    # A python file needs the name of the table; a JSON file is the table.
    elif not is_json and (not isinstance(spec.get("name"), str) or not spec.get("name")):
        problems.append(f"{where}.name: needed to pick the table out of {spec['file']}")


def _check_fields(raw: object, where: str, problems: list[str]) -> None:
    """Validate a carousel ``fields`` override: object of level to list of names."""
    if not isinstance(raw, Mapping):
        problems.append(f"{where}: must be an object of {', '.join(DEFAULT_CAROUSEL_FIELDS)} to a list of names")
        return
    for level, names in raw.items():
        if level not in DEFAULT_CAROUSEL_FIELDS:
            problems.append(f"{where}.{level}: unknown level; one of {', '.join(DEFAULT_CAROUSEL_FIELDS)}")
        elif not isinstance(names, list) or not all(isinstance(x, str) and x for x in names):
            problems.append(f"{where}.{level}: must be a list of names")


def section_problems(cfg: SiteConfig, name: str) -> list[str]:
    """Every problem of one generators section (empty when it is usable); each names its key."""
    entry = cfg.generator(name)
    where = f"site.generators.{name}"
    if not entry:
        return [f"{where}: missing"]
    problems: list[str] = []
    for key in entry:
        if key not in _SECTION_KEYS[name]:
            problems.append(f"{where}.{key}: unknown key; one of {', '.join(_SECTION_KEYS[name])}")
    stem = entry.get("stem")
    # The stem ties the section to a catalog file; one the site does not list would write an unknown file.
    if not isinstance(stem, str) or stem not in cfg.all_stems:
        problems.append(f"{where}.stem: must be one of the site's catalogs ({', '.join(cfg.all_stems)})")
    if name == EMERGENCY:
        for key in ("template_strings", "type_meta", "callouts"):
            if key in entry:
                _check_literal_spec(entry[key], f"{where}.{key}", problems)
        if "reader_strings" in entry:
            _check_literal_spec(entry["reader_strings"], f"{where}.reader_strings", problems, multi=True)
        if not any(k in entry for k in ("template_strings", "type_meta", "callouts", "reader_strings")):
            problems.append(f"{where}: needs at least one of template_strings, type_meta, callouts, reader_strings")
    elif name == ARTICLES:
        if not _is_rel(entry.get("articles_dir")):
            problems.append(f"{where}.articles_dir: must be a relative folder inside the project")
    elif name == PREVIEWS:
        if not _is_rel(entry.get("scraped")):
            problems.append(f"{where}.scraped: must be a relative path inside the project")
        if "listing" in entry and not _is_rel(entry["listing"]):
            problems.append(f"{where}.listing: must be a relative path inside the project")
        fields = entry.get("fields", list(DEFAULT_PREVIEW_FIELDS))
        if not isinstance(fields, list) or not fields or not all(isinstance(x, str) and x for x in fields):
            problems.append(f"{where}.fields: must be a non-empty list of names")
        note = entry.get("english_content_note", DEFAULT_ENGLISH_NOTE)
        # An empty note would drop the must-never-fall-back string from the catalog.
        if not isinstance(note, str) or not note.strip():
            problems.append(f"{where}.english_content_note: must be non-empty text")
    else:  # CAROUSEL
        if not _is_rel(entry.get("features")):
            problems.append(f"{where}.features: must be a relative path inside the project")
        page = entry.get("page_stem", "index")
        if not isinstance(page, str) or page not in cfg.pages:
            problems.append(f"{where}.page_stem: must be one of the site's pages")
        if "fields" in entry:
            _check_fields(entry["fields"], f"{where}.fields", problems)
    return problems


def check_sections(cfg: SiteConfig) -> list[str]:
    """Problems of every source section the config holds (a missing section is not a problem until its stem is used)."""
    out: list[str] = []
    for name in SOURCE_NAMES:
        if cfg.generator(name):
            out.extend(section_problems(cfg, name))
    return out


def section(cfg: SiteConfig, name: str) -> Mapping:
    """The validated section *name*; ``SiteExtractError`` listing every problem when it cannot be used."""
    problems = section_problems(cfg, name)
    if problems:
        raise SiteExtractError("site_extract.section_invalid", section=name, problems="; ".join(problems))
    return cfg.generator(name)


def source_name_for_stem(cfg: SiteConfig, stem: str) -> str | None:
    """The source (emergency, articles, previews, carousel) that fills *stem*, or None for an HTML page."""
    for name in SOURCE_NAMES:
        entry = cfg.generator(name)
        if entry and entry.get("stem") == stem:
            return name
    return None


# --- reading inputs --------------------------------------------------------------------------------------

def _path(root: Path, rel: str) -> Path:
    """Absolute path of a project-relative setting."""
    return Path(root) / rel.replace("\\", "/")


def _module_literals(path: Path) -> dict[str, ast.expr]:
    """Module-level ``NAME = value`` / ``NAME: type = value`` assignments of a python file, as syntax nodes.

    The file is parsed, never imported: the site's code is not run. Later assignments win, as in Python.
    """
    tree = ast.parse(safe_read.read_text(path, "sources._module_literals", encoding="utf-8"), filename=str(path))
    found: dict[str, ast.expr] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    found[target.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            found[node.target.id] = node.value
    return found


def _load_literal(root: Path, spec: Mapping, stem: str, name: str | None = None) -> object:
    """The plain data a ``{file, name}`` pointer names: a JSON file whole, or one assigned value of a python file."""
    rel = spec["file"]
    path = _path(root, rel)
    if not path.is_file():
        raise SiteExtractError("site_extract.source_missing", path=path, stem=stem)
    if rel.lower().endswith(".json"):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise SiteExtractError("site_extract.source_unreadable", path=path, reason=str(exc), stem=stem) from exc
    want = name or spec.get("name", "")
    try:
        nodes = _module_literals(path)
    except (SyntaxError, OSError, UnicodeDecodeError) as exc:
        raise SiteExtractError("site_extract.source_unreadable", path=path, reason=str(exc), stem=stem) from exc
    if want not in nodes:
        raise SiteExtractError("site_extract.literal_missing", name=want, path=path, stem=stem)
    try:
        return ast.literal_eval(nodes[want])
    except (ValueError, SyntaxError, TypeError) as exc:
        # A computed value (a call, a name, an f-string) cannot be read without running the site's code.
        raise SiteExtractError("site_extract.literal_unreadable", name=want, path=path, reason=str(exc),
                               stem=stem) from exc


def _shape(path: Path, stem: str, reason: str) -> SiteExtractError:
    """The error for data that parsed but is not the expected shape."""
    return SiteExtractError("site_extract.source_shape", path=path, stem=stem, reason=reason)


def _texts(value: object, path: Path, stem: str, what: str) -> list[str]:
    """A list/tuple of text from a data pointer; anything else is a shape error."""
    if not isinstance(value, (list, tuple)) or not all(isinstance(x, str) for x in value):
        raise _shape(path, stem, f"{what} must be a list of text")
    return list(value)


# --- emergency -------------------------------------------------------------------------------------------

def extract_emergency(root: Path, cfg: SiteConfig) -> dict[str, str]:
    """The emergency-generated catalog ``{key: english}``, sorted by key.

    Same insertion order as the site (type labels and descriptions, template strings, callout copy and screenshot
    alt text, reader strings) so a key two sources share keeps the same winner. Country names are not here: they
    come from CLDR exonyms, not machine translation.
    """
    entry = section(cfg, EMERGENCY)
    stem = entry["stem"]
    catalog: dict[str, str] = {}

    def add(text: str) -> None:
        catalog[make_key(text)] = text

    if "type_meta" in entry:
        spec = entry["type_meta"]
        meta = _load_literal(root, spec, stem)
        path = _path(root, spec["file"])
        if not isinstance(meta, Mapping):
            raise _shape(path, stem, "the service types must be an object of name to (slug, label, description)")
        for row in meta.values():
            # Each row is (url slug, English label, English description); the slug is structural, never copy.
            if not isinstance(row, (list, tuple)) or len(row) != 3 or not all(isinstance(x, str) for x in row):
                raise _shape(path, stem, "every service type must be (slug, label, description) text")
            add(row[1])
            add(row[2])
    if "template_strings" in entry:
        spec = entry["template_strings"]
        for text in _texts(_load_literal(root, spec, stem), _path(root, spec["file"]), stem, "the template strings"):
            add(text)
    if "callouts" in entry:
        spec = entry["callouts"]
        callouts = _load_literal(root, spec, stem)
        path = _path(root, spec["file"])
        if not isinstance(callouts, Mapping):
            raise _shape(path, stem, "the callouts must be an object of section to (page, text, screenshot)")
        for row in callouts.values():
            if not isinstance(row, (list, tuple)) or len(row) != 3 or not isinstance(row[1], str):
                raise _shape(path, stem, "every callout must be (page, text, screenshot or null)")
            add(row[1])
            shot = row[2]
            # The screenshot's alt text (second item) is copy; a callout without a screenshot has none.
            if shot:
                if not isinstance(shot, (list, tuple)) or len(shot) != 2 or not isinstance(shot[1], str):
                    raise _shape(path, stem, "a callout screenshot must be (file stem, alt text)")
                add(shot[1])
    if "reader_strings" in entry:
        spec = entry["reader_strings"]
        path = _path(root, spec["file"])
        # Labels first, then the values of each message map: the site's reader_config order.
        for name in spec.get("names", []):
            value = _load_literal(root, spec, stem, name)
            if not isinstance(value, str):
                raise _shape(path, stem, f"{name} must be text")
            add(value)
        for name in spec.get("maps", []):
            value = _load_literal(root, spec, stem, name)
            if not isinstance(value, Mapping) or not all(isinstance(v, str) for v in value.values()):
                raise _shape(path, stem, f"{name} must be an object of text")
            for text in value.values():
                add(text)
    return dict(sorted(catalog.items()))


# --- generated article pages ----------------------------------------------------------------------------------

# "- Person Name" at the end of a text node: em dash, en dash or tilde, then a capitalized name.
_ATTRIBUTION_TEXT_RE = re.compile(
    r'(\s*[—–~]\s+)'                    # separator
    r'([A-Z][A-Za-z\s.,\'"()-]{1,80})'  # name (letters, spaces, punctuation)
    r'\s*$'                             # end of string
)
# A separator at the end of a text node followed by a <strong> sibling: ``~ <strong>Josh Clark</strong>, "Title"``.
_SEPARATOR_ONLY_RE = re.compile(r'[—–~]\s*$')


def protect_attributions(html: str) -> str:
    """Wrap blockquote attribution names in ``translate="no"`` spans so the name is never sent to translation.

    Two patterns, only inside ``<blockquote>``: plain text ending in ``- Person Name`` (that tail is wrapped), and a
    trailing separator followed by a ``<strong>`` name (the separator, the name and everything after it are wrapped).
    """
    soup = BeautifulSoup(html, "html.parser")
    for bq in soup.find_all("blockquote"):
        # Collected before changing anything: replacing nodes while iterating would skip some.
        for text_node in list(bq.find_all(string=True)):
            raw = str(text_node)
            parent = text_node.parent
            if parent is None:
                continue
            # Pattern 2: separator at the end of the node, the name in the next <strong>.
            if _SEPARATOR_ONLY_RE.search(raw):
                next_sib = text_node.next_sibling
                if isinstance(next_sib, Tag) and next_sib.name == "strong":
                    sep_match = _SEPARATOR_ONLY_RE.search(raw)
                    before = raw[:sep_match.start()]
                    wrapper = Tag(name="span", attrs={"translate": "no"})
                    sep_text = raw[sep_match.start():]
                    siblings_to_wrap = []
                    sib = text_node.next_sibling
                    while sib is not None:
                        siblings_to_wrap.append(sib)
                        sib = sib.next_sibling
                    text_node.replace_with(NavigableString(before))
                    wrapper.append(NavigableString(sep_text))
                    for sib in siblings_to_wrap:
                        wrapper.append(sib.extract())
                    parent.append(wrapper)
                    continue
            # Pattern 1: plain text with "- Name" at the end.
            match = _ATTRIBUTION_TEXT_RE.search(raw)
            if not match:
                continue
            before = raw[:match.start()]
            wrapper = Tag(name="span", attrs={"translate": "no"})
            wrapper.string = match.group(0).strip()
            text_node.replace_with(NavigableString(before + " "))
            # The replaced node is gone from the tree, so find the text just inserted and put the span after it.
            for node in parent.children:
                if isinstance(node, NavigableString) and str(node).rstrip() == before.rstrip():
                    node.insert_after(wrapper)
                    break
    return str(soup)


def extract_article_page(index_html: Path) -> dict[str, str]:
    """Segments of one generated article page, attributions protected; ``{key: english}``."""
    html = protect_attributions(safe_read.read_text(index_html, "sources.extract_article_page", encoding="utf-8"))
    soup = BeautifulSoup(html, "html.parser")
    catalog: dict[str, str] = {}
    for _node, key, text, _lead, _trail in iter_text_units(soup):
        catalog.setdefault(key, text)
    for _tag, _attr, key, text in iter_attr_units(soup):
        catalog.setdefault(key, text)
    return catalog


def article_slugs(root: Path, cfg: SiteConfig) -> list[str]:
    """Sorted slugs of the articles that have a generated page."""
    base = _path(root, section(cfg, ARTICLES)["articles_dir"])
    if not base.is_dir():
        return []
    return sorted(d.name for d in base.iterdir() if d.is_dir() and (d / "index.html").is_file())


def extract_articles(root: Path, cfg: SiteConfig) -> dict[str, str]:
    """The articles-generated catalog: every article page merged, sorted by key."""
    entry = section(cfg, ARTICLES)
    base = _path(root, entry["articles_dir"])
    # Stricter than the site: a missing folder is a wrong path, and an empty catalog would erase the stored one.
    if not base.is_dir():
        raise SiteExtractError("site_extract.source_missing", path=base, stem=entry["stem"])
    catalog: dict[str, str] = {}
    for slug in article_slugs(root, cfg):
        catalog.update(extract_article_page(base / slug / "index.html"))
    return dict(sorted(catalog.items()))


# --- article previews ----------------------------------------------------------------------------------------

def _read_json(path: Path, stem: str) -> object:
    """JSON file content; curly quotes (a merge or editor accident) get their own plain error."""
    text = safe_read.read_text(path, "sources._read_json", encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        # Curly quotes are the known corruption; name them so the fix is obvious.
        if "“" in text or "”" in text:
            raise SiteExtractError("site_extract.curly_quotes", path=path, stem=stem) from exc
        raise SiteExtractError("site_extract.source_unreadable", path=path, reason=str(exc), stem=stem) from exc


def extract_previews(root: Path, cfg: SiteConfig) -> dict[str, str]:
    """The articles-preview catalog: title/subtitle of every article, the listing intros, and the English note."""
    entry = section(cfg, PREVIEWS)
    stem = entry["stem"]
    scraped = _path(root, entry["scraped"])
    # Stricter than the site: no scraped list means no titles, and writing that would erase the stored catalog.
    if not scraped.is_file():
        raise SiteExtractError("site_extract.source_missing", path=scraped, stem=stem)
    articles = _read_json(scraped, stem)
    if not isinstance(articles, list):
        raise _shape(scraped, stem, "the scraped articles must be a list")
    catalog: dict[str, str] = {}
    for article in articles:
        if not isinstance(article, Mapping):
            raise _shape(scraped, stem, "every scraped article must be an object")
        for field in entry.get("fields", DEFAULT_PREVIEW_FIELDS):
            value = (article.get(field) or "")
            if not isinstance(value, str):
                raise _shape(scraped, stem, f"the {field} of an article must be text")
            value = value.strip()
            if value:
                catalog[make_key(value)] = value
    # Intros live only in the merged listing (the scraped file has none); it may not be built yet, so a missing one adds none.
    if "listing" in entry:
        listing_path = _path(root, entry["listing"])
        if listing_path.is_file():
            listing = _read_json(listing_path, stem)
            if not isinstance(listing, list):
                raise _shape(listing_path, stem, "the listing must be a list")
            for article in listing:
                intro = article.get("intro") if isinstance(article, Mapping) else None
                if isinstance(intro, str) and intro.strip():
                    catalog[make_key(intro.strip())] = intro.strip()
    # Never falls back: this note rides in the catalog so it translates with the previews it annotates.
    note = entry.get("english_content_note", DEFAULT_ENGLISH_NOTE)
    catalog[make_key(note)] = note
    return dict(sorted(catalog.items()))


# --- feature carousel ----------------------------------------------------------------------------------------

def _carousel_fields(entry: Mapping) -> dict[str, tuple[str, ...]]:
    """The translatable fields per level: the defaults with the config's overrides."""
    fields = {level: tuple(names) for level, names in DEFAULT_CAROUSEL_FIELDS.items()}
    for level, names in entry.get("fields", {}).items():
        fields[level] = tuple(names)
    return fields


def _walk_carousel(data: list, fields: Mapping[str, tuple[str, ...]], fn: Callable[[str], str]) -> None:
    """Apply *fn* to every translatable string field, section then its features then its screenshots.

    The page generator walks the same structure, so extract and generate cannot read different fields.
    """
    def apply(obj: Mapping, names: tuple[str, ...]) -> None:
        for field in names:
            value = obj.get(field)
            if isinstance(value, str) and value.strip():
                fn(value)

    for sec in data:
        if not isinstance(sec, Mapping):
            continue
        apply(sec, fields["section"])
        for feature in sec.get("features", []):
            if isinstance(feature, Mapping):
                apply(feature, fields["feature"])
        for shot in sec.get("screenshots", []):
            if isinstance(shot, Mapping):
                apply(shot, fields["screenshot"])


def carousel_text(value: str) -> str:
    """The placeholder text of one carousel field: inline tags masked as ``[[a]]``, whitespace collapsed.

    The value is wrapped in a synthetic root so the page walk's block serializer masks each inline child exactly as
    it does for a page block; plain text comes back normalized.
    """
    root = BeautifulSoup(f"<x>{value}</x>", "html.parser").x
    if root is None:
        return value
    return serialize_block(root)[0]


def extract_carousel(root: Path, cfg: SiteConfig) -> dict[str, str]:
    """The features-carousel catalog ``{key: placeholder_text}``; empty when the features file does not exist yet."""
    entry = section(cfg, CAROUSEL)
    path = _path(root, entry["features"])
    # The features file is a build output; absent means no carousel strings (the site does the same).
    if not path.is_file():
        return {}
    data = _read_json(path, entry["stem"])
    if not isinstance(data, list):
        raise _shape(path, entry["stem"], "the features data must be a list of sections")
    pool: dict[str, str] = {}

    def collect(value: str) -> str:
        text = carousel_text(value)
        # Text with no letter (a number, an arrow) is not copy.
        if text and has_letters(text):
            pool.setdefault(make_key(text), text)
        return value

    _walk_carousel(data, _carousel_fields(entry), collect)
    return pool


# --- dispatch ------------------------------------------------------------------------------------------------

_EXTRACTORS: dict[str, Callable[[Path, SiteConfig], dict[str, str]]] = {
    EMERGENCY: extract_emergency, ARTICLES: extract_articles, PREVIEWS: extract_previews, CAROUSEL: extract_carousel,
}


def extract_source(root: Path, cfg: SiteConfig, name: str) -> dict[str, str]:
    """Run one source extractor by name."""
    return _EXTRACTORS[name](root, cfg)
