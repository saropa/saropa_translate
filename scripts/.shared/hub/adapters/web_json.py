"""Adapter for web JSON catalogs (saropa_drift_advisor ``assets/web/l10n/web.<tag>.json``).

Same layout rules as ``vscode_en_json`` (flat files are the one-level case
of nested), with the ``web_json`` span profile. The drift web English has no
JSON file today (it lives in TS registries, config audit section 4); the
config ``source`` must name an English JSON file. Recorded as an open item
in the WS05 plan.

Config: ``source``, ``pattern``, ``locales``, optional ``file_tags``.
"""
from __future__ import annotations

from hub.adapters import base
from hub.adapters._catalog import Nested


class _Adapter(Nested):
    """The web_json adapter; behavior is the shared Nested class."""

    name = "web_json"
    profile = "web_json"


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
# WS27 Design 7: region variety files are filled in full; nothing in this adapter proves the app
# falls back to the base language. Proof needed before "base": the project's own loader (the user's choice is the only source).
variety_fallback_default = base.VARIETY_FALLBACK_FULL
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
