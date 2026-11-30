"""Scanner for VS Code extensions with an ``en.json`` runtime catalog (saropa_lints, saropa_workspace).

Keys are used through ``l10n('<key>', ...)``: the first argument is the
dotted catalog key (the pattern saropa_lints' ``check_l10n_keys.py`` checks;
re-implemented here from the plan's description, not copied). Projects add
other helper names in ``key_scan.functions``.

``// l10n:passthrough`` on the line of a call marks a deliberate dynamic
key (a key built and checked elsewhere and passed through a variable): that
call is not listed as undetermined. What the real marker covers in
saropa_lints is unverified from the cloud (WS23 task 5, LOCAL).
"""
from __future__ import annotations

from pathlib import Path

from hub.keyscan import _lex, _scanner
from hub.keyscan.model import SourceScan

NAME = "ts_l10n"
ADAPTERS = ("vscode_en_json",)
DEFAULT_SOURCES = ("src/**/*.ts",)
DEFAULT_EXCLUDE = _scanner.DEFAULT_EXCLUDE + ("**/*.d.ts",)
DEFAULT_FUNCTIONS = ("l10n",)
PASSTHROUGH = "l10n:passthrough"


def scan(root: Path, options: _scanner.ScanOptions, adapter: str = "") -> SourceScan:
    """``l10n()`` calls in the extension's TypeScript files."""
    files = _scanner.source_files(root, options.sources or DEFAULT_SOURCES,
                                  DEFAULT_EXCLUDE + options.exclude)
    result = SourceScan(files=len(files))
    for file in files:
        tokens = _scanner.tokens_of(file, _lex.TS)
        # Names for the removal safety net: a key read through a helper or
        # member call this scanner does not know ("this.l10n(...)") stays uncertain.
        _scanner.add_references(result, file, tokens)
        calls = _scanner.find_calls(tokens, DEFAULT_FUNCTIONS + options.functions)
        uses, dynamic = _scanner.classify_calls(file, calls,
                                                skip_lines=_scanner.marker_lines(tokens, PASSTHROUGH))
        result.uses.extend(uses)
        result.dynamic.extend(dynamic)
    return result
