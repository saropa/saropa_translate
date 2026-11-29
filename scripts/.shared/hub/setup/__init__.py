"""Setup check and fix on click (contract C16, workstream WS22, owner ruling R30).

Why a package: the checks (read only), the fixers (act only after a click)
and the instruction texts (administrator-only items, never run) are kept
apart, so it is easy to see which code can change the owner's PC.

* ``items``: C16 types (``SetupItem``, ``FixResult``, ``SetupContext``).
* ``checks``: ``check_all(profile, settings, context)`` over a C14 profile.
* ``fixes``: ``preview`` and ``apply(item_id, confirmed_by, ...)``.
* ``instructions``: the lines shown for everything the hub does not change.
"""
from __future__ import annotations

from .checks import HUB_FOLDERS, check_all, find_item
from .fixes import LOG_FILE, WindowsEnvWriter, apply, preview, read_log
from .items import (
    CONFIRMATIONS,
    FIX_KINDS,
    FIXABLE,
    INSTRUCTIONS,
    OK,
    STATES,
    UNKNOWN,
    EnvWriter,
    FixResult,
    PullClient,
    SetupContext,
    SetupItem,
)

__all__ = [
    "CONFIRMATIONS", "FIXABLE", "FIX_KINDS", "HUB_FOLDERS", "INSTRUCTIONS", "LOG_FILE", "OK",
    "STATES", "UNKNOWN", "EnvWriter", "FixResult", "PullClient", "SetupContext", "SetupItem",
    "WindowsEnvWriter", "apply", "check_all", "find_item", "preview", "read_log",
]
