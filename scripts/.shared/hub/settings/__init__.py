"""Hub settings library: contract C15 (WS07 task 9, owner ruling R28).

One library behind every configuration screen (dashboard WS08, extension
WS13, CLI): ``view()`` returns the ``settings.v1`` read view across the
shared settings and every registered project; ``apply_change()`` validates
one change request and writes it atomically with a history record. See
``store`` for the rules (project writes only after migration approval,
model selection through ``hub.models``, keys only through C13).
"""
from __future__ import annotations

from .paths import hub_root
from .registry import RegisteredProject, RegistryError
from .store import (
    APPLIED,
    CHANGE_SET,
    CHANGE_SET_KIND,
    INVALID,
    NOT_APPROVED,
    REFUSED,
    SCHEMA,
    UNCHANGED,
    ChangeResult,
    SettingsError,
    apply_change,
    history,
    stored_section,
    view,
)

__all__ = [
    "APPLIED", "CHANGE_SET", "CHANGE_SET_KIND", "INVALID", "NOT_APPROVED", "REFUSED", "SCHEMA", "UNCHANGED",
    "ChangeResult", "RegisteredProject", "RegistryError", "SettingsError", "apply_change", "history", "hub_root",
    "stored_section", "view",
]
