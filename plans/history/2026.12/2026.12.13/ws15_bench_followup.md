# WS15: Benchmark (E1): status and follow-ups

> **Archived 2026-12-13.** Tasks 1-8 done; round 1 in `docs/MEASURED_QUALITY.md`. Remaining model run is in `bugs/human/FIRST_REAL_MODEL_RUNS.md`.

Hub plan: "EARLY TEST E1", 5.7-5.9, 12.1 phases E1a and E1b. Branch for follow-ups: `ws15-bench`.

## Stream status: E1a harness

Done at the time of writing (commits `f6b8e41`, `01319d6`, `29fdb35`, `af43031`, `cacd3ca`):

- Commands `bench_run`, `bench_blind_export`, `bench_report` of `scripts/translate.py` (files
  `scripts/.shared/commands/cmd_bench_*.py`).
- Library `scripts/.shared/bench/` with adapters `qwen_chat` (candidates A, A0, R) and
  `index_translate` (B), minimal span checks, ICU parser, placeholder modes.
- Test set `bench/sets/round1.jsonl`, 167 rows. Suite `bench` in the `test` command: 34 fake-engine
  tests pass. Never run against a real Ollama.
- Full dry run A, A0, B: 20,862 first-attempt requests, about 17 h at an estimated 3 s each (estimate).
- A real run needs `--i-said-run-it`, `SAROPA_TRANSLATE_OWNER_GO=run-it` and no agent environment
  variables. The owner runs it.
- Index-Translate tag read from its model card: `hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M`,
  5.78 GB (source).

### Latest status (2026-11-29)

- Suite `bench` re-run on the owner's PC (`python -B scripts/test.py bench`, Windows, Python 3.14):
  34 ran, all passed. Never run on Linux.
- (2026-11-30) E1b round 1 is recorded (`docs/MEASURED_QUALITY.md`, test B1: A, A0, B); task 9 is
  partly done. D7, D8 and the slot count are not decided.
- Hub plan "EARLY TEST E1", 5.8 and 5.9 name the built harness and its commands (task 8 done).
- Follow-up tasks 1-7 done in the cloud (2026-11-29, see the status log); task 8 done; task 9 (E1b,
  LOCAL) partly done (2026-11-30 entry). PC steps are in `bugs/human/WS15_BENCH_PC_CHECKS.md`.

## Owns (from now on)

`scripts/bench_*.py`, `scripts/.shared/bench/`, `bench/sets/`, `changelog.d/ws15.md`.

## Rulings that bind it

D11 (round 1 downloads only Index-Translate-9B; pull command shown first), D15 (benchmark may go ahead
before the cache-loss fixes; no run approved), D17 (round-1 thresholds), D13 (blind judge from a
different model family plus native speakers), contributor rule 1.

## Interface it provides (contract C11, quality results)

The `bench_report` command additionally writes `quality.v1.json` next to its Markdown report. One record per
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
denominator is invalid.

As built (task 1): the file is a JSON list of these records, written only for each candidate's
full-set system. `mode` is `<mode>/<output>/<candidate>` (for example `native/plain/B`) and
`notes` names the candidate. WS17's importer refuses unknown fields, and it identifies a figure by
test, model, tag, mode, locale and metric, where A and A0 (and C and C0) share model and tag. For
the counts, `value` is the count and `denominator` the rows. For `median_s_per_string`, `numerator`
and `denominator` both hold the sample size. W/A/G records exist only for judged runs. A test runs
every record through WS17's `validate_record` against the registry. The model registry (WS17) imports these records; the dashboard reads them
from the registry.

