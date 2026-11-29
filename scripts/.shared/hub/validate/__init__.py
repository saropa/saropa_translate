"""Hub validators: compare an English source with a translated value (contract C2, WS03).

The only judge of "damaged" in the hub. The write path (WS09), audit
(WS07), the golden corpus runner (WS04) and benchmark re-scoring (WS15)
call this package; none of them keeps its own placeholder or residue rule.

This first part (WS03 task 1) holds the contract types only, so other
workstreams can code against them. ``validate`` lands with the checks.

Rulings that bind every check here: validators never repair (plan 3.9: no
append, no strip); allowed differences come from config
(``parity_exceptions``), never from heuristics (plan 3.8); the D17
thresholds are for the benchmark, not for validators.
"""
from __future__ import annotations

from .findings import (
    CHECKS,
    HARD,
    HARD_IDS,
    SOFT,
    SOFT_IDS,
    VALIDATOR_VERSION,
    Finding,
    ValidateContext,
    finding,
    is_hard_clean,
)

__all__ = [
    "CHECKS", "HARD", "HARD_IDS", "SOFT", "SOFT_IDS", "VALIDATOR_VERSION", "Finding",
    "ValidateContext", "finding", "is_hard_clean",
]
