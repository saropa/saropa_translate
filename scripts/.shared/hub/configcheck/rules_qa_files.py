"""File lookup shared by the QA queue rules (``rules_qa_code``, ``rules_qa_data``). Holds no rules.

These rules each care about a handful of files by name or by suffix. Filtering
the whole shared walk once per rule (twice: ``applies`` and ``check``) costs
time on a large project, so the walk of :func:`files.session` is indexed by
name and suffix one time and every rule reads the index.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from hub.configcheck import files

# Data files (catalogs, manifests, provenance) are often above files.MAX_BYTES;
# this cap only guards against reading a runaway file (as ARB_MAX_BYTES does).
DATA_MAX_BYTES = 64_000_000


def _shared(key: tuple, build: Callable[[], object]) -> object:
    """*build()* once per :func:`files.session`; every call outside a session builds again.

    The session dict belongs to ``files``; a separate key keeps these entries
    apart from its walk and text caches, and it is dropped with the session.
    """
    # No session (a rule called alone in a test or tool): always read the disk.
    if files._SESSION is None:
        return build()
    cache = files._SESSION.setdefault("qa", {})
    if key not in cache:
        cache[key] = build()
    return cache[key]


def _index(root: Path) -> tuple[dict, dict]:
    """(files by lower-case name, files by lower-case suffix) over the shared walk of *root*."""
    def build() -> tuple[dict, dict]:
        """One pass over the walk, filling both maps."""
        names: dict[str, list[Path]] = {}
        suffixes: dict[str, list[Path]] = {}
        for path in files.walk(root):
            names.setdefault(path.name.lower(), []).append(path)
            suffixes.setdefault(path.suffix.lower(), []).append(path)
        return names, suffixes

    return _shared(("index", str(root)), build)


def is_test(root: Path, path: Path) -> bool:
    """True for test code and fixtures, which quote the patterns the rules look for."""
    return files.is_test_path(files.rel(root, path))


def named(root: Path, name: str, *, tests: bool = False) -> list[Path]:
    """Files called *name* (case-insensitive); test folders are left out unless *tests*."""
    found = _index(root)[0].get(name.lower(), [])
    return [p for p in found if tests or not is_test(root, p)]


def suffixed(root: Path, suffix: str) -> list[Path]:
    """Non-test files with *suffix* (``.resx``), in walk order."""
    return [p for p in _index(root)[1].get(suffix, []) if not is_test(root, p)]


def sources(root: Path, suffix: str) -> list[tuple[str, str]]:
    """(relative path, text) of each readable non-test source file with *suffix*."""
    def build() -> list[tuple[str, str]]:
        """Read through files.read_text, so the text is shared with the other rules."""
        out = []
        for path in suffixed(root, suffix):
            text = files.read_text(path)
            # Unreadable, protected or oversized files are skipped (files.read_text).
            if text is not None:
                out.append((files.rel(root, path), text))
        return out

    return _shared(("sources", str(root), suffix), build)


def load_json(path: Path) -> tuple[object, str | None]:
    """(parsed JSON, None), or (None, why it cannot be judged). Parsed once per session."""
    def build() -> tuple[object, str | None]:
        """Read and parse with the data-file size cap."""
        try:
            # A protected name is never opened (credential ruling).
            if files.is_protected(path.name) or path.stat().st_size > DATA_MAX_BYTES:
                return None, "too large or protected to read"
            return json.loads(path.read_bytes().decode("utf-8", errors="replace").lstrip("﻿")), None
        except OSError as exc:
            return None, f"unreadable ({type(exc).__name__})"
        except ValueError:
            return None, "not valid JSON"

    return _shared(("json", str(path)), build)


def line_of(text: str, offset: int) -> int:
    """1-based line number of character *offset* in *text*."""
    return text.count("\n", 0, offset) + 1
