# scripts

Entry points only; library code lives in `.shared/` (Saropa convention, as in
`contacts/scripts/.shared`). `.shared` is not a package name, so entry points add the
folder to `sys.path` and import modules flat.

| Entry point | Does | Gate |
|---|---|---|
| `check.py` | Parse all scripts, US spelling scan, changelog section count | none (static) |
| `test.py` | Unit tests for `.shared/tests` and `.shared/i18n/tests` with cache isolation | isolation env |
| `verify_locales.py` | Catalog audit of a target | target |
| `check_locale_garbage.py` | Garbage-value scan of a target | target |
| `bad_translations.py` | Mechanically wrong translations; `--check`, `--purge` | target |
| `coverage_report.py` | Per-locale coverage; `--readme` writes the target's README | target |
| `semantic_check.py` | Embedding-based meaning drift (Ollama bge-m3) | owner go-ahead + target |
| `qwen_status.py` | Read-only Qwen/Ollama status and orphan report | none |
| `nllb_status.py` | NLLB status; `--setup`/`--probe` | owner go-ahead for setup/probe |
| `models.py` | Model license table, `learn` (local files), `fetch-license` (explicit network), `choose`/`selection` | none; runs no model |
| `translate.py` | Translation run | **UNADAPTED, exits** |
| `bench_run.py` | Benchmark E1 (plan 5.7, 5.9); `--dry-run` prints every request and contacts nothing | real run: no agent env vars + `--i-said-run-it` + owner go-ahead |
| `bench_blind_export.py` | Blind judge and native-review CSVs from a run folder | none (offline) |
| `bench_report.py` | Report against the E1 pass criteria | none (offline) |
| `hooks/` | Git hook helpers (spelling, changelog) | none |

Environment:

- `SAROPA_TRANSLATE_TARGET`: consumer extension root (holds `package.nls.json`).
- `SAROPA_TRANSLATE_OWNER_GO=run-it`: owner's per-run go-ahead for model/MT actions.
- `SAROPA_TRANSLATE_CACHE_DIR`: MT cache folder override.
- `SAROPA_TRANSLATE_SETTINGS_DIR`: per-machine settings root for the model choice and learned licenses (default `%LOCALAPPDATA%\saropa-translate`).
- `SAROPA_TRANSLATE_PROTECTED`: extra protected roots (saropa_lints is always protected).

Details: `.shared/i18n/target_paths.py`, `../docs/PROVENANCE.md`.
