# SystemResources context crash in real-run backend builders

Every real `translate run`, `redo run` and daemon job crashed with a TypeError right after planning, before any request reached the model server. The three backend builders constructed the live resource reader without the context it requires.

## Root cause

`SystemResources.__init__(self, ctx, ...)` in `scripts/.shared/hub/pc_profile/live.py` requires a context. Three builders called `SystemResources()` bare: `_dispatch` in `scripts/.shared/hub/cli/run.py`, `_backend` in `scripts/.shared/hub/cli/redo.py` and `ollama_backend` in `scripts/.shared/hub/translate/jobs.py`. Existing tests replaced the backend, so no test ever executed those lines.

## Change

- Added `live.real_resources()`, which builds `SystemResources(collect.default_context())` with a lazy import of `collect`.
- All three builders now call `real_resources()`, so the context choice lives in one place.
- CHANGELOG: one bullet added under `### Fixed` in the open 0.3.0 section. The first fix commit staged a stale CHANGELOG blob; the follow-up commit restored it. Net diff against the pre-fix state is that single added line.

## Tests

- New `scripts/.shared/hub/tests/test_backend_builders.py` (imports `_isolation` first) with four tests: `real_resources` builds with a context, and each of the three real builders constructs a backend using a fake client.
- With the three call sites temporarily reverted to bare `SystemResources()`, 3 of 4 tests fail with TypeError at `cli/run.py:219` and the equivalents; the fourth (direct `real_resources`) passes. Files were restored byte-for-byte and `git status` showed them clean.
- With the fix: `test_backend_builders`, `test_engine_run`, `test_pcprofile_cli_live`, `test_pcprofile_live`, `test_redo`, `test_setup_cli` give 85 passed.
- No translation, model, Ollama, NLLB or semantic-check run was performed.

## Review findings

- No remaining bare `SystemResources(` call under `scripts/`. Other callers (`cmd_pc_profile.py`, `daemon/signals_windows.py`, `cli/engines.py`) already pass a context.
- CHANGELOG net diff is exactly one added `### Fixed` bullet; the 0.3.0 header and prior lines are intact.
- Pre-existing nit, not part of the fix: the 0.3.0 header reads `## [0.3.0]  -Unreleased` (double space, no space before the hyphen), unlike `## [0.2.6] - 2026-12-01`.
