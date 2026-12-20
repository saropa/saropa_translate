# Model upgrade: round 1, then dense llama.cpp only if justified

- **Date:** 2026-12-20
- **Status:** steps 1 and 2 done; step 3 waits for the owner's "run it"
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
3. **Run round 1** (contestants `A`, `B`, `H`; Hebrew, German, Japanese) on the owner's "run it". **Open.**
4. **Only if a llama.cpp model wins:** build dense support (list below), then allow it in `make-default` and Go back. **Gated.**
5. **Separately:** Qwen 4 with `--cache-ram 0` (**flag added**), then the D7 test on the current launch arguments. **Open.**

## Dense-model checklist (gated on round 1)

- [ ] **Registry schema:** `engines/llamacpp/catalog.py` requires `expert_layers`, `ngram_tensor`, `backbone_gb`, `ngram_gb` and `non_expert_gb`.
- [ ] **Launch:** `-ot` and `--n-cpu-moe` are always passed.
- [ ] **Fit:** `engines/llamacpp/fit.py` handles only the expert split.
- [ ] **Install checks:** the 1024/2048 MiB cache trials always run (`engines/install_checks.py`).
- [ ] **File matching:** `engines/llamacpp/files.py` expects `-<quant>.gguf`; `Index-Translate-9B.Q4_K_M.gguf` would never be found.
- [ ] **Prompts:** the hub builds a system plus a user message with no per-model adapter; batch and structured JSON behavior for translation-only models has to be decided.
- [ ] **Upgrade and Go back:** `engines/upgrade.py` knows only Ollama; a llama.cpp default shows "not installed", and Go back fails when the previous model is llama.cpp.
- [ ] **Old strings:** a llama.cpp default has no family in the registry, so nothing is counted.
- [ ] **Old pipeline:** `qwen_engine` reads the same picker and can be handed a llama.cpp id.
- [ ] **Extension:** the llama.cpp card assumes one model.
