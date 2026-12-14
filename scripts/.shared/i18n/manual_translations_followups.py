"""Hand-written repairs that follow the 2026-11-27 translation audit.

Three classes, all in followup_repairs.json ({locale: {English source: value}}):
product names ("Code Health", "Package Vibrancy") that had been translated,
Arabic letter forms in ur values, and translated codicon tokens such as
"$(warning)". Written by an agent without any MT engine; no native-speaker
review. manual_translations_gaps.py folds them into _REPAIRS, so they win over
the MT cache (curated dictionaries.TRANSLATIONS still wins, as for every repair).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict
import sys as _sys  # noqa: E402 - the shared folder must be importable before safe_read
from pathlib import Path as _Path  # noqa: E402
if str(_Path(__file__).resolve().parent.parent) not in _sys.path:
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

REPAIRS_PATH = Path(__file__).resolve().parent / "followup_repairs.json"


def load() -> Dict[str, Dict[str, str]]:
    """Return locale -> {English source: hand translation}.

    A missing or malformed file raises: silently dropping these repairs would let
    the next regeneration restore the defective machine translations.
    """
    return safe_read.read_json(REPAIRS_PATH, "manual_translations_followups.load", encoding="utf-8")
