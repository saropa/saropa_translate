"""HTML -> segment catalog extraction for website localization (port of saropa.com's ``i18n_extract.py``).

Walks a page's DOM once and yields every translatable unit (visible text
nodes + whitelisted attributes), skipping code, brand tokens, and opted-out
subtrees. The SAME iterators drive the page build (``hub.site.build``):
extract reads them into a catalog; build re-walks identically and swaps
each unit for its translation. Keying both sides on a hash of the English
text means the walk order never has to match across runs: a node is found
by what it says, not where it sits.

Ported unchanged in behavior so every catalog key stays byte-identical to the
site's (the key function itself is ``hub.site.keys.make_key``, the single
source). Parser: stdlib ``html.parser`` through BeautifulSoup. ``bs4`` is
imported lazily by ``soup()``'s callers through this module; if it is missing
the error says what to do (see ``require_bs4``).
"""

from __future__ import annotations

import re
import string
from collections.abc import Iterator
from pathlib import Path

from hub.site.keys import make_key, normalize as _normalize
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose


class MissingBs4(ImportError):
    """BeautifulSoup is not installed: the page walk cannot run. The message says what to do."""


try:
    from bs4 import BeautifulSoup, NavigableString
    from bs4.element import CData, Comment, Declaration, Doctype, ProcessingInstruction, Tag
except ImportError as exc:  # pragma: no cover - depends on the PC
    # Never install anything silently: name the package and the reason, and let the person decide.
    raise MissingBs4("The page walk needs the Python package beautifulsoup4 (import name bs4), "
                     "which is not installed for this Python. Install it with: "
                     "python -m pip install beautifulsoup4") from exc

# Special "string" nodes that are NOT human copy. Each subclasses
# NavigableString, so a bare ``isinstance(node, NavigableString)`` lets them
# through: that bug captured the ``<!doctype html>`` content ("html") into the
# catalog, machine-translated it ("HTML ist ein HTML."), and the generator's
# ``node.replace_with`` then overwrote the doctype declaration in every
# localized page — quirks mode + invalid HTML. Skip every special subtype.
_SKIP_STRING_TYPES = (Comment, Doctype, Declaration, CData, ProcessingInstruction)

# Text inside these tags is never translated (code samples, scripts, raw
# SVG markup). ``<title>`` is intentionally absent — page titles ARE
# localized for SEO; their parent is ``title``, not one of these.
_SKIP_TEXT_TAGS = frozenset(
    {"script", "style", "code", "pre", "svg", "noscript", "template", "kbd", "samp"}
)

# Author escape hatches on any ancestor: standard ``translate="no"`` /
# Google's ``notranslate`` class / our explicit ``data-i18n-skip``.
_SKIP_FLAG_CLASS = "notranslate"

# Attributes carrying human-visible copy that should localize. ``href`` /
# ``src`` / ``class`` / ``id`` / ``data-*`` are deliberately excluded.
_TEXT_ATTRS = ("title", "aria-label", "placeholder", "alt")

# data-* is normally NOT translated, but ``data-text`` is the documented
# exception: _hero.scss renders ``content: attr(data-text)`` as a visual
# overlay that mirrors the heading. Left in English it would show behind the
# translated heading. Its value hashes to the same key as the visible text,
# so it dedups into the pool and re-injects with the same translation.
_MIRROR_ATTRS = ("data-text",)

# Only these meta tags hold translatable copy. Everything else in <head>
# (og:url, og:type, theme-color, keywords, ...) must pass through verbatim.
_META_NAME_TRANSLATE = frozenset({"description", "twitter:title", "twitter:description"})
_META_PROPERTY_TRANSLATE = frozenset({"og:title", "og:description"})

# A unit is translatable only if it contains a letter in SOME script. This
# drops pure numbers, punctuation, arrows, and currency without a per-symbol
# blocklist. ``\d`` and ``_`` are excluded so "v2.0" / "id_3" stay put.
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


def has_letters(text: str) -> bool:
    """True if the string has at least one alphabetic character (any script)."""
    return bool(_LETTER.search(text))


def _is_opted_out(node: Tag) -> bool:
    """True if node or any ancestor disables translation."""
    for el in (node, *node.parents):
        if not isinstance(el, Tag):
            continue
        if el.get("translate") == "no" or el.has_attr("data-i18n-skip"):
            return True
        classes = el.get("class") or []
        if _SKIP_FLAG_CLASS in classes:
            return True
    return False