## Follow-up tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Done: write `quality.v1.json` from the `bench_report` command (C11) | CLOUD | Fake-run test produces records whose counts match the Markdown report |
| 2 | Done: adapters for C (Hy-MT2-7B, its structured template), C5 (Q5_K_M) and D (translategemma:4b message format) | CLOUD | Fake-engine tests per adapter; no pull (round 1 downloads only B, D11) |
| 3 | Done: wait instead of stopping when the GPU is busy (plan 6.4 style admission, with a time limit) | CLOUD, LOCAL-VERIFY | Fake GPU signal test |
| 4 | Done: slots 2 and 4 measure only queueing while `OLLAMA_NUM_PARALLEL=1`: record the server setting in the report and refuse a multi-slot run unless the setting matches (D9 is the owner's action) | CLOUD | Test with a fake `/api/ps` and settings probe |
| 5 | Done: Markdown bold as a protected span (or switch the harness to `hub.spans` once WS02 lands) | CLOUD | Round1 rows with `**x**` checked |
| 6 | Done: CLDR plural table checked against `plurals.xml` (shared with WS03 task 5) | CLOUD if `github.com/unicode-org/cldr` raw files are reachable, else LOCAL | Differences listed and fixed |
| 7 | Done: re-score stored outputs with the hub validators (WS03) without rerunning models (plan 5.9) | CLOUD on stored fixture outputs; LOCAL on real outputs in `D:\tmp` | Re-score of a fixture output equals a hand count |
| 8 | Plan text: hub plan 5.8, 5.9 and the E1 section name the built entry points `bench_run.py`, `bench_blind_export.py`, `bench_report.py` | LOCAL (owner's session edits the plan) | Done 2026-11-29 |
| 9 | E1b: show the pull command, owner pulls Index-Translate-9B, owner starts round 1 from the given command, blind export, judge, report | LOCAL | Report against the E1 pass criteria; D7, D8 and slot count decided |

## Open items found

(Contributor appends here.)

- 2026-11-29, task 1 (C11): the model registry (WS17) had no version tag for `hy-mt2-7b`, so its
  importer would have refused the C, C0 and C5 records. On the coordinator's request this
  workstream added the tags `hf.co/unsloth/Hy-MT2-7B-GGUF:Q4_K_M` and `:Q5_K_M` (sizes 4.62 GB and
  5.37 GB, `tag_verified` false) to `scripts/.shared/hub/models/model_registry.json`. It also moved the
  WS17 "untagged version" CLI test to `qingqiu-mt-9b`.
- 2026-11-29, task 7: `bench_rescore` writes a new run folder and never changes the original. Each
  answer's span profile comes from its set row's source file, the mapping WS02's round-trip test uses.
  `structured_parse` and `truncated` stay as stored, because the text validators cannot see them.
- 2026-11-29, task 2: the Hy-MT2 tags `hf.co/unsloth/Hy-MT2-7B-GGUF:Q4_K_M` and `:Q5_K_M` come from
  the unsloth GGUF page (sizes 4.62 GB and 5.37 GB, source). The page says the GGUF needs a llama.cpp
  kernel from PR 22836, so whether the owner's Ollama build loads it is unverified. Not pulled. The
  Chinese rule sentences of the Hy-MT2 structured-data prompt and the middle sentence of the
  TranslateGemma prompt are the harness's own wording (the fetch could quote only short parts), so
  they are unverified word for word against the cards.
- 2026-11-29, task 2: TranslateGemma's required format has no room for constraints, so candidate D
  gets no element list, no context and no retry hint (its retry is the same message at temperature
  0.3), and has plain output only. Sampling is greedy (temperature 0), a harness choice; the Ollama
  page sets only top_k 64 and top_p 0.95.
- 2026-11-29, task 4: the plan 5.8 round-1 command uses `--slots 1,2,4`. It is now refused unless
  `OLLAMA_NUM_PARALLEL` is at least 4 (D9) where the harness can read it (process environment, or
  the Windows user or machine environment). The other choice is `--slots 1`. The harness reads the
  configured value. A server started before a change keeps the old value until it restarts, which
  no API reports. Hub plan 5.8 needs that note (read-only for this workstream).
- 2026-11-29, task 3: the default GPU wait is 30 minutes (`--wait-gpu-minutes`), a starting value
  that plan 6.4 does not state. The free-VRAM signal uses the model file size from `/api/tags` plus
  0.5 GiB, a lower bound until plan 5.4's measured need exists.
- 2026-11-29, task 5: `scripts/.shared/hub/tests/test_spans_roundtrip.py` (WS02) listed bold as a
  known gap for `markup.004`. The gap is closed, so that file now maps the benchmark's bold halves
  to `md_bold` and drops the known difference (a 3-line change in another workstream's test file,
  named in the PR).

## Status log

(Contributor appends dated lines here.)

- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 1-6 done. `PYTHONDONTWRITEBYTECODE=1 python3 -B
  scripts/build.py test tooling bench hub models` after merging main: tooling 52, bench 62 (25 new
  in `test_followups.py`), hub 901, models 67; all passed. `python3 -B scripts/build.py check` passed.
  Unverified on Windows (LOCAL-VERIFY): the GPU mutex wait loop and the registry read of
  `OLLAMA_NUM_PARALLEL`. No model was run, pulled or contacted.
- 2026-11-29 (cloud, Python 3.13.18, Linux): task 7 done. `translate.py bench_rescore` re-scores a
  run folder with `hub.validate`. The synthetic fixture `scripts/.shared/bench/tests/fixtures/rescore_run/`
  (7 answers, 1 transient error) equals the hand count in `test_rescore.py`: 5 hard, 2 clean, 1
  verdict flipped (bold dropped, stored before task 5). Hy-MT2 registry tags were added, and the PC
  items were written to `bugs/human/WS15_BENCH_PC_CHECKS.md`. Test counts are in the PR.
- 2026-11-30: status checked against the code and docs (tests not run, no model run). Tasks 1-7:
  adapters, `admission.py`, `server_settings.py`, `rescore.py` and their tests present. Task 9 partly
  done: `docs/MEASURED_QUALITY.md` test B1 (2026-11-29) records round 1 of A, A0 and B, the re-score
  with the current checker, and a blind AI meaning sample of A0 and B (A not judged, no native
  speakers). No candidate passed the 0.5% gate. Open: D7, D8 and slot count; no B1 record in
  `hub/models/model_quality.json` was found; no box in `bugs/human/WS15_BENCH_PC_CHECKS.md` is
  ticked, so its items 1, 3 and 5 are unverified. Round 2 has not run.
