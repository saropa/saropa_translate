# Compare Models, defaults, Qwen 4, models added, ratings: analysis of round 1

- **Date:** 2026-12-20. Read-only analysis: no code changed, no model run, no pull, no install.
- **Basis:** `docs/analysis/round1_results_2026-12-20.md`, run folder `d:\tmp\saropa_round1_bench\full_ABH` (read only), `d:\tmp\saropa_round1_result_20261220_142122.txt`, `bugs/model_upgrade_fix.md`, `docs/OWNER_REQUIREMENTS.md` (R6, R21, R24, D7, D11, D13, E1 in `plans/PLAN_translation_hub.md`), `docs/UI_STYLE_GUIDE.md`.
- **Method note:** figures marked "recomputed" were counted here from `results.jsonl` and `bench/sets/round1.jsonl` (read only). Anything not checked is marked **unverified**. Code paths are under `scripts/.shared/` unless written otherwise.

## Summary

1. Compare Models needs changes. The biggest: the judging path is a hand-filled CSV of 4,011 rows, no judge exists, and the 5.7 gate cannot be passed by the current default. 12 defects below, smallest first.
2. No default change is justified. The picker takes no quality input, and nothing feeds bench results into the registry without a click.
3. Qwen 4: the install checks ran once (2026-12-14), two small hard-check comparisons exist (German, 40 texts), no quality judgment exists, and the model file is not on the PC now.
4. Hy-MT3-1.8B and 30B-A3B: absent by owner ruling. Gemma 4 judge: an omission (D13 never named the judge). TranslateGemma and Qwen 4 variants: see section 4.
5. A translation rating of n/10 cannot be computed from round 1: every model shows "not tested". Hard checks alone give 8.9 to 9.9 and say nothing about translation quality.

---

## 1. Compare Models tool

### 1.1 Path from a run to blind judgments and a verdict

| Step | What exists | Evidence |
|---|---|---|
| Run | `bench_run`, or Compare in the extension | `commands/cmd_bench_run.py` |
| Make `judgments.csv` | The button **Make Judging Sheets** runs `bench_blind_export --in <run> --out <run>_blind` | `extension/src/screens/tabs/benchmark.ts:821`, `extension/src/checks/kinds/bench.ts:229-231` |
| Fill `verdict` (W, A or G) | **A person edits the CSV by hand.** No screen, no command and no code does it. The tab says "Judging sheets are ready. Fill them in, then write the report." | `dashboard/strings/benchmark.en.json:13`, `bench/blind.py:22-29` (columns `verdict`, `reason` left blank) |
| Read it | **Write Report** passes `--judgments` when the file exists | `benchmark.ts:805-810` |
| Verdict | `bench_report` verdict per candidate and the E1 decision rule | `bench/report.py:153-198` (`_verdict`), `report.py:301-318` (decision rule) |

The judge is not chosen: D13 says "The judge model and the reviewers are not yet named" (`plans/PLAN_translation_hub.md:1187`). No judge adapter, prompt or command exists (`grep` of `bench/` for a judge runner finds none; **unverified** beyond that search).

**Defect 1 (blocks everything).** The export is every system, not the one chosen per candidate. `blind.export` labels all `(candidate, mode, output)` systems and writes every final answer (`bench/blind.py:59-90`). For this run that is 1,161 (A) + 1,425 (B) + 1,425 (H) = **4,011 items** (recomputed from the systems table: 501 + 5x132, 501 + 7x132, 501 + 7x132). The native sheets are 20 rows per language (`NATIVE_PER_LOCALE`), the model-judge sheet has no sampling. Identical translations from different systems are separate items and can get different verdicts.

### 1.2 Does the report show the system chosen per candidate?

- The pass/fail section and the extension table use one system per candidate, the "full combo" (`report.py:full_set_systems`, `json_view` mode string `native/plain/B`). So the chosen system is shown, labeled by mode.
- It is **not chosen from evidence.** The combo is `--full-combo` or the adapter's `default_mode` with `plain` (`cmd_bench_run.py:161-164`). Round 1 ran A raw/plain, B native/plain, H native/plain (`run_meta.json` `full_combo`). No code picks the best mode from the matrix.
- The first Markdown table (`## Hard checks per system`) lists all 21 systems on **different row sets** (501-row full set, 132-row placeholder/markup subset). Percentages in one column are not comparable across those rows. The report prints the row count but no warning.
- `docs/analysis/round1_results_2026-12-20.md` repeats the mix: its "Per language, all modes combined" table counts 387 answers for A and 475 for B and H, because A's raw/plain matrix rows merge into its 501-row system and B's and H's do not (387 = 1161/3, 475 = 1425/3). The result file's per-language table (`saropa_round1_result_20261220_142122.txt:6403-6413`) has the same flaw.

