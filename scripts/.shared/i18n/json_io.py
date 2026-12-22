"""JSON read/write helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
import sys as _sys  # noqa: E402 - the shared folder must be importable before safe_read
from pathlib import Path as _Path  # noqa: E402
if str(_Path(__file__).resolve().parent.parent) not in _sys.path:
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose


def read_json(path: Path) -> Any:
    return safe_read.read_json(path, "json_io.read_json", encoding="utf-8")


# The one formatting convention of every JSON file the tool writes: two-space indent, real characters (no \u
# escapes), keys in their own order, one final newline. ``hub.write.json_format`` formats translation files with
# the same ``dumps``, so a file written here and a file formatted there are byte-identical.
INDENT = 2


def dumps(payload: Any) -> str:
    """*payload* as the tool's canonical JSON text (the convention above), final newline included."""
    return json.dumps(payload, ensure_ascii=False, indent=INDENT) + "\n"


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Fix: text mode without newline="\n" turns every "\n" of dumps() into CRLF on Windows, so a file written
    # here differed from the LF bytes hub.write.json_format treats as canonical. newline="\n" writes them as is.
    path.write_text(dumps(payload), encoding="utf-8", newline="\n")

