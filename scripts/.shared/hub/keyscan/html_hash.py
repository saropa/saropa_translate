"""Scanner for the saropa.com hash-keyed TM (``html_tm`` adapter).

saropa.com keys every catalog string by a hash of its normalized English.
This scanner re-implements that read-only: it extracts text from the
configured page sources, normalizes and hashes each text unit, and reports
those hashes as the keys the pages use. It never runs the site's extractor
(that would run project code, which the scan must not do).

Nothing about the real hash is assumed: the config must state it, and a
missing or unknown setting stops the scan instead of guessing::

    "key_scan": {
      "sources": ["src/pages/**/*.html"],
      "hash": {"algorithm": "sha256", "length": 16, "normalize": "collapse_whitespace"},
      "attributes": ["alt", "title"]
    }

Text units: each HTML text node outside ``script``, ``style`` and
``template``, plus the values of the listed attributes. Whether this matches
the site extractor's units (it may take whole blocks with inline markup) is
the WS23 open item; task 5 (LOCAL) compares against the real TM. No dynamic
form exists, so there are no undetermined calls.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from html.parser import HTMLParser
from pathlib import Path

from hub.keyscan import _scanner
from hub.keyscan.model import KeyScanError, KeyUse, SourceScan

NAME = "html_hash"
ADAPTERS = ("html_tm",)
CFG_HASH = "hash"
CFG_ATTRIBUTES = "attributes"
# Digests the hash config may name: stable, standard ones only.
ALGORITHMS = ("md5", "sha1", "sha256", "sha512")
# Normalizations the hash config may name.
NORMALIZE_COLLAPSE = "collapse_whitespace"
NORMALIZE_NONE = "none"
NORMALIZATIONS = (NORMALIZE_COLLAPSE, NORMALIZE_NONE)
# Elements whose content is code, not page text.
_SKIP_ELEMENTS = frozenset({"script", "style", "template"})
_WS = re.compile(r"\s+")


class _TextUnits(HTMLParser):
    """Collects ``(text, line)`` for text nodes and selected attributes."""

    def __init__(self, attributes: frozenset[str]) -> None:
        """Start with no units; *attributes* are the attribute names that hold text."""
        super().__init__(convert_charrefs=True)
        self.attributes = attributes
        self.units: list[tuple[str, int]] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Track code elements and collect text attributes."""
        # Inside script/style the text is code.
        if tag in _SKIP_ELEMENTS:
            self._skip_depth += 1
        for name, value in attrs:
            # Only configured attributes with a value hold translatable text.
            if name in self.attributes and value:
                self.units.append((value, self.getpos()[0]))

    def handle_endtag(self, tag: str) -> None:
        """Leave a code element."""
        # Unbalanced closing tags must not drive the depth negative.
        if tag in _SKIP_ELEMENTS and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        """Collect a text node outside code elements."""
        # Whitespace-only nodes are layout, not text.
        if not self._skip_depth and data.strip():
            self.units.append((data, self.getpos()[0]))


def hasher(extra: Mapping[str, object]):
    """A function ``text -> key`` from the ``hash`` config; refuses anything not stated."""
    spec = extra.get(CFG_HASH)
    # Without the site's hash definition every key would be wrong.
    if not isinstance(spec, Mapping):
        raise KeyScanError("html_tm key scan needs key_scan.hash (algorithm, length, normalize)")
    algorithm = spec.get("algorithm")
    length = spec.get("length")
    normalize = spec.get("normalize")
    if algorithm not in ALGORITHMS:
        raise KeyScanError(f"key_scan.hash.algorithm must be one of {', '.join(ALGORITHMS)}")
    # bool is an int subclass; True is not a length.
    if not isinstance(length, int) or isinstance(length, bool) or length < 1:
        raise KeyScanError("key_scan.hash.length must be a positive whole number")
    if normalize not in NORMALIZATIONS:
        raise KeyScanError(f"key_scan.hash.normalize must be one of {', '.join(NORMALIZATIONS)}")

    def key_of(text: str) -> str:
        """Hex digest of the normalized text, cut to the configured length."""
        # Collapsing matches how extracted text loses source line breaks.
        norm = _WS.sub(" ", text).strip() if normalize == NORMALIZE_COLLAPSE else text
        return hashlib.new(algorithm, norm.encode("utf-8")).hexdigest()[:length]

    return key_of


def scan(root: Path, options: _scanner.ScanOptions, adapter: str = "") -> SourceScan:
    """Hash keys of the text units in the configured page sources."""
    # Page sources differ per site; no default glob is safe.
    if not options.sources:
        raise KeyScanError("html_tm key scan needs key_scan.sources (page globs)")
    key_of = hasher(options.extra)
    raw_attrs = options.extra.get(CFG_ATTRIBUTES, [])
    # Same list rule as every other key_scan list.
    if isinstance(raw_attrs, str) or not isinstance(raw_attrs, list) \
            or not all(isinstance(a, str) and a for a in raw_attrs):
        raise KeyScanError("key_scan.attributes must be a list of attribute names")
    files = _scanner.source_files(root, options.sources, _scanner.DEFAULT_EXCLUDE + options.exclude)
    result = SourceScan(files=len(files))
    for file in files:
        parser = _TextUnits(frozenset(a.lower() for a in raw_attrs))
        parser.feed(file.text)
        parser.close()
        for text, line in parser.units:
            result.uses.append(KeyUse(key_of(text), file.path, line))
    return result
