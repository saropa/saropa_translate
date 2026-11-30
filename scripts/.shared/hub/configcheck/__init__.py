"""Per-project translation configuration check (workstream WS06, contract C8).

Turns the findings of ``docs/CONFIG_AUDIT_2026-11-29.md`` into read-only
rules, so the hub reports the same issues on demand and notices when one is
fixed or comes back. Rules read files only: they never run project code,
hooks, builds or tests, never write into a project, and never open
credential or ``.env`` files (``files.NEVER_OPEN``).

Import qualified (``from hub.configcheck import runner``), like the other
hub subpackages.
"""
from __future__ import annotations

from hub.configcheck.runner import ConfigFinding, Rule, all_rules, checked_rules, run

__all__ = ["ConfigFinding", "Rule", "all_rules", "checked_rules", "run"]
