"""Write the untracked-translation sample (sourcelint's ``provenance.untracked_suspect``) as a CSV file.

Kept apart from sourcelint.py, which reads catalogs through the adapters: a module that knows catalog formats
must not also write files (T20, test_write_source_scan). This one writes only the sample list into the tool's
data folder, never a catalog.
"""
from __future__ import annotations

import csv
from pathlib import Path

HEADER = ["locale", "key", "english", "value", "class", "untracked_in_locale"]


def _safe_cell(cell):
    """*cell* with a leading apostrophe when a spreadsheet would read it as a formula.

    Why: the sample holds translated and English text; a value starting with = + - @ (or a tab or
    carriage return) runs as a formula when the CSV is opened in Excel or Sheets (formula injection).
    The apostrophe makes the program show the text as text.
    """
    if isinstance(cell, str) and cell.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + cell
    return cell


def write_sample(target: Path, rows: list[tuple]) -> str:
    """Write *rows* under HEADER to *target*; returns its path, or "" when it could not be saved."""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(HEADER)
            writer.writerows([[_safe_cell(c) for c in row] for row in rows])
        return str(target)
    except OSError:
        return ""
