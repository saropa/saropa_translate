"""Scanner for ``vscode.l10n`` bundles and TS string registries (saropa-log-capture, drift advisor host).

Two kinds of lookup, told apart because their keys differ:

* ``vscode.l10n.t('<English>')`` and ``l10n.t(...)`` (when ``l10n`` is
  imported from ``vscode``): the English text is the key. The object form
  ``vscode.l10n.t({message: '...', comment: [...]})`` uses ``message``.
  Configured in ``key_scan.english_functions`` (added to these defaults).
* The project's registry functions (``t('panel.title')``, ``vt(...)``):
  the symbolic registry key. Configured in ``key_scan.functions``; defaults
  ``t`` and ``vt`` for the ``ts_registry`` adapter only.

For the ``vscode_l10n_bundle`` adapter the catalog key is the English text,
so both kinds compare against it directly. For ``ts_registry`` the catalog
key is the symbolic key and the bundle is keyed by English; the driver maps
an English-text use to its symbolic key through ``Entry.meta["file_key"]``.

Literals joined with ``+`` across lines are one key (the truncation bug of
the drift extractor, config audit section 4, finding 8, must not repeat in
the scan).
"""
from __future__ import annotations

from pathlib import Path

from hub.keyscan import _lex, _scanner
from hub.keyscan.model import SourceScan

NAME = "ts_bundle"
ADAPTERS = ("vscode_l10n_bundle", "ts_registry")
DEFAULT_SOURCES = ("src/**/*.ts",)
DEFAULT_EXCLUDE = _scanner.DEFAULT_EXCLUDE + ("**/*.d.ts",)
DEFAULT_ENGLISH_FUNCTIONS = ("vscode.l10n.t", "l10n.t")
DEFAULT_FUNCTIONS = ("t", "vt")
REGISTRY_ADAPTER = "ts_registry"


def scan(root: Path, options: _scanner.ScanOptions, adapter: str = "") -> SourceScan:
    """English-keyed and registry-keyed lookups in the extension's TypeScript files.

    The registry defaults (``t``, ``vt``) apply only to the ``ts_registry``
    adapter: a plain bundle project has no registry, and a ``t(`` there
    could be any function.
    """
    files = _scanner.source_files(root, options.sources or DEFAULT_SOURCES,
                                  DEFAULT_EXCLUDE + options.exclude)
    result = SourceScan(files=len(files))
    english_names = DEFAULT_ENGLISH_FUNCTIONS + options.english_functions
    symbolic_names = (DEFAULT_FUNCTIONS if adapter == REGISTRY_ADAPTER else ()) + options.functions
    for file in files:
        tokens = _scanner.tokens_of(file, _lex.TS)
        # Names for the removal safety net: a key or English text passed through
        # an unknown helper is still named in the code. The registry's own
        # source files are left out at compare time (they name every key).
        _scanner.add_references(result, file, tokens)
        # One pass over both name lists, so "vscode.l10n.t(" is never also read as "t(".
        calls = _scanner.find_calls(tokens, english_names + symbolic_names)
        english = [c for c in calls if c.name in english_names]
        symbolic = [c for c in calls if c.name not in english_names]
        for group, is_english in ((english, True), (symbolic, False)):
            uses, dynamic = _scanner.classify_calls(file, group, allow_object=is_english, english=is_english)
            result.uses.extend(uses)
            result.dynamic.extend(dynamic)
    return result
