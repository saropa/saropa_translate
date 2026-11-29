"""Catalog format adapters (workstream WS05, contract C4 in ``base.py``).

Import qualified (``from hub.adapters import arb``): ``bench/adapters/`` is
a different package (model prompt adapters), and putting ``hub/`` itself on
``sys.path`` would make the two collide (hub plan section 11).
"""
from __future__ import annotations

import importlib

# Every adapter name, in one place; each is also its module name.
NAMES = ("vscode_en_json", "vscode_nls", "vscode_l10n_bundle", "arb", "web_json", "html_tm",
         "static_json", "ts_registry")


def get(name: str):
    """The adapter module for *name* (it provides ``name``, ``discover``, ``read``, ``render``)."""
    # Refuse unknown names instead of importing an arbitrary module.
    if name not in NAMES:
        raise KeyError(f"unknown adapter {name!r}; known: {', '.join(NAMES)}")
    return importlib.import_module(f"hub.adapters.{name}")