Recomputed, per-language rates for the full-set system of each candidate only (the numbers `quality.v1.json` holds; 167 rows each):

| | de | he | ja | all (501) |
|---|---|---|---|---|
| A raw/plain | 4 (2.4%) | 11 (6.6%) | 6 (3.6%) | 21 (4.2%) |
| B native/plain | 5 (3.0%) | 12 (7.2%) | 5 (3.0%) | 22 (4.4%) |
| H native/plain | 2 (1.2%) | 19 (11.4%) | 4 (2.4%) | 25 (5.0%) |

German and Japanese separate nothing. Hebrew is where H is worse; its 19 Hebrew failures include 15 ICU breaks (A 4, B 8).

### 1.3 num_ctx

- H ran at 8192, A and B at 2048. The cause is code: `HyMt3Adapter.min_num_ctx = 8192` (`bench/adapters/hy_mt3.py:39,49`), "Card: max_context 8192".
- Justification: the only one is a comment quoting the model card. A card's `max_context` is a ceiling, not a requirement, so the comment does not justify raising H to 4x the window. Whether H works at 2048 is **unverified** (never run).
- Visibility: the report header prints one `num_ctx 2048` for the run (`report.py:220`). `loads.jsonl` records H at `num_ctx 8192, context_length 8192`, but the Markdown memory table has no num_ctx column (`report.py:255-258`). So the report states 2048 for all three while H ran at 8192. The comparison of peak VRAM and spare memory (H 1345 MiB spare, A 691) is therefore not like for like; H still has the most spare memory despite the larger window.

### 1.4 Plan 5.7 thresholds against a baseline of 4.2%

- Gate: at most 0.5% hard failures after one retry, zero ICU breaks, zero leaks (`report.py:THRESHOLDS`). At n = 501, 0.5% is 2.5 rows. Baseline A has 21 (8.4x the limit).
- A model whose true failure rate is 1% passes this gate only about 12% of the time (Poisson, mean 5.01, P(X<=2) = 0.124, recomputed). The gate is a test for a near-perfect model on a set that was built to be hard.
- The set is adversarial by design (`round1.jsonl`, 167 rows: 40 first_run, 30 placeholder_dense, 25 icu, 20 short_label, 18 golden rejects, 14 markup, 10 brand, 10 long). Recomputed split, all three languages, each candidate's own system:

| | plain-prose rows (first_run, short_label, long): 210 | adversarial rows (placeholder_dense, icu, golden, brand, markup): 291 |
|---|---|---|
| A | 4 (1.9%) | 17 (5.8%) |
| B | 4 (1.9%) | 18 (6.2%) |
| H | 2 (1.0%) | 23 (7.9%) |

- Paired, the same rows: A and B fail on almost disjoint rows (A only 18, B only 19, both 3); A and H: 15, 19, both 6. The difference between candidates is inside noise at this n.
- One retry is not what production does. The hub ladder has retry-with-defect, alternate mode, a split and then park (`hub/translate/ladder.py:1-12`); the bench scores two attempts. Bench failure rates therefore overstate the rate of strings that end parked. How much is **unverified**.
- 5.7 also asks for a median at most 3 s; all three are about 0.4 s (not binding).

Proposed change (owner decides, section 6): keep zero prompt leaks and the GPU fit rules; replace the absolute hard-failure and ICU gates with (a) a paired comparison against A on the same rows (McNemar, report the counts only) and (b) the absolute figure reported on the plain-prose subset, with the adversarial subset reported apart. Zero ICU breaks stays only as a per-category line (below).

### 1.5 Hebrew plural categories against CLDR

