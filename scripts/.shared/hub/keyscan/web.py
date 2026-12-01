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
from hub.keyscan.model import KeyUse, SourceScan

NAME = "web"
ADAPTERS = ("web_json",)
DEFAULT_SOURCES = ("assets/web/**/*.ts", "assets/web/**/*.js")
DEFAULT_EXCLUDE = _scanner.DEFAULT_EXCLUDE + ("**/*.d.ts", "**/*.min.js")
DEFAULT_FUNCTIONS = ("t",)
# ``key_scan.plural_functions``: lookups that take a BASE key and a count and read
# ``<base>.one`` / ``<base>.other`` (the dashboard's ``tp``). Not in the shared option
# list, so it arrives in ``options.extra``.
CFG_PLURAL_FUNCTIONS = "plural_functions"
# The plural categories a base key can expand to; the count picks one at run time.
PLURAL_SUFFIXES = ("zero", "one", "two", "few", "many", "other")


def scan(root: Path, options: _scanner.ScanOptions, adapter: str = "") -> SourceScan:
    """Lookup calls in the web sources."""
    files = _scanner.source_files(root, options.sources or DEFAULT_SOURCES,
                                  DEFAULT_EXCLUDE + options.exclude)
    result = SourceScan(files=len(files))
    # Configured names replace the default: the web lookup has one project-specific name.
    plural = tuple(options.extra.get(CFG_PLURAL_FUNCTIONS) or ())
    names = (options.functions or DEFAULT_FUNCTIONS) + tuple(n for n in plural if n not in (options.functions or ()))
    for file in files:
        tokens = _scanner.tokens_of(file, _lex.TS)
        # Names for the removal safety net: "i18n.t('key')" is a member call the
        # plain-name match skips, but the key's name is still in the code.
        _scanner.add_references(result, file, tokens)
        calls = _scanner.find_calls(tokens, names)
        uses, dynamic = _scanner.classify_calls(file, [c for c in calls if c.name not in plural])
        result.uses.extend(uses)
        result.dynamic.extend(dynamic)
        # A plural lookup names a base ("problems.bulk.remove"); the catalog holds its forms
        # ("...remove.one"). Each form is read as used, but as an inferred use: a form the catalog
        # lacks (no "few" in English) is not a missing text.
        p_uses, p_dynamic = _scanner.classify_calls(file, [c for c in calls if c.name in plural])
        for use in p_uses:
            result.uses.extend(KeyUse(f"{use.key}.{suffix}", use.file, use.line, inferred=True)
                               for suffix in PLURAL_SUFFIXES)
        # A plural call built at run time keeps its known start, as any dynamic call.
        result.dynamic.extend(p_dynamic)
    return result
