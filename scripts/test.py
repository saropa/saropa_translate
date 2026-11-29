#!/usr/bin/env python3
"""Entry point: run the unit tests with cache isolation.

Runs unittest discovery over ``scripts/.shared/tests`` (repo tooling) and
``scripts/.shared/i18n/tests`` (translation pipeline). The i18n suite imports
``_isolation`` first in every file, which points the MT cache at a temporary
folder and removes the owner go-ahead and target variables; this runner sets
the same environment up front as a second layer, so a test added without the
import still cannot reach the real cache.

Usage:
    py -3 scripts/test.py            # both suites
    py -3 scripts/test.py i18n       # pipeline suite only
    py -3 scripts/test.py tooling    # spelling/hook tooling only
    py -3 scripts/test.py bench      # benchmark harness (fake engine, no sockets)
    py -3 scripts/test.py hub        # hub library (storage profiling on temp folders)
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

SHARED = Path(__file__).resolve().parent / ".shared"
# "bench" is the benchmark harness suite: fake engine only, sockets and
# subprocesses blocked by its _bench_env helper, isolation imported first.
# "hub" covers hub library modules (storage profiling): temp folders and
# tiny sizes only, isolation imported first.
SUITES = {"tooling": SHARED / "tests", "i18n": SHARED / "i18n" / "tests", "bench": SHARED / "bench" / "tests",
          "hub": SHARED / "hub" / "tests",
          # "models" covers model licenses, ranking and the stored choice:
          # temp settings and fake Ollama stores only, network blocked.
          "models": SHARED / "hub" / "models" / "tests"}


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
        for name in names:
            start = SUITES[name]
            # -s start dir doubles as top-level dir, so the tests folder (and
            # its _isolation.py) is on sys.path for every test module.
            cmd = [sys.executable, "-m", "unittest", "discover", "-s", str(start), "-v"]
            print(f"[test] {name}: {start}", flush=True)
            result = subprocess.run(cmd, env=env, cwd=str(start))
            status = status or result.returncode
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
