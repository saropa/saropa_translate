# WS01: Foundation for parallel work

> **Archived 2026-12-13.** Done: the Windows console and hook checks were verified on the owner's PC on 2026-11-30 (`plans/history/2026.11/2026.11.30/ws01_windows_console_and_hook.md`).

Status: tasks 1, 2, 3 (CLOUD half) and 5 done in the cloud, task 4 declined by the owner (no CI), task 6 done (secret gate in pre-commit). Remaining: task 3 Windows console check (owner; the check is now `py -3 scripts/build.py check`). Wave 1, start first (a few hours of work). Mode: CLOUD (one LOCAL-VERIFY item).
Branch: `ws01-foundation`.

## Goal

Give every other workstream the shared pieces it needs on day one, so no two branches edit the same
file: a hub test environment, the changelog fragment folder, a Unicode-safe `check` command, and an
optional CI proposal.

## Read first

- `docs/CONTRIBUTOR_RULES.md` (all of it).
- `scripts/.shared/commands/cmd_test.py`, `scripts/.shared/commands/cmd_check.py` (commands `test` and
  `check` of `scripts/build.py`), `scripts/.shared/bench/tests/_bench_env.py` (the pattern to
  copy), `scripts/.shared/hub/tests/test_storage.py` (how hub tests import `_isolation`).

## Rulings that bind it

Contributor rules 2 (tests) and 7 (shared files). No new dependency or CI workflow without the owner's
permission (rule 3.5).

## Owns

- `scripts/.shared/hub/tests/_hub_env.py` (new)
- `changelog.d/README.md` (new), `changelog.d/ws01.md`
- `scripts/.shared/commands/cmd_check.py`, `scripts/.shared/commands/cmd_test.py`, `.gitattributes`, `.githooks/` (ongoing owner of these files)
- `.github/workflows/` (owner declined task 4 on 2026-11-29: no CI)

Does not touch: `scripts/.shared/hub/__init__.py`, `hub/storage.py`, `hub/tests/test_storage.py`,
anything under `bench/`, `i18n/`, `hub/models/`.

## Interfaces it provides

**`_hub_env` contract** (every hub test, after `import _isolation`):

```python
import _hub_env  # noqa: E402,F401  (after _isolation)
```

Effects: refuses to load unless `_isolation` is in `sys.modules`; replaces `socket.socket` and
`socket.create_connection` with classes that raise; replaces `subprocess.Popen` with one that raises;
puts `scripts/.shared` on `sys.path` so `import hub...` works; exposes `REPO` and `SHARED` paths and
`fixture_dir(stream: str) -> Path` returning `scripts/.shared/hub/tests/fixtures/<stream>/`.

**Hub test file naming** (no shared files between streams): `scripts/.shared/hub/tests/test_<stream>_*.py`,
fixtures in `scripts/.shared/hub/tests/fixtures/<stream>/`. Stream prefixes: `spans`, `validate`,
`golden`, `adapters`, `configcheck`, `cli`, `audit`, `report`, `write`, `engine`.

