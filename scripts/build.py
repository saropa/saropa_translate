#!/usr/bin/env python3
"""build: the project build for saropa_translate: static checks, then unit tests.

Run (from the repo root):
    py -3 scripts/build.py                    numbered menu on a console; full build otherwise
    py -3 scripts/build.py full [suite ...]   checks, then tests (default mode)
    py -3 scripts/build.py check              static checks only
    py -3 scripts/build.py test [suite ...]   unit tests only (suite names: --help)
    py -3 scripts/build.py package            private VS Code install file (.vsix) from extension/
    py -3 scripts/build.py screens [options]  screenshots of the screens from VS Code (--help lists options)
    py -3 scripts/build.py --help

Steps:
    check  scripts/.shared/commands/cmd_check.py: every script parses, US
           spelling scan, one readable CHANGELOG Unreleased section, no
           drive path, key or user name in CHANGELOG.md, each [log]
           link matching its section's version.
    test   scripts/.shared/commands/cmd_test.py: unit tests with cache
           isolation (temporary cache folder, owner go-ahead and target
           variables removed); no suite names means every suite.
    package scripts/.shared/commands/cmd_package.py: compile and test the
           extension, write the .vsix and check its content. Never part of
           "full"; needs npm install in extension/.
    screens scripts/.shared/commands/cmd_screens.py: open the screens in a
           throwaway VS Code window with fixture data and capture them (Windows).
           Never part of "full": it opens a window.

Each step runs in its own child process with this interpreter and ``-B`` (no
``__pycache__`` left in the repo). A full build stops at the first failing
step, marks the rest skipped and prints a summary either way. With no
arguments and no interactive console (a pipe, a scheduler, CI) the full build
runs without asking, the same safe default as the menu's first choice.

Every mode is for developers and needs a checkout: the copy bundled inside the
installed extension has no tests, extension sources or git, so it refuses.

Nothing here publishes, commits, translates or starts a model; it sets no
owner go-ahead. Translation tools are ``scripts/translate.py``.

Exit codes:
    0  build passed (or the menu was left without running anything)
    1  checks failed
    2  usage error (unknown mode or suite, unreadable menu answer)
    3  tests failed
    4  packaging failed
    5  screenshots failed
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SHARED = SCRIPTS / ".shared"
COMMANDS_DIR = SHARED / "commands"
REPO = SCRIPTS.parent
# Guarded so a second import (tests load this file as a module) does not
# stack duplicate entries in front of the path.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

import data_paths  # noqa: E402 - tells a bundled copy from a checkout
import suite_table  # noqa: E402 - data only: the test suite names
from entry_console import split_args, stdin_is_console  # noqa: E402

ENTRY = "build.py"

# Step name -> (command file, exit code of the build when this step fails).
# The single place that ties a step to its file and its failure code.
STEPS: dict[str, tuple[str, int]] = {
    "check": ("cmd_check.py", 1),
    "test": ("cmd_test.py", 3),
    "package": ("cmd_package.py", 4),
    "screens": ("cmd_screens.py", 5),
}
# Mode -> steps it runs, in order. "full" is the default build.
MODES: dict[str, tuple[str, ...]] = {
    "full": ("check", "test"),
    "check": ("check",),
    "test": ("test",),
    # Asked for by name only: it needs Node and writes a file, so "full" leaves it out.
    "package": ("package",),
    # Asked for by name only: it opens a VS Code window, so "full" leaves it out.
    "screens": ("screens",),
}
# Steps that receive the words typed after the mode: suite names, or screenshot options.
STEPS_WITH_ARGS = ("test", "screens")
USAGE_ERROR = 2


def _suite_names() -> tuple[str, ...]:
    """The test suite names, from ``scripts/.shared/suite_table.py`` (their one source).

    Fix: the names were typed out in the usage text and the menu prompt and
    had already drifted (``daemon`` was missing). The table is a data-only
    module shared with the test runner, so reading it runs nothing of the
    runner's module body.
    """
    return tuple(suite_table.SUITES)


def usage() -> str:
    """Short usage text for --help and for an unknown mode."""
    return (f"usage: {ENTRY} [full|check|test|package|screens] [suite ...]\n"
            "  full   checks, then tests (default; stops at the first failure)\n"
            "  check  static checks only\n"
            f"  test   unit tests only; suites: {', '.join(_suite_names())} (default: all)\n"
            "  package  the private VS Code install file (.vsix) from extension/\n"
            "  screens  screenshots of the screens from VS Code; options: screens --help\n"
            "With no arguments on a console a numbered menu opens; without a console the full build runs.")


def unknown_suites(suites: list[str]) -> list[str]:
    """Suite names that the test runner does not know, in the order given.

    Checked before any step runs. Fix: a mistyped suite reached the test
    step, whose usage exit 2 the build reported as "tests failed" (exit 3),
    and a full build ran every check first.
    """
    known = set(_suite_names())
    return [name for name in suites if name not in known]


def _reject_suites(bad: list[str]) -> int:
    """Print the usage error for unknown suite names; returns the usage exit code."""
    print(f"{ENTRY}: unknown suite(s) {bad}; choose from {list(_suite_names())}", file=sys.stderr)
    return USAGE_ERROR


def _clock() -> str:
    """Local time as a 12-hour clock with minutes, for the step start lines."""
    return time.strftime("%I:%M %p").lstrip("0")


def run_step(name: str, suites: list[str]) -> tuple[int, float]:
    """Run one step in a child process; returns (its exit code, seconds taken).

    The typed words go to the test step (suite names) and the screens step
    (its options); the other steps take no arguments.
    """
    script, _fail_code = STEPS[name]
    cmd = [sys.executable, "-B", str(COMMANDS_DIR / script)]
    # Only these steps understand extra words.
    if name in STEPS_WITH_ARGS:
        cmd += suites
    started = time.monotonic()
    result = subprocess.run(cmd, cwd=str(REPO), check=False)
    return result.returncode, time.monotonic() - started


def build(mode: str, suites: list[str]) -> int:
    """Run the steps of ``mode`` in order, stop at the first failure, print a summary."""
    steps = MODES[mode]
    results: list[tuple[str, str, float, int]] = []
    exit_code = 0
    for index, name in enumerate(steps, start=1):
        # After a failure the remaining steps are reported, not run.
        if exit_code:
            results.append((name, "SKIPPED", 0.0, 0))
            continue
        print(f"[build] step {index} of {len(steps)}: {name} (started {_clock()})", flush=True)
        code, seconds = run_step(name, suites)
        # A non-zero child exit fails the build with this step's own code.
        if code:
            exit_code = STEPS[name][1]
            results.append((name, "FAIL", seconds, code))
        else:
            results.append((name, "PASS", seconds, 0))
    _summary(mode, results, exit_code)
    return exit_code


def _summary(mode: str, results: list[tuple[str, str, float, int]], exit_code: int) -> None:
    """Print one line per step and the overall result (ASCII only: any console encodes it)."""
    print(f"\n[build] summary ({mode}):")
    for name, status, seconds, code in results:
        # Skipped steps took no time; a failed step shows its own exit code.
        detail = "" if status == "SKIPPED" else f"  {seconds:.1f} s"
        if status == "FAIL":
            detail += f"  (exit {code})"
        print(f"  {name:<6} {status:<8}{detail}")
    total = sum(r[2] for r in results)
    if exit_code:
        failed = next(r[0] for r in results if r[1] == "FAIL")
        print(f"[build] FAILED at {failed}; build exit {exit_code}; {total:.1f} s total")
    else:
        print(f"[build] PASSED; {total:.1f} s total")


def menu() -> int:
    """Numbered menu of build modes; runs the chosen one once."""
    choices = (("full", "Full build: checks, then tests"),
               ("check", "Checks only"),
               ("test", "Tests only (choose suites)"),
               ("package", "Package the VS Code extension (.vsix)"),
               ("screens", "Screenshots of every screen (opens a VS Code window)"))
    print("build.py modes:")
    for number, (_mode, text) in enumerate(choices, start=1):
        print(f"  {number}. {text}")
    # Loop until a valid choice or a quit; a typo should not end the session.
    while True:
        try:
            choice = input(f"Choose 1-{len(choices)} (blank or q to quit): ").strip()
        except (EOFError, KeyboardInterrupt):
            # Ctrl+Z / Ctrl+C at the prompt: say so rather than end silently.
            print("\nNothing run.")
            return 0
        if choice in ("", "q", "Q"):
            print("Nothing run.")
            return 0
        if choice.isdigit() and 1 <= int(choice) <= len(choices):
            mode = choices[int(choice) - 1][0]
            break
        print(f"Not a choice: {choice!r}.")
    suites: list[str] = []
    # Only modes with a test step ask which suites to run.
    if "test" in MODES[mode]:
        try:
            line = input(f"Suites (blank for all: {' '.join(_suite_names())}): ")
        except (EOFError, KeyboardInterrupt):
            print("\nNothing run.")
            return 0
        try:
            suites = split_args(line)
        except ValueError as exc:
            print(f"Could not read the suites: {exc}. Nothing run.", file=sys.stderr)
            return USAGE_ERROR
        # A typo in a suite name is a usage error, reported before anything runs.
        bad = unknown_suites(suites)
        if bad:
            return _reject_suites(bad)
    # Screenshot options are optional; blank takes every tab, theme and width.
    if mode == "screens":
        try:
            suites = split_args(input("Options (blank for every tab, theme and width): "))
        except (EOFError, KeyboardInterrupt):
            print("\nNothing run.")
            return 0
        except ValueError as exc:
            print(f"Could not read the options: {exc}. Nothing run.", file=sys.stderr)
            return USAGE_ERROR
    # Echo the equivalent command so the build can be repeated without the menu.
    print(f"Running: {ENTRY} {' '.join([mode, *suites])}", flush=True)
    return build(mode, suites)


def main(argv: list[str] | None = None) -> int:
    """Pick the mode from ``argv``, the menu, or the non-interactive default."""
    argv = sys.argv[1:] if argv is None else list(argv)
    # A bundled copy has no tests or extension sources; a build there would "pass" with zero tests.
    # --help still answers, so the refusal is not the only thing a person can read.
    if data_paths.is_bundled() and argv[:1] not in (["-h"], ["--help"], ["help"]):
        print(f"{ENTRY}: this is the copy bundled in the extension; run build.py from a "
              "saropa_translate checkout.", file=sys.stderr)
        return USAGE_ERROR
    if not argv:
        # A person at a console chooses; anything else gets the full build,
        # which only reads the repo and writes temp files, so it is safe unasked.
        return menu() if stdin_is_console() else build("full", [])
    mode, rest = argv[0], argv[1:]
    if mode in ("-h", "--help", "help"):
        print(usage())
        return 0
    # Unknown mode, or extra words after "check" or "package" (which take none): usage error.
    if mode not in MODES or (mode in ("check", "package") and rest):
        print(f"{ENTRY}: unknown mode or arguments {argv!r}\n\n{usage()}", file=sys.stderr)
        return USAGE_ERROR
    # Suite names are checked up front so a typo exits 2 without running the checks.
    # The screens step's words are its own options, checked by that step.
    bad = [] if mode == "screens" else unknown_suites(rest)
    if bad:
        return _reject_suites(bad)
    return build(mode, rest)


if __name__ == "__main__":
    raise SystemExit(main())
