# PC check: speed of a model run partly on the CPU through Ollama

Report: `bugs/engine_ollama_vram_check_ignores_resident_and_offload.md` (its one open item). The owner ruled
that a model listed in the engine setting `offload_models` may skip the graphics memory check before load
only once its speed is measured. The hub refuses such a model before load today, so the measurement is made
with Ollama directly. Needs the owner's PC and go-ahead for any model pull.

## Steps

- [ ] Pick the model you would allow partly on the CPU (the D16 reviewer model; for example a 14B model
      that does not fit in 8 GB). Pull it only if it is not already in Ollama.
- [ ] Close other apps that use the graphics card. In a console:
      `ollama run <model> --verbose "Translate into German: Your changes were saved."`
- [ ] Repeat three times. Write the `eval rate` (tokens/s) from the last run and the load time of the first.
- [ ] While it answers, `ollama ps` shows the CPU/GPU split. Write it.
- [ ] Do the same with the model in use now (qwen3.5:9b) for comparison.

## Expected

The partly offloaded model is slower. The number decides whether it is usable: as a guide, under about
5 tokens/s a 200-text review takes too long to be worth it.

## Results

| Model | CPU/GPU split | Load time | eval rate (tokens/s) |
|---|---|---|---|
| | | | |
| qwen3.5:9b | | | |

Once filled in, tell the hub thread. If the speed is usable, the code change is to let a model listed in
`offload_models` pass the pre-load check (`scripts/.shared/hub/engines/ollama.py`, `_check_vram`); if not, the
report closes as declined. Delete this file after that.
