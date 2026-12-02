# Ollama VRAM pre-load check ignores a resident model and `offload_models`

Status: Open (needs an owner ruling: both change the memory policy)

## Attribution Evidence

`scripts/.shared/hub/engines/ollama.py`: `OllamaBackend.prepare` calls `_check_vram` before any load.

## What happens

1. `_check_vram` compares free VRAM with the model file size plus 0.5 GiB. It never reads `/api/ps`.
   A copy of the same model still loaded (keep_alive after a run that did not unload, or another
   client) counts as used memory, so the model can be refused although it is already on the card.
2. `offload_models` ("models allowed partly on the CPU") skips only the residency check after the
   load. The pre-load check still demands the full size plus 0.5 GiB, so a listed model that does
   not fit is refused before partial offload can happen.
3. The engine checklist on Run > Translate judges "fits" by total VRAM, so it shows green while free
   VRAM is short; the refusal appears only after the confirm click and planning.

Not the cause of the 2026-12-02 refusal: `/api/ps` listed no model afterwards, and the setting
`offload_models` is empty.

## Options

- A. Resident same model: skip the free-VRAM check when `/api/ps` shows the model with
  `size_vram == size`. Recommended.
- B. Offload: skip the pre-load check for tags in `offload_models`. Recommended only with a measured
  speed note.
- C. Preflight: a checklist line on Run > Translate from a fresh free-VRAM read. A reading goes
  stale, so it must not be the only gate.
