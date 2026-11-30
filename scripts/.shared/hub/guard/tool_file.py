"""``<data>/tool.json``: where the tool and its Python are on this PC.

Format (``tool.v1``)::

    {"schema": "tool.v1",
     "tool": "<tool folder>/scripts/translate.py",
     "python": "<python folder>/python.exe"}

(Placeholders, not drive letters: the install file's packaging check refuses any
drive path inside a bundled tool file.)

The VS Code extension rewrites it on every start. ``guard install`` only
fills it in when it is missing or points at files that are gone, so a console
user gets a working hook without the extension and the extension's record is
never overwritten while it works. The hook reads it with ``sed``, so each
value is a plain JSON string; forward slashes and JSON-escaped backslashes
are both understood.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hub.project_config._io import JsonFileError, read_object
from hub.write.atomic import atomic_write_bytes

SCHEMA = "tool.v1"
FILE_NAME = "tool.json"
# This file is scripts/.shared/hub/guard/tool_file.py, so the entry script is three folders up.
ENTRY_SCRIPT = Path(__file__).resolve().parents[3] / "translate.py"


def path(data_root: Path) -> Path:
    """``<data>/tool.json``."""
    return Path(data_root) / FILE_NAME


def usable(data_root: Path) -> bool:
    """True when the record names a tool script and a Python that both exist."""
    try:
        data = read_object(path(data_root), label=FILE_NAME)
    except (JsonFileError, OSError):
        # A damaged record is as useless to the hook as a missing one.
        return False
    # No file yet (None) or a different schema: nothing to trust.
    if not data or data.get("schema") != SCHEMA:
        return False
    return all(isinstance(data.get(k), str) and Path(data[k]).is_file() for k in ("tool", "python"))


def ensure(data_root: Path) -> bool:
    """Record this running tool unless a working record exists; False when it cannot be recorded."""
    # A working record belongs to whoever wrote it (normally the extension).
    if usable(data_root):
        return True
    python = sys.executable
    # An embedded interpreter can have no executable; a hook could not start it.
    if not python or not Path(python).is_file() or not ENTRY_SCRIPT.is_file():
        return False
    record = {"schema": SCHEMA, "tool": ENTRY_SCRIPT.as_posix(), "python": Path(python).as_posix()}
    # One value per line, non-ASCII unescaped: the hook reads this with sed.
    data = (json.dumps(record, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        # The data folder may not exist yet on a first console install.
        path(data_root).parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(path(data_root), data)
    except OSError:
        # Read-only or full data folder: the caller reports no_tool_file.
        return False
    return True