- Code: `required()` in `hub/validate/cldr_plurals.py:596-618` takes the locale's categories, drops optional ones, and drops any category whose integers are fully covered by explicit `=N` selectors. `he` cardinal is `one two other` (`cldr_plurals.py:106`), with `one` = {1} and `two` = {2} covered (`:232`). The Flutter rule is the same (`:435`). The table cites CLDR 49 `plurals.xml` (`:3-5`).
- Owner's list is "one, two, many, other". That is Hebrew before CLDR 42, which dropped `many` for `he`; CLDR 42 or later (the table's CLDR 49) gives one, two, other. That statement is from general knowledge, not from a CLDR file on this PC (the file is not committed; the module says CLDR 49 itself is not on the PC), so it is **unverified here**. Consistent with it: package:intl's Hebrew rule in the code returns only one, two, other.
- So the check is right for the CLDR the project targets, and `many` is never required. Consequence if the owner's runtime ICU is CLDR 41 or older (Windows `icu.dll` 68.2 is CLDR 38.1, per the module's own note): `many` would exist there. The module does not record the CLDR release for `he` against that runtime; **unverified**.
- What the data shows (recomputed from `results.jsonl`, final answers): every `icu_category_missing` in Hebrew is "he needs ['two']". A: 4 Hebrew ICU rows, B: 8, H: 15, of 22 ICU rows per language in the full phase. So all three models leave out the dual form, even though the prompt lists the needed forms (`adapters/base.py:259-300`, `icu_instructions`). The `two` finding is the same cause in all three, and it is the dominant Hebrew finding.
- Severity: the check marks a missing needed form HARD (owner ruling quoted at `bench/checks.py:281-287`). ICU shows the `other` text for a count of 2 when `two` is absent, so the string still displays; the harm is Hebrew dual agreement. Whether that justifies a hard failure is the owner's call (section 6). The report folds `icu_category_missing` into "ICU breaks" (`report.py:ICU_IDS`) next to parse and skeleton breaks, so a plural-form omission and a broken message count the same. Defect 6 below.

### 1.6 Repaired whitespace

- The report has a "Repaired whitespace" section (`report.py:251-254`, counted at `:119`) and the repair exists (`hub/validate/edge_repair.py`, called at `bench/runner.py:522`).
- **Round 1 predates it.** The repair commit is `66374637` at 5:34 PM; the run's last write is 3:26 PM (results.jsonl mtime 15:26:52). `results.jsonl` contains 0 `output_repaired` findings (recomputed).
- Effect on this data: H structured fails 34 to 39% mostly on `edge_whitespace` (`report.md`: H/native/structured 36 of 51 failures). A sample row: English trailing whitespace `''`, model returned `' '` (he, H raw structured). That is exactly what the repair restores. So the H structured numbers in the round-1 write-up measure the harness without the repair. After the repair they may drop; **unverified**.
- `bench_rescore` cannot recover it: it re-validates stored text and "Nothing is repaired" (`bench/rescore.py:20-22`). Hard failures whose only findings are edge or newline (the repairable kinds): A 3, B 6, H 5 of the plain full-set rows (recomputed); the structured H rows are not in that count.
- Surfaced? Only as a count section in the Markdown, and only when non-zero. It is not in `bench-report.v1` JSON (`json_view`) and so not in the extension; the user cannot see it.

### 1.7 Results say what to do

The tab has next-action strings for the unjudged case (`benchmark.next.sheets`, `benchmark.next.fill`) and the failure case: `benchmark.quality.fail_next` = "Compare another model before using this one" (`dashboard/strings/benchmark.en.json`). In round 1 every candidate, the one already in use included, is "Not passed". The text then tells the user to compare another model before using the model they are using. It names no fix that works. Also not shown: which check failed per language (the reasons list exists: `benchmark.reason.*`, but there is no per-language line), that the gate failed the baseline too, and the num_ctx difference.

### 1.8 Defects and proposed changes, smallest first

