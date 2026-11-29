"""Protected-span tokenizer for the benchmark (plan 3.5, minimal E1a form).

Splits an English string into the parts that must survive translation byte
for byte (placeholders, markup, URLs, brands, edge whitespace) so that

* the prompt builders can list every span with its count (plan 3.6: "told,
  every time, exactly which spans exist, in the form it receives them"),
* the tag and sentinel modes can encode and restore them, and
* ``checks`` can compare span multisets with counts (plan 3.8).

It is deliberately one positional scanner, not a chain of regex passes:
at each position the patterns are tried in priority order, so a code span
that contains ``{filePath}`` is one ``code`` span and the brace inside it is
not counted twice. The hub's Phase 1 parser replaces this module.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from bench import icu
# WS15 task 5: markdown bold uses the hub parser's own pattern (plan 3.5),
# so the benchmark and the hub agree on what a bold pair is. Only the
# compiled pattern is shared; the rest of this tokenizer stays separate
# until the harness moves to ``hub.spans`` as a whole.
from hub.spans import parser as _hub_parser
# The do-not-translate word boundary is the hub parser's, so the two never differ.
from hub.spans.parser import blocks_dnt

# Brand and do-not-translate terms (plan 3.2, last rows). Longest first so
# "Saropa Lints" wins over "Saropa". Case-sensitive on purpose: "dart analyze"
# in a code span is a command, not the brand.
BRANDS: tuple[str, ...] = tuple(sorted({
    "Saropa Lints", "Saropa Contacts", "Saropa Log Capture", "Saropa Drift Advisor",
    "Saropa Workspace", "Saropa", "Visual Studio Code", "VS Code", "pub.dev",
    "GitHub", "Flutter", "Dart", "Drift", "SQLite", "Ollama", "Google",
}, key=len, reverse=True))

# Span types that tag mode leaves raw (plan 3.6 recommendation: brace tokens,
# dollar variables and printf go raw, listed exactly in the prompt).
RAW_IN_TAG_MODE = frozenset({"brace", "dollar", "printf"})
# Span types never encoded in any mode: whitespace and newlines must simply
# be kept, and ICU blocks keep their frame by instruction in E1a.
NEVER_ENCODED = frozenset({"lead_ws", "trail_ws", "newline", "escaped_newline", "icu"})
# Opening and closing halves of linked spans.
OPEN_TYPES = frozenset({"markup_open", "html_open", "md_link_open", "md_bold_open"})
CLOSE_TYPES = frozenset({"markup_close", "html_close", "md_link_target", "md_bold_close"})

# Human-readable descriptions used in prompts ("<x1/> (1 time, a web address)").
DESCRIPTIONS = {
    "brace": "a placeholder", "dollar": "a placeholder", "printf": "a placeholder",
    "codicon": "an icon code", "code": "code", "url": "a web address",
    "command": "a command link", "email": "an e-mail address", "entity": "an HTML entity",
    "brand": "a product name", "html_void": "an HTML tag", "md_link_target": "a link target",
    "markup_open": "a markup tag", "markup_close": "a markup tag",
    "html_open": "an HTML tag", "html_close": "an HTML tag", "md_link_open": "a link marker",
    "md_bold_open": "a bold marker", "md_bold_close": "a bold marker",
}

_HTML_VOID = frozenset({"br", "hr", "img", "wbr", "input", "meta", "link"})

# Ordered (type, pattern) list: the first pattern that matches at a position
# wins. ICU is handled before this table by a balanced-brace scan.
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("code", re.compile(r"`[^`\n]+`")),
    ("brace", re.compile(r"\{\s*[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*\s*(?:,\s*(?:number|date|time)[^{}]*)?\}")),
    ("codicon", re.compile(r"\$\([a-z0-9-]+(?:~spin)?\)")),
    ("dollar", re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}|\$[A-Za-z_][A-Za-z0-9_]*")),
    # Not after a word character or '%', and not followed by a letter, so
    # "50%ige" and "{pct}% scanned" are not printf tokens.
    ("printf", re.compile(r"(?<![\w%])%(?:\d+\$)?[-+0#]?\d*(?:\.\d+)?[sdif@](?![A-Za-z])")),
    ("markup", re.compile(r"\[\[/?[A-Za-z0-9]+\]\]")),
    ("html", re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")),
    ("entity", re.compile(r"&(?:[A-Za-z]+|#\d+|#x[0-9A-Fa-f]+);")),
    ("command", re.compile(r"command:[A-Za-z0-9_.\-]+(?:\?[^\s)\]]*)?")),
    ("url", re.compile(r"(?:https?|ftp)://[^\s<>\"'`)\]]+")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("escaped_newline", re.compile(r"\\n")),
    ("newline", re.compile(r"\n")),
]
# A full markdown link; its "[" and "](target)" become linked spans.
_MD_LINK = re.compile(r"\[(?!\[)([^\[\]\n]+)\](\((?:[^()\s]|\([^()\s]*\))+\))")
# A full **bold** run; its two "**" markers become linked spans around
# translatable text (WS15 task 5). Same compiled pattern as the hub parser.
_MD_BOLD = _hub_parser._MD_BOLD
_LEAD_WS = re.compile(r"^[ \t ]+")
_TRAIL_WS = re.compile(r"[ \t ]+$")
# URL matches stop before trailing sentence punctuation (plan 3.2 URL rule).
_URL_TRAIL = ".,;:!?'\""


@dataclass(frozen=True)
class Span:
    """One protected part of a string: its type, exact bytes and position."""
    type: str
    text: str
    start: int
    end: int

    @property
    def key(self) -> tuple[str, str]:
        """What multiset comparisons count: type and exact bytes, never position."""
        return (self.type, self.text)


def _icu_end(text: str, start: int) -> int:
    """Index after the brace that closes the ICU block opened at *start*; -1 if unbalanced."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i + 1
    return -1


