# Hazards and safety rules

Status as of 2026-11-29. The plan's standing rules are in
[PLAN_translation_hub.md, "Standing rules" and "Section 0 status"](../plans/PLAN_translation_hub.md);
this file adds the hazards found since and the rules a session follows.

## Rules for every session

1. **No translation run, model run or start, `ollama pull`, download or benchmark without the
   owner saying "run it" for that specific run.** In this repo the code enforces it: every model
   start, pull, download or MT action needs `SAROPA_TRANSLATE_OWNER_GO=run-it` for that run
   (`scripts/.shared/i18n/target_paths.py`). An agent never sets that variable on its own.
   When blocked, hand over the command with absolute paths.
2. **Other projects are edited only after the owner approves that project's migration.** The
   exception is bug files: the full report goes in this repo's `bugs\qa_queue\`, a stub in that
   project's `bugs\`, under the owner's standing permission for those files and nothing else.
   `target_paths.is_protected` refuses any path with a `saropa_lints` component as a target or
   output.
3. **No test touches a real translation cache.** Every test under
   `scripts/.shared/i18n/tests/` imports `_isolation` first. A test without it is a defect.
4. **Never trust an empty cache load** (hazard H2 below). Treat an empty or tiny cache as damage,
   not as a fresh start.
5. **Commit by explicit path.** `research\`, `docs\handover\`, `CLAUDE*.md` and other agent
   material stay out of git; `.githooks/pre-commit` blocks them even when force-added.
6. **The owner manages this repo's git setup** (remotes, branches). Do not add or change
   remotes or branches and do not rewrite history.

## Hazards

| ID | Hazard | Where | Status | What protects against it now |
|---|---|---|---|---|
| H1 | `test_parallel_prefetch.py` wrote the real saropa_lints `mt_provenance.json`: 240 of its 352 entries are that test's dummy keys (checked by key hash) | `d:\src\saropa_lints\extension\scripts\i18n\tests\` | Fixed in saropa_lints commit `52e4772c0` (cache redirected to a temp folder); **not run since**, so the fix is unverified | Do not run the saropa_lints i18n tests |
| H1b | The saropa_workspace copy of the same test can still write its real translation cache: its 40- and 200-string cases reach the checkpoint in `mt_fallback.py` (about line 987) | `d:\src\saropa_workspace\extension\scripts\i18n\tests\test_parallel_prefetch.py` | Open (code reading) | Do not run the saropa_workspace i18n tests |
| H2 | `load_provenance()` and `load_mt_cache()` return empty on any read or JSON error; the next save overwrites the file | `d:\src\saropa_lints\extension\scripts\i18n\mt_fallback.py` (148-155, 229-238); saropa_workspace has the same code; **this repo's port has the same code** (`scripts/.shared/i18n/mt_fallback.py` 156-163 and 237-246, read 2026-11-29) | Fixed in this repo (`577b76e`, `5f29e96`; `plans/history/2026.11/2026.11.29/infra_cache_load_error_returns_empty_then_overwrites.md`); open in the other two copies | Nothing in the other two. Provenance is what protects manual values from being overwritten |
| H3 | The saropa_lints provenance file went from about 90,000 entries (recorded 2026-11-20; what that figure counted is unverified) to 352. What destroyed them is unverified | saropa_lints `.cache\` | Open | Copies of the already-damaged state in `research\cache_backup_20261129\` and `research\tmp_copies\mt_cache_backup_20261129\` (local only). Older data is not in them |
| H4 | An Ollama server that accepts connections from other machines lets them use the GPU and read prompts | Ollama app setting | Setup rule | The hub connects to `127.0.0.1` only; setup gap check (WS18); decision D9 (owner) |
| H5 | Ollama `context_length=262144`: a client that omits `num_ctx` may load qwen3.5:9b with a 256K window, about 8 GiB of KV (estimate), forcing a CPU spill. The same log prints `default_num_ctx=4096`; which applies is unverified | same | Configured; no setting changed | Always send `num_ctx`; D9 |
| H6 | An `OLLAMA_MODELS` value that points at a source project folder, or differs between scopes, makes a process look for models in the wrong place | Environment variables | Setup rule | Setup gap check (WS18); decision D9 (owner) |
| H7 | Translation deny guards named in `D:\.claude` cleanup notes are reported absent from `settings.json` | Claude Code settings | **Unverified** (reported, not checked) | Rule 1 above, and the code gate in this repo |
| H8 | Repair code that makes damage worse runs automatically: saropa_lints `translator.py` appends a missing token at the end (T5); contacts `strip_unknown_placeholders.py` deletes whole brace blocks (T6). The port here includes `translator.py` unchanged | plan 3.3 | Open | No translation runs here; entry points disabled |
| H9 | The only copy of the damage-count method is a throwaway script, `D:\tmp\l10n_verify_compare_e1fb40c6.py` | `D:\tmp` | At risk of cleanup | See [DAMAGED_CATALOG_COUNTS.md](DAMAGED_CATALOG_COUNTS.md); decision D28 |
| H10 | Misconfigured background work locked the machine once (2026-05-24) | history report | Background daemon not built | Plan section 6 |
| H11 | A run that stopped after the model answered and before the file was written lost the answer, and a failed write lost it too | The run's memory only (before staged translation) | Mitigated | Every engine answer is stored in the project's holding database (`<tool data folder>/holding/<project>.sqlite3`) before any write, judged by the write path's own checks with no model, and written only when it passes, pinned to the text on disk. A stopped run's answers are saved by the next run or by Save Them Now on Translate; a failing answer stays in the database and on Problems. A file that cannot be read stops the run before any model call and is moved aside, never deleted (`holding --set-aside`) |

## Before any translation run in saropa_lints or saropa_workspace

From the plan's section 0, still open:
1. Find what destroyed the provenance entries, or record the search as exhausted.
2. Look for an older copy (File History, shadow copies, other clones).
3. Make both cache loads fail loudly, with a backup before save.
4. Isolate the saropa_workspace prefetch test.

Each of these is work in another project: it is filed as a bug there, by a session opened on
that project, when the owner asks.
