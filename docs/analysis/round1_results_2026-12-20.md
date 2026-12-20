# Round 1 results: qwen3.5:9b (A), Index-Translate-9B (B), Hy-MT3-7B (H)

- **Run:** 2026-12-20, 2:21 PM to 3:27 PM, RTX 3070 (8 GB), Ollama 0.40.25, languages he, de, ja.
- **Set:** `bench/sets/round1.jsonl` (sha256 `6dee7e76c0b07501`), full size, 4,281 of 4,281 requests, 0 request failures. Small run: 360 of 360.
- **Source:** `d:\tmp\saropa_round1_result_20261220_142122.txt` (run folders `d:\tmp\saropa_round1_bench\`).
- **Scope:** automatic hard checks only. No blind judgments were given, so quality is **unmeasured** and the E1 decision rule is not decided.

## Hard checks, plain mode on the 501-row set (each candidate's own mode)

| System | Failed after retry | ICU breaks | Prompt leaks | Tokens/s |
|---|---|---|---|---|
| A / raw / plain | 21 of 501 (4.2%) | 5 | 0 | 65.1 |
| B / native / plain | 22 of 501 (4.4%) | 9 | 1 | 73.3 |
| H / native / plain | 25 of 501 (5.0%) | 16 | 0 | 68.1 |

All three fail the plan 5.7 gate on hard failures and ICU breaks, including the current default A. The gate does not separate the candidates on this set.

H's ICU findings: `icu_category_missing` 13, `icu_parse` 3.

## Hard checks, 132-row systems, plain mode

| Mode | A | B | H |
|---|---|---|---|
| raw | on the 501-row set above | 5 (3.8%) | 2 (1.5%) |
| sentinel | 8 (6.1%) | 3 (2.3%) | 2 (1.5%) |
| tag | 4 (3.0%) | 6 (4.5%) | 2 (1.5%) |

Gaps of 1 to 3 strings are within noise.

## Structured mode

H fails 34% to 39% of structured rows (native 38.6%, raw 37.1%, tag 34.1%), mostly `edge_whitespace` (34 to 39 rows). A and B stay at 1.5% to 5.3%. H sentinel structured is 5.3%. Whether the whitespace failures are the model's or the harness's trimming is **unverified**.

## Per language, all modes combined (fail after retry)

| | de | he | ja |
|---|---|---|---|
| A (387 answers) | 9 (2.3%) | 20 (5.2%) | 15 (3.9%) |
| B (475) | 19 (4.0%) | 24 (5.1%) | 20 (4.2%) |
| H (475) | 40 (8.4%) | 81 (17.1%) | 62 (13.1%) |

H's totals include its structured-mode failures, so the gap overstates plain-mode behavior.

## Memory and speed (num_ctx 2048 for A and B, 8192 for H)

| | Peak VRAM MiB | Spare MiB | Fits GPU | Throughput strings/s |
|---|---|---|---|---|
| A | 7501 | 691 | yes | 2.24 to 2.41 |
| B | 7186 | 1006 | yes | 2.52 to 2.87 |
| H | 6847 | 1345 | yes | 2.40 to 2.49 |

## Established by this run

- Hy-MT3-7B pulls with `hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M` and loads in Ollama 0.40.25.
- Index-Translate-9B pulls and loads the same way.
- The three candidates run on the 8 GB card with at least 691 MiB spare.

## Not established

- Translation quality in any language (needs blind judgments, D13).
- Whether H's `edge_whitespace` failures are fixable.
- Whether the plan 5.7 thresholds suit this set.
