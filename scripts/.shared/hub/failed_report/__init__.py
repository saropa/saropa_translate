"""Failed translations, one report for an AI or a person (``translate.py failed_report``; contract ``failed-translations.v1``).

* ``build``: one read of the project (reusing the check's stored verdicts), the
  holding store's held answers and the removal ledger, joined per text.
* ``markdown``: the same report as one page to paste into an AI chat.
* ``store``: the saved reports in the tool's own data folder, never the project.

Read only for the project: it writes no translation file and runs no model.
"""
from __future__ import annotations

from .build import SCHEMA, ReportError, Snapshot, build, placeholders, snapshot
from .markdown import render
from .store import Saved, StoreError, listed, save

__all__ = ["SCHEMA", "ReportError", "Saved", "Snapshot", "StoreError", "build", "listed", "placeholders", "render",
           "save", "snapshot"]
