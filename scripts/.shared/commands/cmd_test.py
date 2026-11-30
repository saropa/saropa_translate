#!/usr/bin/env python3
"""Command ``test``: run the unit tests with cache isolation.

Runs unittest discovery over ``scripts/.shared/tests`` (repo tooling) and
``scripts/.shared/i18n/tests`` (translation pipeline), and the other suites of
``suite_table``; the ``extension`` suite is ``npm test``. The i18n suite imports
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
    py -3 scripts/build.py test extension  # npm test in extension/ (skipped without node_modules)
"""
from __future__ import annotations

import os
import shutil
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
SUITES = {name: Path(os.path.normpath(SHARED / folder)) for name, folder in suite_table.SUITES.items()}
# Suites whose files run one child process each (see _patterns).
PER_FILE = suite_table.PER_FILE
# Suites that are npm packages, not unittest folders.
NPM = suite_table.NPM
# Engine key variables (hub.keystore.store.ENV_PREFIX); a test pins the two together.
KEY_ENV_PREFIX = "SAROPA_TRANSLATE_KEY_"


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
        # No test child (Python or Node) may see a real engine key.
        for name in [n for n in env if n.upper().startswith(KEY_ENV_PREFIX)]:
            env.pop(name)
        env["PYTHONUTF8"] = "1"
        for index, name in enumerate(names, start=1):
            start = SUITES[name]
            # "suite N of M" is what the VS Code page reads for its progress.
            print(f"[test] suite {index} of {len(names)}: {name} ({start})", flush=True)
            # npm suites have no unittest files to discover.
            if name in NPM:
                code = _npm_test(name, start, env)
                status = status or code
                continue
            for pattern in _patterns(name, start):
                # -s start dir doubles as top-level dir, so the tests folder (and
                # its _isolation.py) is on sys.path for every test module.
                cmd = [sys.executable, "-m", "unittest", "discover", "-s", str(start), "-p", pattern, "-v"]
                result = subprocess.run(cmd, env=env, cwd=str(start), check=False)
                status = status or result.returncode
    return status


def _npm_test(name: str, start: Path, env: dict[str, str]) -> int:
    """Run ``npm test`` in *start*; a missing install is a printed skip, not a failure.

    The build never installs anything, so a checkout without
    ``node_modules`` (or a PC without Node) must still pass.
    """
    if not (start / "node_modules").is_dir():
        print(f"[test] {name}: SKIPPED, no node_modules in {start} (run 'npm install' there to enable)", flush=True)
        return 0
    # The full path is needed on Windows, where npm is npm.cmd.
    npm = shutil.which("npm")
    if npm is None:
        print(f"[test] {name}: SKIPPED, npm was not found on PATH", flush=True)
        return 0
    return subprocess.run([npm, "test"], env=env, cwd=str(start), check=False).returncode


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