def tokenize(text: str) -> list[Span]:
    """All protected spans of *text*, left to right, non-overlapping."""
    spans: list[Span] = []
    lead = _LEAD_WS.match(text)
    trail = _TRAIL_WS.search(text)
    # A whitespace-only string has one edge, not two overlapping ones.
    if lead:
        spans.append(Span("lead_ws", lead.group(), 0, lead.end()))
    if trail and (not lead or trail.start() >= lead.end()):
        spans.append(Span("trail_ws", trail.group(), trail.start(), len(text)))
    body_start = lead.end() if lead else 0
    body_end = trail.start() if trail and trail.start() >= body_start else len(text)

    # Markdown links and bold first: their two halves are found as a pair, which a
    # left-to-right single-token scan cannot do.
    forced: dict[int, Span] = {}
    for m in _MD_LINK.finditer(text, body_start, body_end):
        forced[m.start()] = Span("md_link_open", "[", m.start(), m.start() + 1)
        forced[m.start(2) - 1] = Span("md_link_target", text[m.start(2) - 1:m.end()], m.start(2) - 1, m.end())
    for m in _MD_BOLD.finditer(text, body_start, body_end):
        # A marker already claimed by a link half is left to the link: the
        # two forms never share a character in well-formed markdown.
        if m.start() in forced or m.end() - 2 in forced:
            continue
        forced[m.start()] = Span("md_bold_open", "**", m.start(), m.start() + 2)
        forced[m.end() - 2] = Span("md_bold_close", "**", m.end() - 2, m.end())

    pos = body_start
    while pos < body_end:
        if pos in forced:
            span = forced[pos]
            spans.append(span)
            pos = span.end
            continue
        if text[pos] == "{" and icu.ICU_START.match(text, pos):
            end = _icu_end(text, pos)
            # An unbalanced ICU block is kept as one span to the end, so the
            # check sees it as an ICU span that fails to parse.
            end = end if end > 0 else body_end
            spans.append(Span("icu", text[pos:end], pos, end))
            pos = end
            continue
        span = _match_at(text, pos, body_end)
        if span:
            spans.append(span)
            pos = span.end
        else:
            pos += 1
    spans.sort(key=lambda s: s.start)
    return spans


