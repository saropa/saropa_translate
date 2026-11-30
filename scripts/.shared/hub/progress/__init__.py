"""Progress history of each project: recorded points and the data the charts read.

``history`` records one point per audit and per translation run into
``<hub root>/history/<project>.jsonl`` (never into a project); ``view``
turns those points into the ``progress-view.v1`` data of
``translate.py status progress`` and ``dashboard/js/progress.js``.
"""
from __future__ import annotations

from .history import AUDIT, RUN, record, record_audit
from .view import SCHEMA, build

__all__ = ["AUDIT", "RUN", "SCHEMA", "build", "record", "record_audit"]
