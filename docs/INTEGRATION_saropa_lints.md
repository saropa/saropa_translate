# Integration: how saropa_lints would consume this repo

Status: analysis only. Nothing in saropa_lints was changed, and nothing needs to
change there now.

## Current state

- saropa_lints owns a complete, working copy of the pipeline in
  `extension/scripts/i18n/` plus `extension/scripts/generate_translations.py`
  (source of the port, commit `77846a46e`). Its publish flow
  (`scripts/modules/_extension_publish.py`, `scripts/publish.py`) calls
  `generate_locales.py` in audit mode (`--fail-on-missing`) as a coverage gate.
- This repo holds a gated copy. Its translation entry points are disabled
  (unadapted), and `target_paths.is_protected` refuses every path inside
  saropa_lints, so this repo cannot currently read-write lints catalogs as a
  target.
- The two copies will drift from the first lints commit after `77846a46e` that
  touches `extension/scripts/i18n/`.

## Decision: no change to saropa_lints now

saropa_lints keeps running its own pipeline until this repo has (1) an adapted,
consumer-neutral translation entry point and (2) an owner-approved way to target
saropa_lints. Switching earlier would break the lints publish gate and its tests.

## Target design

1. **Hub engine API** in this repo: a function or CLI taking a consumer config
   (catalog layout, source files, locales, curated dictionary path, report dir)
   instead of the lints-shaped constants in `generate_locales.py`.
2. **Consumer config per project**, kept in the consumer repo, e.g.
   `extension/saropa_translate.json` in saropa_lints, naming
   `package.nls.json`, `src/i18n/locales/en.json`, the 24 locales and the
   dictionaries location.
3. **Explicit write permission**: protected status stays the default. A target
   becomes writable only when the owner approves it, for example an allowlist
   file in this repo (`SAROPA_TRANSLATE_ALLOWED` or `config/allowed_targets.json`).
   Until then saropa_lints remains read-only to this repo.
4. **Translation memory**: lints `dictionaries.py`, `manual_translations*.py`,
   `invented_repairs/` and `followup_repairs.json` move into a shared
   memory in this repo, keyed by consumer, so curated values are reused across
   projects.

## Exact changes saropa_lints would need (when the design above exists)

| File in saropa_lints | Change |
|---|---|
| `extension/scripts/generate_translations.py` | Replace the body with a call into this repo's engine entry point (absolute path or installed package), passing the lints consumer config; keep its `--locales` and `--no-commit` flags and the auto-commit of touched catalogs in lints. |
| `extension/scripts/i18n/generate_locales.py` and siblings (`mt_fallback.py`, `qwen_engine.py`, `nllb_engine.py`, `translator.py`, `bad_translations.py`, `verify_locales.py`, `check_locale_garbage.py`, `locale_catalog_check.py`, `coverage_report.py`, `semantic_check.py`, `vram_report.py`) | Remove after the hub copy is the source of truth, or reduce to thin shims that import from this repo. |
| `extension/scripts/i18n/dictionaries.py`, `manual_translations*.py`, `invented_repairs/`, `followup_repairs.json`, `english_allowed.json`, `invented_phrases.json`, `bad_translations_blocklist.json` | Move into this repo's translation memory; lints keeps only its consumer config. |
| `extension/scripts/i18n/tests/` | Move the engine tests here (already ported); lints keeps only tests of its own wiring. |
| `scripts/modules/_extension_publish.py`, `scripts/publish.py` (locale coverage gate) | Call this repo's read-only audit (`verify_locales` / coverage) against `extension/`, which needs read access only; no write permission required. |
| `extension/scripts/i18n/README.md`, `.claude/rules/i18n.md`, `CLAUDE.md` (regenerate command) | Point the regenerate command at the new entry point. |
| `.gitignore` (`extension/scripts/i18n/.cache/`) | Keep until the cache moves; then the cache lives here. |
| `extension/src/test/i18n/localeParity.test.ts` | No change: it reads the shipped catalogs, which stay in lints. |

## Open decisions for the owner

- Whether saropa_lints may ever be a writable target of this repo, and how that
  approval is recorded.
- Whether the hub is consumed by absolute path, as an installed Python package,
  or vendored per consumer.
- Which copy wins if lints changes its pipeline before the switch (port the
  lints change here, or freeze lints).
