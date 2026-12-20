# Review of `bugs/model_upgrade_fix.md` (2026-12-20)

Verdict: do not implement as written. Method: code read and public web sources. Nothing was run.

## Wrong about the code

- `make-default` does not refuse `@llama.cpp` tags. It accepts them (`scripts/.shared/hub/cli/engines.py:772`), and the Ollama-only picker then receives the id. `docs/ENGINES_CLI.md:371` says it is refused.
- Already in place: port 11480, host 127.0.0.1, thinking off, no presence penalty, no `reasoning_effort`, `-ot` for the n-gram table, shared GPU memory warning, language name table, `<think>` rejection, `--model` on `llamacpp status/download/quant`.
- The Python test sample calls `build_chat_payload`, which does not exist, and asserts a `presence_penalty` key that is deliberately absent. The TypeScript sample has the wrong test path.
- `engines status` already succeeds without Ollama. llama.cpp is not listed in `engines[]`.

## Wrong about the outside world

- `--moe-cache-fit` needs llama.cpp b13435 or newer, not b13368.
- Regression #33369 is Vulkan only and fixed in b13035. It is no reason to bump the CUDA build.
- Index-Translate takes one user message with no system message, and its card template uses Chinese language names.
- Ungarbled-v2 has no UD-IQ4_XS quant (smallest 36.49 GiB), so it does not fit the 32 GB PC like the base build.
- The "Gemma 4 trails Hy-MT3-7B by ~10 points" figure has no 12B measurement behind it.

## Confirmed

Hy-MT3 (1.8B, 7B, 30B) and Index-Translate-9B repos, file sizes, Apache 2.0 licenses, Hebrew support and paper scores. Hy-MT3 is plain Apache 2.0 with no territory exclusion (7B license file read).

## Work the plan misses for dense models

- Registry schema, launch arguments and fit are expert-split only (`catalog.py`, `launch.py`, `fit.py`).
- GGUF matching needs `-<quant>.gguf`; the Index file uses a dot, so it would never be found.
- The hub run path has no translation-only prompt adapter.
- `upgrade.py` knows only Ollama: a llama.cpp default shows "not installed" and Go back breaks.
- `old-strings` counts nothing for a llama.cpp default.

## Conflicts with rulings

- R6/D11: round 1 downloads only Index-Translate-9B.
- D16: reviewer is off by default; no MoE until about 18 GB RAM is free.
- D7: the automatic pick is already ruled.
- Section 7.3 runs whole test suites; only focused tests are allowed.
- Not asked for: llama.cpp release check, PLaMo preset, Ungarbled repo.
