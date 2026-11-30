"""Scanner for web JSON catalogs (saropa_drift_advisor web UI, ``assets/web/l10n/web.<tag>.json``).

The web UI looks strings up through a function named in the project config
(``key_scan.functions``; default ``t``) whose first argument is the catalog
key. Both TypeScript and plain JavaScript sources are read. The lookup
function's real name in drift advisor is unverified from the cloud (WS23
task 5, LOCAL).
"""
from __future__ import annotations

from pathlib import Path

from hub.keyscan import _lex, _scanner
from hub.keyscan.model import SourceScan

NAME = "web"
ADAPTERS = ("web_json",)
DEFAULT_SOURCES = ("assets/web/**/*.ts", "assets/web/**/*.js")
DEFAULT_EXCLUDE = _scanner.DEFAULT_EXCLUDE + ("**/*.d.ts", "**/*.min.js")
DEFAULT_FUNCTIONS = ("t",)


def scan(root: Path, options: _scanner.ScanOptions, adapter: str = "") -> SourceScan:
    """Lookup calls in the web sources."""
    files = _scanner.source_files(root, options.sources or DEFAULT_SOURCES,
                                  DEFAULT_EXCLUDE + options.exclude)
    result = SourceScan(files=len(files))
    # Configured names replace the default: the web lookup has one project-specific name.
    names = options.functions or DEFAULT_FUNCTIONS
    for file in files:
        tokens = _scanner.tokens_of(file, _lex.TS)
        # Names for the removal safety net: "i18n.t('key')" is a member call the
        # plain-name match skips, but the key's name is still in the code.
        _scanner.add_references(result, file, tokens)
        uses, dynamic = _scanner.classify_calls(file, _scanner.find_calls(tokens, names))
        result.uses.extend(uses)
        result.dynamic.extend(dynamic)
    return result
