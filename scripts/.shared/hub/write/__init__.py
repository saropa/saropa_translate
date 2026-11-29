"""The hub's one catalog write path (WS09, contract C6, hub plan 3.9).

``commit_value`` is the only function in the hub that writes a catalog
value; ``end_run`` re-verifies a run's writes. ``atomic`` and ``backup``
are its file primitives; ``baseline`` is the shrink-only baseline and the
read-only gate behind ``check --staged``. A source scan test fails when any
other hub module writes a catalog (plan 3.9, invariant 11).
"""
from __future__ import annotations

from hub.memory.provenance import Provenance

from .commit import CommitResult, ProjectRef, RefusedWrite, RunReport, commit_value, end_run

__all__ = ["CommitResult", "ProjectRef", "Provenance", "RefusedWrite", "RunReport", "commit_value", "end_run"]
