#!/usr/bin/env python3
"""Command ``check``: static repo checks (no translation, no model, no tests).

1. Every ``.py`` under ``scripts/`` parses (``ast.parse``; nothing is executed).
2. No British spellings in tracked source (``scripts/.shared/us_spelling.py``,
   the same scanner the pre-commit hook uses).
3. CHANGELOG.md has at most one Unreleased section.

Replaces the saropa_lints publish-time audits that apply to a Python repo;
the Dart, extension and pub.dev audits were not ported (docs/PROVENANCE.md).

Usage:
    py -3 scripts/build.py check
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

# This file is scripts/.shared/commands/cmd_check.py: commands, .shared and
# scripts sit between it and the repo root, so the root is parents[3].
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts" / ".shared"))
# The hook helpers moved with the commands into scripts/.shared/hooks; that
# folder goes on sys.path so changelog_guard imports flat, as the hook runs it.
sys.path.insert(0, str(REPO / "scripts" / ".shared" / "hooks"))
from us_spelling import print_spelling_report, scan_directory  # noqa: E402
from changelog_guard import count_unreleased_sections  # noqa: E402


def check_syntax() -> int:
    """Count files that fail to parse; prints each failure."""
    bad = 0
    for path in sorted((REPO / "scripts").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            ast.parse(path.read_text(encoding="utf-8"), str(path))
        except SyntaxError as exc:
            bad += 1
            print(f"SYNTAX {path.relative_to(REPO)}: {exc}")
    return bad


def _utf8_console() -> None:
    """Make stdout and stderr encode UTF-8, replacing what cannot be encoded.

    Fix: on a Windows console with the cp1252 code page (no ``PYTHONUTF8=1``),
    the spelling report's U+25B6 heading raised ``UnicodeEncodeError`` and
    the check command exited 1 with a traceback although every check passed.
    ``errors="replace"`` keeps any other character from crashing the run.
    """
    for stream in (sys.stdout, sys.stderr):
        # A replaced stream (an IDE, a test runner, None under pythonw) may
        # lack reconfigure(); leave it as it is rather than fail the checks.
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    """Run all checks; exit 1 when any fails."""
    _utf8_console()
    failures = 0
    syntax = check_syntax()
    print(f"syntax: {syntax} file(s) failed")
    failures += bool(syntax)

    hits = scan_directory(REPO)
    print_spelling_report(hits, REPO)
    failures += bool(hits)

    changelog = REPO / "CHANGELOG.md"
    sections = count_unreleased_sections(changelog.read_text(encoding="utf-8")) if changelog.is_file() else 0
    print(f"changelog: {sections} Unreleased section(s)")
    failures += sections > 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
