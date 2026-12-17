# Measured translation quality

Every quality figure measured on the owner's PC so far, in one tracked place. Everything not in this
file is **not measured**. The source files sit in the git-ignored `research/` folder on the owner's PC
(`research/qwen_benchmark_review.md`, `research/qwen_benchmark_report.md`); another session checked
these figures against them on 2026-11-29. The model table (`plans/history/2026.12/2026.12.13/ws17_model_table.md`,
contract C11) imports from here; the configuration screen shows only these figures, each with its test,
date, sample size and domain.

## Test Q1: Qwen comparison, 2026-11-29

- Domain: 40 UI strings per locale, locales de, ar, ja, zh: 160 rows per model, one pass.
- Judge: Claude Opus 5.5. **Not native speakers, not blind.**
- Rubric: G good, A awkward but understandable, W wrong meaning.
- Speed: average seconds per string at 1 slot, `num_ctx` 2048.
- Known defect: 5 of qwen3.5:9b's W rows come from one prompt defect (hub plan 3.3, T2).

| Model | Good % | Awkward % | Wrong % | Rows | s per string |
|---|---|---|---|---|---|
| qwen3.5:9b | 65.0 | 29.4 | 5.6 | 160 | 2.70 |
| qwen3.5:4b | 51.2 | 34.4 | 14.4 | 160 | 2.61 |
| qwen3:8b | 45.0 | 38.8 | 16.2 | 160 | 2.64 |

Per language, n = 40 per cell, good / awkward / wrong %:

| Locale | qwen3.5:9b | qwen3.5:4b | qwen3:8b |
|---|---|---|---|
| de | 60 / 35 / 5 | 52.5 / 27.5 / 20 | 45 / 42.5 / 12.5 |
| ar | 57.5 / 40 / 2.5 | 32.5 / 47.5 / 20 | 25 / 52.5 / 22.5 |
| ja | 65 / 25 / 10 | 45 / 42.5 / 12.5 | 42.5 / 35 / 22.5 |
| zh | 77.5 / 17.5 / 5 | 75 / 20 / 5 | 67.5 / 25 / 7.5 |

### Use of Q1: the automatic model pick (decision D7, 2026-12-17)

The automatic model pick and the Engines upgrade check rank the registry by these figures
(`scripts/.shared/hub/models/model_choice.py`; the registry has no hand-kept ladder). Q1 is the
reference test because it covers the most models (3 of the 5 runnable ones). Per card, with the
need figures in the registry (`model_registry.json`):

- 5.5 GB up to under 11 GB: qwen3.5:9b (65.0% good, 5.6% wrong; need 5.5 GB measured). An 8 GB card gets it.
- 3.0 GB up to under 5.5 GB: qwen3.5:4b (51.2% good, 14.4% wrong; need 3.0 GB is an estimate).
- 11 GB and more: qwen3:14b stays. Q1 did not measure it, so no figure beats it, and a model that
  needs less memory than a larger unmeasured one is not presumed better.
- qwen3:4b has no figure; it is bounded above by the measured qwen3:8b (a smaller member of the same
  line is not presumed better), so qwen3.5:4b outranks it.
- No card read: the registry's `no_gpu_default` (qwen3:8b), unchanged; nothing was measured on CPU.
- A new Q1-style measurement in `model_quality.json` changes the pick with no code change. The
  translation cache stamp follows the model, so the first run after this change re-translates strings
  cached under the old pick's stamp.

## Test Q0: wrong-only check, 2026-11-19

Different rubric (wrong or not wrong only); **do not merge with Q1.**

- Domain: 40 strings per locale, de, ar, ja: 120 rows per model.
- qwen3:8b: 25 of 120 wrong.
- NLLB-200-3.3B: about 71 of 120 wrong (the source gives an approximate count).
- `docs/FINDINGS.md` section 2 cites what matches this test as 2026-11-20, "about 21%" and "about 59%"
  wrong (25/120 = 20.8%, 71/120 = 59.2%); the date differs by one day and is unverified.

## Test B1: benchmark round 1, 2026-11-29

