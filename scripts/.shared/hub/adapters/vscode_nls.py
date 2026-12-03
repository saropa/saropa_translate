"""Adapter for VS Code manifest strings (``package.nls.json`` and ``package.nls.<tag>.json``).

Flat ``key -> string``; VS Code also accepts ``key -> {"message", "comment"}``,
whose comment goes into ``Entry.meta["comment"]``.

Config: ``source`` (``package.nls.json``), ``pattern``
(``package.nls.{file_tag}.json``), ``locales``, optional ``file_tags``.
"""
from __future__ import annotations

from hub.adapters import base
from hub.adapters._catalog import FlatMessages


class _Adapter(FlatMessages):
    """The vscode_nls adapter; behavior is the shared FlatMessages class."""

    name = "vscode_nls"
    profile = "nls"


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
# WS27 Design 7: region variety files are filled in full; nothing in this adapter proves the app
# falls back to the base language. Proof needed before "base": VS Code's bundle lookup order for a region tag, and whether it ever asks for pt-PT, fr-CA or es-419.
variety_fallback_default = base.VARIETY_FALLBACK_FULL
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
