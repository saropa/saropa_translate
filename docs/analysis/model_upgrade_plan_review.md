# Response to the handover "Engine Decoupling (llama.cpp-First) and Late-2026 Model Stack Migration"

- **Date:** 2026-12-20
- **Plan reviewed:** `bugs/model_upgrade_fix.md`
- **Method:** the repository code and requirement documents were read, and outside claims were checked against public pages. Nothing was run: no tests, no model, no download. Code findings are from reading, not from execution.
- Code paths are under `scripts/.shared/hub/` unless written otherwise.

## 1. Verdict

Not accepted as written. The direction (run `@llama.cpp` models without depending on Ollama, and test dedicated translation models on the 8 GB card) is sound. The plan is not safe to execute because:

1. It describes the current code wrongly in places that change the work: several "fixes" already exist, and one stated restriction does not.
2. It contains outside facts that are wrong, two of which would send the implementer to the wrong build number and the wrong prompt format.
3. It leaves out most of the work needed to run a dense model.
4. Parts of it override standing owner rulings without saying so.

## 2. Corrections: the current code

| Plan says | What the code does |
|---|---|
| `make-default` refuses non-Ollama models and the restriction must be lifted (Seam 3) | It does not refuse `@llama.cpp` tags. The refusal fires only when the model registry lists the tag (`cli/engines.py:772`). A llama.cpp id is not found (`models/model_registry.py:62-73`), so it is stored as `local:<tag>` with license tier `unclear`, and `models/model_pick.py:139-153` hands it to the Ollama-only picker. `docs/CLI_REFERENCE.md:371` says it is refused. This is a defect, the reverse of the plan's statement. |
| Qwen 4 needs `presence_penalty: 0.0`, no `reasoning_effort`, thinking off, an explicit port and `-ot` | `presence_penalty` and `reasoning_effort` are never sent. `enable_thinking` is false (`engines/llamacpp/backend.py:455`). Host `127.0.0.1` and port `11480` are passed (`launch.py:47`, `server.py:36`). `-ot <ngram>=CPU` is passed (`launch.py:43-45`). Only a `min_build` change and `--cache-ram` would be new. |
| `--load-mode mmap` must be added | Deliberately not passed, because mmap is the default (`launch.py:25-27`). |
| `min_build` is `server.min_build` | It is a per-model field in `models/llamacpp_models.json:12`. |
| `llamacpp` is a single-model sidecar | Partly true. The registry already takes a list (`engines/llamacpp/catalog.py:80-98`) holding one entry. `--model` already exists on `status`, `download` and `quant` (`cli/llamacpp.py:87-93`), and `check-model` already routes `@llama.cpp` tags. The hard-coded default is `cli/llamacpp.py:76`. |
| `engines status` must be made to succeed without Ollama | It already does (`cli/engines.py:538-552`, `engines/upgrade.py:452-474`). llama.cpp is not listed in `engines[]`; that part of the plan stands (`engines/commands.py:214-222`). |
| A locale-to-language-name table must be built | `prompts/languages.py` already holds English and Chinese names. |
| `<think>` blocks can reach the catalogs | The hub rejects them as control tokens (`validate/leaks.py:36`), and the old pipeline strips them (`scripts/.shared/i18n/qwen_engine.py:1421-1423`). |
| Shared GPU memory should raise attention above about 100-150 MB | The check exists with a 256 MiB limit and a fix line (`engines/install_checks.py:69,628-631`). Changing the limit needs a measurement that justifies it. |
| Cap `-c` to 4096 or 8192 | `-c` is `max(run num_ctx, 8192)` (`backend.py:52,315`). A 4096 cap contradicts the floor. |
| `old-strings` follows a per-model `replaces` chain | It builds `family:*` globs from family generations (`cli/engines.py:866-873`). |
| Llama processes can be orphaned on cancel | Cancel already kills the process tree, and stop runs in `finally`. The remaining gap is a hard crash of Python: there is no Windows job object, and the next start refuses with `PortBusy`. |

