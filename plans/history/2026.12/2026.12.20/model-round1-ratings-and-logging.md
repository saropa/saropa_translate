# Model round 1, check ratings n/10, per-model profiles and logging

Round 1 of the model upgrade plan was run and measured (qwen3.5:9b, Index-Translate-9B, Hy-MT3-7B), the three models were rated n/10 per language on the hard checks after an automatic whitespace and line-break repair, and the ratings, per-model prompt formats and a logging slice were added to the hub, the benchmark and the extension. The work is released as part of 0.13.0 (Unreleased); the dense-model work is not started and the model upgrade bug stays open.

## What changed

- **Model list and default safety:** `engines make-default` refuses `@llama.cpp` tags (exit 2). Hy-MT3-7B joins the registry and the benchmark as contestant H. The llama.cpp server starts with `--cache-ram 0`.
- **Edge repair:** `hub/validate/edge_repair.py` restores the English text's leading and trailing whitespace and line-break form on every engine answer before validation, in the translation ladder and in the benchmark runner. `bench_rescore` applies it to stored answers and keeps the original text, the repair kinds and the verdict before the repair.
- **Ratings:** `bench/rating.py` produces a rating out of 10 (passed of tested strings, none under 40 tested), the paired comparison against the default, and `rating.v1.json` (`docs/contracts/bench-rating.v1.md`). The quality store accepts the `rating_out_of_10` metric; `models quality-import` and `quality-undo` answer in JSON. Compare Models, Setup > Models and Setup > Engine show the rating, the paired table, the window each model ran at and an Add Ratings to Models button with Undo.
- **Model profiles:** `hub/prompts/profiles.py` holds the format each model was rated in (Index-Translate-9B, Hy-MT3, Hy-MT2): wording, message assembly, language names, sampling, context, one string per request. A default whose registry row has no memory figure shows "current" instead of "unknown".
- **Logging slice:** the graphics card lock writes a holder record and is no longer leaked on error or released twice; wait lines every 60 seconds with numbers; `status.json` is rewritten every 30 seconds during a run and `daemon status` asks the live helper first; job rows and run logs give reasons with numbers; a terminal command that cannot queue names one of four causes; the Logs tab lists every kind of log; terminal commands print `Log: <path>`; logs use the 12-hour clock.
- **Defects found in review and fixed in this finish:**
  - The report's "passed before the automatic fixes" figure equaled the repaired pass count for live-scored runs. The runner now records the hard count before the repair (`output_unrepaired_hard`, `hard_unrepaired`), and a re-score keeps the raw answer.
  - A failing acceptance record write no longer turns an accepted job into an error answer (`daemon/hub_backend.py`).
  - A refused connection is no longer reported as "replaced; the job may be in the line" (`daemon/cli_queue.py`).
  - A comment in `hub/translate/jobs.py` named the run log where the line goes to the hub's Python log.
  - Three tests asserted Index-Translate-9B as vendor-only and the tracked store as the seed import alone; they now account for the round 1 rating records.

## Evidence

Round 1: 4,281 of 4,281 requests, 0 request failures, RTX 3070 (8 GB), languages he, de, ja, 501-row set `bench/sets/round1.jsonl` (details in `docs/analysis/round1_results_2026-12-20.md`). Blind judging was replaced by the hard-check rating after repair.

| Model | Overall | he | de | ja |
|---|---|---|---|---|
| qwen3.5:9b | 9.3 (467 of 501) | 8.7 (145 of 167) | 9.7 (162 of 167) | 9.6 (160 of 167) |
| Index-Translate-9B | 9.6 (480 of 501) | 9.2 (153 of 167) | 9.8 (164 of 167) | 9.8 (163 of 167) |
| Hy-MT3-7B | 9.5 (477 of 501) | 8.9 (149 of 167) | 9.9 (166 of 167) | 9.7 (162 of 167) |

The rating measures the automatic hard checks only, not translation quality as a person judges it. All three fit the 8 GB card (peak 7501, 7186 and 6847 MiB).

## Tests run

