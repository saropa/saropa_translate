"""Per-project hub memory files (WS09): protected values, known-bad outputs, provenance, quality levels.

Every store is an append-only JSON-lines file under the project's committed
``.saropa/translate/`` folder (hub plan 11), read loudly (an unreadable
line stops the caller; invariant 3). ``tm_client.py`` (the Python client of
the translation memory service) belongs to WS12 and is not imported here.
"""
from __future__ import annotations

from ._common import STATE_FOLDER, StringId, value_hash
from ._jsonl import StoreReadError
from .known_bad import KnownBadStore
from .levels import LevelStore, TransitionRefused
from .protected import ProtectedStore
from .provenance import Provenance

__all__ = [
    "STATE_FOLDER",
    "KnownBadStore",
    "LevelStore",
    "ProtectedStore",
    "Provenance",
    "StoreReadError",
    "StringId",
    "TransitionRefused",
    "value_hash",
]
