# WS15: Benchmark (E1): status and follow-ups

Hub plan: "EARLY TEST E1", 5.7-5.9, 12.1 phases E1a and E1b. Branch for follow-ups: `ws15-bench`.

## Stream status: E1a harness

Done at the time of writing (commits `f6b8e41`, `01319d6`, `29fdb35`, `af43031`, `cacd3ca`):

- Entry points `scripts/bench_run.py`, `scripts/bench_blind_export.py`, `scripts/bench_report.py`.
- Library `scripts/.shared/bench/` with adapters `qwen_chat` (candidates A, A0, R) and
  `index_translate` (B), minimal span checks, ICU parser, placeholder modes.
- Test set `bench/sets/round1.jsonl`, 167 rows. Suite `bench` in `scripts/test.py`: 34 fake-engine
  tests pass. Never run against a real Ollama.
- Full dry run A, A0, B: 20,862 first-attempt requests, about 17 h at an estimated 3 s each (estimate).
- A real run needs `--i-said-run-it`, `SAROPA_TRANSLATE_OWNER_GO=run-it` and no agent environment
  variables. The owner runs it.
- Index-Translate tag read from its model card: `hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M`,
  5.78 GB (source).

### Latest status (2026-11-29)

- Suite `bench` re-run on the owner's PC (`python -B scripts/test.py bench`, Windows, Python 3.14):
  34 ran, all passed. Never run on Linux.
- No real run, no pull and no E1b step is recorded in the repository; D7 and D8 still wait on E1.
- Hub plan "EARLY TEST E1" and 5.8 now say the harness is built; the 5.8 commands still show the
  planned names and flags (task 8 open).
- Follow-up tasks 1-9: none started.

## Owns (from now on)

`scripts/bench_*.py`, `scripts/.shared/bench/`, `bench/sets/`, `changelog.d/ws15.md`.

## Rulings that bind it

D11 (round 1 downloads only Index-Translate-9B; pull command shown first), D15 (benchmark may go ahead
before the cache-loss fixes; no run approved), D17 (round-1 thresholds), D13 (blind judge from a
different model family plus native speakers), contributor rule 1.

## Interface it provides (contract C11, quality results)

`bench_report.py` additionally writes `quality.v1.json` next to its Markdown report. One record per
model, locale (or `"*"` for all) and metric:

```json
{"schema": "quality.v1", "test_id": "bench-round1-2026-12-xx", "test_date": "2026-12-xx",
 "domain": "Saropa UI strings, bench/sets/round1.jsonl", "model_id": "index-translate-9b",
 "model_tag": "hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M", "model_digest": "...",
 "mode": "raw", "locale": "de", "metric": "good_rate", "numerator": 0, "denominator": 0,
 "value": 0.0, "judge": "blind model judge <name>", "source": "measured"}
```

Metrics: `good_rate`, `awkward_rate`, `wrong_rate` (blind W/A/G), `hard_fail_after_retry_rate`,
`icu_break_count`, `prompt_leak_count`, `median_s_per_string`. A record without numerator and
denominator is invalid. The model registry (WS17) imports these records; the dashboard reads them
from the registry.

## Follow-up tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Write `quality.v1.json` from `bench_report.py` (C11) | CLOUD | Fake-run test produces records whose counts match the Markdown report |
| 2 | Adapters for C (Hy-MT2-7B, its structured template), C5 (Q5_K_M) and D (translategemma:4b message format) | CLOUD | Fake-engine tests per adapter; no pull (round 1 downloads only B, D11) |
| 3 | Wait instead of stopping when the GPU is busy (plan 6.4 style admission, with a time limit) | CLOUD, LOCAL-VERIFY | Fake GPU signal test |
| 4 | Slots 2 and 4 measure only queueing while `OLLAMA_NUM_PARALLEL=1`: record the server setting in the report and refuse a multi-slot run unless the setting matches (D9 is the owner's action) | CLOUD | Test with a fake `/api/ps` and settings probe |
| 5 | Markdown bold as a protected span (or switch the harness to `hub.spans` once WS02 lands) | CLOUD | Round1 rows with `**x**` checked |
| 6 | CLDR plural table checked against `plurals.xml` (shared with WS03 task 5) | CLOUD if `github.com/unicode-org/cldr` raw files are reachable, else LOCAL | Differences listed and fixed |
| 7 | Re-score stored outputs with the hub validators (WS03) without rerunning models (plan 5.9) | CLOUD on stored fixture outputs; LOCAL on real outputs in `D:\tmp` | Re-score of a fixture output equals a hand count |
| 8 | Plan text: the commands in hub plan 5.8 and 5.9 name `run_bench.py`, `blind_export.py`, `report.py`; the built names are `bench_run.py`, `bench_blind_export.py`, `bench_report.py` | LOCAL (owner's session edits the plan) | Plan 5.8, 5.9 and the E1 section updated |
| 9 | E1b: show the pull command, owner pulls Index-Translate-9B, owner starts round 1 from the given command, blind export, judge, report | LOCAL | Report against the E1 pass criteria; D7, D8 and slot count decided |

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