Python, one process per file, isolated environment, from each test file's folder (64 files, all pass after the fixes above): the bench tests (`test_bench_json`, `test_bench_wait_label`, `test_edge_repair_bench`, `test_followups`, `test_gates`, `test_rating`, `test_rescore`, `test_rescore_repair`, `test_resume`, `test_runner`, `test_spans_checks`, `test_speed`, `test_wait_heartbeat`), the daemon tests (`cli_causes`, `cli_submit`, `gpu_holder`, `logging`, `reason_text`, `runner`, `status_live`, `wait_text`, `windows`, `admission`, `agents`, `idle_jobs`, `live_actions`, `queue`, `scheduler`, `server`, `waits`), the model tests (`locale_choice`, `model_choice`, `models`, `quality`, `quality_rating`), the hub tests (engine, prompt, profile, edge-repair, upgrade, llama.cpp, report views, store, safe-read and related files) and `tests/test_entry_dispatch`, `test_entry_log`, `test_log_layout`, `test_cmd_test_count`. `scripts/build.py check` passes (syntax, US spelling, changelog).

Extension: `node --test` on `benchmark.ratings`, `benchmark.tab`, `benchmark.trial`, `benchmark.screen`, `engines.screen`, `engines.checks`, `engines.data`, `models.screen`, `models.tab`, `logs.other`, `logs.tab`, `markers.guards`, `screens.host`: all pass. `style.guards` could not run: the `typescript` package is not installed for the extension. `tsc` ran against another project's type packages (the extension has no installed dependencies), reported only environment errors (vscode API version, missing `typescript` and `@vscode/test-electron`) and still emitted the test output.

Not run: any model, translation or benchmark; `style.guards` and the integration test (dependencies not installed).

## Open items

Tracked in `bugs/model_upgrade_fix.md` (stays open): Qwen 4 retest (needs "run it" and a 23.4 GB download); the dense llama.cpp checklist (gated on round 1); remaining logging items (single hub folder, retention, verbosity, profile description into the job's run log); screens still read the plan 5.7 verdict fields; a screenshot fixture for the rated view; the `PROMPT_VERSION` bump decision; retry temperature for profile models; review nits left unfixed (GPU holder unlink race, `status.json` thread safety, `Log:` line after a `--json` document with merged stderr, prose line before `daemon status` JSON, Hy-MT3 hub adapter lacks the plural-form and edge-space lines the benchmark adapter sends).

## Hardening of the four weak spots (2026-12-20)

Branch `harden-0-13-0`, owner-approved hardening of four items left open by the work above. No model, translation, benchmark or download was run; `SAROPA_TRANSLATE_OWNER_GO` was never set.

- **Prompt version.** `PROMPT_VERSION` stays 13. A bump reaches `runner.held_reason`, which releases every held text of every model on the next run (and a queued idle job would send them). Values of a profiled model instead store the profile and its revision in the prompt version (`13+hy-mt3-7b.1`, `profiles.stamp`, set in `ladder.py` and `jobs.py`); the held-text rule reads only the global part (`profiles.base_of`), so nothing is released and no cache key changed (translation memory looks up by source hash, context and locale, not by prompt version). Parks made before this change stay held.
- **Hub and benchmark parity.** The benchmark's edge-space line moved into the profile wording (`HyWording.keep_edges`, `INDEX_KEEP_EDGES`, `has_edge_space`); the benchmark and hub adapters of all three profiled models use it. The plural-form line was not moved: the hub never sends a whole ICU message or an edge space to a model (`units.strip_edges` cuts edges; one unit per branch with a hint), so there is no hub input for that line. The parity test covers edge-space, plural and plain strings for all three models.
- **GPU holder race and shared queue.** `read_gpu_holder` now claims the record by atomic rename and puts back one that is not the dead holder's. `Queue.line_held` was iterating the entries without the queue lock while the status beat thread called it; it takes the lock now, and the held-line text reads one locked snapshot (`Queue.line_snapshot`).
- **Live safety net.** No command prints the hub's request body without a model run (`run --dry-run` prints adapter, mode and window only). Nothing was built; the smallest owner step is recorded in `bugs/model_upgrade_fix.md`.

Tests: `test_model_profiles`, `test_held_prompt_revision`, `test_daemon_race_hardening` (new), and the neighbors named in the commit; all pass. The new race and lock tests fail on the code before the fix.
