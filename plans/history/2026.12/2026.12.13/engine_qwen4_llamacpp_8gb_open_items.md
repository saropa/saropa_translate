# Qwen4-35B-A3B on 8 GB cards through llama.cpp: open items

Status: Closed. See "Closing (2026-12-13)" at the end.
already be done"). Check each item against main before working on it.

## Done (2026-12-14)

- Items 1 and 4 (the PC measurements: load time, speed, memory, fit constants, `n_cpu_moe`, `--moe-cache-mib`) are
  now automatic steps of the install: `llamacpp download` runs `hub.engines.install_checks.run_llamacpp` when the files
  are complete, and Setup > Engine > Model checks shows the result card with Check This Model to run it again.
  Tests: `scripts/.shared/hub/tests/test_install_checks.py`, `extension/test/unit/engines.checks.test.ts`.
- First result arrives on the first install run (not an owner chore).
- Item 3 (default on 8 GB cards, D7) stays the owner's ruling and a plain note; it waits on the quality comparison in
  Compare Models.

## Background

On 2026-12-05 the owner pasted a guide on running Qwen4-35B-A3B on an 8 GB card with llama.cpp hybrid
offload. Plan: `plans/history/2026.12/2026.12.13/qwen4_llamacpp_8gb.md` (it lists the guide's claims, which were checked and
corrected). Merged so far:

- PR #1: runner core (`hub/engines/llamacpp/`, `hub/engines/route.py`, model id `qwen4-35b-a3b@llama.cpp`).
- PR #2: `translate.py llamacpp status|install|download`.
- PR #3: the Engine page llama.cpp card and the PC checks file `bugs/human/QWEN4_LLAMACPP_8GB_PC_CHECKS.md`.
- PR #4: install reads `/releases?per_page=20` (llama.cpp's numbered builds are pre-releases, so
  `/releases/latest` is v0.7.0 with no Windows files); Compare Models contestant Q4
  (`bench/llamacpp_client.py`); Try a Model and Use as Default for the llama.cpp model.

## Open

1. **PC checks not run.** Plan task 4 (LOCAL). `bugs/human/QWEN4_LLAMACPP_8GB_PC_CHECKS.md` covers the
   install, the download and resume, the first load, speed, memory, the fit constants, `--moe-cache-mib`,
   Try a Model, a Compare Models run and quality against qwen3.5:9b. No result is recorded yet.
2. **The checks file is out of date.** It names the model folder under the hub's llama.cpp folder and the
   setting `engine.llamacpp_folder`. b288b2e moved the files into `saropa-llamacpp` inside Ollama's model
   folder, added Choose Folder, and took setting names off the card. Update the steps before the owner
   runs them.
3. **Default on 8 GB cards (decision D7).** Nothing picks the llama.cpp model automatically. The decision
   waits on item 1's quality comparison and then needs the owner's ruling.
4. **Fit constants unmeasured.** Desktop 1.0 GB, compute 1.5 GB, system reserve 4.0 GB and live margin
   0.3 GB are estimates from one published run (`hub/engines/llamacpp/fit.py`). Item 1 measures them.
5. **Guide claims still unverified.** `--moe-cache-mib auto` (the hub passes a number only, off by
   default) and "Ollama counts the n-gram table as card memory". Neither is relied on.

## May already be done

These commits on main after 2026-12-05 touch the same areas. They may close or change items above:

- 8755e40: reads the newer llama.cpp version line, so an install is recognized.
- 227b523: the size choice fits free memory; `llamacpp quant --set/--default`; refusals name apps and a
  smaller size.
- b288b2e, 74c740f, 10c1f10: the model files and llama.cpp folder placement and hardening.
- a29a863: one Engine card for both ways to run Qwen4 (Ollama and llama.cpp).
- 7ddb8e9: Compare Models sizes need from measured loads and never skips silently.

## Not part of this report

The cloud (Linux) test run still fails path and drive tests in 8 hub files and some extension screens.
They fail on main without this work.

---

## Closing (2026-12-13)

Closed 2026-12-13.

- Item 2 fixed here: `bugs/human/QWEN4_LLAMACPP_8GB_PC_CHECKS.md` now names the `saropa-llamacpp` folder inside Ollama's model folder, the Choose Folder button and the `translate.py settings set engine....` commands.
- Items 1, 3 and 4 are steps of that PC checks file (sections 4-7 and Results); the D7 default waits on its quality comparison.
- Item 5: `--moe-cache-mib` is section 6 of the checks file; the n-gram claim is not relied on by any code, so it is dropped.
- The "may already be done" commits are on main; the checks file is written against main.
