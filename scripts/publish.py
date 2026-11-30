#!/usr/bin/env python3
"""publish: release the VS Code extension to the Marketplace and Open VSX, then tag and release on GitHub.

Run (from the repo root):
    py -3 scripts/publish.py                  numbered menu on a console; dry run otherwise
    py -3 scripts/publish.py dry-run          every check, tests and a package; nothing written or uploaded
    py -3 scripts/publish.py full             the whole release, no questions asked
    py -3 scripts/publish.py full --version 0.3.0 --skip-open-vsx
    py -3 scripts/publish.py --help

Steps (done of total, each with its start time and the elapsed time):
    1 preflight, 2 checks and tests (build.py full), 3 version and changelog,
    4 package (build.py package), 5 VS Code Marketplace, 6 Open VSX,
    7 commit and push, 8 tag, 9 GitHub release.
The flow lives in ``scripts/.shared/publish_flow.py``; the checks, tests and
packaging are ``scripts/build.py``'s own steps, run as child processes.

Credentials: the Marketplace sign-in is VSCE_PAT or a stored ``vsce login``;
Open VSX needs OVSX_PAT (or --skip-open-vsx); GitHub needs ``gh auth login``.
A missing one stops a full run in preflight with a plain message, before
anything is written. Token values are never printed or stored.

Without a console and without arguments the dry run runs: an unattended
start must never publish. Nothing here translates, starts a model or sets the
owner's go-ahead.

Exit codes:
    0  released (or the dry run found nothing in the way, or the menu was left)
    1  a step failed or a blocker was found
    2  usage error
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SHARED = SCRIPTS / ".shared"
# Guarded so a second import (tests load this file as a module) does not
# stack duplicate entries in front of the path.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

import data_paths  # noqa: E402 - tells a bundled copy from a checkout
import publish_flow as flow  # noqa: E402
from entry_console import stdin_is_console  # noqa: E402

ENTRY = "publish.py"
USAGE_ERROR = 2


class Progress:
    """Prints "step N of total" lines with the start time and the elapsed time of the run."""

    def __init__(self) -> None:
        """Start the run clock."""
        self.started = time.monotonic()
        self.results: list[tuple[str, str]] = []

    def begin(self, name: str) -> None:
        """Announce a step: its number, its start time (12-hour clock) and the time so far."""
        index = flow.STEPS.index(name) + 1
        print(f"\n[publish] step {index} of {len(flow.STEPS)} ({index * 100 // len(flow.STEPS)}%): {name}"
              f" - started {flow.clock()}, {flow.elapsed(time.monotonic() - self.started)} elapsed", flush=True)

    def end(self, name: str, status: str) -> None:
        """Record a step's result for the summary."""
        self.results.append((name, status))

    def summary(self, ok: bool, dry_run: bool) -> None:
        """One line per step, then the overall result with the finish time and total time."""
        print("\n[publish] summary" + (" (dry run)" if dry_run else "") + ":")
        recorded = dict(self.results)
        for name in flow.STEPS:
            # Steps never reached are shown as skipped, so the list is always complete.
            print(f"  {name:<22} {recorded.get(name, 'SKIPPED')}")
        verdict = "PASSED" if ok else "FAILED"
        print(f"[publish] {verdict} at {flow.clock()}; {flow.elapsed(time.monotonic() - self.started)} total")


def _print_plan(plan: flow.Plan) -> None:
    """Show what the run found: version, sign-ins, notes and blockers (never a token)."""
    print(f"  extension: {plan.publisher}.{plan.name} {plan.current_version} -> {plan.version}")
    print(f"  Marketplace sign-in: {plan.marketplace_auth or 'none'}")
    for note in plan.notes:
        print(f"  note: {note}")
    for blocker in plan.blockers:
        print(f"  BLOCKER: {blocker}")


def dry_run(version: str | None, skip_open_vsx: bool) -> int:
    """Preflight, tests and a package at the current version; lists what a full run would do."""
    progress = Progress()
    plan = flow.Plan(dry_run=True, skip_open_vsx=skip_open_vsx)
    progress.begin("preflight")
    flow.preflight(plan, version)
    _print_plan(plan)
    progress.end("preflight", "BLOCKED" if plan.blockers else "PASS")
    ok = not plan.blockers
    progress.begin("checks and tests")
    tests_ok = flow.run_build("full")
    progress.end("checks and tests", "PASS" if tests_ok else "FAIL")
    progress.begin("version and changelog")
    # Nothing is written: the edits are only described.
    print(f"  would set {plan.version} in extension/package.json and package-lock.json")
    # One changelog: the root file. The package step copies it into extension/ (vscode:prepublish).
    print(f"  would rename the Unreleased heading to '## [{plan.version}] - <today>' in CHANGELOG.md"
          " (the package step copies it to extension/CHANGELOG.md)")
    progress.end("version and changelog", "DRY")
    progress.begin("package")
    # Packaged at the current version so the .vsix content check runs without editing package.json.
    package_ok = flow.run_build("package")
    progress.end("package", "PASS" if package_ok else "FAIL")
    # The uploads, commit, tag and release are listed as the commands they would run.
    for name, command in flow.step_commands(plan).items():
        # Open VSX is shown as skipped when the run was told to leave it out.
        if name == "open vsx" and skip_open_vsx:
            progress.end(name, "SKIPPED (--skip-open-vsx)")
            continue
        progress.begin(name)
        print(f"  would run: {command}")
        progress.end(name, "DRY")
    ok = ok and tests_ok and package_ok
    progress.summary(ok, dry_run=True)
    # The verdict line says what to do next, not only whether it passed.
    if plan.blockers:
        print(f"[publish] fix the {len(plan.blockers)} blocker(s) above before a full run.")
    elif ok:
        print(f'[publish] ready: py -3 "{SCRIPTS / ENTRY}" full' + (" --skip-open-vsx" if skip_open_vsx else ""))
    return 0 if ok else 1


