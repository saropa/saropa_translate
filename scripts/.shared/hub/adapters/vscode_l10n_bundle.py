"""Adapter for ``vscode.l10n`` bundles (``l10n/bundle.l10n.json`` and ``bundle.l10n.<tag>.json``).

The English bundle maps each key to its English text; for strings from
``vscode.l10n.t("...")`` the key is the English text itself. Values may also
be ``{"message", "comment"}`` objects (``l10n.t({message, comment})``).
Positional ``{0}`` placeholders are handled by the ``vscode_l10n`` profile.

Config: ``source`` (``l10n/bundle.l10n.json``), ``pattern``
(``l10n/bundle.l10n.{file_tag}.json``), ``locales``, optional ``file_tags``.
"""
from __future__ import annotations

from hub.adapters import base
from hub.adapters._catalog import FlatMessages


class _Adapter(FlatMessages):
    """The vscode_l10n_bundle adapter; behavior is the shared FlatMessages class."""

    name = "vscode_l10n_bundle"
    profile = "vscode_l10n"


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
# WS27 Design 7: region variety files are filled in full; nothing in this adapter proves the app
# falls back to the base language. Proof needed before "base": VS Code's bundle lookup order for a region tag, and whether it ever asks for pt-PT, fr-CA or es-419.
variety_fallback_default = base.VARIETY_FALLBACK_FULL
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
