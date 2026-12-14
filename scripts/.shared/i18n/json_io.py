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


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