**Changelog fragments**: `changelog.d/<ws-id>.md`, plain `- ` bullets in the CHANGELOG style (past tense,
what changed and why). The owner's session folds them.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Write `_hub_env.py` as above, modeled on `_bench_env.py`, every block commented | CLOUD | `scripts/.shared/hub/tests/test_hubenv_guard.py`: opening a socket raises; `subprocess.Popen` raises; importing `_hub_env` without `_isolation` raises. `python scripts/test.py hub` passes, including the existing 23 storage tests |
| 2 | Create `changelog.d/README.md` (rule text from contributor rules 7) and `changelog.d/ws01.md` | CLOUD | `python scripts/check.py` still passes; the changelog guard ignores `changelog.d/` |
| 3 | Fix `scripts/check.py` crashing on a cp1252 console when it prints U+25B6 unless `PYTHONUTF8=1` (reported by the storage stream): reconfigure stdout and stderr to UTF-8 with `errors="replace"` at start, with a comment naming the crash | CLOUD, LOCAL-VERIFY | Unit test in `scripts/.shared/tests/test_check_console.py` runs `check.py` in a child process with `PYTHONIOENCODING=cp1252` and `PYTHONUTF8=0` and expects exit 0. Owner confirms once in a real Windows console |
| 4 | Propose (do not add) a GitHub Actions workflow that runs `python scripts/check.py` and `python scripts/test.py tooling i18n bench hub` on pull requests, with the YAML in the PR description | CLOUD | Owner approves or declines in the PR. If approved: workflow file added in the same PR; it never sets `SAROPA_TRANSLATE_OWNER_GO`, has no secrets and no network step beyond checkout and setup-python |
| 5 | Record which Python the cloud session uses (`python --version`) and whether every current suite passes there | CLOUD | Counts per suite in the PR. Any failure that comes from Windows-only code (storage stream's Windows probes) is listed, not fixed here |
| 6 | Add the one-line call to WS20's `scripts/.shared/hooks/secret_guard.py` in `.githooks/pre-commit` in the same PR as WS20 task 5 | CLOUD | Hook blocks a staged fixture key; normal commits pass |

## Dependencies and parallelism

Depends on nothing. Every hub workstream's first test PR depends on task 1. Tasks 2-5 can run in any
order. Expected length: under one day.

## Open items found

(Contributor appends here.)

- 2026-11-29, WS01: `_hub_env` patches `socket` and `subprocess` for its whole process. In one shared
  discovery process this also broke two `test_storage.py` tests on Linux, because
  `platform.platform()` (called by `storage.main`) runs `uname -p` through `subprocess`. Resolved for
  WS01 by running each hub test file in its own child process (`PER_FILE` in `scripts/test.py`).
  When `test_storage.py` adopts `_hub_env` (its owner's change, not WS01's), it must mock
  `platform.platform` in its two `MainTests` run tests, or they fail on Linux. On Windows
  `platform.processor()` takes no subprocess path in 3.12 and later (source: CPython `platform.py`);
  unverified on the owner's PC.
- 2026-11-29, WS01: the cloud session had to push to its session branch `claude/project-thread-ra2oay`
  instead of the plan's `ws01-foundation`. The owner may rename the branch on merge.
- 2026-11-29, WS01: the hub suite's 1 skip on Linux is `test_storage` "unbuffered reads are implemented
  for Windows" (`skipUnless(os.name == "nt")`), Windows-only by design.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29, cloud, Python 3.13.18 (Linux). Task 1 done: `_hub_env.py` and `test_hubenv_guard.py`
  (8 tests); hub suite 31 ran, 30 passed, 1 skipped (Windows-only), 23 storage tests included. Task 2
  done: `changelog.d/README.md` and `changelog.d/ws01.md`; `check.py` exit 0; the guard reads
  `CHANGELOG.md` only. Task 3 CLOUD half done: `test_check_console.py` passes, and fails (exit 1,
  `UnicodeEncodeError`) against the unfixed `check.py`; Windows console check is LOCAL-VERIFY. Task 4
  proposed in the PR description, no workflow file added. Task 5 done: before changes, tooling 22,
  bench 34, hub 23 (1 skipped), models 24, all passed; after, tooling 23, bench 34, hub 31 (1 skipped),
  models 24, all passed; `check.py` passed both times. Command:
  `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py tooling bench hub models`. Task 6 not started
  (waits for WS20 task 5).
- 2026-11-29, owner declined task 4: no CI workflow, because CI breaks builds, runs out of tokens and
  blocks builds, and is slow. Checks run through local scripts (`scripts/check.py`, `scripts/test.py`)
  called by publish scripts. This repository has no publish script yet, so there is nothing to wire
  them into; `.github/workflows/` stays empty.
- 2026-11-29, cloud, Python 3.13.18 (Linux). Task 6 done: `.githooks/pre-commit` runs
  `scripts/hooks/secret_guard.py --staged` on every staged file. `test_precommit_secret.py` (3 tests:
  staged key blocks, key read from the index, normal file passes) passes, and 2 of its 3 fail against
  the previous hook. `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py tooling bench hub models`:
  tooling 26, bench 37, hub 470 (1 skipped, Windows-only), models 24, 0 failures; `check.py` passed.
  Unverified: the hook under Git for Windows `sh` (LOCAL-VERIFY).
- 2026-11-30: checked against code at 347b092. Tasks 1, 2, 3 (cloud half), 5 and 6: files present;
  hub and tooling suites run on Windows (`commands/cmd_test.py hub tooling`, Python 3.14), every test
  file passed (some tests skipped). Task 4: no workflow file, as ruled. Open, no recorded result: the
  two checks in `bugs/human/WS01_WINDOWS_CONSOLE_AND_HOOK.md` (task 3 cp1252 console, task 6 hook
  blocking a staged key under Git for Windows).
