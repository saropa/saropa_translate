# PC checks: Qwen4-35B-A3B on the 8 GB card through llama.cpp

Plan: `plans/history/2026.12/2026.12.13/qwen4_llamacpp_8gb.md` (tasks 1-3 merged). These steps need the real PC
(RTX 3070 8 GB, 32 GB RAM) and the owner's go-ahead for each install and download. Tick each box and
write the numbers in the Results section. File a bug in `bugs/` for anything that fails.

## Done: the install runs the measurements itself

Owner ruling (2026-12-14): the extension runs these checks as part of the model install, so nobody runs them by
hand. When the llama.cpp download finishes, `llamacpp download` runs the install checks in the same run
(`hub.engines.install_checks.run_llamacpp`); Setup > Engine > Model checks shows the result card, and Check This Model
runs them again. Implemented and tested with fake engines (`hub/tests/test_install_checks.py`):

- [x] Section 4: first load time, texts a minute, dedicated and shared graphics memory (the shared figure of the
      server's own process), system memory used, and the layers in system memory (`n_cpu_moe`).
- [x] Section 5: the free card memory after load, and the split trial (fewer layers in system memory, run only when
      over 1 GB is free) with its speed. The fit constants stay estimates in `fit.py`; the measured free memory is
      in the result card.
- [x] Section 6: the expert cache trials at 1024 and 2048 MiB with their speeds. Each trial is switched off again
      when it ends.
- [x] The Results table below is filled by the card, not by hand.

First result arrives on the first install run: every number above (this PC has no recorded run yet).

Still a person's step: sections 1-3 are the install itself (the person presses Install llama.cpp and Download), and
section 7's quality comparison against qwen3.5:9b (Compare Models, already in the extension) answers decision D7,
which is the owner's and stays a plain note: nothing picks the llama.cpp model as the default until it is ruled.

## 1. Status before anything is installed

- [ ] Open Setup > Engine. The Models section shows the llama.cpp card for Qwen4-35B-A3B.
- [ ] The card names UD-IQ4_XS as the quant and shows the expert split (about 33 of 40 layers in system
      memory) and the memory need.
- [ ] Console: `python scripts/translate.py llamacpp status` says the same and the next step is install.
- [ ] The card names the folder it will use. With no folder chosen, that is `saropa-llamacpp` inside the
      model folder Ollama uses (the hub folder only when Ollama's folder is missing).
- [ ] If that folder is not on an NVMe drive, the card and status warn about it. Press Choose Folder… on
      the card and pick a folder on an NVMe drive; Use Default Folder goes back.

## 2. Install llama.cpp

- [ ] Press Install llama.cpp on the card and confirm. Progress shows, and it ends with a build of
      b12973 or newer. (Fixed 2026-12-05: it said "no Windows CUDA build in the release" because
      GitHub's latest release is now v0.7.0 with no Windows files; it now takes the newest b-build.)
- [ ] The folder from section 1 holds `bin/llama-server.exe` and the CUDA runtime DLLs.
- [ ] `bin\llama-server.exe --version` prints the same build.
- [ ] Press the button again later when a newer release is out: it says Upgrade and swaps the folder.

## 3. Download the model

- [ ] Press Download UD-IQ4_XS and confirm. Progress shows the file and the bytes.
- [ ] Stop VS Code part way, open it again and press Download again: it resumes from the `.part` file.
- [ ] When it ends, status says ready and the `.gguf` files are under `models/unsloth__<repo name>` in the
      folder from section 1.

## 4. First load and a short run

- [ ] Press Use This Model. `shared.engine.model` is now `qwen4-35b-a3b@llama.cpp`.
- [ ] Translate one small project language (about 50 texts). `llama-server` starts on 127.0.0.1:11480,
      the run finishes, and the server stops at the end.
- [ ] Task Manager during the run: write dedicated GPU memory, shared GPU memory and RAM used.
- [ ] Note the load time (start to first text) and texts per minute.
- [ ] Shared GPU memory stays near 0. If it grows, the NVIDIA memory fallback is on; follow the setup
      warning for llama-server.exe.

## 5. Fit constants

The fit rule uses estimates: desktop 1.0 GB, compute 1.5 GB, system reserve 4.0 GB, live margin 0.3 GB.

- [ ] Note the n_cpu_moe value in the server log (`logs/llama-server.log` in the folder from section 1).
- [ ] Note free VRAM after load (nvidia-smi). If more than 1 GB is free, set it 4 lower with
      `python scripts/translate.py settings set engine.llamacpp_n_cpu_moe <value>` and repeat the short
      run. Write the speed. If it fails to start, write the error. Put it back with
      `python scripts/translate.py settings set engine.llamacpp_n_cpu_moe null`.
- [ ] If the first start ran out of memory and the hub retried, note how many retries.

## 6. MoE cache (optional speed setting)

- [ ] `python scripts/translate.py settings set engine.llamacpp_moe_cache_mib 1024`, then repeat the short
      run. Write the speed.
- [ ] Repeat with 2048. Keep the best value or set it back with `... engine.llamacpp_moe_cache_mib null`.

## 7. Translation quality against qwen3.5:9b

- [ ] This PC > Models lists "Qwen 4, 35B-A3B (Split across card and memory (llama.cpp))" and
      shows it as Installed once the download is done.
- [ ] Under Compare Models, choose Qwen 4 and press Compare with (the model in use). The llama.cpp server starts and stops,
      and the result line gives both pass counts.
- [ ] Compare Models: tick Qwen 4 and Qwen 3.5 (Usual settings), press Compare Models. Qwen 4
      is not skipped as "spills to CPU", and Last results shows both models.
- [ ] (2026-12-14 fix) Do the Compare Models step above with VS Code and a browser left open. Qwen 4 can
      be ticked and runs; it is not refused for free memory and no download is offered for it. Write how
      long its 40 texts took, and whether the PC stayed usable during the run.

- [ ] Pick the same 100 texts in German and Japanese. Translate with qwen3.5:9b, then with
      `qwen4-35b-a3b@llama.cpp` (Redo on those texts).
- [ ] Compare the Review counts (held back, placeholder errors, runaways) and read 20 of each.
- [ ] Write which is better and by how much. This answers whether Qwen4 through llama.cpp should be
      the default on 8 GB cards (decision D7); nothing picks it automatically until then.

## Results

| Check | Value |
|---|---|
| llama.cpp build | |
| Drive kind of the llama.cpp folder | |
| Download time | |
| Load time | |
| Texts per minute (default) | |
| Dedicated / shared GPU memory | |
| RAM used | |
| n_cpu_moe used / best working | |
| Speed with moe cache 1024 / 2048 | |
| Quality vs qwen3.5:9b | |
