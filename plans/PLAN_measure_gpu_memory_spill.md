# Measure whether a loaded model spills into main memory

Status: not started.

## Problem

The memory fallback card in Setup judges only the driver setting (CUDA memory fallback). It does not measure whether a loaded model actually sits partly in main memory. A misread or ignored setting goes unnoticed, and a spilling setting raises a warning even when every model fits in video memory.

## Goal

While a model is loaded, measure how much of it is in main memory and show the result on the memory fallback card, next to the value read from the driver. Any warning the measurement raises names its fix in the same card (UI style guide 7.11); a measurement that cannot be taken is neutral information.

## Existing code to reuse

* `hub/engines/ollama.py`: `OllamaClient.ps()` (`/api/ps`, `size` and `size_vram`), `resident()`, the load check that unloads a model with `size_vram < size`, and `unload()`.
* `bench/runner.py`: records `size`, `size_vram` and `fits_gpu` per load; `bench/admission.py`: waits while another client holds the GPU.
* `hub/pc_profile/live.py`: free video memory and RAM readings, with `parse_vram_query` and a fake for tests.
* `hub/setup/items.py`: `facts` and `neutral` on a setup item; `hub/setup/instructions.py`: `sysmem_facts` and `sysmem_fallback`.
* The Setup screen already draws fact lines and neutral notes.

## Open points

* `size_vram == size` reports only the layers Ollama itself placed on the GPU. Driver fallback happens below Ollama, so a second source is needed. Candidate: the Windows performance counters for GPU process memory (shared usage) of the model process. Unverified.
* Which process holds the model memory (`ollama.exe` or `llama-server.exe`) and how to find it.
* The shared-usage amount that counts as spilling, given the baseline a process uses without a spill.
* Taking the reading during a run the person already started, without loading anything for the check itself.
* How long a stored reading stays valid (driver update, other programs using video memory, another model or context size).
* What the card shows when the setting and the measurement disagree.
* macOS and non-NVIDIA PCs: neutral or absent.

## Verification

Code is testable against fakes. Confirming that the reading matches a real spill needs a model loaded on the GPU, which requires the owner's explicit "run it" for that specific run.

## Known limits of the setting check, not hardened

* The driver read uses undocumented NVAPI entry points and an undocumented setting id; verified only on driver 621.47.
* A value a program inherits that differs from the global one is worded as the program's own value.
* The card shows the Global Settings steps also when only a program value is wrong.