## 3. Corrections: outside facts

| Plan says | Checked |
|---|---|
| `min_build` 13368 provides `--moe-cache-fit` | Wrong. The flag merged on Dec 17, after v1.2.0 (b13368). It needs **b13435 or newer**. |
| Regression #33369 (b12818-b12867) stranded weights on CPU | It is a **Vulkan** problem, fixed by b13035. It gives no reason to bump a CUDA build. |
| Index-Translate takes a system role | Wrong. Its card sends **one user message, no system message**. |
| Index-Translate takes English language names | Its card template is in Chinese and uses **Chinese names**. No English template is given. |
| Ungarbled-v2 is an `lm_head` patch of the same size as the base build | It changes 251 tensors through merged LoRAs, and ships only UD-Q4_K_XL (36.49 GiB), UD-Q6_K and Q8_0. There is **no UD-IQ4_XS**, so the plan's comparison on the 32 GB PC does not work as described. |
| The German 25% to 70% and Japanese 13.8x leak figures describe v2 | They are on the **v1** card. The v2 card gives different base figures and no penalty 1.5 figures. |
| The 1.5 presence penalty is Unsloth's advice | It is also Qwen's own non-thinking default. |
| Gemma 4 trails Hy-MT3-7B by about 10 points | The paper has no 12B row. 31B trails by 10.25 and 26B-A4B by 15.3. |
| Qwen 4 is about 56.4B total on disk | 56.4B is a parameter count, not a disk size. |
| Strata is tailored to the 125B pack and targets 12 GB or more | Its page also lists Qwen4-35B packs and a 6 GiB minimum card. |

**Confirmed:** the Hy-MT3 (1.8B, 7B, 30B-A3B) and Index-Translate-9B repositories, file sizes and Apache 2.0 licenses; Hebrew support; the paper scores; Hy-MT3's single-user-turn prompt and sampling values; Index-Translate's temperature 0 with thinking off; the llama.cpp default port change to 9931; Qwen 4's `reasoning_effort` values. Hy-MT3 is plain Apache 2.0 with no territory exclusion (7B license file read).

**Not found or not checked:** `basalt#1747`; the 40-45% MTP acceptance figure; the long reasoning loops and doubled verbosity; the VRAM and sysmem-fallback estimates in section 6; the cloud and cluster model list. Treat these as unverified and do not build on them.

**A caution on scores:** every score is a vendor figure. The Index-Translate figure in the paper is Tencent's measurement of a competitor. None of them says which model is better on Saropa's strings.

## 4. Response by section

### Section 1: architecture

- **Accept:** `@llama.cpp` models should work on a PC without Ollama, and Ollama stays supported.
- **Change:** "promote llama.cpp to primary engine" is a result, not a step. It follows from a measured comparison. The automatic pick is already ruled (newest family with a fit, largest version that fits; 8 GB gives `qwen3.5:9b`), so any llama.cpp preference must fit inside that rule.

### Section 2: engine triage

Accept keeping the managed llama.cpp runner and adding no other runtime. Nothing here needs code.

### Section 3: models

- **Round 1** rules that only Index-Translate-9B is downloaded (R6, D11). Adding Hy-MT3-7B is the one addition worth asking the owner for. Hy-MT3-1.8B and 30B-A3B wait.
- **Index-Translate-9B and Hy-MT2** are already in the registry and the Compare Models bench, with single-user-turn adapters in `scripts/.shared/bench/adapters/`. Start from those.
- **30B MoE as heavy reviewer:** the reviewer setting is off by default (D16), and the standing plan says no MoE until about 18 GB of RAM is free.
- **PLaMo preset and the third-party Ungarbled repository:** not requested. Leave out unless the owner asks.

### Section 4: Qwen 4

