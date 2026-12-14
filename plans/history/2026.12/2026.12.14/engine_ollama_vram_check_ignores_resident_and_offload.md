# Ollama VRAM pre-load check ignores resident models and `offload_models`

Status: Closed. Every item is implemented and tested with fake engines; the first measured figures arrive on the first
install run (below).

## Attribution Evidence

`scripts/.shared/hub/engines/ollama.py`: `OllamaBackend.prepare` calls `_check_vram` before any load.

## Root cause

- The pre-load check read free graphics memory only. Memory held by other loaded models counted as taken although a
  load unloads them, so a model that would have loaded was refused.
- `offload_models` ("models allowed partly on the CPU") skipped only the residency check after the load. The pre-load
  check still demanded the full size plus 0.5 GiB, so a listed model that does not fit was refused before a partial
  offload could happen, and no speed figure for such a model existed to decide whether it is worth allowing.

## Owner rulings

- A model already fully loaded on the card skips the free-VRAM check.
- Run > Translate warns about low graphics memory before the confirm click; the check at model load stays the gate.
- `offload_models` bypasses the pre-load check only after its speed is measured.
- No automatic fallback or `step_down` model.
- The graphics memory check uses each model's measured loaded size, per model and context size; a model never
  measured keeps the estimate.
- The extension runs the open checks itself as part of the model install (Setup > Engine); the person starting the
  install is the go-ahead for them. Nobody runs them by hand.

## Done

- Already loaded model skips the check; the Translate warning before the confirm click; measured loaded sizes.
- The check counts memory held by other resident models as freed by the load
  (`ollama.reclaimable_vram`, `vram_refusal(..., reclaim)`), in the load gate and in the Translate/Engine low-memory
  warning (`engines.load_memory`), one rule for both. Tests: `test_install_checks.py`
  (`test_other_resident_models_count_as_freed_by_the_load`, `test_the_gate_check_counts_resident_models_too`).
- The offload speed measurement runs by itself after a model install and from Check This Model
  (`engines check-model`, `hub.engines.install_checks`): load, three short answers, the last one's rate, the
  card/CPU split. Kept per model build (`engines/install_checks.json`).
- The gate: a model in `offload_models` skips the pre-load check only when its measured speed partly on the CPU is at
  least 5 tokens a second (`MIN_TOKENS_PER_S`); unmeasured, too slow or another build keeps the refusal. The
  low-memory warning follows the same rule. Tests: `test_a_usable_offload_opens_the_gate_only_for_a_listed_model`,
  `test_a_listed_model_is_refused_before_it_was_measured`, `test_a_slow_offload_is_a_warning_with_its_fix_and_keeps_the_gate_shut`,
  `test_the_status_warning_follows_the_gate`.
- Result card with verdict, each check, what to do next and Check This Model on Setup > Engine > Model checks
  (extension tests `engines.checks`, `engines.screen`).

## First result arrives on the first install run

- The measured speed of the model the owner would allow partly on the CPU (the D16 reviewer model, for example a 14B
  model that does not fit in 8 GB), and of qwen3.5:9b for comparison. The code, the gate and the card are done; the
  figure itself is produced by the install checks when that model is next installed or checked. Not an owner chore.

## Commits

See `CHANGELOG.md`, 0.9.0 Unreleased: "Setup > Engine > Model checks" and the two Fixed entries on the memory check.