| # | Defect | Evidence | Change |
|---|---|---|---|
| 1 | Memory table has no `num_ctx` column; header says one window for all | `report.py:220`, `loads.jsonl` | Add num_ctx per candidate to the table and to `bench-report.v1` |
| 2 | num_ctx floor 8192 for H justified only by a card ceiling | `hy_mt3.py:39` | Record the reason in the report; run H at 2048 once to check (needs "run it") |
| 3 | "Repaired whitespace" absent from JSON and extension | `report.py:json_view` | Add `repaired` per model to the JSON; show beside the failure rate |
| 4 | Per-language table in the write-up mixes modes and row sets | result txt `:6403`, round1 doc | Print per-language rows for each candidate's chosen system only; add the row set to every table title |
| 5 | First Markdown table mixes 501-row and 132-row systems | `report.py:234` | Split into "chosen system, full set" and "placeholder and markup subset" tables |
| 6 | Plural-form omission counted as an ICU break with parse and skeleton breaks | `report.py:ICU_IDS` | Count `icu_category_missing` as its own column, with the missing forms named |
| 7 | "Compare another model" shown when the gate also fails the model in use | `benchmark.quality.fail_next` | Say "No model passed; the one in use failed too" and name the failing checks per language |
| 8 | Round-1 data predates the repair; rescore does not repair | `rescore.py:20`, commit `66374637` | Apply `repair_output` in `bench_rescore` so stored answers are re-scored without a run |
| 9 | Chosen system per candidate is a preset, not evidence | `cmd_bench_run.py:161` | Pick per candidate the mode with the lowest failure rate on the matrix, and say when the gap is within noise |
| 10 | Blind export is 4,011 rows, unsampled, duplicates judged twice | `blind.py:59` | Export only the chosen system per candidate, deduplicate identical translations per row, sample per language |
| 11 | Gate thresholds unreachable by the baseline; no paired comparison | `report.py:THRESHOLDS` | Section 1.4 |
| 12 | No judge, no in-tool judging: the CSV is filled by hand | D13 | Name the judge (section 6), add a judge command; or a UI table for verdicts |

Smallest first: 1, 2, 3, 6, 7, 4, 5, 8, 9, 10, 11, 12.

---

## 2. Default models