def _in_skip_tag(node: NavigableString) -> bool:
    """True if a text node sits inside a never-translate tag."""
    for parent in node.parents:
        if isinstance(parent, Tag) and parent.name in _SKIP_TEXT_TAGS:
            return True
    return False


# --- inline-aware block segmentation --------------------------------------
# Inline formatting tags fragment one sentence across several text nodes:
#   <h1>The <span class="hero-accent">superpower</span> your book is missing.</h1>
# splits into "The", "superpower", "your book is missing." Translating each tiny
# fragment ALONE makes NLLB hallucinate on the short ones (the bare "The" came
# back as a whole Arabic sentence) — the documented RTL hero overflow + doubled
# headline. Fix: translate the ENTIRE inline content of a leaf block as ONE
# segment, wrapping each inline child in a ``[[x]]…[[/x]]`` placeholder so the
# tags can be re-applied after translation. i18n_translate masks the placeholders
# through MT with the same sentinel machinery as brand terms (so they survive
# verbatim or the whole segment falls back to clean English); i18n_generate
# re-injects the inline tags at the placeholder positions. When a TM value's
# placeholders are broken or invalidly nested, the block keeps its English (links
# and styling intact) and the key is logged; markup is never dropped.

# Inline tags whose text is part of the surrounding sentence. code/kbd/samp/pre
# are intentionally excluded — they live in _SKIP_TEXT_TAGS (never translated).
_INLINE_TAGS = frozenset({
    "a", "abbr", "b", "bdi", "bdo", "br", "cite", "data", "dfn", "del", "em",
    "i", "ins", "mark", "q", "s", "small", "span", "strong", "sub", "sup",
    "time", "u", "var", "wbr",
})

# Placeholder for the i-th inline child: [[a]]…[[/a]], [[b]]…[[/b]], … Letters
# (not digits) because NLLB drops trailing digits from out-of-vocab tokens.
# Capped at 26 inline children per block; a block with more is left fragmented.
_PH_LETTERS = string.ascii_lowercase
_PH_TOKEN_RE = re.compile(r"\[\[/?[a-z]\]\]")


def _has_optout_attrs(tag: Tag) -> bool:
    """True if this element itself carries a translate-disabling attr/class."""
    return (
        tag.get("translate") == "no"
        or tag.has_attr("data-i18n-skip")
        or _SKIP_FLAG_CLASS in (tag.get("class") or [])
    )


def is_defraggable_block(tag: Tag) -> bool:
    """True if ``tag`` is a leaf block whose inline content should translate whole.

    Leaf block = a non-inline, non-skip element whose EVERY element descendant is
    an inline tag (no nested block, no code/script, none opted out), with at least
    one inline child and at least one letter of text. Such a block's sentence is
    fragmented by its inline children, so it must be translated as a single unit.
    Anything failing these rules falls back to the per-text-node path, where the
    existing opt-out / skip-tag handling still applies.
    """
    if tag.name in _INLINE_TAGS or tag.name in _SKIP_TEXT_TAGS:
        return False
    # data-i18n-split opts a block OUT of whole-block de-fragging so each inline
    # child's text translates as its OWN segment (falls through to the per-text-node
    # path below). For link menus (header nav, footer section-menu) the children are
    # DISCRETE LABELS, not one sentence fragmented by inline tags: de-fragging them
    # built a fragile [[a]]..[[r]] placeholder block that MT reordered/dropped tokens
    # in, so generate stripped it to dead bare text (every link + the FAQ item lost).
    # Per-label ALSO keeps each label tracked in the audit — a de-frag block hidden
    # with data-i18n-skip instead ships untracked English the coverage report never
    # counts. See plans/locale_pages_rendering_fix_plan.md Issue I.
    if tag.has_attr("data-i18n-split"):
        return False
    inline_count = 0
    has_text = False
    for desc in tag.descendants:
        if isinstance(desc, Tag):
            if desc.name not in _INLINE_TAGS or _has_optout_attrs(desc):
                return False  # nested block, code/script, or opted-out → bail
            inline_count += 1
        elif isinstance(desc, NavigableString) and not isinstance(desc, _SKIP_STRING_TYPES):
            if has_letters(str(desc)):
                has_text = True
    if inline_count == 0 or inline_count > len(_PH_LETTERS):
        return False
    return has_text


