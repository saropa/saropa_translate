# WS14: Harden the ported pipeline

Status: not started. Wave 2 (small; may run alongside wave 1 if a session is free). Mode: CLOUD.
Branch: `ws14-port-hardening`. Hub plan: section 0 and standing rule 3; `docs/HAZARDS_AND_SAFETY.md`
H2 and H8; OPEN_ITEMS D34.

## Goal

Fix the two silent-empty cache loads and the failing ported tests in this repo's copy of the
saropa_lints pipeline, so the copy is safe to keep and so the fix can serve as the reference for the
same bug in saropa_lints and saropa_workspace (which only their own sessions may change).

## Read first

`bugs/infra_cache_load_error_returns_empty_then_overwrites.md`; `docs/HAZARDS_AND_SAFETY.md` (H2, H8);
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

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