Run files: `D:\tmp\bench_round1\` and `D:\tmp\bench_round1_judge\` (outside the repository, not
tracked). Set `bench/sets/round1.jsonl` (sha256 starts `936cc575401b68c3`), locales de, ar, ja, zh,
Ollama 0.40.16, `num_ctx` 2048, 8 GB GPU. 5,446 planned first attempts (450 of them timing requests)
plus 292 retries. **qwen3:8b, the current production model, was not in this run.**

Candidates:

- **A**: qwen3.5:9b, temperature 0.1, presence penalty 1.5 (the penalty on repeated tokens that the
  model library applies by default).
- **A0**: the same model and settings with the presence penalty set to 0.
- **B**: Index-Translate-9B, a model built for translation
  (`hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M`), temperature 0, its own prompt format.

### Broken strings (automatic checks, no judge)

Full set: 167 strings x 4 locales = 668 per candidate, each candidate's own prompt mode, plain output.
"Broken" means at least one hard check failed (placeholder, markup, ICU, brand name, line break, edge
space, prompt echo, truncation). A broken answer got one retry. Gate: at most 0.5% broken after retry.

| Candidate | Broken, first attempt | Broken after retry | ICU breaks | Prompt echo | Corrected after retry |
|---|---|---|---|---|---|
| A | 53 (7.9%) | 45 (6.7%) | 25 | 0 | 38 (5.7%) |
| A0 | 24 (3.6%) | 22 (3.3%) | 11 | 0 | 12 (1.8%) |
| B | 57 (8.5%) | 46 (6.9%) | 17 | 8 | 26 (3.9%) |

- The first four number columns are what the harness reported. They include checker false positives
  (`plans/history/2026.11/2026.11.29/bench_checks_false_positive_*.md`).
- "Corrected" re-scores the same saved answers with the three false positives removed. It was done
  with a temporary patch; the current checker's figures are in the next subsection.
- No candidate passes the gate, before or after correction.
- Without the 176 placeholder-dense and markup strings (492 per candidate), as reported after retry:
  A 41 (8.3%), A0 20 (4.1%), B 37 (7.5%).
- Prompt echo counts a string if the first or the final answer echoed the prompt.

### Re-scored with the current checker

The saved answers were re-scored by the checker in `scripts/.shared/bench/` with no model call: the
three false positives removed (commit `5bb9c92`), markdown bold and ordinal tables included, and the
plural rule: a missing form the language needs fails, an extra form is only noted. Output:
`D:\tmp\bench_round1_rescored\combined\` (not tracked).

| Candidate | First attempt, of 668 | After retry, of 668 | First attempt, of 492 | After retry, of 492 | ICU breaks, of 668 |
|---|---|---|---|---|---|
| A | 50 (7.5%) | 42 (6.3%) | 42 (8.5%) | 38 (7.7%) | 23 |
| A0 | 27 (4.0%) | 25 (3.7%) | 25 (5.1%) | 23 (4.7%) | 14 |
| B | 51 (7.6%) | 38 (5.7%) | 37 (7.5%) | 29 (5.9%) | 20 |

- Prompt echo is unchanged (A 0, A0 0, B 8 of 668). No candidate passes the gate.
- A missing plural form is a final failure in 5 (A), 13 (A0) and 12 (B) rows, all `ar`; it is the only
  hard finding in 4, 13 and 12 of them. The run's prompts told the model to keep the English
  selectors; the prompts now list the forms each language needs, and no run has used them.
- The run's retries were ordered by the old checker. A 7, A0 10 and B 18 full-set rows were retried
  although the current checker accepts the first answer; all 35 retry answers also pass. A 4, A0 13
  and B 12 rows fail on the first attempt and had no retry, so their after-retry figure is the first
  answer's.
- The retry answers and retry prompts are those of the old run; a new run was not made.

### Speed and memory

| Candidate | Median s per string, first attempt | Spare GPU memory at peak, MiB | Fits GPU |
|---|---|---|---|
| A | 0.44 | 711 | yes |
| A0 | 0.41 | 995 | yes |
| B | 0.41 | 1276 | yes |

### Blind meaning sample (A0 and B only)

- Domain: the same 40 strings in each of de, ar, ja, zh: 160 rows per candidate, final attempt,
  seed 20261129. Categories: brand, first_run, golden, icu, long, short_label. **Placeholder-dense
  and markup strings are not in the sample.**
- Judge: AI (Claude Opus 5.5), blind to the candidate. **Not native speakers.**
- **A was not judged.**
- Rubric as in Q1. The sample differs from Q1; **do not merge with Q1.**

| Candidate | Good % | Awkward % | Wrong % | Rows |
|---|---|---|---|---|
| A0 | 56.9 | 36.2 | 6.9 | 160 |
| B | 83.1 | 14.4 | 2.5 | 160 |

Per language, n = 40 per cell, good / awkward / wrong counts:

| Locale | A0 | B |
|---|---|---|
| de | 22 / 16 / 2 | 32 / 7 / 1 |
| ar | 17 / 18 / 5 | 33 / 6 / 1 |
| ja | 21 / 16 / 3 | 32 / 7 / 1 |
| zh | 31 / 8 / 1 | 36 / 3 / 1 |

## Not measured

Hy-MT2-7B, translategemma, every locale outside the tests above, native review, the meaning quality of
candidate A on the B1 set, qwen3:8b on the B1 set, and any quality figure from parallel slots. The
round-2 comparison has not run. Vendor-published scores (hub plan 5.3) are vendor claims, not
measurements.
