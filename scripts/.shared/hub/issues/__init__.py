"""Per-project issue database of the tool (contract ``docs/contracts/issues.v1.md``).

The tool keeps its own record of every issue it has raised for a project, so
the same issue is never shown as new twice: a repeat sighting updates the
existing row, a fixed one is closed by the tool, and one that comes back is
reopened under the same number.

Modules:

``signatures``
    The stable identity of an issue (16 hex of SHA-256 over its parts).
``store``
    The SQLite database in the tool's data folder (``<hub root>/issues/issues.db``).
``sync``
    Turns one ``project-check.v1`` document into opened, updated, closed and
    reopened issues, and runs the manual-issue rules.
``values``
    Reads the current value of a named text, for manual issues.

Nothing here writes into a project, reads another project's bug files, or
depends on any owner-specific path: the database lives only in the tool's
data folder, keyed by the folder id the project check already uses.
"""
from __future__ import annotations
