# WS01: Foundation for parallel work

Status: not started. Wave 1, start first (a few hours of work). Mode: CLOUD (one LOCAL-VERIFY item).
Branch: `ws01-foundation`.

## Goal

Give every other workstream the shared pieces it needs on day one, so no two branches edit the same
file: a hub test environment, the changelog fragment folder, a Unicode-safe `scripts/check.py`, and an
optional CI proposal.

## Read first

- `docs/CONTRIBUTOR_RULES.md` (all of it).
- `scripts/test.py`, `scripts/check.py`, `scripts/.shared/bench/tests/_bench_env.py` (the pattern to
  copy), `scripts/.shared/hub/tests/test_storage.py` (how hub tests import `_isolation`).

## Rulings that bind it

Contributor rules 2 (tests) and 7 (shared files). No new dependency or CI workflow without the owner's
permission (rule 3.5).

## Owns

- `scripts/.shared/hub/tests/_hub_env.py` (new)
- `changelog.d/README.md` (new), `changelog.d/ws01.md`
- `scripts/check.py`, `scripts/test.py`, `.gitattributes`, `.githooks/` (ongoing owner of these files)
- `.github/workflows/` (only if the owner approves task 4)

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
| 6 | Add the one-line call to WS20's `scripts/hooks/secret_guard.py` in `.githooks/pre-commit` in the same PR as WS20 task 5 | CLOUD | Hook blocks a staged fixture key; normal commits pass |

## Dependencies and parallelism

Depends on nothing. Every hub workstream's first test PR depends on task 1. Tasks 2-5 can run in any
order. Expected length: under one day.

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
