"""File and JSON reads that fail with context: which file, and what it was being read for.

Why this exists: a bare ``path.read_text()`` or ``json.loads(...)`` that fails raises an error whose message names
no purpose ("Expecting value: line 1 column 1"), so a crash report said a file was bad without saying which one the
tool was reading or why. These helpers do the same read and let the SAME exception type escape, so every existing
``except`` clause keeps working, but first they:

* set ``filename`` on the exception (the field ``hub.causes`` reads to name the file in a ``saropa-cause:`` line and
  in the ``--json`` envelope), when the exception has none;
* add a note (``what`` was being read, and the path), which ``traceback`` prints and ``hub.crash`` writes to
  ``reports/errors.log``.

Standard library only and importable wherever ``scripts/.shared`` is on ``sys.path`` (hub and i18n alike), so the
net cannot fail on the thing that failed.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _annotate(exc: BaseException, path: object, what: str) -> None:
    """Attach the path and purpose to *exc* in place; never raises (annotating must not hide the real error)."""
    try:
        # OSError already names its file; a ValueError / UnicodeDecodeError / JSONDecodeError does not.
        if getattr(exc, "filename", None) is None and path is not None:
            exc.filename = str(path)  # type: ignore[attr-defined]
        # ``add_note`` exists from Python 3.11; older interpreters just lose the note, not the error.
        if hasattr(exc, "add_note"):
            exc.add_note(f"while reading {what}" + (f": {path}" if path is not None else ""))
    except Exception:  # noqa: BLE001 - see docstring: the original error must reach the caller unchanged
        pass


def _target(path: Path | str):
    """*path* as something with ``read_text`` / ``read_bytes``: a Path, or an object (a resource) that already has them."""
    return path if hasattr(path, "read_bytes") else Path(path)


def read_text(path: Path | str, what: str, *args: Any, **kwargs: Any) -> str:
    """``path.read_text(*args, **kwargs)`` that names *what* was being read when it fails.

    The arguments are forwarded untouched, so a caller that never passed an encoding keeps the same default.
    """
    try:
        return _target(path).read_text(*args, **kwargs)
    except (OSError, ValueError) as exc:
        # Same exception type out, with the file and purpose attached.
        _annotate(exc, path, what)
        raise


def read_bytes(path: Path | str, what: str) -> bytes:
    """``path.read_bytes()`` that names *what* was being read when it fails."""
    try:
        return _target(path).read_bytes()
    except OSError as exc:
        _annotate(exc, path, what)
        raise


def loads(text: str | bytes, what: str, path: Path | str | None = None) -> Any:
    """``json.loads`` that names *what* was being parsed (and the file it came from, when known) on failure."""
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as exc:
        # JSONDecodeError and a bad byte sequence are both ValueError; RecursionError is a pathologically nested file.
        _annotate(exc, path, what)
        raise


def read_json(path: Path | str, what: str, *args: Any, **kwargs: Any) -> Any:
    """Parse the JSON file at *path* (read arguments forwarded); a failure names the file and *what* it was for."""
    return loads(read_text(path, what, *args, **kwargs), what, path)
