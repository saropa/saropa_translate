"""Brand-word suggestions: scan a project's English source strings and propose do-not-translate candidates.

Plan Phase 7 / Decision 8. The brand list (``hub.spans.brand_list``) is edited by hand today; this module is the
suggestion source. It is read only: it reads the project's English files through the adapters, writes nothing and
runs no model. The developer's decision (accept or reject) is stored by ``brand_list.accept`` / ``reject``.

Two candidate classes, because the measurement (``docs/analysis/non_native_flow_measurements.md`` section 6) showed
that frequency alone suggests every button label (English, Translate, Again):

``identifier``
    Tokens whose SHAPE says "not a word of any language": CamelCase inside (``SQLite``), ALLCAPS (``JSON``),
    dotted names (``llama.cpp``), underscores (``OLLAMA_MODELS``), a digit after a letter (``l10n``), and slash
    names with one such part. These are the real candidates; the measured top of this class was JSON, llama.cpp,
    translate.py, NLLB, OLLAMA_MODELS.
``capitalized``
    A capitalized word in the middle of a sentence. Plain capitalized words are mostly ordinary labels, so a word
    only passes when it also clears the shape filter below (never lower case anywhere, at least four letters,
    used in prose rather than in Title Case labels, in at least two different strings).

A term already on the effective list, covered by a longer listed term ("Code" inside "VS Code") or rejected for
the project is never offered again.
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from hub.adapters import base
from hub.spans import brand_list

from . import catalogs

SCHEMA = "brand-suggestions.v1"
# Candidate classes, also the ``kind`` of each suggestion (a screen may word them differently).
KIND_IDENTIFIER = "identifier"
KIND_CAPITALIZED = "capitalized"
DEFAULT_MIN_COUNT = 3
DEFAULT_LIMIT = 50
# Examples and file keys listed per suggestion, and the longest example text kept (a screen shows one line).
MAX_EXAMPLES = 3
MAX_KEYS = 5
MAX_EXAMPLE_CHARS = 120
# A capitalized word shorter than this is an abbreviation or a particle, never an offered brand.
MIN_CAPITALIZED_LETTERS = 4

# Parts of a text that are not words: ICU/format placeholders, tags, printf codes and links. Removed before the
# scan so ``{count}`` or ``https://example.com`` never become candidates (links are lower case by convention).
_NOISE = re.compile(r"\{[^{}]*\}|\$\{[^}]*\}|<[^>]*>|%\d*\$?[sdfi@]|https?://\S+|www\.\S+")
# One token: starts with a letter, continues with letters, digits and the joiners . _ + # /. Hyphen is a
# separator so hyphenated ordinary words split into words.
_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_.+#/]*")
# Lower then upper inside ("DiceBear", "iCloud") or two capitals then lower ("SQLite", "NVIDIAs" excluded by length).
_CAMEL = re.compile(r"[a-z][A-Z]|[A-Z]{2}[a-z]")
_ALLCAPS = re.compile(r"[A-Z]{2,}")
_DIGIT_AFTER_LETTER = re.compile(r"[A-Za-z]\d")
# A letters-dot-letters inner dot ("llama.cpp"); "e.g" is excluded by the two-letter part rule below.
_DOTTED = re.compile(r"[A-Za-z0-9_]{2,}\.[A-Za-z0-9_]{2,}")
_UNDERSCORE = re.compile(r"[A-Za-z0-9]_[A-Za-z0-9]")
_CAPITALIZED_WORD = re.compile(r"[A-Z][a-z]+")
# A sentence ends here; the next word is at a sentence start and so proves nothing about being a name.
_SENTENCE_END = re.compile(r"[.!?:;•…]\s*$")


def _clean_text(text: str) -> str:
    """The text without placeholders, tags and links; applied until stable because ICU braces nest."""
    previous = None
    while previous != text:
        previous = text
        text = _NOISE.sub(" ", text)
    return text


def _is_identifier_shape(token: str) -> str | None:
    """The shape name that makes *token* identifier-like, or None for an ordinary word.

    Checked on the token as one unit, so a part of a longer name is never offered on its own.
    """
    if _CAMEL.search(token):
        return "camel"
    if _ALLCAPS.fullmatch(token):
        return "allcaps"
    if _UNDERSCORE.search(token):
        return "underscore"
    if _DOTTED.search(token):
        return "dotted"
    if _DIGIT_AFTER_LETTER.search(token):
        return "digit"
    return None


def _trim(token: str) -> str:
    """The token without sentence punctuation stuck to its end ("translate.py." at a sentence end)."""
    return token.rstrip("._+#/")


def _identifier_candidate(token: str) -> tuple[str, str] | None:
    """``(term, shape)`` when *token* is an identifier-like name worth counting, else None."""
    token = _trim(token)
    # One letter is never a name; two letters only pass as ALLCAPS (PC, GB, AI).
    if len(token) < 2:
        return None
    if "/" in token:
        parts = [p for p in token.split("/") if p]
        # "and/or", "read/write": every part must be a real piece, and one part must itself be identifier-like,
        # otherwise a slash joins two ordinary words.
        if len(parts) < 2 or any(len(p) < 2 for p in parts):
            return None
        shapes = [_is_identifier_shape(p) for p in parts]
        if not any(shapes):
            return None
        return token, "slash"
    shape = _is_identifier_shape(token)
    return (token, shape) if shape else None


def _mask_listed(text: str, listed: list[str]) -> str:
    """*text* with every listed term replaced by a space, so words inside a listed name ("Code" of "VS Code")
    are not counted again and a listed name never reappears as its own suggestion."""
    for term in listed:
        text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", " ", text)
    return text


def _is_title_case(words: list[str]) -> bool:
    """True when every word of a text of at least two words starts with a capital: a label ("Translate Again"),
    where a capitalized word says nothing about being a name."""
    return len(words) >= 2 and all(w[:1].isupper() for w in words)


def _capitalized_in(text: str) -> list[str]:
    """Capitalized words of *text* that stand in mid-sentence prose (not first, not after a sentence end, not in a
    Title Case label)."""
    words = re.findall(r"[A-Za-z][A-Za-z']*", text)
    if _is_title_case(words):
        return []
    found: list[str] = []
    for match in _CAPITALIZED_WORD.finditer(text):
        # The match must be a whole word (not the start of "SQLite" or "iCloud"): letter before or after rejects.
        before = text[:match.start()]
        after = text[match.end():match.end() + 1]
        if (before and before[-1].isalnum()) or (after and (after.isalnum() or after in "_.")):
            continue
        # First word of the text, or first after a sentence end: capital letter is grammar, not a name.
        if not before.strip() or _SENTENCE_END.search(before):
            continue
        found.append(match.group(0))
    return found


class _Stat:
    """What is known about one candidate: which strings use it and in which shape."""

    def __init__(self, kind: str, shape: str) -> None:
        """Start empty; strings are added in scan order."""
        self.kind = kind
        self.shape = shape
        # (file, key, text) of each distinct string using the term; a repeat in one string counts once.
        self.uses: dict[tuple[str, str], str] = {}


def rank(strings: list[tuple[str, str, str]], *, listed: list[str], rejected: set[str],
         min_count: int = DEFAULT_MIN_COUNT, limit: int = DEFAULT_LIMIT) -> list[dict]:
    """Ranked suggestions from ``(file, key, english)`` rows. Pure: no file or settings access.

    *listed* are the terms already on the effective list (masked out of the text first, longest first) and
    *rejected* the terms the developer refused. Count is the number of distinct strings that use the term.
    """
    # Longest first so "Saropa Lints" is removed before "Saropa" would leave a stray "Lints".
    ordered = sorted({t for t in listed if t}, key=len, reverse=True)
    stats: dict[str, _Stat] = {}
    # Lower-case words seen anywhere: a capitalized word that also appears in lower case is an ordinary word.
    lower_seen: set[str] = set()
    for file, key, english in strings:
        # A shouted text ("UPDATE", "N/A") makes every word ALLCAPS; the shape would prove nothing there.
        if english.isupper():
            continue
        text = _mask_listed(_clean_text(english), ordered)
        # Words in lower case anywhere, including at a sentence start in lower case ("translate").
        lower_seen.update(w for w in re.findall(r"[a-z]+", text))
        # Identifier-like tokens first; a token is judged whole, so "llama.cpp" is not also counted as "llama".
        identifier_spans: list[tuple[int, int]] = []
        for match in _TOKEN.finditer(text):
            cand = _identifier_candidate(match.group(0))
            if cand is None:
                continue
            term, shape = cand
            identifier_spans.append(match.span())
            stat = stats.setdefault(term, _Stat(KIND_IDENTIFIER, shape))
            stat.uses.setdefault((file, key), english)
        # Mid-sentence capitalized words, skipped where a token was already taken as an identifier.
        masked = text
        for start, end in identifier_spans:
            masked = masked[:start] + " " * (end - start) + masked[end:]
        for word in _capitalized_in(masked):
            if len(word) < MIN_CAPITALIZED_LETTERS:
                continue
            stat = stats.setdefault(word, _Stat(KIND_CAPITALIZED, "capitalized"))
            if stat.kind == KIND_CAPITALIZED:
                stat.uses.setdefault((file, key), english)
    out: list[dict] = []
    for term, stat in stats.items():
        count = len(stat.uses)
        if count < min_count or term in rejected or term in ordered:
            continue
        if stat.kind == KIND_CAPITALIZED:
            # Shape filter: an ordinary word also written in lower case is a label word, never a brand; and one
            # string used often is one UI text, not evidence (two different strings at least).
            if term.lower() in lower_seen or count < 2:
                continue
        keys = [f"{file}:{key}" for file, key in stat.uses]
        examples = [_shorten(text) for text in stat.uses.values()]
        out.append({"term": term, "kind": stat.kind, "shape": stat.shape, "count": count,
                    "examples": examples[:MAX_EXAMPLES], "keys": keys[:MAX_KEYS]})
    # Identifier-like first (the measured real candidates), then by use count, then by name for a stable order.
    out.sort(key=lambda s: (s["kind"] != KIND_IDENTIFIER, -s["count"], s["term"]))
    return out[:limit] if limit > 0 else out


def _shorten(text: str) -> str:
    """One example line: collapsed whitespace, cut to a length a screen shows on one line."""
    one = " ".join(text.split())
    return one if len(one) <= MAX_EXAMPLE_CHARS else one[:MAX_EXAMPLE_CHARS - 1] + "…"


def collect(root: Path, config) -> list[tuple[str, str, str]]:
    """``(file, key, english)`` of every readable English string of the project, each English file once.

    A file that cannot be read is skipped: the project check already reports it, and a suggestion scan must not
    fail for the rest of the project.
    """
    rows: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for res in catalogs.discover(root, config):
        for source in res.sources:
            # Two resources can share one English file; its texts are counted once.
            if source.path in seen:
                continue
            seen.add(source.path)
            try:
                entries = res.adapter.read(root, source, source)
            except base.AdapterError:
                continue
            rows.extend((source.path, e.key, e.english) for e in entries if isinstance(e.english, str) and e.english)
    return rows


def suggest(root: Path, config, hub: Path, project: str, *, min_count: int = DEFAULT_MIN_COUNT,
            limit: int = DEFAULT_LIMIT) -> dict:
    """The ``brand-suggestions.v1`` document for one project; reads only."""
    rows = collect(root, config)
    # Every scope: a term listed for the legacy shield only (a file name) is as listed as a parser term.
    listed: list[str] = []
    for scope in brand_list.SCOPES:
        if scope == brand_list.SCOPE_WHOLE_STRING:
            # Whole strings are not words inside a sentence; they do not hide a word from the scan.
            continue
        listed += brand_list.effective(scope, project=project, project_terms=tuple(config.dnt_terms), root=hub)
    rejected = set(brand_list.state(hub)["rejected"].get(project, ()))
    suggestions = rank(rows, listed=listed, rejected=rejected, min_count=min_count, limit=limit)
    return {"schema": SCHEMA, "project": project, "strings": len(rows), "min_count": min_count,
            "suggestions": suggestions}
