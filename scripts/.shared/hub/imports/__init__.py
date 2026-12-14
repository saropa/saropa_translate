"""One-time imports of an old project's data files into the hub's data (hub-side gap 10).

An old project (contacts is the model) kept its known-bad ledger, manual overrides, allowed-identical lists,
English variant lists, glossary and brand names in files of its own. Each module of this package reads one of
those sources (read only, never run as code) and writes the matching hub data; the registry below lets a screen list
every kind with its plain-language title, what it brings in, and the source file path.

``service`` builds the three documents (``list``, ``preview``, ``apply``) that ``hub.cli.legacy_import`` prints
(``docs/contracts/legacy_import.v1.md``).
"""
from __future__ import annotations

from . import (
    brands,
    cognate_patterns,
    english_variants,
    glossary,
    identical_values,
    known_bad,
    manual_overrides,
)
from ._base import Kind

# The order a screen lists them in: the small settings lists first, then the two that write per-text records.
KINDS: tuple[Kind, ...] = tuple(m.KIND for m in (
    brands, glossary, english_variants, identical_values, cognate_patterns, manual_overrides, known_bad))


def ids() -> tuple[str, ...]:
    """The stable id of every kind, in listing order."""
    return tuple(k.id for k in KINDS)


def get(kind_id: str) -> Kind:
    """The kind with id *kind_id*; KeyError for an unknown id."""
    for kind in KINDS:
        if kind.id == kind_id:
            return kind
    raise KeyError(kind_id)
