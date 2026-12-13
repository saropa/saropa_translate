# WS14: Harden the ported pipeline

> **Archived 2026-12-13.** Done: task 4 verified on the owner's PC on 2026-11-30 (`plans/history/2026.11/2026.11.30/ws14_i18n_suite_python_314.md`).

Status: CLOUD tasks 1, 2, 3, 3b done (2026-11-29); task 4 LOCAL open. Wave 2 (small; may run alongside wave 1 if a session is free). Mode: CLOUD.
Branch: `ws14-port-hardening`. Hub plan: section 0 and standing rule 3; `docs/HAZARDS_AND_SAFETY.md`
H2 and H8; OPEN_ITEMS D34.

## Goal

Fix the two silent-empty cache loads and the failing ported tests in this repo's copy of the
saropa_lints pipeline, so the copy is safe to keep and so the fix can serve as the reference for the
same bug in saropa_lints and saropa_workspace (which only their own sessions may change).

## Read first

`plans/history/2026.11/2026.11.29/infra_cache_load_error_returns_empty_then_overwrites.md`; `docs/HAZARDS_AND_SAFETY.md` (H2, H8);
`scripts/.shared/i18n/mt_fallback.py` (`load_mt_cache`, `load_provenance`, about lines 156-163 and
237-246); `scripts/.shared/i18n/tests/` (`TestFallbackLog`).

## Rulings that bind it

Invariant 3 (unreadable state stops the run; never start empty and save over it) and invariant 4
(backup before write). No translation run: entry points stay disabled. Other projects are not edited.

## Owns

- `scripts/.shared/i18n/` (code and tests). The bench, hub and models streams do not touch it.
- `changelog.d/ws14.md`

Does not edit the bug file (contributor rules 7); the PR names the bug and the owner's session updates
it.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | `load_mt_cache` and `load_provenance` raise on read or JSON errors (file present but unreadable), return empty only when the file is absent; save writes a `.bak` copy first, atomically | CLOUD | New tests with a corrupt file in the isolated cache folder: load raises, nothing is saved, the original bytes are unchanged |
| 2 | Fix the 3 `TestFallbackLog` errors (D34) or record why each is environment-specific | CLOUD | `python scripts/test.py i18n`: 0 errors, or each remaining one explained in the PR |
| 3 | Disable the `translator.py` append of a missing token (T5, H8) in the port: the value is rejected instead | CLOUD | Test: a translation missing `{x}` is rejected, never appended |
| 3b | The ported `qwen_engine.py` model ladder (`qwen3:14b/8b/4b`) lacks qwen3.5: add `qwen3.5:9b` and `qwen3.5:4b` per the model table (WS17), without changing the default until E1 decides (D7) | CLOUD | Ladder test with a mocked VRAM probe; no model contacted |
| 4 | Re-run the i18n suite on the owner's PC with Python 3.14 | LOCAL | Counts recorded here |

## Dependencies and parallelism

Independent of every other workstream (needs WS01 only for the changelog fragment folder).

## Windows-specific notes

Atomic save over an open file on Windows: LOCAL-VERIFY (task 4).

## Open items found

- 2026-11-29: on Linux the i18n suite had 8 failures in `test_qwen_process_hygiene.py` on top of
  the 3 `TestFallbackLog` errors. Cause: `find_orphan_model_hosts` returns [] on every non-Windows
  platform by design, and those tests assumed Windows. Fixed in the tests (task 2), not in the code.
  The Windows baseline at `4ab17f7` reported 1 failure; which test that was is unverified (no
  Windows run here). Task 4 shows whether it remains.
- 2026-11-29: the cloud session pushed to its assigned branch `claude/project-thread-aq8dk4`, not
  `ws14-port-hardening`; the session's branch rule overrides the plan's name.
- 2026-11-29: `bad_translations.py --purge` still copies `mt_strings.json` to `mt_strings.json.bak`
  itself; it ran before the load, so a damaged cache replaced the good `.bak`. Removed in
  `5f29e96` (the saves back up both files).
- 2026-11-29: the bug file `plans/history/2026.11/2026.11.29/infra_cache_load_error_returns_empty_then_overwrites.md` is not
  edited here (contributor rules 7); the owner's session sets it to Fix Ready with this PR as the
  reference. The same fix is still needed in saropa_lints and saropa_workspace (their own sessions).

## Status log

- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 1, 2, 3, 3b done.
  `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py i18n`: 278 ran, 0 failures, 0 errors,
  5 skipped (shipped-catalog audits, no catalogs in this repo). Before the change: 256 ran,
  8 failures, 3 errors. New tests: `test_cache_load_safety.py` (9), `test_translator_placeholders.py`
  (6), `test_qwen_model_ladder.py` (6), plus 1 POSIX case in `test_qwen_process_hygiene.py`.
  `scripts/test.py tooling bench hub models`: tooling 23, bench 37, hub 209, models 24, all passed;
  `python3 -B scripts/check.py` passed. Unverified: atomic `.bak` and save over an open file on
  Windows (task 4, LOCAL-VERIFY).
- 2026-11-30: status checked against the code (files and git history; tests not run). Tasks 1-3 and
  3b: `CacheLoadError` and the `.bak` write in `i18n/mt_fallback.py`, and the three new test files,
  present. Task 4 open: `plans/README.md` records a Windows Python 3.14 full build with no failures,
  but no i18n suite counts are recorded here, and save over an open file is unverified.
