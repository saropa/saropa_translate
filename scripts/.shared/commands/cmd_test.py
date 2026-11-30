#!/usr/bin/env python3
"""Command ``test``: run the unit tests with cache isolation.

Runs unittest discovery over ``scripts/.shared/tests`` (repo tooling) and
``scripts/.shared/i18n/tests`` (translation pipeline). The i18n suite imports
``_isolation`` first in every file, which points the MT cache at a temporary
folder and removes the owner go-ahead and target variables; this runner sets
the same environment up front as a second layer, so a test added without the
import still cannot reach the real cache.

Usage:
    py -3 scripts/build.py test            # all suites
    py -3 scripts/build.py test i18n       # pipeline suite only
    py -3 scripts/build.py test tooling    # spelling/hook tooling only
    py -3 scripts/build.py test bench      # benchmark harness (fake engine, no sockets)
    py -3 scripts/build.py test hub        # hub library (one child process per test file)
    py -3 scripts/build.py test models     # model licenses, ranking and choice
    py -3 scripts/build.py test daemon     # daemon queue, admission, scheduler (fakes)
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

# This file is scripts/.shared/commands/cmd_test.py, so .shared is its
# grandparent folder; every suite path below hangs off it.
SHARED = Path(__file__).resolve().parents[1]
# The suite table lives in scripts/.shared/suite_table.py (data only), so
# build.py can read the names without loading this file. Guarded so a
# second load does not stack duplicate path entries.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
import suite_table  # noqa: E402

# Suite name -> absolute test folder, in the table's order.
SUITES = {name: SHARED / folder for name, folder in suite_table.SUITES.items()}
# Suites whose files run one child process each (see _patterns).
PER_FILE = suite_table.PER_FILE


def main(argv: list[str]) -> int:
    """Run the selected suites in child processes; non-zero if any fails."""
    names = argv or list(SUITES)
    unknown = [n for n in names if n not in SUITES]
    if unknown:
        print(f"unknown suite(s): {unknown}; choose from {list(SUITES)}", file=sys.stderr)
        return 2
    status = 0
    with tempfile.TemporaryDirectory(prefix="saropa_translate_test_cache_") as tmp:
        env = os.environ.copy()
        # Second isolation layer (the first is tests/_isolation.py).
        env["SAROPA_TRANSLATE_CACHE_DIR"] = tmp
        for name in ("SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_TARGET",
                     "SAROPA_I18N_MACHINE_TRANSLATE"):
            env.pop(name, None)
        env["PYTHONUTF8"] = "1"
        for index, name in enumerate(names, start=1):
            start = SUITES[name]
            # "suite N of M" is what the VS Code page reads for its progress.
            print(f"[test] suite {index} of {len(names)}: {name} ({start})", flush=True)
            for pattern in _patterns(name, start):
                # -s start dir doubles as top-level dir, so the tests folder (and
                # its _isolation.py) is on sys.path for every test module.
                cmd = [sys.executable, "-m", "unittest", "discover", "-s", str(start), "-p", pattern, "-v"]
                result = subprocess.run(cmd, env=env, cwd=str(start), check=False)
                status = status or result.returncode
    return status


def _patterns(name: str, start: Path) -> list[str]:
    """Discovery patterns for one suite: one per file for PER_FILE suites, else the default.

    A PER_FILE suite runs each test file in its own child process, so the
    process-wide socket and subprocess blocks of ``_hub_env`` apply exactly
    to the files that import it. Fix: with one shared process, importing
    ``_hub_env`` in one file also blocked ``subprocess`` for
    ``test_storage.py``, whose ``platform.platform()`` call runs ``uname -p``
    on Linux, and two storage tests failed depending on discovery order.
    """
    if name not in PER_FILE:
        return ["test*.py"]
    # Sorted for a stable run order; an empty folder still runs discovery
    # once so the suite reports "Ran 0 tests" instead of printing nothing.
    files = sorted(p.name for p in start.glob("test*.py"))
    return files or ["test*.py"]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