def _match_at(text: str, pos: int, limit: int) -> Span | None:
    """The highest-priority span starting exactly at *pos*, or None."""
    for kind, pattern in _PATTERNS:
        m = pattern.match(text, pos, limit)
        if not m:
            continue
        value = m.group()
        if kind == "url":
            # Keep sentence punctuation out of the URL.
            value = value.rstrip(_URL_TRAIL)
        if kind == "markup":
            kind = "markup_close" if value.startswith("[[/") else "markup_open"
        elif kind == "html":
            name = re.match(r"</?([A-Za-z0-9]+)", value).group(1).lower()
            if value.startswith("</"):
                kind = "html_close"
            elif value.endswith("/>") or name in _HTML_VOID:
                kind = "html_void"
            else:
                kind = "html_open"
        return Span(kind, value, pos, pos + len(value))
    # Brands last: a brand inside a URL or code span was consumed above.
    return _match_brand(text, pos, limit)


def _match_brand(text: str, pos: int, limit: int) -> Span | None:
    """The brand starting at *pos* that stands as its own word, or None.

    Fix: a regex with Unicode word-character boundaries (and ``isalnum`` on the left) counted
    kana, CJK and Arabic letters as part of the word, so a brand touching one
    ("pub.dev" before a Japanese particle) was lost although kept byte for byte.
    """
    # A Latin letter, digit, "_" or combining mark before it: inside a longer word.
    if pos > 0 and blocks_dnt(text[pos - 1]):
        return None
    # BRANDS is longest first, so "Saropa Lints" wins; a longer name that fails
    # the right boundary still lets a shorter one be tried.
    for brand in BRANDS:
        end = pos + len(brand)
        # Must fit before the trailing edge, match exactly, and not run on.
        if end <= limit and text.startswith(brand, pos) and (end == len(text) or not blocks_dnt(text[end])):
            return Span("brand", brand, pos, end)
    return None


def multiset(spans: list[Span], skip: frozenset[str] = frozenset()) -> Counter:
    """Counter of span keys, leaving out the types in *skip*."""
    return Counter(s.key for s in spans if s.type not in skip)


def pair_name(span: Span) -> str:
    """Name that links an opening span to its closing span ("a" for [[a]] / [[/a]])."""
    if span.type in ("markup_open", "markup_close"):
        return "markup:" + span.text.strip("[]/")
    if span.type in ("html_open", "html_close"):
        return "html:" + re.match(r"</?([A-Za-z0-9]+)", span.text).group(1).lower()
    # Bold markers pair with each other, never with a link half.
    if span.type in ("md_bold_open", "md_bold_close"):
        return "md_bold"
    return "md_link"


def nesting(spans: list[Span]) -> tuple[Counter, bool]:
    """(Counter of (pair, parent pair) for every linked pair, well_nested flag).

    Two strings nest "as in English" (plan 3.8) when these counters are equal
    and both are well nested: every close follows a matching open.
    """
    stack: list[str] = []
    relations: Counter = Counter()
    ok = True
    for span in spans:
        if span.type in OPEN_TYPES:
            name = pair_name(span)
            relations[(name, stack[-1] if stack else "")] += 1
            stack.append(name)
        elif span.type in CLOSE_TYPES:
            name = pair_name(span)
            # A close without its open on top of the stack breaks nesting.
            if stack and stack[-1] == name:
                stack.pop()
            else:
                ok = False
    return relations, ok and not stack


def describe(spans: list[Span]) -> list[dict]:
    """Serializable span list for the test-set file: type and exact text, in order."""
    return [{"type": s.type, "text": s.text} for s in spans]
