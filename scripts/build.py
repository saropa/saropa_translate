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
           variables removed); no suite names means every suite. Only the
           test files covering what changed since the last release tag run
           (scripts/.shared/test_select.py); --all-tests runs every file.
    package scripts/.shared/commands/cmd_package.py: compile and test the
           extension, write the .vsix and check its content. Never part of
           "full"; needs npm install in extension/.
    screens scripts/.shared/commands/cmd_screens.py: open the screens in a
           throwaway VS Code window with fixture data and capture them (Windows).
           Never part of "full": it opens a window.

Each step runs in its own child process with this interpreter and ``-B`` (no
``__pycache__`` left in the repo). Every step prints "step N of M", percent
done, its 12-hour start time and the time so far, in color on a terminal
(plain with ``NO_COLOR`` or a pipe).

On a console a failed step asks ``[I]gnore  [R]etry  [A]bort`` (no default;
end of input or Ctrl+C means Abort). Retry runs the real step again; Ignore
goes on to the next step, lists the step under "ignored failures" in the
summary and still exits non-zero; Abort stops and marks the rest NOT RUN.
Ignoring a failed package step never moves a .vsix: the package step deletes
a refused file and moves only a file that passed every check.

Without a console (a pipe, a scheduler, the VS Code page), with ``CI`` set, or
with ``--no-prompt`` (anywhere on the command line; for a parent process that
asks its own question about the whole build, such as ``publish.py``), nothing is asked:
the build stops at the first failure, exactly as before. With no arguments and
no console the full build runs without asking, the same safe default as the
menu's first choice. A step that skipped a part (the ``extension`` test suite
without ``node_modules``) is reported as PASS with the skip named, never as
plain PASS.

Every mode is for developers and needs a checkout: the copy bundled inside the
installed extension has no tests, extension sources or git, so it refuses.

Nothing here publishes, commits, translates or starts a model; it sets no
owner go-ahead. Translation tools are ``scripts/translate.py``.

