#!/usr/bin/env python3
"""Entry point: static repo checks (no translation, no model, no tests).

1. Every ``.py`` under ``scripts/`` parses (``ast.parse``; nothing is executed).
2. No British spellings in tracked source (``scripts/.shared/us_spelling.py``,
   the same scanner the pre-commit hook uses).
3. CHANGELOG.md has at most one Unreleased section.

Replaces the saropa_lints publish-time audits that apply to a Python repo;
the Dart, extension and pub.dev audits were not ported (docs/PROVENANCE.md).

Usage:
    py -3 scripts/check.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / ".shared"))
sys.path.insert(0, str(REPO / "scripts" / "hooks"))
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


def main() -> int:
    """Run all checks; exit 1 when any fails."""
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
