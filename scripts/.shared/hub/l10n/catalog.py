"""Catalog layout and loading for the hub's own UI strings (WS21 task 1).

Layout: ``<root>/<locale>/<area>.json``. Each area file is one flat JSON
object of dotted keys to strings, and every key starts with the area name
and a dot (``cli.audit.done`` lives in ``cli.json``). One file per area
means no two workstreams edit the same file (WS21 "Owns": ``cli`` and
``audit`` WS07, ``report`` WS08, and so on). English (``en``) is the source;
every other locale holds translations of English keys.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

# The catalogs shipped with the hub; tests always pass their own root.
DEFAULT_ROOT = Path(__file__).resolve().parent / "locales"
# Area names are file stems: lowercase identifiers, so a key prefix is unambiguous.
_AREA = re.compile(r"^[a-z][a-z0-9_]*$")
# A key after the area prefix: dotted lowercase identifiers (``cli.audit.done``).
_KEY = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+$")


class CatalogError(ValueError):
    """An area file that cannot be used: unreadable, not JSON, or breaking the layout rules."""


@dataclass(frozen=True)
class Problem:
    """One reason an area file, or part of it, was not loaded.

    Fields:
        locale: the locale folder name.
        area: the area file stem.
        message: what is wrong, without absolute paths (C5 rule: no paths in reports).
    """

    locale: str
    area: str
    message: str


def available_locales(root: Path | None = None) -> list[str]:
    """Locale folder names under *root* that hold at least one area file, sorted."""
    base = DEFAULT_ROOT if root is None else Path(root)
    # A missing root means no catalogs yet (only English keys as ids).
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and any(p.glob("*.json")))


def load_locale(locale: str, root: Path | None = None) -> tuple[dict[str, str], list[Problem]]:
    """Every key of one locale, merged across area files, plus the problems found.

    A broken area file is skipped and reported, never fatal: one bad
    translation file must not stop the CLI from printing in English. Within
    a readable file, a key or value that breaks the layout is skipped alone.
    """
    base = DEFAULT_ROOT if root is None else Path(root)
    folder = base / locale
    merged: dict[str, str] = {}
    problems: list[Problem] = []
    # No folder: an empty catalog, so every key falls back to English.
    if not folder.is_dir():
        return merged, problems
    for path in sorted(folder.glob("*.json")):
        area = path.stem
        try:
            entries = _read_area(path, area)
        except CatalogError as exc:
            # Whole file unusable: report it and keep loading the other areas.
            problems.append(Problem(locale, area, str(exc)))
            continue
        for key, value in entries.items():
            # Keys must carry their area prefix, so areas never collide.
            if not key.startswith(area + ".") or not _KEY.match(key):
                problems.append(Problem(locale, area, f"key {key!r} does not start with {area + '.'!r}"
                                        " or is not a dotted lowercase id"))
                continue
            # Only strings are UI text; a number or list is a layout error.
            if not isinstance(value, str):
                problems.append(Problem(locale, area, f"value of {key!r} is not a string"))
                continue
            merged[key] = value
    return merged, problems


def _read_area(path: Path, area: str) -> dict:
    """Parse one area file into a dict; CatalogError for any reason it cannot be used."""
    # The file stem becomes the key prefix, so it must be a plain identifier.
    if not _AREA.match(area):
        raise CatalogError(f"area file name {area!r} is not a lowercase identifier")
    try:
        # utf-8-sig: a BOM written by a Windows editor must not break the load.
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CatalogError(f"cannot read area file: {type(exc).__name__}") from None
    # The layout is one flat object per file.
    if not isinstance(data, dict):
        raise CatalogError("area file is not a JSON object")
    return data
