# WS17: Model table, licenses and expected quality

> **Archived 2026-12-13.** CLOUD tasks done; the LOCAL license tasks are obsolete under the owner's ruling (`plans/history/2026.11/2026.11.30/ws17_model_licenses_and_e1_import.md`).

Hub plan 5.10, 5.11; D12 (decided: the app learns licenses, prefers engines accordingly, shows a table,
users choose model and version); owner ruling on expected quality (below). Branch for follow-ups:
`ws17-models`.

## Stream status: model table

Done at the time of writing (commit `04b06d9`): `scripts/models.py` (now the `models` command of `scripts/translate.py`); `scripts/.shared/hub/models/`
(`model_registry.json`, `model_registry.py`, `model_license.py`, `model_local.py`, `model_rank.py`,
`model_settings.py`, `models_cli.py`, `tests/` with its own `_isolation.py`); suite `models`; 24 tests
pass.

### Latest status (2026-11-29)

- Suite `models` re-run on the owner's PC (`python -B scripts/test.py models`, Windows, Python
  3.14): 24 ran, all passed. Never run on Linux.
- `learn` has not read the real model store and `fetch-license` has not fetched a real URL (tasks 4
  and 6). Registry entries without a recorded read stay unknown or unverified.
- Conflicts recorded in the registry: Hy-MT2-7B (Hugging Face LICENSE.txt read against plan 5.3) and
  Gemma 4 (plan 5.3 against 5.10); both rank as unclear.
- `model_quality.json`, the C11 import and API, the quality and key table columns and the
  per-language choice are done (tasks 1, 2, 3, 7, 8, 10; status log 2026-11-29). LOCAL tasks 4, 5, 6, 9 open.

## Owns (from now on)

The `models` row of `scripts/translate.py`, `scripts/.shared/hub/models/`, `changelog.d/ws17.md`.

## Owner ruling: expected quality on the configuration screen

The web configuration screen reports the expected quality of each model and engine choice, from
measured test results: for example percent good, per model, and per language where measured. Rules:

1. Only measured numbers, each shown with its source test, date, sample size and domain.
2. Vendor-published scores are labeled "vendor" and never mixed with measured ones.
3. A choice with no result shows "not tested".
4. The figures in the owner's example (80%, 70%) are illustrative and are never data.

## Contract C11 (benchmark to registry to screen)

1. The `bench_report` command writes `quality.v1.json` (schema in WS15).
2. This workstream imports it: `translate.py models quality-import <path>` validates every record (numerator,
   denominator, test id, date, domain, judge, source required) and stores it in a tracked
   `scripts/.shared/hub/models/model_quality.json` (measured results from the owner's runs; the owner
   approves each import commit).
3. API for the screen and the CLI table:

```python
def quality_for(model_id: str, locale: str | None = None) -> list[dict]   # [] means "not tested"
def quality_summary(model_id: str) -> dict   # {"status": "measured"|"vendor-only"|"not tested", ...}
```

4. The dashboard (WS08) and the extension (WS13) read only this API (or its JSON), never the benchmark
   folder.

Seed data: `docs/MEASURED_QUALITY.md` (tracked). Test Q1 (2026-11-29, 160 rows per model, de, ar,
ja, zh, overall and per locale with n = 40, judged by a model, not blind, not native) and test Q0
(2026-11-19, wrong-only rubric, 120 rows, qwen3:8b and NLLB-200-3.3B). The two tests use different
rubrics and are imported as separate test ids, never merged. Q1 imports with `judge: "Claude Opus 5.5,
not blind, not native"` so the screen can show that caveat. Vendor scores (hub plan 5.3 table,
Index-Translate-9B model card: FLORES COMET-22, WMT26 judge, IFscore) import with `source: "vendor"`.
Every other model and locale shows "not tested".

