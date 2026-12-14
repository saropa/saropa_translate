"""Brands: the old project's do-not-translate brand names -> the project's ``dnt_terms``.

Source (read only): ``scripts/.shared/l10n/l10n_brands.py``, a Python module that holds one literal table::

    BRANDS: dict[str, list[str]] = {"DiceBear": ["dice bear", "Dice Bear", "dicebear"], "GitHub": [...]}

(canonical spelling -> known damaged spellings). The file is parsed as text with ``ast`` and only that one literal is
evaluated: the module is NEVER imported or run, because importing would run another project's code and write
``__pycache__`` into its folder. The canonical spellings become ``dnt_terms`` (names the translation must keep as
written). The damaged spellings have no destination in the project settings and are reported as not imported.

Destination: the settings copy of the project, through the same list ``projconf change --op add-dnt`` fills.
"""
from __future__ import annotations

import ast
import sys

from . import _settings
from ._base import (
    ADD,
    ALREADY,
    FILE_FOUND,
    FILE_UNREADABLE,
    SKIPPED,
    WRITES_SETTINGS,
    Context,
    Kind,
    Plan,
    SourceFile,
    SourceSpec,
    Tally,
    locate,
    read_text,
)

SOURCE = "scripts/.shared/l10n/l10n_brands.py"
TABLE = "BRANDS"


def _table(found: SourceFile) -> dict | None:
    """The ``BRANDS`` literal of the source, or None after marking the file unreadable with the cause."""
    text = read_text(found)
    if text is None:
        return None
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError) as exc:
        found.state, found.code, found.detail = FILE_UNREADABLE, "brands_not_python", str(exc)
        return None
    for node in tree.body:
        # ``BRANDS: dict[...] = {...}`` or ``BRANDS = {...}``.
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == TABLE:
            value = node.value
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == TABLE for t in node.targets):
            value = node.value
        else:
            continue
        try:
            table = ast.literal_eval(value) if value is not None else None
        except (ValueError, SyntaxError, RecursionError):
            table = None
        if isinstance(table, dict):
            return table
        # Present but not a plain literal (computed): nothing safe to read.
        found.state, found.code, found.detail = FILE_UNREADABLE, "brands_not_literal", ""
        return None
    found.state, found.code, found.detail = FILE_UNREADABLE, "brands_not_found", ""
    return None


def inventory(ctx: Context) -> tuple[list[SourceFile], int]:
    """The source file and how many brands it lists (read only)."""
    files = [locate(ctx.source, SOURCE)]
    table = _table(files[0]) if files[0].state == FILE_FOUND else None
    return files, len(table) if table is not None else 0


def plan(ctx: Context) -> Plan:
    """What importing the brand names would add to the do-not-translate list; reads only."""
    files = [locate(ctx.source, SOURCE)]
    tally = Tally(ctx.max_items)
    table = _table(files[0]) if files[0].state == FILE_FOUND else None
    result = Plan(KIND.id, files, tally, len(table) if table is not None else 0)
    if table is None:
        return result
    result.blocked = _settings.blocked_for(ctx)
    if result.blocked:
        return result
    have = list(ctx.settings.get("dnt_terms", []))
    new = list(have)
    forms = 0
    for brand, spellings in table.items():
        # The same rule as the add-dnt operation: one printable line of text.
        if not isinstance(brand, str) or not brand.strip() or not brand.isprintable():
            tally.add(SKIPPED, repr(brand), code="term_invalid", file=SOURCE)
            continue
        term = brand.strip()
        forms += len(spellings) if isinstance(spellings, (list, tuple)) else 0
        if term in new:
            tally.add(ALREADY, term, file=SOURCE)
        else:
            new.append(term)
            tally.add(ADD, term, file=SOURCE)
    if forms:
        # One line for all the damaged spellings, so what the old project knew is not silently dropped.
        tally.add(SKIPPED, TABLE, detail=str(forms), code="brand_forms_no_destination", file=SOURCE)

    def mutate(settings: dict) -> None:
        """Set the do-not-translate list (only when a name was added)."""
        if new != have:
            settings["dnt_terms"] = new

    result.mutate = mutate
    return result


KIND = Kind("brands", "legacy_import.kind.brands.title", "legacy_import.kind.brands.brings",
            "legacy_import.kind.brands.destination", "legacy_import.unit.brands", WRITES_SETTINGS,
            (SourceSpec(SOURCE),), sys.modules[__name__])
