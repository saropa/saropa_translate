"""Adapter for the VS Code runtime catalogs in the saropa_lints layout.

English is a nested JSON object (``src/i18n/locales/en.json``); each locale
file has the same shape. Keys are the member names joined with dots, as the
ported ``verify_locales.flatten`` does. Values must be strings.

Config: ``source``, ``pattern`` (for example ``src/i18n/locales/{file_tag}.json``),
``locales``, optional ``file_tags`` and ``source_tag`` (see ``base``).
"""
from __future__ import annotations

from hub.adapters import base
from hub.adapters._catalog import Nested


class _Adapter(Nested):
    """The vscode_en_json adapter; behavior is the shared Nested class."""

    name = "vscode_en_json"
    profile = "vscode_json"


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
# WS27 Design 7: region variety files are filled in full; nothing in this adapter proves the app
# falls back to the base language. Proof needed before "base": VS Code's bundle lookup order for a region tag, and whether it ever asks for pt-PT, fr-CA or es-419.
variety_fallback_default = base.VARIETY_FALLBACK_FULL
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
