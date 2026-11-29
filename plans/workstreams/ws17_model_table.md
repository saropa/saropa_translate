# WS17: Model table, licenses and expected quality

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
- `model_quality.json` and the C11 import do not exist yet (tasks 1-3). Follow-up tasks 1-10: none
  started.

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

## Status log

(Contributor appends dated lines here.)
