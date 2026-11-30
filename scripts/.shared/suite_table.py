"""The unit test suites: one table, read by the test runner and by ``scripts/build.py``.

Data only, no imports and no side effects. ``build.py`` lists and checks the
suite names from here without loading the test runner
(``commands/cmd_test.py``), so nothing that file does at import time can run
on ``build.py --help``; ``cmd_test.py`` turns the folders into paths and
runs them. Not named ``test_*.py`` so unittest discovery never picks it up.
"""

# Suite name -> its test folder, relative to scripts/.shared. Order is the
# run order and the order help text lists them in.
SUITES: dict[str, str] = {
    # Repo tooling: spelling, hooks, the two entry points.
    "tooling": "tests",
    # Translation pipeline; every file imports _isolation first.
    "i18n": "i18n/tests",
    # Benchmark harness: fake engine only, sockets and subprocesses blocked by _bench_env.
    "bench": "bench/tests",
    # Hub library: temp folders and tiny sizes only, isolation imported first.
    "hub": "hub/tests",
    # Model licenses, ranking and the stored choice: temp settings, fake Ollama stores, network blocked.
    "models": "hub/models/tests",
    # WS11: daemon queue, admission and scheduler on fakes.
    "daemon": "daemon/tests",
    # The VS Code extension's own tests (npm test); skipped without node_modules.
    "extension": "../../extension",
}

# Suites whose files run one child process each: the hub suite, because
# _hub_env patches socket and subprocess for its whole process and hub
# streams opt into it file by file (see cmd_test._patterns).
PER_FILE: frozenset[str] = frozenset({"hub"})

# Suites run with "npm test" in their folder instead of unittest discovery.
NPM: frozenset[str] = frozenset({"extension"})