## Follow-up tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | `quality-import` and `quality_for` / `quality_summary` (C11) with schema validation | CLOUD | Records without sample size refused; empty result gives "not tested"; vendor records never counted as measured |
| 2 | Import tests Q1 and Q0 from `docs/MEASURED_QUALITY.md` | CLOUD | Q1: three models, overall sample 160 and per-locale sample 40; Q0: two models, sample 120, wrong rate only; the two never combined |
| 3 | Add `quality` columns to `translate.py models table` (measured good rate with sample size, or "not tested") | CLOUD | Snapshot test |
| 4 | Verify licenses with `learn` against the real model store | LOCAL | Table output reviewed by the owner |
| 5 | Gemma 4 license: plan 5.3 says Apache 2.0, plan 5.10 says Gemma terms; record the conflict for the owner | LOCAL (owner's session edits the plan) | Conflict listed in OPEN_ITEMS by the owner's session |
| 6 | `fetch-license` has never run against a real URL: run it once for each registry model with a license URL | LOCAL (network on the owner's PC; no model download) | Evidence recorded per model |
| 7 | Per-language model choice (user setting): the screen lets the user pick a model per language; default for every language is the global selection; the E1 decision rule allows routing | CLOUD | Settings test: an unset language uses the global model |
| 8 | Align the suite's `_isolation.py` with `scripts/.shared/i18n/tests/_isolation.py` or document why it differs | CLOUD | One source of truth, or a comment naming the difference |
| 9 | Import the E1 results from WS15 (`quality.v1.json`) | LOCAL | Owner approves each import commit |
| 10 | Registry field `needs_key` per engine (contract C13, WS20); the table shows key present or absent, never the key | CLOUD | Snapshot test with a fake protector |

## Open items found

- Gemma 4 license conflict between hub plan 5.3 and 5.10 (task 5).
- Vendor scores have no sample size, so "records without sample size refused" applies to measured
  records only; vendor records are accepted with a `source_ref` and must not carry counts. Owner to
  confirm.
- Vendor `test_date` is 2026-11-29, the date the hub plan recorded the figures; the model card's own
  date is not recorded. The vendor rows for Qwen3.5-9B and TranslateGemma-12B are attached to the tags
  `qwen3.5:9b` and `translategemma:12b`; the card does not state the quantized build it tested.
- Q0's judge is not recorded in `docs/MEASURED_QUALITY.md`; the record says so. Q0's NLLB row has no
  `model_tag` because the exact build is not recorded, and its count (71) is flagged approximate.
- Q1's speed column (mean seconds per string) is not imported: C11 has `median_s_per_string` only.
- New catalog area `scripts/.shared/hub/l10n/locales/en/models.json` (owned by WS17) for the strings
  this workstream added, registered as resource `hub_models` in `.saropa-translate/config.yaml` (one
  entry, as WS21's `test_l10n_config` requires); the WS21 ownership list should name it. The older
  `models` CLI strings stay plain `print` text, recorded in WS21's `hardcoded_baseline.json`.
- `hub/tests/test_write_source_scan.py`: one line added to `NON_CATALOG_WRITERS` for
  `models/model_quality.py`, as that test's docstring asks for a new writer.
- Task 7: the per-language choice is stored and exposed (`selection_for_locale`); the configuration
  screen that lets the user pick it is WS08's, and engine routing that reads it is WS10's.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29: Tasks 1, 2, 3, 7, 8 and 10 done (cloud). Evidence, Python 3.13.18 on Linux:
  `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py test tooling bench hub models`: tooling 48,
  bench 37, hub 843, models 67 (was 24), 0 failures; after merging main: tooling 52, bench 37, hub 901,
  models 67, 0 failures; `python3 -B scripts/build.py check` passed; `i18n`
  278 ran, OK (5 skipped). Unverified: Windows behavior of the key column against the real DPAPI store
  (LOCAL-VERIFY; tests use `FakeProtector`). Tasks 4, 5, 6 and 9 remain LOCAL.
- 2026-11-30: checked against the code on `build/plans` (suites not re-run). Tasks 1, 2, 3, 7, 8 and 10
  are present; the task 7 choice is now read by engine routing (`hub/engines/settings.py`) and offered
  on the extension Engines tab, which supersedes that note under "Open items found". Tasks 4, 5, 6 and
  9 stay open: no recorded result in the repository, and the Gemma 4 conflict is not listed in
  `docs/OPEN_ITEMS.md`. Also open: strings of `hub/models/models_cli.py` are still in
  `hub/l10n/hardcoded_baseline.json`.
