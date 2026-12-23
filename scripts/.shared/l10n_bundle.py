"""Keep the extension's English string bundle current before the tests that compare it run.

``extension/l10n/bundle.l10n.json`` is generated from the ``t()`` texts in ``extension/src`` by
``extension/tools/l10n.js`` (what ``npm run l10n`` runs). A commit that edits a text without
running it leaves the file stale, and the extension test that compares them then stops a release
for something the tool can repair. The generator only reads the sources and writes this one
file: no network, model or translation.

Every run of the extension tests goes through ``refresh_and_report`` first: ``build.py package``
(``commands/cmd_package.py``, so publish's package step too) and ``build.py test`` or ``full``
(``commands/cmd_test.py``, so publish's "Tests only" too). Also used by ``publish_flow``, which lists the bundle among the release files.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# Both paths are relative to the repo root; publish names the bundle to git with this text.
BUNDLE_REL = "extension/l10n/bundle.l10n.json"
GENERATOR_REL = "tools/l10n.js"
# Seconds. The generator parses a few hundred files; far longer than this means it is stuck.
TIME_LIMIT = 300


def refresh(extension: Path, node: str, env: dict[str, str]) -> tuple[str, str]:
    """Run the generator in *extension*; returns (line to show, problem), one of them ``""``."""
    bundle = extension / "l10n" / "bundle.l10n.json"
    # Compared before and after: the generator leaves a current file untouched.
    before = bundle.read_bytes() if bundle.is_file() else None
    try:
        done = subprocess.run([node, GENERATOR_REL], cwd=str(extension), env=env, check=False, text=True,
                              encoding="utf-8", errors="replace", capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=TIME_LIMIT)
    except (OSError, subprocess.TimeoutExpired) as error:
        return "", _problem(extension, str(error))
    # A crash of the generator (an unreadable source, a missing typescript package) stops the run.
    if done.returncode != 0:
        return "", _problem(extension, (done.stderr or done.stdout).strip())
    if before == bundle.read_bytes():
        return f"{BUNDLE_REL} was already current", ""
    return f"{BUNDLE_REL} was out of date and has been refreshed from the texts in extension/src", ""


def refresh_and_report(extension: Path, node: str, env: dict[str, str], step: str) -> bool:
    """Refresh and print the one line (or the problem) under *step*'s name; False means stop the run."""
    line, problem = refresh(extension, node, env)
    if problem:
        print(f"{step}: {problem}", file=sys.stderr, flush=True)
        return False
    # Unmarked and flushed, so a publish shows it on the terminal, ahead of the tests.
    print(f"{step}: {line}", flush=True)
    return True


def _problem(extension: Path, detail: str) -> str:
    """What failed, why (the generator's own words) and how to fix it."""
    return (f"could not regenerate {extension / 'l10n' / 'bundle.l10n.json'}, so the run stopped before any test.\n"
            f"Why: {detail}\n"
            f"Fix: correct the file named above (for a missing module, run npm ci in {extension}), "
            "then run again.")
