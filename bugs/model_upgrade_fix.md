# Model upgrade: round 1, then dense llama.cpp only if justified

- **Date:** 2026-12-20
- **Status:** OPEN. Steps 1, 2 and 3 done; the round 1 hard-check run was measured and rated n/10 after the automatic repair. Step 4 (dense llama.cpp support) stays gated and unstarted; step 5 (Qwen 4 retest) is open and needs the owner's "run it" plus a 23.4 GB download.
- **Basis:** [docs/analysis/model_upgrade_plan_review.md](../docs/analysis/model_upgrade_plan_review.md)
- Code paths are under `scripts/.shared/hub/` unless written otherwise.

## Owner rulings

- Index-Translate keeps the single-user-turn Chinese template with Chinese language names.
- llama.cpp `min_build` stays 12973.
- Ungarbled-v2 is dropped. PLaMo is dropped.
- The 256 MiB shared graphics memory limit stays.
- Round 1 is `qwen3.5:9b`, Index-Translate-9B and Hy-MT3-7B.
- Hy-MT3 1.8B and 30B-A3B are left out.
- Dense-model seams are held until round 1 is measured.

## Sequence

1. **Fix `make-default`** so it refuses `@llama.cpp` tags. **Done.**
2. **Owner ruling on Hy-MT3-7B.** **Done:** it joins round 1 (D11). Registry entry and bench contestant `H` added.
3. **Run round 1** (contestants `A`, `B`, `H`; Hebrew, German, Japanese). **Done 2026-12-20** ([results](../docs/analysis/round1_results_2026-12-20.md)): 4,281 of 4,281 requests. Blind judging was replaced by a hard-check rating after the edge whitespace and line-break repair (`bench/rating.py`, passed of 501 tested, as n/10): `qwen3.5:9b` 9.3, Index-Translate-9B 9.6, Hy-MT3-7B 9.5 overall; Hebrew 8.7, 9.2, 8.9. Twelve rated records are in the quality store. The E1 decision rule is not decided.
4. **Only if a llama.cpp model wins:** build dense support (list below), then allow it in `make-default` and Go back. **Gated.**
5. **Separately:** Qwen 4 with `--cache-ram 0` (**flag added**), then the D7 test on the current launch arguments. **Open:** the retest needs the owner's "run it" and a 23.4 GB download.

## Dense-model checklist (gated on round 1)

- [ ] **Registry schema:** `engines/llamacpp/catalog.py` requires `expert_layers`, `ngram_tensor`, `backbone_gb`, `ngram_gb` and `non_expert_gb`.
- [ ] **Launch:** `-ot` and `--n-cpu-moe` are always passed.
- [ ] **Fit:** `engines/llamacpp/fit.py` handles only the expert split.
- [ ] **Install checks:** the 1024/2048 MiB cache trials always run (`engines/install_checks.py`).
- [ ] **File matching:** `engines/llamacpp/files.py` expects `-<quant>.gguf`; `Index-Translate-9B.Q4_K_M.gguf` would never be found.
- [ ] **Prompts:** per-model formats now exist for Index-Translate-9B, Hy-MT3 and Hy-MT2 (`hub/prompts/profiles.py`, run one string per request); what stays open is whether llama.cpp translation-only models need batch and structured JSON behavior, and the Hy-MT3 hub adapter does not yet send the plural-form line and the leading/trailing-space line the benchmark adapter sends.
- [ ] **Upgrade and Go back:** `engines/upgrade.py` knows only Ollama; a llama.cpp default shows "not installed", and Go back fails when the previous model is llama.cpp.
- [ ] **Old strings:** a llama.cpp default has no family in the registry, so nothing is counted.
- [ ] **Old pipeline:** `qwen_engine` reads the same picker and can be handed a llama.cpp id.
- [ ] **Extension:** the llama.cpp card assumes one model.

## Open follow-ups from round 1

- [ ] **Qwen 4 retest** after this work: needs the owner's "run it" and a 23.4 GB download.
- [ ] **Logging, remaining items** (`docs/analysis/logging_audit.md`): one hub log folder, retention, verbosity setting; the profile description goes to the hub's Python log, not the job's run log.
- [ ] **Switch screens off the plan 5.7 verdict fields** onto the rating and the paired comparison.
- [ ] **Screenshot fixture** for the rated Compare Models view.
- [x] **`PROMPT_VERSION` bump:** decided not to bump (a bump sends held texts again). Values of a profiled model carry the profile and its revision in the stored prompt version (`13+hy-mt3-7b.1`, `profiles.stamp`); the held-text rule compares only the global part (`profiles.base_of`). Bump the profile's `revision` when its wording changes. Held texts parked before this change stay held; the stamp does not release them.
- [ ] **Retry temperature:** a profile model's retry runs at 0.3, not the card's temperature the rating was made at; decide and document.
- [x] **Hardened 2026-12-20:** GPU holder removal no longer deletes a new holder's record (`daemon/locks.py`); the status beat thread and the poll thread now read the queue under its lock (`daemon/queue.py` `line_held`, `line_snapshot`); Hy-MT3 and Hy-MT2 hub adapters send the same edge-space line as the benchmark (plural wording stays benchmark-only: the hub never sends a whole plural, it sends one unit per branch with a hint); no hub command prints the exact request body without a model run, so the live comparison stays open (see below).
- [ ] **Review nits left unfixed** (2026-12-20): `run_logged` prints `Log:` after a `--json` document when stderr is merged (`entry_log.py`); `daemon status` prints a prose line before the JSON.
- [ ] **Live check of the hub's request** against the benchmark's: no command prints the hub's message body without contacting a model (`run --dry-run` lists adapter, mode and window only). Smallest owner step: one string through `run <project> --limit 1 --model <tag>` with the owner's "run it" and the Ollama server's debug log on, compared with `bench_run --dry-run --show-prompts 1` for the same candidate.
