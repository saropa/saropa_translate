# Qwen4-35B-A3B on an 8 GB card with the hub's own llama.cpp server

> **Archived 2026-12-13.** Tasks 1-3 and 5 built and merged; task 4 is `bugs/human/QWEN4_LLAMACPP_8GB_PC_CHECKS.md`.

Status: in progress (started 2026-12-05).

## Problem

Qwen4-35B-A3B is in the model list as the Ollama tag `qwen4:35b-a3b` (37 GB). On an 8 GB card the
Engine page shows it as too big, and a run refuses any model that is not fully on the card. Ollama splits
by whole layers only, so even an allowed partial load would be slow.

The model is a mixture of experts (3B of 35B parameters active per token) with a separate 20B n-gram
table (Engram) that is read 16 rows per token. llama.cpp can keep the attention and shared parts on the
card, the routed experts of the first N layers in system memory (`--n-cpu-moe N`) and the n-gram table
in the memory-mapped file on disk (`-ot per_layer_token_embd=CPU`). Published runs on 8 GB cards reach
37 to 44 tokens a second.

## Goal

The hub runs `qwen4-35b-a3b@llama.cpp` end to end on an 8 GB card: it detects the PC's memory, picks
the quant, installs or upgrades llama.cpp, downloads the model files (each with the owner's click),
starts and stops its own `llama-server`, and translates through the same ladder, checks and write path
as an Ollama model.

## The owner's guide, checked (2026-12-05)

The guide the owner pasted was compared with published sources. What changed in the hub because of it:

| Guide claim | Finding | Used as |
|---|---|---|
| llama.cpp b12969 added Qwen4; use b12973+ | source: PR 33626 merged 2026-12-03; atomic.chat says b12973+; published 8 GB runs used b12973 and b12977 | `min_build` 12973 |
| `--n-cpu-moe`, `-ngl 99`, `-ot per_layer_token_embd=CPU` | source: vramcalculator.com, qwen4-local-fit, Travellerr0x command lines | launch flags (`-ngl 999`) |
| `--moe-cache-mib auto` doubles speed | the flag exists (llama.cpp PR 29887, off by default); `auto` is unverified; reports say it helps with little VRAM and slows with plenty | setting `llamacpp_moe_cache_mib`, off until measured |
| `--load-mode mmap --lazy-mode on` | memory mapping is the default; a published test found `--lazy-mode on` saved nothing and doubled load time | not passed |
| `--spec-type none` to drop the MTP head | the MTP head is off unless `--spec-type draft-mtp` is given | not passed |
| 16 GB RAM: UD-IQ2_XS | no source lists a UD-IQ2_XS file; UD-IQ2_XXS (11.87 GB backbone) was measured on 8 GB + 16 GB at 43.8 tok/s | UD-IQ2_XXS |
| UD-Q3_K_XL 29.5 GB, UD-Q4_K_XL 35.8 GB | sources give 30.88 GB and 36.24 GB | source sizes |
| UD-Q4_K_XL as the top tier | the guide scores it below UD-IQ4_XS (95.0 vs 95.2 percent) and it needs more memory | left out; UD-IQ4_XS is the top quant |
| Ollama and LM Studio count the n-gram table as card memory | unverified (no second source) | not relied on; the hub runs llama.cpp itself |
| Non-thinking sampling: temperature 0.7, top_p 0.8, presence_penalty 1.5 | source: atomic.chat | top_k 20, top_p 0.8; the hub's own temperature (0.1) and seed; presence_penalty not sent (it penalizes placeholders a translation must repeat) |
| Thinking off with `enable_thinking: false` | source: atomic.chat (send it in `chat_template_kwargs`, with no effort level) | every request |
| min_p 0.01 for 1-2 bit quants | guide only | sent for the small quants |

## Design

* `hub/models/llamacpp_models.json`: the model, its quants (download, backbone, n-gram table and
  non-expert sizes, each with its source), minimum build and sampling.
* `hub/engines/llamacpp/`: `fit` (quant by total memory, expert split by free card memory), `build`
  (`llama-server --version`), `files` (split GGUF parts), `launch` (command line), `server` (start, health,
  stop, 127.0.0.1 only, never adopts another program on the port), `backend` (prepare, complete, finish).
* `hub/engines/route.py`: every run backend builder (run, redo, variants, daemon jobs) wraps the Ollama
  backend; `@llama.cpp` ids go to the llama.cpp backend, built only when asked for. One model in memory
  at a time across both servers; the step-down list can cross servers.
* Engine settings: `llamacpp_folder`, `llamacpp_port` (11480), `llamacpp_quant`, `llamacpp_n_cpu_moe`,
  `llamacpp_moe_cache_mib`.
* Out of memory while loading: four more layers' experts go to system memory, up to three times.

## Tasks

1. [x] Runner core: model list, fit, build check, files, launch, server, backend, routing, settings, tests.
2. [x] Setup: `translate.py llamacpp status|install|download`. Install takes the latest GitHub release's
   Windows CUDA build for the driver's CUDA version plus its runtime, unpacks to `bin.new` and swaps only
   when `llama-server` is there. Download lists the quant's files from Hugging Face, checks disk room,
   resumes `.part` files with Range requests and checks size and sha256. Status reports the next step
   (no_fit, install, upgrade, download, ready) and warns when the folder is not on NVMe. Both downloads
   need the owner's go-ahead for the run.
3. [x] Engine page: a llama.cpp card in the Models section (extension and dashboard) shows the quant
   the fit chose, its expert split and memory need, the installed build, a disk warning, and the next
   step as one button: Install or Upgrade llama.cpp, Download (quant), Use This Model or Stop Using It.
   Install and Download ask first and run with the owner's go-ahead; Use sets `shared.engine.model`.
   The engines check reads `llamacpp status` last and never fails on it.
4. [ ] PC checks (LOCAL): `bugs/human/QWEN4_LLAMACPP_8GB_PC_CHECKS.md`: install, download, first load,
   speed, memory, fit constants, moe cache, translation quality against qwen3.5:9b.
5. [x] Compare Models: contestant Q4 (`bench/llamacpp_client.py` routes `@llama.cpp` ids to llama-server;
   the runner does not skip a split model), Try a Model offers the model when ready and routes the trial,
   Use as Default sets `shared.engine.model`. Install reads `/releases?per_page=20`, not `/releases/latest`
   (the numbered builds are pre-releases; "latest" is v0.7.0 with no Windows files).

## Open points

* Whether the model becomes the default on 8 GB cards is decision D7's, after the PC checks and a
  quality comparison; nothing chooses it automatically.
* The fit constants (desktop 1.0 GB, compute 1.5 GB, system reserve 4.0 GB) are estimates checked
  against one published run; the PC checks measure them.