def full(version: str | None, skip_open_vsx: bool) -> int:
    """The whole release; stops at the first failure and prints how to finish by hand."""
    progress = Progress()
    plan = flow.Plan(dry_run=False, skip_open_vsx=skip_open_vsx)

    def fail(step: str, message: str) -> int:
        """Record the failure, print the plain reason and the commands left, and return 1."""
        progress.end(step, "FAIL")
        print(f"[publish] {step} failed: {message}")
        # Before the stores nothing left the machine; the version edits are undone with git.
        if flow.STEPS.index(step) < flow.STEPS.index("marketplace") and changed:
            print(f'  nothing was published; undo the version edits: git -C "{flow.REPO}" checkout -- '
                  + " ".join(changed))
        elif flow.STEPS.index(step) >= flow.STEPS.index("marketplace"):
            print("  to finish by hand, fix the cause and run:")
            for command in flow.remaining_commands(plan, step):
                print(f"    {command}")
        progress.summary(False, dry_run=False)
        return 1

    changed: list[str] = []
    progress.begin("preflight")
    flow.preflight(plan, version)
    _print_plan(plan)
    # Every blocker is reported at once, before any file is touched.
    if plan.blockers:
        return fail("preflight", f"{len(plan.blockers)} blocker(s) listed above")
    progress.end("preflight", "PASS")

    progress.begin("checks and tests")
    if not flow.run_build("full"):
        return fail("checks and tests", "build.py full did not pass")
    progress.end("checks and tests", "PASS")

    progress.begin("version and changelog")
    try:
        changed = flow.apply_version(plan)
    except (OSError, ValueError) as error:
        return fail("version and changelog", str(error))
    print("  updated: " + ", ".join(changed))
    progress.end("version and changelog", "PASS")

    progress.begin("package")
    # build.py package names the file from package.json, which now holds the new version.
    if not flow.run_build("package") or not plan.vsix.is_file():
        return fail("package", f"build.py package did not write {plan.vsix.name}")
    progress.end("package", "PASS")

    # Each remaining step is a (name, action) pair so the failure path is the same for all.
    steps = [("marketplace", lambda: flow.publish_marketplace(plan)),
             ("open vsx", lambda: flow.publish_open_vsx(plan)),
             ("commit and push", lambda: flow.commit_and_push(plan, changed)),
             ("tag", lambda: flow.tag_and_push(plan)),
             ("github release", lambda: flow.github_release(plan))]
    for name, action in steps:
        # Open VSX is left out only when the run was told so.
        if name == "open vsx" and skip_open_vsx:
            progress.end(name, "SKIPPED (--skip-open-vsx)")
            continue
        progress.begin(name)
        if not action():
            return fail(name, "see the output above")
        progress.end(name, "PASS")
    progress.summary(True, dry_run=False)
    print(f"[publish] released {plan.tag}: {flow.MARKETPLACE_MANAGE_URL}{plan.publisher}")
    return 0


def menu(args: argparse.Namespace) -> int:
    """Numbered menu on a console: dry run (default) or full release."""
    print("publish.py modes:\n  1. Dry run: checks, tests, package; nothing written or uploaded\n"
          "  2. Full release: version, package, Marketplace, Open VSX, commit, tag, GitHub release")
    try:
        choice = input("Choose 1-2 (blank or q to quit): ").strip()
    except (EOFError, KeyboardInterrupt):
        # Ctrl+Z / Ctrl+C at the prompt: say so rather than end silently.
        print("\nNothing run.")
        return 0
    # Only the two numbers start anything; everything else leaves.
    if choice == "1":
        return dry_run(args.version, args.skip_open_vsx)
    if choice == "2":
        return full(args.version, args.skip_open_vsx)
    print("Nothing run.")
    return 0


def parse(argv: list[str]) -> argparse.Namespace:
    """The mode word and the two options; argparse exits 2 on a usage error."""
    parser = argparse.ArgumentParser(prog=ENTRY, description="Release the VS Code extension.")
    parser.add_argument("mode", nargs="?", choices=("full", "dry-run"),
                        help="full: release; dry-run: check only (default without a console)")
    parser.add_argument("--dry-run", dest="dry_flag", action="store_true", help="same as the dry-run mode")
    parser.add_argument("--version", help="release version X.Y.Z (default: one patch above the highest recorded)")
    parser.add_argument("--skip-open-vsx", action="store_true", help="publish to the VS Code Marketplace only")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Pick the mode from the arguments, the menu, or the safe unattended default (dry run)."""
    argv = sys.argv[1:] if argv is None else list(argv)
    # The copy bundled in the extension has no git checkout or extension sources to release.
    if data_paths.is_bundled():
        print(f"{ENTRY}: this is the copy bundled in the extension; run it from a checkout.", file=sys.stderr)
        return USAGE_ERROR
    args = parse(argv)
    # --dry-run wins over "full" so a cautious flag can never be overridden by the mode word.
    if args.dry_flag or args.mode == "dry-run":
        return dry_run(args.version, args.skip_open_vsx)
    if args.mode == "full":
        return full(args.version, args.skip_open_vsx)
    # No mode: a person chooses; anything unattended gets the dry run, which uploads nothing.
    return menu(args) if stdin_is_console() else dry_run(args.version, args.skip_open_vsx)


if __name__ == "__main__":
    raise SystemExit(main())