- Drop the flag "fixes" that already exist.
- Keep `min_build` at 12973 unless a named feature needs more. If `--moe-cache-fit` is adopted, require b13435. It also needs a setting and a trial: the current check trials `--moe-cache-mib` only.
- `--cache-ram 0` is a reasonable addition on a 32 GB PC.
- The PC checks in `bugs/human/QWEN4_LLAMACPP_8GB_PC_CHECKS.md` sections 4-6 already run inside `llamacpp download`. A launch change must therefore land **before the download**, not "before sections 4-7". A build bump also changes that file's section 2 and `tests/test_llamacpp.py`.

### Section 5: code seams

The plan's scope is too small. Running a dense model needs all of this:

1. **Registry schema:** `catalog.py:83-86` requires `expert_layers`, `ngram_tensor`, `backbone_gb`, `ngram_gb` and `non_expert_gb`.
2. **Launch:** `-ot` and `--n-cpu-moe` are always passed.
3. **Fit:** `fit.py:80-99` handles only the expert split.
4. **Install checks:** the 1024/2048 MiB cache trials always run (`install_checks.py:579-582`).
5. **File matching:** `files.py` expects `-<quant>.gguf`. The Index file is `Index-Translate-9B.Q4_K_M.gguf`, so it would never be found.
6. **Prompts:** the hub builds a system plus a user message with no per-model adapter. Batch and structured JSON behavior for translation-only models has to be decided.
7. **Upgrade and Go back:** `upgrade.py:323-386` knows only Ollama. A llama.cpp default shows "not installed", and Go back fails when the previous model is llama.cpp.
8. **Old strings:** a llama.cpp default has no family in the registry, so nothing is counted.
9. **Old pipeline:** `qwen_engine` reads the same picker and can be handed a llama.cpp id.
10. **Extension:** the llama.cpp card assumes one model. The plan writes both `models?: CliLlama[]` and `CliLlamaModel[]`; pick one.

The proposed `MODEL_PROFILES` block also needs the two Index-Translate corrections from section 3 of this response.

### Section 6: gotchas

- **R40:** `llamacpp status` does run `llama-server --version`. The rule is "start no server", not "start no llama-server".
- Keep the consent gate, no hard-coded paths, and the foreign-folder protection. These are correct.
- The port, shared memory, context and cleanup items are covered in section 2 of this response.

### Section 7: tests

- **Python sample:** `build_chat_payload` does not exist. The equivalent is `LlamaCppBackend.body(ModelCall)` (`backend.py:447`). The assertion `presence_penalty == 0.0` fails because the key is absent by design.
- **TypeScript sample:** tests live in `extension/test/unit/`, so the import path is wrong. The `as unknown as CheckContext` cast removes parameter typing, which strict mode should reject (not compiled). Its assertions look satisfiable by today's code, so it does not drive the change.
- **Checklist 7.3:** running the whole Python suite and `npm test` breaks the focused-tests rule. Run only the test files for the files touched.

### Missing from the plan

- `docs/UI_STYLE_GUIDE.md`, and the rule that every warning carries its fix.
- The CHANGELOG entry.
- Native reviewers, which D13 pairs with the blind judge.

## 5. Proposed sequence instead

1. **Fix the defect:** `make-default` refuses `@llama.cpp` tags, matching `docs/CLI_REFERENCE.md`, with one focused test.
2. **Owner ruling:** whether Hy-MT3-7B joins round 1.
3. **Run round 1** on the existing bench adapters, on the owner's "run it", with Hebrew, German and Japanese. No hub changes are needed to learn which model wins.
4. **Only if a llama.cpp model wins:** build dense support (the ten items above), then allow it in `make-default` and Go back.
5. **Separately:** Qwen 4 with `--cache-ram 0`, then the D7 test on the current launch arguments.

The point of this order: the large change is made only after a measurement shows it is worth making.

## 6. Questions for the plan's author

1. What is the source for Index-Translate accepting a system role and English language names? Its card shows neither.
2. Which feature requires b13368, given that `--moe-cache-fit` needs b13435 and #33369 is Vulkan only?
3. How was Ungarbled-v2 meant to run on 32 GB, with no quant under 36.49 GiB?
4. What measured problem justifies lowering the shared GPU memory limit from 256 MiB?