- The automatic pick is `model_choice.best`: the newest family generation with a version that fits the card, then the largest fitting version. It states "No quality ranking and no special cases" (`hub/models/model_choice.py:5`). `model_pick.py` order: pin, stored selection, card rule, no-card default (`:1-20`).
- Quality is never an input to the pick. The D7 text "derived from the registry and measured Q1 quality" (`plans/PLAN_translation_hub.md:1181`) overstates the code: only the family chain and `vram_need_gb` are read (`model_choice.py:candidates`).
- What the picker can use from this run: `vram_need_gb` per version. `loaded_sizes.json` stores measured loaded sizes, but only for `qwen3.5:9b` and `translategemma:4b` (`%LOCALAPPDATA%\saropa-translate\engines\loaded_sizes.json`); the round-1 Ollama loads of B and H are not there (the file's mtime is from 2026-12-14). Index-Translate's registry entry still reads "1,276 MiB spare"; round 1 measured 1,006 MiB. Hy-MT3-7B has `fits_gpu: None` though round 1 measured it fitting with 1,345 MiB spare. These registry fields are written by hand.
- Bench to registry: not automatic. `bench_report` writes `quality.v1.json` next to the report (`report.py:write_quality`). Importing it is `translate.py models quality-import` or the button **Show Scores on Engine** (`benchmark.ts:839`), a click that also changes the tracked `model_quality.json`; the module says "the owner approves each import commit" (`model_quality.py:7-9`). Round 1 is not imported: `model_quality.json` holds 63 records, none with a round-1 test id.
- Even after import, the Engine row shows the headline only from `good_rate` or `wrong_rate` (`model_quality.py:_headline`, `HEADLINE_METRICS`). Hard-check-only records give status "measured" with no headline. The row reads `broken_rate` (`engines.ts:593`), so the hard-check rate would show; good and wrong would show "not tested".
- Justified default change: **none.** Round 1 holds hard checks only. D7 and E1 require passing every criterion and 30% fewer W rows than A, which needs blind judgments (E1 decision rule, plan lines 50-55); the report prints "Not decided: A and B both need blind judgments." All three fail the gate including A, so the replacement rule cannot fire either way. The default stays `qwen3.5:9b`.
- Only measured quality of qwen3.5:9b today: test Q1 (2026-11-29), judge Claude Opus 5.5, **not blind, not native**: good 104 of 160, wrong 9 of 160 (`model_quality.json`).

---

## 3. Qwen 4 (Qwen4-35B-A3B)

### Where it stands in the repo

- Registered twice: `qwen4` in `model_registry.json` with Ollama tag `qwen4:35b-a3b` (fits "no size fits an 8 GB card (estimate)"), and `qwen4-35b-a3b@llama.cpp` in `llamacpp_models.json` (five quants, UD-IQ4_XS 32.04 GB down to UD-IQ1_S 21.27 GB; build at least b12973).
- Compare Models contestant `Q4` ("Qwen 4"), a Qwen chat prompt, thinking off, split across card and memory (`bench/adapters/__init__.py`, `extension/src/checks/kinds/bench.ts:58`).
- `engines make-default qwen4-35b-a3b@llama.cpp` is refused (commit `1185cec7`; `bugs/model_upgrade_fix.md` step 1 done), and the dense/llama.cpp seams are held until a llama.cpp model wins (step 4 gated).
- `bugs/human/QWEN4_LLAMACPP_8GB_PC_CHECKS.md`: the install checks were automated (done); its sections 1-7 boxes are all unticked and its Results table is blank. The file was not updated from the card.

### On this PC (read only)

| Item | State | Evidence |
|---|---|---|
| llama.cpp program | Installed: `F:\Ollama\saropa-llamacpp\bin\llama-server.exe` and CUDA DLLs | directory listing; `engines\llamacpp_program.json` |
| Model folder | **Empty.** `F:\Ollama\saropa-llamacpp\models\unsloth__Qwen4-35B-A3B-GGUF` has no files; its mtime is 2026-12-19 9:01 PM. No `.gguf` or `.part` file under F:, no `qwen4` path | listing |
| Who removed the files | **Unverified** (no log read for it) | |
| What was downloaded before | `UD-IQ2_XXS`, two parts, 23.40 GB: `loads.jsonl` of the 12-11 and 12-14 runs name `Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf:23396782368` | `%LOCALAPPDATA%\saropa-translate\benchmarks\` |
| Setting now | `engine.llamacpp_quant`: last set to `UD-IQ1_S` (2026-12-14, 10:21 PM local); `engine.model` was set to Qwen 4 then cleared (12-14 9:12 PM and 10:08 PM local) | `settings\history.jsonl`, `settings\shared.json` |
| Install checks | **Ran once**, 2026-12-14 9:47 PM, state `ok`: loaded in 9 s; card 6.6 GB of 8.0 GB used, 1.4 GB free; system memory 6.7 GB; shared graphics memory none; 24 layers in system memory; **39.5 texts a minute**; with 20 layers 42.6; expert cache 1024 MiB 69.9; 2048 MiB **79.7** texts a minute. Oddity: the speed line reads "(0 tokens a second)" | `engines\install_checks.json` |
| Quant the check used | **Unverified.** The quant setting was unset at that time (cleared 2026-12-14 8:42 AM local, set again 10:21 PM), so the card-fit default applied | `settings\history.jsonl` |
| Compare runs (hard checks only) | 2026-12-05: Q4 skipped (not downloaded). 12-06: skipped (needs 18.3 GB free memory, 6.0 GB free). 12-09: no results. 12-11 and 12-14: German, 40 texts, Q4 UD-IQ2_XXS: **0 of 40 failed**, median 1.17 s (12-11) and 1.57 s (12-14), against A 0.44 s. 12-14: peak card 6,619 MiB, spare 1,573 MiB | `benchmarks\*\results.jsonl`, `loads.jsonl` (recomputed) |
| Set of those runs | sha `3d9a39f6...`, **not** the round-1 set (`6dee7e76...`); the two are not comparable with `full_ABH` | `run_meta.json` |
| Quality | **None.** No blind judgment, no judge, no native review. Registry quality strings are third-party and unverified ("95.2 percent of BF16", `llamacpp_models.json`) | |

### Measured, not measured, blockers

- **Measured on this PC:** it loads and runs on the 8 GB card at the IQ2_XXS size; speed 39.5 to 79.7 texts a minute (install checks, whose test is not the bench's, so a comparison with A's 134 to 145 strings a minute from the timing table is **unverified**); German 40 texts with no hard failure.
- **Not measured:** quality in any language; Hebrew and Japanese at all; any size above IQ2_XXS; the round-1 set; the speed against the same texts as A; the `--cache-ram 0` effect (flag added, test open per `bugs/model_upgrade_fix.md` step 5).
- **Blocks "runs adequately":** (1) the GGUF is not on disk, (2) no quality verdict (needs judgments, D13, judge unnamed), (3) D7 test not run, (4) even a win cannot become the default: `make-default` refuses `@llama.cpp` and the dense seams are gated.
- I do not claim it works or fails. The only evidence is above.

### Owner step still needed

1. Read-only status (no download):
   `D:\Tools\Python\Python314\python.exe d:\src\saropa_translate\scripts\translate.py llamacpp status --format text`
2. Download (23.4 GB, the owner's go-ahead for this download): the extension button **Download** on Setup > Engine, or
   `$env:SAROPA_TRANSLATE_OWNER_GO='run-it'; D:\Tools\Python\Python314\python.exe d:\src\saropa_translate\scripts\translate.py llamacpp download --model qwen4-35b-a3b@llama.cpp --quant UD-IQ2_XXS`
   (the `--quant` and `--model` options are from `hub/cli/llamacpp.py:90-95`; running it is unverified). The download chains the install checks.
3. The round-1 comparison with Qwen 4 on the round-1 set (the owner's "run it", typed `--i-said-run-it`, from the owner's terminal): `bench_run --size full --round 1 --candidates A,Q4 --locales he,de,ja --quant Q4=UD-IQ2_XXS --set d:\src\saropa_translate\bench\sets\round1.jsonl --out d:\tmp\saropa_round1_bench\full_AQ4`, preceded by `--dry-run` to inspect it. Both the flag names and the runtime are **unverified** against a live run.
4. Then the blind judgments (section 1) before D7 can be answered.

---

## 4. Models added

### Model registry (`hub/models/model_registry.json`, 13 entries)

index-translate-9b (plan rank 1), qwen3.5 (versions 9b, 4b), hy-mt2-7b (Q4_K_M, Q5_K_M; license conflicting), hy-mt3-7b (Q4_K_M; `fits_gpu` None), translategemma (4b, 12b), qingqiu-mt-9b (no tag), qwen3 (8b, 14b, 4b), qwen2.5 (7b), gemma4 (12b; fits no; license conflicting), qwen3.6 (27b), qwen3.8 (27b), qwen4 (`qwen4:35b-a3b`), nllb-200 (owner ruling: excluded, D4). `watch` list for tags to look for in Ollama: `qwen4:35b-a3b`, `qwen4:9b`, `qwen4:8b`, `qwen4:4b`, `qwen4:14b`.

### Bench candidates (`bench/adapters/__init__.py`, extension list `bench.ts:57-64`)

A qwen3.5:9b (presence_penalty 1.5), A0 (same, presence_penalty 0), B Index-Translate-9B, R qwen3:8b, C Hy-MT2-7B Q4_K_M, C0 (temperature 0), C5 (Q5_K_M), D translategemma:4b, Q4 Qwen4-35B-A3B (llama.cpp), H Hy-MT3-7B Q4_K_M.

### Catalog (engines status `catalog`: every Ollama version of the registry)

Tagged versions: index-translate-9b 1, qwen3.5 2, hy-mt2 2, hy-mt3 1, translategemma 2, qwen3 3, qwen2.5 1, gemma4 1, qwen3.6 1, qwen3.8 1, qwen4 1 (the nllb entry is not Ollama; qingqiu has no tag).

### llama.cpp registry (`hub/models/llamacpp_models.json`)

One model: `qwen4-35b-a3b@llama.cpp`, five quants.

### The plan's models that are absent

| Model | Where it is | By ruling or omission |
|---|---|---|
| Hy-MT3-1.8B | absent everywhere | **Owner ruling.** `bugs/model_upgrade_fix.md`: "Hy-MT3 1.8B and 30B-A3B are left out" |
| Hy-MT3-30B-A3B | absent everywhere | **Owner ruling**, same line |
| TranslateGemma | In the registry (4b, 12b) and bench as D (4b). The 12b has no bench candidate (it does not fit; 5.7 round 2 only) | Present; 12b absence is by plan (does not fit) |
| Gemma 4 judge | `gemma4:12b` is in the registry (does not fit; plan round 2 reviewer). **No judge role, adapter or command** | **Omission.** D13 requires a judge from a different family and says the judge model is not named; nobody ruled on it |
| Qwen 4 variants (9b, 8b, 4b, 14b) | only in the registry `watch` list | **Omission / not available**: the registry watches for the tags; none is registered as a version and the llama.cpp registry has only the 35B-A3B. No owner ruling found (**unverified** that none exists outside the files read) |
| Hy-MT2 in round 1 | present, not in the round-1 download | by D11 |

---

## 5. Translation ratings (n/10) with (i) notes

### 5.1 What already exists

| Piece | Where |
|---|---|
| Measured store, vendor kept apart, "not tested" when empty | `hub/models/model_quality.py` (status `measured`, `vendor-only`, `not tested`; ruling items 1-4 at `:11-21`) |
| Records: good, awkward, wrong, hard_fail_after_retry rates; ICU-break and leak counts; median seconds; each with test id, date, numerator and denominator, domain, judge, source, optional `notes` | `model_quality.py:44-64`; `report.py:quality_records` |
| Headline: newest measured test's all-language good rate, else wrong rate | `model_quality.py:_headline` |
| Engines status: `default.quality`, `default.replacement_quality` (`quality_summary`) | `docs/CLI_REFERENCE.md:52`; `hub/engines/upgrade.py:371` |
| Model row numbers `brokenPct`, `goodPct`, `wrongPct`, `sample`, `testDate`; gray "not tested", never 0 | `extension/src/screens/tabs/engines.ts:205-228,593`; `dashboard/js/screens/tabs/engines.js:482,877`; `dashboard/strings.en.json:256-264` |
| Compare Models results table: Translated wrongly, Good meaning, Texts, Result | `dashboard/strings/benchmark.en.json` (`benchmark.table.*`) |
| R24 rule | Only measured numbers, each with test, date, sample size, domain; vendor labeled "vendor"; no result is "not tested"; the owner's 80% and 70% are illustrative |
| Stored today | Q0 and Q1 (not blind, Opus judge) for qwen3, qwen3.5 (9b, 4b), nllb-200; vendor scores for five models. None for Index-Translate-9B, Hy-MT3-7B, Qwen 4 except vendor figures for Index-Translate (shown as "vendor") |

There is no `n/10`, no per-model note field in the screens, and no per-language note text. The importer accepts a free `notes` per record, but `report.py:quality_records` writes only a one-line candidate note.

### 5.2 Rating computed only from measured data

Two separate figures, never merged into one "translation" number:

1. **Meaning rating (the translation rating).** From blind W/A/G judgments, per language: `10 x (G + 0.5 x A) / judged`, rounded to one decimal. Shown only when at least 40 texts are judged in that language by a named judge from another model family (D13). Overall rating: the mean of the languages that have one, with the language count shown ("3 of 24 languages"). Each carries test id, date, sample size, domain, judge (R24). Blind win rate against A (the E1 comparison: W rows 30% fewer) is a second line, not folded in.
2. **Placeholder safety (checks).** `10 x (1 - failed_after_retry / rows)` per language. This is not translation quality. Hard checks test tokens, plural forms and edges; a wrong-but-intact translation passes. Show it as a percent ("95.8% pass the checks"), which the row already does as `brokenPct`, and do not scale it to ten.

### 5.3 What round 1 alone shows

- Meaning rating: **not tested** (gray) for A, B and H in every language. There are no judgments.
- Safety (recomputed, quality.v1 figures; failed-after-retry on 167 rows per language):

| | de | he | ja | all |
|---|---|---|---|---|
| A qwen3.5:9b | 9.8 | 9.3 | 9.6 | 9.6 |
| B Index-Translate-9B | 9.7 | 9.3 | 9.7 | 9.6 |
| H Hy-MT3-7B | 9.9 | 8.9 | 9.8 | 9.5 |

  Every value sits between 8.9 and 9.9. A ten-point scale of this figure shows a Hebrew gap and no quality difference, and it would read as "excellent" for models whose translation quality is unmeasured. **Recommendation: do not show it as n/10.**

### 5.4 Where the (i) text comes from

- Per model and language: the top finding ids with counts, from `summarize` (`finding_ids`, per system and per language: `report.py:_accumulate`). Today these are not stored per language. Proposal: `quality_records` writes them into each record's `notes`, which the importer already accepts.
- Plain-language text from a string bundle keyed by finding id, translation-ready and without banned words (style guide 3.3: not "finding", "hard", "locale"), at most 20 words per sentence (3.2). Examples from round 1:
  - H, Hebrew: "13 plural texts lack the dual form Hebrew needs ('two'); all three models do this."
  - H, Hebrew: "3 plural texts did not parse as messages."
  - H structured answers: "36 answers added or dropped spaces at the edges; this run predates the whitespace repair."
  - B: "1 translation repeated the instructions."
- The sentence for a language with no judgments: "Meaning is not rated: no one has judged these translations yet."

### 5.5 Per language or overall; where it shows

- Both. The headline is per language when a language is chosen (Translate has a language), else overall with the count of rated languages. Per-language rows go in a fold.
- **Setup > Engine** model table: `ModelRow` already has the measured numbers; add `rating`, `ratingNote`. **Setup > Compare Models** results table: add the rating column beside "Good meaning". **Dashboard** Models page (`models.*` strings): the same row. The Engine row and the dashboard use the same view model (R28 says shared pages), so one change.
- Style guide constraints:
  - The (i) is an info mark with a tooltip of **one sentence** and opens nothing (UI guide 5.2, lines 212-214). Detail per language **cannot** live in the (i); it goes in a `kit.fold` ("Rating details", with a count pill: guide 7.17) or **Explain**. "Hide nothing" is satisfied by the fold.
  - Status color (5.4, R41): not tested is **neutral gray**. A low rating is yellow or red **only with its fix in the same card** (7.11): the fix is a button "Compare Another Model" that opens Compare Models, or, when nothing can clear it, the text stays neutral gray info. Green only for a checked and fine result. One icon per status, on the outer element (one signal).
  - Vendor figures stay labeled "vendor" and never enter the rating.
  - Detail text carries no raw paths or ids (7.15); a file it mentions is a link.
  - The string bundle test bans the words listed in 3.3.

### 5.6 Warnings on the screens this would touch, and their fixes

No screen was changed. For the planned change, a warning list must be written per screen; the existing ones this touches: the compare tab's "Not passed" verdict has the fix "Compare another model" (no longer true when the gate fails the model in use, defect 7), and the engine row's hard-check badge has the row fix. Any rating row that becomes yellow or red needs its button or sentence in the same change.

---

## 6. Decisions only the owner can make

| # | Decision | Recommended answer |
|---|---|---|
| 1 | Allow an n/10 built from hard checks? | No. Show "Meaning: not tested" gray, and "95.8% pass the checks" as a percent |
| 2 | Meaning-rating formula and floor | `10 x (G + 0.5A) / judged`, at least 40 judged per language, judge named; overall = mean of rated languages with the count |
| 3 | The blind judge (D13) | A model of a different family from Qwen and Hy (the Index-Translate model is Qwen-based): Gemma 4 on partial offload for round 1; plus a native check of 20 rows each for he, de and ja. The judge reads the chosen system per candidate only |
| 4 | Revise the 5.7 gate (D17 allows it) | Keep zero leaks and GPU fit; compare to A on the same rows (counts, McNemar); report plain-prose and adversarial subsets apart; drop the absolute 0.5% and zero-ICU gates |
| 5 | Missing Hebrew `two` form: hard or soft? | Keep hard (your ruling stands) but report it as its own column, not as an ICU break; add a Hebrew plural prompt example before the next run |
| 6 | Hebrew CLDR release | Keep CLDR 49 (one, two, other); record in the report which CLDR the runtime uses |
| 7 | num_ctx | Show it per candidate; run H once at 2048 to see whether the 8192 floor is needed ("run it") |
| 8 | Re-score round 1 with the whitespace repair | Yes: add repair to `bench_rescore` (no model run), then re-read H structured |
| 9 | Pick the chosen mode from data | Yes, from the matrix, saying when the gap is noise |
| 10 | Judging sheet size | Chosen system per candidate, deduplicated, 40 rows per language per candidate |
| 11 | Import round-1 `quality.v1.json` into the registry | After the judgments exist, so the Engine row shows good and wrong, not only checks; one click, one commit |
| 12 | Qwen 4: spend the 23.4 GB download and a run? | Yes, but only after the judge exists, in one round with A, B and H, UD-IQ2_XXS, set `round1.jsonl` |
| 13 | Registry fit fields for B and H (hand-written) | Update from `loads.jsonl` in the same change as the import |
| 14 | Hy-MT3-1.8B, 30B-A3B | Stay out (your ruling) |
| 15 | Qwen 4 smaller variants (9b, 8b, 4b, 14b) | Wait until a tag exists in Ollama; the watch list covers it |
| 16 | Default model | Keep `qwen3.5:9b`; no change is justified |
