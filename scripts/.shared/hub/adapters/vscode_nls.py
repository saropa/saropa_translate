"""Adapter for VS Code manifest strings (``package.nls.json`` and ``package.nls.<tag>.json``).

Flat ``key -> string``; VS Code also accepts ``key -> {"message", "comment"}``,
whose comment goes into ``Entry.meta["comment"]``.

Config: ``source`` (``package.nls.json``), ``pattern``
(``package.nls.{file_tag}.json``), ``locales``, optional ``file_tags``.
"""
from __future__ import annotations

from hub.adapters._catalog import FlatMessages


class _Adapter(FlatMessages):
    """The vscode_nls adapter; behavior is the shared FlatMessages class."""

    name = "vscode_nls"
    profile = "nls"


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
