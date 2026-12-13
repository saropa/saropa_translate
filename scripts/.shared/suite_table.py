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
    # WS12: the translation memory service's Dart tests (dart test in tm/); skipped without
    # the Dart SDK or before "dart pub get" ran there.
    "tm": "../../tm",
}

# Suites run with "npm test" in their folder instead of unittest discovery.
NPM: frozenset[str] = frozenset({"extension"})
# Suites run with "dart test" in their folder.
DART: frozenset[str] = frozenset({"tm"})
# Every suite that is not a unittest folder: its own tool runs it and its exit code is the result.
EXTERNAL: frozenset[str] = NPM | DART