Exit codes (a failure that was ignored keeps its step's code):
    0  build passed (or the menu was left without running anything)
    1  checks failed
    2  usage error (unknown mode or suite, unreadable menu answer)
    3  tests failed
    4  packaging failed
    5  screenshots failed
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

SCRIPTS = Path(__file__).resolve().parent
SHARED = SCRIPTS / ".shared"
COMMANDS_DIR = SHARED / "commands"
REPO = SCRIPTS.parent
# Guarded so a second import (tests load this file as a module) does not
# stack duplicate entries in front of the path.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

import data_paths  # noqa: E402 - tells a bundled copy from a checkout
import publish_console as console  # noqa: E402 - color, clock, elapsed and the Ignore/Retry/Abort prompt
import suite_table  # noqa: E402 - data only: the test suite names
import test_select  # noqa: E402 - the full-suite switch and its flag
from entry_console import BUILD_NOTES_ENV, split_args, stdin_is_console  # noqa: E402

ENTRY = "build.py"

# Step name -> (command file, exit code of the build when this step fails).
# The single place that ties a step to its file and its failure code.
STEPS: dict[str, tuple[str, int]] = {
    "check": ("cmd_check.py", 1),
    "test": ("cmd_test.py", 3),
    "package": ("cmd_package.py", 4),
    "screens": ("cmd_screens.py", 5),
}
# Step name -> (how to fix a failure, what Ignore means), shown with the failure prompt.
STEP_HELP: dict[str, tuple[str, str]] = {
    "check": ("fix the lines marked FAIL above, then press R",
              "the next step still runs; the build ends with exit 1"),
    "test": ("fix the suites named FAILED above, then press R",
             "the next step still runs; the build ends with exit 3"),
    "package": ("fix what the package step printed above (npm install in extension/ when tools "
                "are missing), then press R",
                "no .vsix reaches the project root (the package step deletes a refused file); "
                "the build ends with exit 4"),
    "screens": ("fix what the screens step printed above, then press R (Retry takes every shot again)",
                "the screenshots taken so far stay in reports/screens; the build ends with exit 5"),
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
# A parent that asks its own question about the whole build (publish.py) passes this,
# so a failure is never asked about twice.
NO_PROMPT_FLAG = "--no-prompt"
# Runs every test even when an identical clean pass is recorded; passed on to the test step.
FORCE_TESTS_FLAG = "--force-tests"
# The full suite instead of the files covering the changes. It reaches the test and package
# steps in their child environment, since the package step takes no arguments.
ALL_TESTS_FLAG = test_select.ALL_FLAG
# Dirty-only selection (--dirty-tests): compare against HEAD and skip sibling-test fan-out.
DIRTY_TESTS_FLAG = test_select.DIRTY_FLAG
# Summary statuses that count as passed (the skip detail follows "PASS").
PASSED = "PASS"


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
    return (f"usage: {ENTRY} [full|check|test|package|screens] [suite ...] [{NO_PROMPT_FLAG}]\n"
            "  full   checks, then tests (default)\n"
            "  check  static checks only\n"
            f"  test   unit tests only; suites: {', '.join(_suite_names())} (default: all)\n"
            "         only the test files covering what changed since the last release tag run\n"
            f"         {test_select.SINCE_FLAG} <ref>: since that git ref instead (an agent's merge base); lists the files not run\n"
            "  package  the private VS Code install file (.vsix) from extension/\n"
            "  screens  screenshots of the screens from VS Code; options: screens --help\n"
            f"  {NO_PROMPT_FLAG}  never ask Ignore/Retry/Abort; stop at the first failure\n"
            f"  {ALL_TESTS_FLAG}  the full suite: every test file, changed or not (test, full and package)\n"
            f"  {FORCE_TESTS_FLAG}  run the tests even when an identical clean pass is recorded\n"
            "With no arguments on a console a numbered menu opens; without a console the full build runs.\n"
            "On a console a failed step asks [I]gnore [R]etry [A]bort.")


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


def can_prompt(no_prompt: bool = False) -> bool:
    """Whether a failure may be asked about: a person at a console, not CI, not ``--no-prompt``.

    Without this a run under a pipe, a scheduler or CI would wait on a
    question nobody can answer, and a run under publish.py (which inherits the
    console) would ask once here and again in publish.py.
    """
    # The parent asked for no questions; it decides about the whole build itself.
    if no_prompt:
        return False
    # CI services set CI=true; their stdin may still look like a terminal.
    if os.environ.get("CI", "").strip().lower() not in ("", "0", "false", "no"):
        return False
    return stdin_is_console()


def run_step(name: str, suites: list[str]) -> tuple[int, float, list[str]]:
    """Run one step in a child process; returns (its exit code, seconds taken, its notes).

    The typed words go to the test step (suite names) and the screens step
    (its options); the other steps take no arguments. The notes are lines the
    step wrote to the file named by ``BUILD_NOTES_ENV`` (a skipped suite), so
    the summary can say what a PASS left out.
    """
    script, _fail_code = STEPS[name]
    cmd = [sys.executable, "-B", str(COMMANDS_DIR / script)]
    # Only these steps understand extra words; strip --dirty-tests before forwarding to cmd_test.py
    # because it travels via SAROPA_DIRTY_TESTS in the child environment (just like package uses).
    if name in STEPS_WITH_ARGS:
        cmd += [w for w in suites if w != DIRTY_TESTS_FLAG]
    handle, notes_path = tempfile.mkstemp(prefix="saropa_build_notes_", suffix=".txt")
    os.close(handle)
    env = dict(os.environ, **{BUILD_NOTES_ENV: notes_path})
    # Only the child's environment is changed; this process's stays as it was.
    if ALL_TESTS_FLAG in suites:
        env[test_select.ALL_ENV] = "1"
    if DIRTY_TESTS_FLAG in suites and ALL_TESTS_FLAG not in suites:
        env[test_select.DIRTY_ENV] = "1"
    started = time.monotonic()
    try:
        # Only a failure to start the child propagates (the caller reports "could not start").
        result = subprocess.run(cmd, cwd=str(REPO), env=env, check=False)
        seconds = time.monotonic() - started
        # Fix (review): the notes were read inside the same try as the spawn, so an
        # unreadable notes file was reported as "could not start" and the step's real exit
        # code was lost. The notes are optional extras: unreadable means no notes.
        try:
            text = Path(notes_path).read_text(encoding="utf-8")
        except (OSError, ValueError):
            # ValueError covers a notes file that is not valid UTF-8.
            text = ""
        notes = [line for line in text.splitlines() if line.strip()]
    finally:
        # The notes file is this run's alone; it never stays behind in the temp folder.
        Path(notes_path).unlink(missing_ok=True)
    return result.returncode, seconds, notes


def _begin(index: int, total: int, name: str, started: float) -> None:
    """Step line: N of M, percent done before it, 12-hour start time and time so far, in color.

    Fix: the old line had no percent or elapsed time and no color.
    """
    head = console.paint("bold", f"step {index} of {total} ({(index - 1) * 100 // total}% done): {name}")
    print(f"\n{console.paint('magenta', '[build]')} {head} - started {console.clock()}, "
          f"{console.elapsed(time.monotonic() - started)} elapsed", flush=True)


def _attempt(name: str, suites: list[str], interactive: bool,
             input_fn: Callable[[str], str] | None) -> tuple[str, float, int, list[str]]:
    """Run one step until it passes, is ignored or is aborted; returns (status, seconds, exit, notes).

    Status is ``PASS`` (with any skip appended), ``IGNORED``, ``FAIL`` (no
    console: stopped without asking) or ``ABORTED``. Retry runs the real step
    again; the seconds add up over every attempt.
    """
    seconds = 0.0
    while True:
        try:
            code, taken, *rest = run_step(name, suites)
        except KeyboardInterrupt:
            # Ctrl+C while the step runs ends the build cleanly, like Abort.
            print()
            console.say("warn", f"{name}: interrupted (Ctrl+C)")
            return "ABORTED (Ctrl+C)", seconds, STEPS[name][1], []
        except OSError as error:
            # The child could not even start; that is a failure the owner decides about like any other.
            code, taken, rest = -1, 0.0, []
            console.say("fail", f"{name}: could not start: {error}")
        seconds += taken
        # Older fakes and callers return (code, seconds) only; the notes are then empty.
        notes = rest[0] if rest else []
        if not code:
            # A skipped part is named in the status, so a partial pass never reads as plain PASS.
            status = f"{PASSED}, {len(notes)} SKIPPED ({'; '.join(notes)})" if notes else PASSED
            return status, seconds, 0, notes
        # Nobody can answer (pipe, scheduler, CI, publish.py): stop here, as the build always did.
        if not interactive:
            return "FAIL", seconds, code, notes
        fix, effect = STEP_HELP[name]
        choice = console.ask_failure(f"{name} failed (exit {code})",
                                     [f"build.py step '{name}' exited {code}; its output is above"],
                                     fix=fix, ignore_effect=effect, interactive=True, input_fn=input_fn)
        if choice == "retry":
            console.say("info", f"retrying {name} at {console.clock()}")
            continue
        if choice == "ignore":
            console.say("warn", f"ignored: {name}")
            return "IGNORED", seconds, code, notes
        return "ABORTED", seconds, code, notes


def build(mode: str, suites: list[str], *, interactive: bool | None = None,
          input_fn: Callable[[str], str] | None = None) -> int:
    """Run the steps of ``mode`` in order, asking about each failure on a console; print a summary.

    *interactive* None means "a person at a console, not CI" (``can_prompt``);
    tests pass it and *input_fn* directly.
    """
    steps = MODES[mode]
    interactive = can_prompt() if interactive is None else interactive
    started = time.monotonic()
    # Step -> (status, seconds, child exit code); a step never reached has no entry.
    results: dict[str, tuple[str, float, int]] = {}
    exit_code = 0
    for index, name in enumerate(steps, start=1):
        _begin(index, len(steps), name, started)
        status, seconds, code, _notes = _attempt(name, suites, interactive, input_fn)
        results[name] = (status, seconds, code)
        _end(name, status, seconds)
        # Anything but a pass sets the exit code once: the first failed step's own code.
        if not status.startswith(PASSED) and not exit_code:
            exit_code = STEPS[name][1]
        # FAIL (no console) and ABORTED stop the build; IGNORED goes on to the next step.
        if status == "FAIL" or status.startswith("ABORTED"):
            break
    _summary(mode, steps, results, exit_code, time.monotonic() - started)
    return exit_code


def _status_color(status: str) -> str:
    """Summary color: a pass with a skip is yellow (a warning), the rest follow the shared table."""
    if status.startswith(PASSED) and status != PASSED:
        return "yellow"
    return console.status_color(status)


def _end(name: str, status: str, seconds: float) -> None:
    """The step's result line, in its color, with the time it took."""
    color = _status_color(status)
    print(f"  {name}: {console.paint(color, status) if color else status} "
          f"({console.elapsed(seconds)})", flush=True)


def _summary(mode: str, steps: tuple[str, ...], results: dict[str, tuple[str, float, int]],
             exit_code: int, total: float) -> None:
    """One colored line per step (never reached: NOT RUN), the ignored failures, then the verdict.

    ASCII only, so every console code page shows it; color only on a terminal.
    """
    print(f"\n{console.paint('magenta', '[build]')} summary ({mode}):")
    for name in steps:
        status, seconds, code = results.get(name, ("NOT RUN", 0.0, 0))
        color = _status_color(status)
        detail = "" if status == "NOT RUN" else f"  {console.elapsed(seconds)}"
        # A step that did not pass shows its own child's exit code.
        if code:
            detail += f"  (exit {code})"
        print(f"  {name:<8} {console.paint(color, status) if color else status}{detail}")
    ignored = [name for name in steps if results.get(name, ("",))[0] == "IGNORED"]
    # Ignored failures are listed by name, so a build with gaps never reads as clean.
    if ignored:
        print(console.paint("yellow", f"  ignored failures ({len(ignored)}):"))
        for name in ignored:
            print(console.paint("yellow", f"    - {name}: exit {results[name][2]}"))
    when = f"at {console.clock()}; {console.elapsed(total)} total"
    if exit_code:
        first = next(name for name in steps if name in results and not results[name][0].startswith(PASSED))
        # Ignored failures get their own wording; a stop names where it stopped.
        if ignored and all(results[name][0] == "IGNORED" for name in results
                           if not results[name][0].startswith(PASSED)):
            line = f"[build] FINISHED WITH {len(ignored)} IGNORED FAILURE(S) (first: {first}); build exit {exit_code}"
        else:
            line = f"[build] FAILED at {first}; build exit {exit_code}"
        print(console.paint("red", f"{line}; {when}"), flush=True)
        return
    skipped = [name for name in steps if results.get(name, (PASSED,))[0] != PASSED]
    # A pass with a skipped part says so in yellow; only a complete pass is plain green.
    if skipped:
        print(console.paint("yellow", f"[build] PASSED WITH SKIPS in {', '.join(skipped)}; {when}"), flush=True)
    else:
        print(console.paint("green", f"[build] PASSED {when}"), flush=True)


def _ask(prompt: str) -> str | None:
    """One menu answer, or None at end of input or Ctrl+C (which leave the menu)."""
    try:
        return input(prompt)
    except (EOFError, KeyboardInterrupt):
        # Ctrl+Z / Ctrl+C at the prompt: say so rather than end silently.
        print("\nNothing run.")
        return None


def menu() -> int:
    """Numbered menu of build modes; runs the chosen one once.

    Every typo asks again: a wrong number, an unclosed quote or an unknown
    suite name. Fix: the last two used to end the menu with a usage error.
    """
    choices = (("full", "Full build: checks, then tests"),
               ("check", "Checks only"),
               ("test", "Tests only (choose suites)"),
               ("package", "Package the VS Code extension (.vsix)"),
               ("screens", "Screenshots of every screen (opens a VS Code window)"))
    print(console.paint("magenta", "build.py modes:"))
    for number, (_mode, text) in enumerate(choices, start=1):
        print(f"  {console.paint('cyan', str(number))}. {text}")
    # Loop until a valid choice or a quit; a typo should not end the session.
    while True:
        choice = _ask(f"Choose 1-{len(choices)} (blank or q to quit): ")
        if choice is None:
            return 0
        choice = choice.strip()
        if choice in ("", "q", "Q"):
            print("Nothing run.")
            return 0
        if choice.isdigit() and 1 <= int(choice) <= len(choices):
            mode = choices[int(choice) - 1][0]
            break
        console.say("warn", f"Not a choice: {choice!r}. Enter 1-{len(choices)}, or q.")
    suites: list[str] = []
    # Only modes with a test step ask which suites to run; a typo asks again.
    while "test" in MODES[mode]:
        line = _ask(f"Suites (blank for all: {' '.join(_suite_names())}): ")
        if line is None:
            return 0
        try:
            suites = split_args(line)
        except ValueError as exc:
            console.say("warn", f"Could not read the suites: {exc}. Try again.")
            continue
        bad = unknown_suites(suites)
        # Unknown names are named, with the valid ones, before anything runs.
        if bad:
            console.say("warn", f"Unknown suite(s) {' '.join(bad)}; choose from {' '.join(_suite_names())}.")
            continue
        break
    # Screenshot options are optional; blank takes every tab, theme and width. A typo asks again.
    while mode == "screens":
        line = _ask("Options (blank for every tab, theme and width): ")
        if line is None:
            return 0
        try:
            suites = split_args(line)
        except ValueError as exc:
            console.say("warn", f"Could not read the options: {exc}. Try again.")
            continue
        break
    # Echo the equivalent command so the build can be repeated without the menu.
    print(f"Running: {ENTRY} {' '.join([mode, *suites])}", flush=True)
    return build(mode, suites)


def main(argv: list[str] | None = None) -> int:
    """Pick the mode from ``argv``, the menu, or the non-interactive default."""
    argv = sys.argv[1:] if argv is None else list(argv)
    # The flag may sit anywhere; it is removed before the mode and suites are read.
    no_prompt = NO_PROMPT_FLAG in argv
    argv = [word for word in argv if word != NO_PROMPT_FLAG]
    # A bundled copy has no tests or extension sources; a build there would "pass" with zero tests.
    # --help still answers, so the refusal is not the only thing a person can read.
    if data_paths.is_bundled() and argv[:1] not in (["-h"], ["--help"], ["help"]):
        print(f"{ENTRY}: this is the copy bundled in the extension; run build.py from a "
              "saropa_translate checkout.", file=sys.stderr)
        return USAGE_ERROR
    interactive = can_prompt(no_prompt)
    if not argv:
        # A person at a console chooses; anything else gets the full build,
        # which only reads the repo and writes temp files, so it is safe unasked.
        return menu() if interactive else build("full", [], interactive=False)
    mode, rest = argv[0], argv[1:]
    if mode in ("-h", "--help", "help"):
        print(usage())
        return 0
    # Unknown mode, or extra words after "check" or "package" (which take none, apart from
    # the full-suite or dirty-tests flags for the package step's tests): usage error.
    if mode not in MODES or (mode == "check" and rest) or (mode == "package" and set(rest) - {ALL_TESTS_FLAG, DIRTY_TESTS_FLAG}):
        print(f"{ENTRY}: unknown mode or arguments {argv!r}\n\n{usage()}", file=sys.stderr)
        return USAGE_ERROR
    # Suite names are checked up front so a typo exits 2 without running the checks.
    # The screens step's words are its own options, checked by that step.
    # The test flags stay among the words; run_step forwards DIRTY_TESTS_FLAG via environment.
    flags = (FORCE_TESTS_FLAG, ALL_TESTS_FLAG, DIRTY_TESTS_FLAG)
    # --changed-since <ref> carries a value that is no suite name; the test step validates the ref.
    try:
        _since, suite_words = test_select.split_since(rest)
    except ValueError as error:
        print(f"{ENTRY}: {error}", file=sys.stderr)
        return USAGE_ERROR
    bad = [] if mode == "screens" else unknown_suites([word for word in suite_words if word not in flags])
    if bad:
        return _reject_suites(bad)
    return build(mode, rest, interactive=interactive)


if __name__ == "__main__":
    # An exception that escapes main() is recorded in errors.log, reported with a plain cause and exits 70
    # (hub.crash) instead of leaving a bare traceback; main() itself stays directly callable for tests.
    # Imported here so the usage text and a bundled-copy refusal never depend on the library.
    from hub import crash  # noqa: E402

    raise SystemExit(crash.run_guarded(main, sys.argv[1:], command="build"))
