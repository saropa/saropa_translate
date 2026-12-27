#!/usr/bin/env python3
"""Command ``check``: static repo checks (no translation, no model, no tests).

1. Every ``.py`` under ``scripts/`` parses (``ast.parse``; nothing is executed).
2. No British spellings in tracked source (``scripts/.shared/us_spelling.py``,
   the same scanner the pre-commit hook uses).
3. CHANGELOG.md has at most one Unreleased section, headed in a form publish.py reads.
4. CHANGELOG.md holds no drive path, key or this machine's user name: it ships in
   the .vsix, and finding it only at packaging comes after publish.py has edited
   the version files. An account name that is an ordinary word (``root``,
   ``build``) counts only inside a home-folder path.
5. Every ``[log]`` link in CHANGELOG.md points at the version its section's heading
   names (``<major>.x/#vX-Y-Z``); a section without a link passes.

6. The fast static guard tests (``hooks/static_guards.py``, the same scans the pre-commit hook runs):
   direct catalog write, drive path in shipped code, literal language list, report text, command and
   README tables, config resources, settings fixture, contract fixtures. A failure with a mechanical
   fix is repaired and staged; the rest print what to edit.

Replaces the saropa_lints publish-time audits that apply to a Python repo;
the Dart, extension and pub.dev audits were not ported (docs/PROVENANCE.md).

Usage:
    py -3 scripts/build.py check
"""
from __future__ import annotations

import ast
import sys
import time
from pathlib import Path

# This file is scripts/.shared/commands/cmd_check.py: commands, .shared and
# scripts sit between it and the repo root, so the root is parents[3].
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts" / ".shared"))
# The hook helpers moved with the commands into scripts/.shared/hooks; that
# folder goes on sys.path so changelog_guard imports flat, as the hook runs it.
sys.path.insert(0, str(REPO / "scripts" / ".shared" / "hooks"))
from us_spelling import print_spelling_report, scan_directory  # noqa: E402
import static_guards  # noqa: E402 - the guard runner shared with the pre-commit hook
from changelog_guard import count_unreleased_sections, heading_problems, log_link_problems  # noqa: E402
# The packaging scan, reused as is so the two can never disagree; the commands folder is
# added so the import also works when a test loads this file instead of running it.
sys.path.append(str(Path(__file__).resolve().parent))
from cmd_package import text_problems  # noqa: E402
# The shared console look: color only on a terminal without NO_COLOR, 12-hour clock, elapsed text.
from publish_console import clock, elapsed, paint  # noqa: E402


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


def check_changelog(path: Path, user: str) -> int:
    """Check the changelog's headings and content; prints each problem and returns how many."""
    # A checkout without a changelog has nothing to check here.
    if not path.is_file():
        print("changelog: no CHANGELOG.md")
        return 0
    text = path.read_text(encoding="utf-8")
    # Each [log] link must open its own section's notes; a stale anchor sends readers to the wrong release.
    problems = heading_problems(text) + log_link_problems(text) + text_problems(path.name, text, user)
    print(f"changelog: {count_unreleased_sections(text)} Unreleased section(s), {len(problems)} problem(s)")
    for problem in problems:
        print(f"CHANGELOG {problem}")
    return len(problems)


def _begin(index: int, total: int, name: str, started: float) -> None:
    """Progress line before one check: N of M, percent done, 12-hour start time, time so far.

    Fix: the three checks ran with no progress or color, so a slow spelling
    scan looked like a hang and a failure did not stand out.
    """
    print(paint("bold", f"[check] {index} of {total} ({(index - 1) * 100 // total}% done): {name}")
          + f" - started {clock()}, {elapsed(time.monotonic() - started)} elapsed", flush=True)


def _verdict(name: str, failed: bool) -> None:
    """One colored result line per check, so a failure is visible among the report lines."""
    # Red names the failed check; green confirms a pass without reading the detail.
    print(paint("red", f"[check] {name}: FAIL") if failed else paint("green", f"[check] {name}: PASS"), flush=True)


def main() -> int:
    """Run all checks; exit 1 when any fails."""
    _utf8_console()
    started = time.monotonic()
    names = ("syntax", "US spelling", "changelog", "static guards")
    failed: list[str] = []

    _begin(1, len(names), names[0], started)
    syntax = check_syntax()
    print(f"syntax: {syntax} file(s) failed")
    # Each check records its own failure, so the closing line can name every one.
    if syntax:
        failed.append(names[0])
    _verdict(names[0], bool(syntax))

    _begin(2, len(names), names[1], started)
    hits = scan_directory(REPO)
    print_spelling_report(hits, REPO)
    if hits:
        # Group hits by top directory (or extension/<subdir>) so worktree/scratch folders stand out.
        by_root: dict[str, int] = {}
        for hit in hits:
            rel = Path(str(getattr(hit, "path", hit))).as_posix().lstrip("./")
            parts = rel.split("/")
            bucket = "/".join(parts[:2]) if len(parts) >= 2 and parts[0] == "extension" else parts[0]
            by_root[bucket] = by_root.get(bucket, 0) + 1
        print("US spelling hits by path group: " + ", ".join(f"{k}={v}" for k, v in sorted(by_root.items())))
        failed.append(names[1])
    _verdict(names[1], bool(hits))

    _begin(3, len(names), names[2], started)
    problems = check_changelog(REPO / "CHANGELOG.md", Path.home().name)
    if problems:
        failed.append(names[2])
    _verdict(names[2], bool(problems))

    # The same guard runner as the commit hook, over every guard: the scans that used to fail only at publish.
    _begin(4, len(names), names[3], started)
    guard_status = static_guards.run(None, hook=False)
    if guard_status:
        failed.append(names[3])
    _verdict(names[3], bool(guard_status))

    # The closing line names the failed checks, so the summary is readable without scrolling.
    if failed:
        print(paint("red", f"[check] FAILED: {', '.join(failed)}; {elapsed(time.monotonic() - started)} total"))
        return 1
    print(paint("green", f"[check] every check passed; {elapsed(time.monotonic() - started)} total"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
