# Ollama VRAM pre-load check ignores `offload_models`

Status: Open: `offload_models` (until its speed is measured) and the size estimate below (needs a ruling).

## Attribution Evidence

`scripts/.shared/hub/engines/ollama.py`: `OllamaBackend.prepare` calls `_check_vram` before any load.

## Open

`offload_models` ("models allowed partly on the CPU") skips only the residency check after the load.
The pre-load check still demands the full size plus 0.5 GiB, so a listed model that does not fit is
refused before partial offload can happen.

The size estimate is high for `qwen3.5:9b`: `/api/ps` on 2026-12-02 listed it fully on the card at
`num_ctx` 2048 with `size_vram` 5,537,131,396 bytes, while the check demands 7,087,696,462 (file size
plus 0.5 GiB). One reading; the threshold is unchanged. Option: use the measured loaded size of a
model, per `num_ctx`, once recorded.

## Owner rulings

- A model already fully loaded on the card skips the free-VRAM check. Done.
- Run > Translate warns about low graphics memory before the confirm click; the check at model load
  stays the gate. Done.
- `offload_models` bypasses the pre-load check only after its speed is measured.
- No automatic fallback or `step_down` model.
