# Measured translation quality

Every quality figure measured on the owner's PC so far, in one tracked place. Everything not in this
file is **not measured**. The source files sit in the git-ignored `research/` folder on the owner's PC
(`research/qwen_benchmark_review.md`, `research/qwen_benchmark_report.md`); another session checked
these figures against them on 2026-11-29. The model table (`plans/workstreams/ws17_model_table.md`,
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

## Test Q0: wrong-only check, 2026-11-19

Different rubric (wrong or not wrong only); **do not merge with Q1.**

- Domain: 40 strings per locale, de, ar, ja: 120 rows per model.
- qwen3:8b: 25 of 120 wrong.
- NLLB-200-3.3B: about 71 of 120 wrong (the source gives an approximate count).
- `docs/FINDINGS.md` section 2 cites what matches this test as 2026-11-20, "about 21%" and "about 59%"
  wrong (25/120 = 20.8%, 71/120 = 59.2%); the date differs by one day and is unverified.

## Not measured

Every other model (Index-Translate-9B, Hy-MT2-7B, translategemma), every other locale, native review,
blind judging, placeholder retention per model, and parallel-slot speed. The round-2 comparison has not
run. Vendor-published scores (hub plan 5.3) are vendor claims, not measurements.
