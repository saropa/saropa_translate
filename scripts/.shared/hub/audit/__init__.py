"""Read-only audit over a project's catalogs and its C5 output (WS07 tasks 4 and 5).

``run.audit_project`` joins the adapters (C4), spans (C1) and validators
(C2) for one project; ``run.build`` wraps project blocks into a C5
document; ``c5`` defines and checks the ``audit.v1`` contract and writes it
atomically. Nothing here translates or writes a catalog.
"""
from __future__ import annotations

from . import c5
from .c5 import C5Error
from .run import (
           HUB_VERSION,
           AuditError,
           audit_file_name,
           audit_project,
           build,
           latest_audit,
           utc_stamp,
)

__all__ = ["HUB_VERSION", "AuditError", "C5Error", "audit_file_name", "audit_project", "build", "c5",
           "latest_audit", "utc_stamp"]
