# Ollama VRAM pre-load check ignores `offload_models`

Status: Open. Only the `offload_models` item stays open, until its speed is measured.

## Attribution Evidence

`scripts/.shared/hub/engines/ollama.py`: `OllamaBackend.prepare` calls `_check_vram` before any load.

## Open

`offload_models` ("models allowed partly on the CPU") skips only the residency check after the load.
The pre-load check still demands the full size plus 0.5 GiB, so a listed model that does not fit is
refused before partial offload can happen.

## Owner rulings

- A model already fully loaded on the card skips the free-VRAM check. Done.
- Run > Translate warns about low graphics memory before the confirm click; the check at model load
  stays the gate. Done.
- `offload_models` bypasses the pre-load check only after its speed is measured.
- No automatic fallback or `step_down` model.
- The graphics memory check uses each model's measured loaded size, per model and context size; a
  model never measured keeps the estimate. Done.

## Waiting on

The speed measurement: `bugs/human/FIRST_REAL_MODEL_RUNS.md`, section B (2026-12-13).
