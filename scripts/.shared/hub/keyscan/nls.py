"""Scanner for VS Code manifest strings (``package.nls*.json``, every Saropa extension).

``package.json`` refers to manifest strings as ``"%key%"`` values (command
titles, setting descriptions). A key is used when some string in
``package.json`` is exactly ``%key%``. The manifest has no dynamic form, so
this scanner reports no undetermined calls.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.keyscan import _lex, _scanner
from hub.keyscan.model import KeyUse, SourceScan

NAME = "nls"
ADAPTERS = ("vscode_nls",)
DEFAULT_SOURCES = ("package.json",)
# "%key%" with no "%" inside: what VS Code substitutes.
_REF = re.compile(r"^%([^%\s]+)%$")


def scan(root: Path, options: _scanner.ScanOptions, adapter: str = "") -> SourceScan:
    """``%key%`` references in the manifest."""
    files = _scanner.source_files(root, options.sources or DEFAULT_SOURCES,
                                  _scanner.DEFAULT_EXCLUDE + options.exclude)
    result = SourceScan(files=len(files))
    for file in files:
        tokens = _scanner.tokens_of(file, _lex.TS)
        # Names for the removal safety net: a key named in the manifest other
        # than as a whole "%key%" value is not proven unused.
        _scanner.add_references(result, file, tokens)
        for tok in tokens:
            match = _REF.match(tok.text) if tok.kind == _lex.STR else None
            # Only whole-string references are substituted by VS Code.
            if match:
                result.uses.append(KeyUse(match.group(1), file.path, tok.line))
    return result