def serialize_block(block: Tag) -> tuple[str, list[Tag]]:
    """Return ``(placeholder_text, inline_elements)`` for a de-fraggable block.

    ``placeholder_text`` is the block's full inline content with each inline child
    wrapped in ``[[x]]…[[/x]]`` (x = its index letter, in document order), then
    whitespace-normalized; ``inline_elements[i]`` is the Tag for index i. Nested
    inline is handled recursively. Extract and generate both call this on the same
    source DOM, so the index↔element mapping is identical across runs.
    """
    elements: list[Tag] = []

    def walk(node: Tag) -> str:
        parts: list[str] = []
        for child in node.children:
            if isinstance(child, Tag) and child.name in _INLINE_TAGS:
                letter = _PH_LETTERS[len(elements)]
                elements.append(child)
                parts.append(f"[[{letter}]]{walk(child)}[[/{letter}]]")
            elif isinstance(child, NavigableString) and not isinstance(child, _SKIP_STRING_TYPES):
                parts.append(str(child))
        return "".join(parts)

    return _normalize(walk(block)), elements


def _tag_in_skip(tag: Tag) -> bool:
    """True if any ancestor is a never-translate tag (template, noscript, …)."""
    return any(isinstance(p, Tag) and p.name in _SKIP_TEXT_TAGS for p in tag.parents)


def iter_text_units(soup: BeautifulSoup) -> Iterator[tuple[NavigableString | Tag, str, str, str, str]]:
    """Yield ``(node, key, text, lead, trail)`` for each translatable unit.

    Two kinds of unit, distinguished by ``node`` type so generation can dispatch:
      * a de-fraggable leaf block → ``node`` is the block ``Tag`` and ``text`` is
        its placeholder-wrapped inline content (``lead``/``trail`` empty); the
        block is replaced wholesale on generate.
      * a loose text node → ``node`` is the ``NavigableString`` and ``text`` is the
        normalized English; ``lead``/``trail`` carry a preserved surrounding space
        so re-injection never glues adjacent inline elements together.

    Pass 1 emits the block units and records the text nodes they consume; pass 2
    emits every remaining loose text node, so nothing is translated twice.
    """
    consumed: set[int] = set()
    for tag in soup.find_all(True):
        if _tag_in_skip(tag) or _is_opted_out(tag) or not is_defraggable_block(tag):
            continue
        text, _elements = serialize_block(tag)
        if not text or not has_letters(text):
            continue
        for desc in tag.descendants:
            if isinstance(desc, NavigableString):
                consumed.add(id(desc))
        yield tag, make_key(text), text, "", ""

    for node in soup.find_all(string=True):
        if id(node) in consumed:
            continue
        if isinstance(node, _SKIP_STRING_TYPES) or not isinstance(node, NavigableString):
            continue
        raw = str(node)
        stripped = raw.strip()
        if not stripped or not has_letters(stripped):
            continue
        if _in_skip_tag(node) or (node.parent is not None and _is_opted_out(node.parent)):
            continue
        lead = " " if raw[:1].isspace() else ""
        trail = " " if raw[-1:].isspace() else ""
        text = _normalize(stripped)
        yield node, make_key(text), text, lead, trail


def _attr_is_translatable_meta(tag: Tag) -> bool:
    """True for the whitelisted <meta> tags whose ``content`` localizes."""
    if tag.name != "meta":
        return False
    return (
        tag.get("name") in _META_NAME_TRANSLATE
        or tag.get("property") in _META_PROPERTY_TRANSLATE
    )


def iter_attr_units(soup: BeautifulSoup) -> Iterator[tuple[Tag, str, str, str]]:
    """Yield ``(tag, attr_name, key, text)`` for translatable attributes."""
    for tag in soup.find_all(True):
        if _is_opted_out(tag):
            continue
        # Whitelisted meta content (description, og/twitter title+description).
        if _attr_is_translatable_meta(tag):
            val = (tag.get("content") or "").strip()
            if val and has_letters(val):
                yield tag, "content", make_key(val), _normalize(val)
            continue
        for attr in (*_TEXT_ATTRS, *_MIRROR_ATTRS):
            val = (tag.get(attr) or "").strip()
            if val and has_letters(val):
                yield tag, attr, make_key(val), _normalize(val)


def extract_catalog(html_path: Path) -> dict[str, str]:
    """Parse a page and return ``{key: english_text}`` (deduped, ordered)."""
    soup = BeautifulSoup(safe_read.read_text(html_path, "extract.extract_catalog", encoding="utf-8"), "html.parser")
    catalog: dict[str, str] = {}
    for _node, key, text, _lead, _trail in iter_text_units(soup):
        catalog.setdefault(key, text)
    for _tag, _attr, key, text in iter_attr_units(soup):
        catalog.setdefault(key, text)
    return catalog
