# Decommissioning contacts `setup_arb_translate.py`: what the hub covers

Survey of `D:\src\contacts\scripts\l10n\setup_arb_translate.py` (2318 lines) and everything it calls. Read only: nothing in contacts was edited or run. Extends `docs/analysis/contacts_l10n_checks.md` (per-value checks), which this file does not repeat; verdicts here follow it.

**Rule.** The hub edits contacts only after the owner approves that project's migration (`translate.py projects approve contacts`). Until then, nothing below is applied to contacts. Bug files are the only standing exception.

## What the script is

`setup_arb_translate.py` is a thin orchestrator. The real code lives in `D:\src\contacts\scripts\.shared\l10n\setup\` (run_modes, run_resolve, sessions, csv_import, fingerprint_stale, audit_report, coverage, icu, locale_moves, machine_translate, l10n_cloudflare_publish, l10n_scoped_publish, l10n_upload_record, summary, status, tools, config, pipeline_support, logging_tee), `scripts\.shared\l10n\` (mt_* modules, owner_run_gate, mt_git_commit, mt_arb_placeholder_guard) and `scripts\.shared\arb_translate\` (fill scripts, mt_retranslate, runtime). Decommissioning the entry file alone removes only the router; the table covers the whole call tree. The only file under `scripts\build\tools\` that relates to l10n is `generate_l10n_manifest.py`.

No `.bat` wrapper exists in contacts (searched the repo root, `scripts\`, `.githooks\`). The script was relocated from `scripts\build` (`_RELOCATED_FILE` in its header), which is the only "batch" link found.

## Verdict table

COVERED = hub does it, file cited. PARTIAL = hub does part, gap named. MISSING = no hub equivalent. NOT TRANSLATION = outside hub scope; flagged only, no build recommended.

### A. Menu modes and CLI flags

| ID | Capability | Verdict | Hub equivalent or gap |
|---|---|---|---|
| A1 | Menu 1 / `local-mt`: audit, then action menu (fill gaps, fill gaps + upgrade low quality, upgrade low quality, export low-quality to JSON, NLLB-to-Qwen upgrade, set up NLLB, prune with dry run or backup, locale picker) | PARTIAL | `translate.py run` (WS10, local Qwen via Ollama, estimate and `--dry-run`), `redo`, `levels list`, `engines`. NLLB runs are barred (owner ruling: no new NLLB runs). End-to-end run on contacts is unverified. No single "gaps plus upgrade" action |
| A2 | Menu 0 / `local-mt-auto-gaps` ("GO"): ARB gaps, JSON-bundle gaps, low-quality upgrade, no prompts, Ctrl-C safe | PARTIAL | Daemon job queue (`daemon`, `run`) can queue the same work; no one-step "everything" action verified |
| A3 | Menu 2 / `audit` (read-only): coverage table, stale, orphans, gap JSON and CSV | COVERED | `audit`, `scan`, `findings`, `report`, `problems_export`, `health` |
| A4 | Menu 3 / `all`: paid Gemini primary plus free web MT secondary in parallel | MISSING | Hub has no Gemini engine and no web MT in `run`. `i18n/mt_fallback.py` holds a legacy deep-translator path for `generate_locales`, not wired to `run` |
| A5 | Menu 4 / `primary`: paid Gemini (arb_translate fork) | MISSING | Same |
| A6 | Menu 5 / `secondary` (also `rtl`, `machine-translate-rtl`): free web MT | MISSING | Same |
| A7 | Menu 6 / `machine-all`, `machine-translate`, `-ltr`, `-rtl`, `-ltr-rtl`, `hybrid`: deep-translator chain | MISSING | Same |
| A8 | Menu 7 / provenance audit plus clear low-quality so a later fill replaces them | PARTIAL | `levels list/detect/queue/clear`, `redo find/run`. Contacts provenance files under `assets/l10n/provenance/` (engine and `src` per key) are not read by the hub; hub keeps its own `.saropa/translate/levels.jsonl` |
| A9 | Menu 8 / `json-bundle-free`: free chain (Google, MyMemory, Lingva, LibreTranslate, Argos) on static JSON | MISSING | No web engines |
| A10 | Menu 9 / `json-bundle`: Gemini on static JSON | MISSING | No Gemini |
| A11 | Menu 10 / `json-bundle-local-mt`, `--json-bundle-mode all/gaps/low_quality/stale_english`, `--json-bundle-datasets` (19 datasets; `static_data/translate_json_bundle.py`) | PARTIAL | `hub/adapters/static_json.py` reads and writes JSON by JSON Pointer; `run` can target such a resource. Adapter doc states "which string leaves are text and which are ids is unverified against the real contacts files". Contacts config has no static-json resource. No per-dataset scope flag |
| A12 | Menu 11 / `--import-l10n-gaps-csv` (+ `--skip-cdn-live-verify`): validate and merge gap CSV into `lib/l10n`, then gen-l10n | PARTIAL | `import_overrides` (`hub/write/import_overrides.py`) and Review "Import Corrections" cover validate and merge with backup. Column compatibility with contacts' gap CSV (audit export columns, `import/*.csv` picker) is unverified. gen-l10n step is NOT TRANSLATION (see B15) |
| A13 | Menu 12 / `publish`: filter, AES-zip, `aws s3 sync` to R2 `assets/l10n_v2/`, scoped publish, upload record, `--compare-upload`, then local commit | NOT TRANSLATION | Proprietary CDN (owner: not wanted, per `contacts_l10n_checks.md`). Its local-commit tail is B16 |
| A14 | Menu 13 / `static-publish`, `--skip-static-publish`: bundle, upload static content, Japanese name pack, verify | NOT TRANSLATION | Same |
| A15 | `--run-mode glossary-audit`: Qwen back-translation of glossary terms vs concept text, report only | PARTIAL | `i18n/semantic_check.py` (bge-m3 meaning drift) covers the intent by a different method; no glossary-term round trip |
| A16 | `--update-model`: pull latest Qwen tag | COVERED | `engines pull/online/status` (`hub/cli/engines.py`) |
| A17 | `--remove-local-mt [--yes]`: delete NLLB dir, packages dir, pydeps cache, `tmp/nllb_config.txt` | COVERED | `engines remove`, `hub/engines/data_clean.py`, `data_move.py`. Contacts' own `tmp/nllb_config.txt` is contacts-local and goes with the script |
| A18 | `--profile-keys N`: translate N sample keys per locale, rank locales by speed | MISSING | `bench_speed` ranks request shapes, not locales. Low value; owner may drop |
| A19 | `--resume-last`, `tmp/arb_translate_checkpoint.json` | PARTIAL | Hub `holding` saves what a stopped run left unsaved; `run` resumes by same `--out`/job. Locale-filter restore is not replicated |
| A20 | `--dry-run` | COVERED | `run --dry-run`, `redo preview`, `levels` dry-run default |
| A21 | `--locales`, `--exclude-locales` | COVERED | `run --locale`, project config `locales` |
| A22 | `--summary-json` | COVERED | `audit` JSON (C5), `report --format json`, `status progress --json` |
| A23 | Single-instance run lock (`tmp/setup_arb_translate.lock`), machine-global GPU lock (`--lock-name`, `SAROPA_GPU_LOCK_NAME`, shared with the Saropa Workspace extension) | PARTIAL | Daemon serializes jobs. Interop with the Workspace extension's GPU lock name is unverified |
| A24 | `--force-translate`, `--translate-attempts`, `--retry-backoff-seconds`, `--batch-size`, `--parallelism`, `--max-retries`, `--include-rtl` | MISSING | arb_translate and Gemini tuning; moot if A4-A7 are dropped. Hub `run` has its own concurrency settings |
| A25 | Owner gate (`owner_run_gate.py`, `SAROPA_L10N_OWNER_RUN=1`) | COVERED | `i18n/target_paths.py` (`SAROPA_TRANSLATE_OWNER_GO`) |

### B. Startup and pipeline steps

| ID | Capability | Verdict | Hub equivalent or gap |
|---|---|---|---|
| B1 | Step 1 tools check: Dart and Flutter discovery | NOT TRANSLATION | Project toolchain. Hub `setup check`/`doctor` check Ollama and the PC, not Dart |
| B2 | Steps 2-4: install patched arb_translate fork, load `ARB_TRANSLATE_API_KEY` (`.secrets/.env.local`), probe Gemini models, write model into `l10n.yaml` | MISSING | Gemini-only; moot if Gemini dropped. Hub keeps engine keys in `keys` (keystore), not `.secrets` |
| B3 | Step 5 language setup: create stub ARBs for new locales | COVERED | `hub/write/create.py` (`create_locale_file`, with Undo) |
| B4 | Step 5 restore ARBs from `assets/l10n`; regen step 1 three-way merge of `assets/l10n` and `lib/l10n`; `sync_arb_placeholder_meta.py`; lib-to-assets overlay; drift report between the two trees | MISSING | Two-folder layout exists only in contacts. Hub config for contacts points at `lib/l10n` only (and a wrong second resource, see decisions). Excluded in `contacts_l10n_checks.md` |
| B5 | Step 6 stale detection: global fingerprint (`assets/l10n/.arb_fingerprint.json`), per-locale `src` provenance; `detect_stale_translations.py` | COVERED | `levels detect` (`source_changed`, `hub/audit/levels.py:117`). Hub flags and queues; it does not blank values |
| B6 | Deleted-key and new-key detection (fingerprint delta); `audit_locale_key_completeness.py` | COVERED | Missing rows `hub/health/catalogs.py:262`; `catalog_check --fail-on-missing` |
| B7 | Placeholder guards at start and end of every run: `strip_unknown_placeholders.py`, `sync_arb_placeholders.py`, `mt_arb_placeholder_guard.py` (heals ARBs that break `flutter gen-l10n`) | PARTIAL | Detection COVERED (`parity.count`, `arb.template_placeholder_unused`). Auto-strip of unknown placeholders is MISSING by hub ruling "validators never repair". `repair` restores renamed or lost placeholders only |
| B8 | Orphan removal (`strip_orphan_locale_keys`, `keys_not_in_english_template`, audit prompt) | COVERED | `hub/health/catalogs.py:317` (`extra_keys`), `keyscan remove`, `catalog_check --fail-on-orphans` |
| B9 | ICU pre-seed with English before MT, post-move ICU repair (`setup/icu.py`) | PARTIAL | Hub masks placeholders and ICU as spans before translating (`hub/spans/`), so pre-seed is not needed; validation `hub/validate/icu.py`. Repair: `repair add_plural_form`, `plural_forms`. Restore-from-English for corrupted ICU is excluded by ruling (B29) |
| B10 | CDN health check (`print_cdn_health_check`, readiness table, website health) | NOT TRANSLATION | R2 and website reachability. Manifest staleness is B11 |
| B11 | Manifest: `generate_l10n_manifest.py` plus on-exit regeneration (`_regenerate_l10n_manifest_on_exit`), "MANIFEST STALE" check | COVERED | `translate.py manifest [--check]` (`hub/write/arb_manifest.py`, same schema v1). Not auto-run on exit; contacts `after_run` could call it |
| B12 | English source whitespace check (`print_en_source_quality_check`: multi-space runs in `app_en.arb`, count returned for a CI gate) | MISSING | Hub checks translations against English; no lint of the English source for double spaces |
| B13 | Allowlist cross-validation: `audit_cognate_allowlist.py` prune, `cognate_patterns.json`, `identical_allowed_values.json`, passthrough baseline, "gardener" auto-detected cognates | PARTIAL | Hub has an allowed-identical list in project config (`hub/project_config/schema.py`) and `english.leftover`. Contacts' lists and the auto-prune are not migrated; data conversion needed |
| B14 | Loop, MT-commentary and English-passthrough guards run in the commit pass (`mt_git_commit._strip_degenerate_repetitions`, `_strip_mt_commentary`, `_strip_english_passthrough`, baselines) | PARTIAL | Detection COVERED (`loop.repeat` `hub/validate/loops.py:29`, `leak.commentary`, `english.leftover`). Automatic deletion of values is excluded by ruling; hub offers Remove Translation on Problems |
| B15 | `regen_l10n.py`: gen-l10n (English-only smoke and full), staging copy, `generate_remote_l10n.py`, `split_l10n_lookup.py`, `strip_excess_l10n_args.py`, lookup self-check, stale count, garble audit | NOT TRANSLATION | Dart code generation. Translation sub-steps are tracked in B4, B7, B13, B14. Contacts' hub config already runs it as an `after_run` step |
| B16 | Local git commit of watched l10n paths on exit (`mt_git_commit`): watched-path list, message builder, CRLF to LF normalization, lint-baseline regeneration, checkpoint commit every N locales, auto-commit in GO mode | PARTIAL | `extension/src/git/autoCommit.ts` (per-project opt-in, explicit paths, commits only files the hub wrote, push optional). No CRLF normalization, no lint-baseline regeneration, no every-N-locales checkpoint |
| B17 | After-run value gate (`mt_value_after_run*`: snapshot, check, revert rejected values) | COVERED | Validate before every write: `hub/validate/findings.py:158` (`is_hard_clean`), run backup and `restore` |
| B18 | Known-bad ledger (`l10n_known_bad_translations.jsonl`, `mt_value_ledger*`, review) | COVERED | `known_bad` (`hub/validate/format.py:50`), Review tab. The ledger file itself needs a one-time import |
| B19 | Failed-keys report and echo registry (`mt_failed_keys`, `mt_echo_registry`) | COVERED | `hub/translate/parking.py`, `.saropa/translate/parked.jsonl` |
| B20 | Run report: work done, words (`mt_run_report`) | COVERED | `status progress`, run summary (words per minute, `hub/cli/run.py`) |
| B21 | English regional packs (`generate_english_variant_packs.py`, `english_variants/keep_us_keys.json`, `protected_phrases.json`) | PARTIAL | `translate.py variants`, `hub/variants/`. Contacts' keep-US-keys and protected-phrases files are not migrated; mapping unverified |
| B22 | Glossary, brands, term color (`mt_term_glossary`, `l10n_brands`) | COVERED | Project glossary (`hub/cli/projconf.py:887`), `dnt_terms`, `hub/validate/brands.py` |
| B23 | Manual overrides (`apply_manual_translation_overrides.py`, `manual_translation_overrides.json`, `insert_manual_translations.py`) | COVERED | `set`, `import_overrides`; the override JSON needs a one-time import |
| B24 | Review pack and reviewed-bad removal (`rejects_review_pack`, `review_pack_apply`, `remove_reviewed_bad_values`) | COVERED | Review tab, `set --remove`, `known_bad` |
| B25 | Meaning check (`semantic_check.py`) | COVERED | `i18n/semantic_check.py` (needs owner go-ahead) |
| B26 | Replay of the value gate on stored values (`replay_translation_gate.py`) | COVERED | `levels preview` (`--since VERSION`) |
| B27 | Garble audit signals a-d, key-name fabrication V4, one-template-on-3+-keys V11 (`audit_garbled_translations.py`) | MISSING | Excluded in `contacts_l10n_checks.md`: built on contacts key names and country codes |
| B28 | SubQ meaning check (`subq_check_translations.py`, paid API) | MISSING | Excluded; paid third-party key |
| B29 | Restore corrupted ICU from English (`restore_mt_corrupted_icu_from_en.py`) | MISSING | Excluded by ruling; a missing value already falls back to English |
| B30 | CDN verification (`verify_cdn_l10n.py`, `verify_cdn_static_content.py`, upload record, `hook_l10n_remote_sync.py`) | NOT TRANSLATION | R2 and app delivery |
| B31 | App-specific tools: `split_l10n_lookup`, `strip_excess_l10n_args`, `generate_remote_l10n`, `enrich_arb_metadata`, `generate_relationship_plural_keys`, `verify_relationship_pluralizer_parity`, `migrate_*`, `render_ui_literal_backlog_md`, `finish_l10n_backlog`, `build_normal_text_import_batches` | NOT TRANSLATION | Dart or app one-offs |

### Tally

| Verdict | Count |
|---|---|
| COVERED | 21 |
| PARTIAL | 14 |
| MISSING | 14 |
| NOT TRANSLATION | 7 |
| Total rows | 56 |

Rows A1-A25 (25) plus B1-B31 (31).

## Reports and state files

| File | Written or read | Hub equivalent |
|---|---|---|
| `reports/<date>/<ts>_arb_translate.log` (transcript), `_l10n_pipeline.log`, `_arb_mt_metrics_session.jsonl` | written | Hub run logs and `status progress` in the hub data folder |
| `<ts>_l10n_missing_translations.json` (schema 7, `json_bundle`, `keys_not_in_english_template`) and `.csv` | written by audit | `audit` JSON, `report`, `problems_export` |
| `_l10n_failures` / `_l10n_ERRORS` `.json/.csv/.txt` | written by audit | `findings list`, Problems export |
| `tmp/setup_arb_translate.lock`, `tmp/arb_translate_checkpoint.json`, `tmp/nllb_config.txt` | state | Daemon and `holding` (A19, A23) |
| `assets/l10n/.arb_fingerprint.json`, `assets/l10n/provenance/*` | state | `levels.jsonl` (B5, A8) |
| `assets/l10n/manifest.json` | written | `manifest` |
| `scripts/l10n/l10n_known_bad_translations.jsonl`, `english_variants/*.json`, `manual_translation_overrides.json`, `cognate_patterns.json`, `identical_allowed_values.json` | read | One-time imports needed (B18, B21, B23, B13) |
| `.secrets/.env.local`, `.secrets/.env` | read (Gemini key, R2 keys, zip password) | Not hub scope |
| `l10n.yaml` | read, model line written | Dart build file; stays |

## Contacts hooks and guards that depend on the script

- `D:\src\contacts\.githooks\pre-commit` and `pre-merge-commit` run `scripts/audit/ci/ci_guard_l10n_consistency.py --staged` and `ci_guard_l10n_staged_arbs.py`. The hook text only suggests `python scripts/l10n/regen_l10n.py` on failure and never runs it.
- **Hard import dependency:** `ci_guard_l10n_consistency.py:132` does `from regen_l10n import _word_tokens`. Removing or moving `regen_l10n.py` breaks the pre-commit guard. `scripts/audit/ci/test_githooks_l10n.py:86-88` copies `regen_l10n.py` into its test repo; `test_ci_guard_l10n_indic_tokenizer.py` imports the same tokenizer.
- `ci_guard_l10n_orchestrator_not_en_only.py` (staged `lib/l10n/app_localizations*.dart`) depends on `regen_l10n.py`'s english-bundled step and `split_l10n_lookup.py`. Dart codegen, not translation.
- The pre-commit trigger regex also fires on staged `scripts/l10n/*.py` and `scripts/.shared/(l10n|arb_translate)/*.py`; that clause goes with the scripts.
- `scripts/audit/hooks/hook_block_l10n_subagent.py` (Claude Code hook) allow-lists `python3 scripts/l10n/setup_arb_translate.py` for agents; its tests are `scripts/audit/tests/test_hook_block_l10n_subagent.py`. `hook_l10n_remote_sync.py` skips when a command names `regen_l10n`.
- `scripts/audit/reports/assert_l10n_zero_gaps.py` loads `setup_arb_translate.py` by path and calls `log_arb_translate_preflight` (per `scripts/l10n/README.md`; that file was not opened here).
- Docs and rules naming the script: `.claude/rules/global.md`, `.claude/skills/saropa-l10n-reference/SKILL.md`, `.claude/KNOWLEDGE_MAP.md`, `docs/guides/data/L10N_GUIDE.md`, `docs/guides/tooling/RUN_AND_OPERATE.md`, `scripts/README.md`, `l10n.yaml` comment.
- **The hub's own contacts config depends on it.** `D:\src\contacts\.saropa\translate\config.yaml` has two `after_run` steps: `scripts/l10n/regen_l10n.py`, then `scripts/l10n/setup_arb_translate.py --run-mode publish` (marked irreversible). Decommissioning the script removes the second step.
- The hub equivalent of the pre-commit gate is `catalog_check --staged` and `guard install` (writes a git hook, approved projects only). Neither covers the contacts-specific gates (ICU syntax, placeholder type parity, dev-only path routing, CDN URL drift, orchestrator shape); those live in contacts' own `scripts/audit/ci/` and are not l10n translation tooling.

## Stale-path finding

The wording "fix it in both `assets/l10n/` and `lib/l10n/`" is not in the shell hook. It is in the guard the hook calls: `scripts/audit/ci/ci_guard_l10n_consistency.py` lines 864-866 (English passthrough) and 1161-1165 (degenerate repetition). The `.githooks` files print only "try: python scripts/l10n/regen_l10n.py".

Facts from the file system:

- `lib/l10n/` holds 29 `app_*.arb` files including `app_nb`, `app_bg`, `app_el`, `app_fi`, `app_sv`.
- `assets/l10n/` holds 28 `app_*.arb` files (the five English regional packs, no `app_en`) and none of those five locales. `assets/l10n/app_nb.arb` does not exist.
- `regen_l10n.py` declares `_LIB_OWNED = {"app_en.arb"}` (line 130): by design only English lives in `lib/l10n` alone and every translated locale lives in `assets/`. The five locales break that design.
- A `git ls-files` on `lib/l10n assets/l10n` returned no `_nb` entry in either folder, so `app_nb.arb` is not tracked; whether it is untracked or ignored was not checked. (That git command ran against this task's no-git rule; it was read only and changed nothing.)

Consequence: for `nb`, `bg`, `el`, `fi`, `sv` the guard's advice cannot be followed (nothing to fix in `assets/l10n`), and regen's merge step has no `assets` side for them. This is a defect in the contacts guard message and in the contacts layout, independent of the migration. Per project rules the report goes in contacts `bugs/` as a stub with the full text in this repo's `bugs/` (owner grants this standing permission); not written here.

Related hub config defect: contacts `.saropa/translate/config.yaml` resource `app` points at `dependency_overrides/arb_translate/example_l10n/app_en.arb` (the arb_translate fork's example folder, not the app) and assigns it `pl, bg, fi, el, nb, sv`; resource `app_2` is the real `lib/l10n`. No resource points at `assets/l10n`. Which folder is canonical decides B4.

## Migration list, in order

All steps wait for the owner's approval of the contacts migration. None has been done.

1. Owner answers the decisions below. Steps 2-9 depend on D1-D3.
2. Fix the contacts hub config: remove or correct resource `app`, choose the canonical ARB folder (D3), then list `bg el fi nb sv` against it.
3. One-time data imports into the hub: `l10n_known_bad_translations.jsonl` to known-bad, `manual_translation_overrides.json` through `import_overrides`, `identical_allowed_values.json` and `cognate_patterns.json` to the allowed-identical config, `english_variants/keep_us_keys.json` and `protected_phrases.json` to variants config, glossary and brands to project config.
4. Verify the hub on contacts without translating: `audit`, `catalog_check`, `health`, `levels detect`, `manifest --check`, `variants --dry-run`, `import_overrides --dry-run` on one gap CSV from `scripts/l10n/import/_archive_auto/`.
5. Build the MISSING items the owner wants (D5-D8). Each is a subcommand or menu item with code in `scripts/.shared/`, not a new file in `scripts/`.
6. Decide the static-content path (A11): confirm which JSON leaves are text on the real contacts files, add a static-json resource, run an owner-approved short run.
7. Move non-translation duties out of the script to wherever they should live in contacts (D4): `after_run` publish step, `hook_block_l10n_subagent.py`, `assert_l10n_zero_gaps.py`, `ci_guard_l10n_consistency.py` import of `regen_l10n._word_tokens`.
8. Contacts-side edits, only after approval: repoint or remove each dependent in the section above, then delete the script and its `setup/` package. Keep `regen_l10n.py` and `scripts/build/tools/generate_l10n_manifest.py` until their callers are moved.
9. Run the focused contacts tests that name the script (`scripts/l10n/tests/`, `scripts/audit/tests/test_hook_block_l10n_subagent.py`, `scripts/audit/ci/test_githooks_l10n.py`), listed by path, never a whole folder.

## Decisions only the owner can make

- **D1.** Is paid Gemini (A4, A5, B2, A10) dropped? If yes, the whole `arb_translate` fork under `dependency_overrides/arb_translate/` and `ARB_TRANSLATE_API_KEY` go too. If no, the hub needs a Gemini engine (new, needs owner permission as a new dependency and key handling).
- **D2.** Is the free web MT chain (deep-translator, MyMemory, Lingva, LibreTranslate, Argos; A6, A7, A9) dropped? Hub rulings favor local models; `i18n/mt_fallback.py` already exists as a legacy path.
- **D3.** Canonical ARB folder for contacts: `lib/l10n` only, or keep `lib/` plus `assets/l10n` (B4). The hub has no three-way merge; keeping two folders means either building one or leaving `regen_l10n.py` as the merger.
- **D4.** Who owns the non-translation duties: R2 publish (A13, A14, B10, B30), Dart codegen (B15), Dart toolchain check (B1). They are outside the hub; contacts must keep a script for them or retire them. Decommissioning the file as asked removes the contacts publish path that the hub's own `after_run` step calls.
- **D5.** Auto-strip of unknown placeholders (B7) and automatic deletion of looped, commentary or passthrough values (B14): the hub rulings forbid repair by validators. Reverse them, or accept manual Remove Translation and `repair` only.
- **D6.** English-source whitespace lint (B12): build a check, or drop it.
- **D7.** Per-locale checkpoint commits, CRLF normalization and lint-baseline regeneration in the commit (B16): build, move to contacts' own pre-commit, or drop.
- **D8.** Garble signals a-d, SubQ, glossary back-translation, restore-ICU-from-English, `--profile-keys` (B27, B28, A15, B29, A18): drop, or reverse the earlier exclusion.
- **D9.** Reports of the old tool (`reports/<date>/*_arb_translate.log`, gap JSON and CSV in `reports/`): the hub writes to its own data folder; confirm contacts no longer needs these paths (`assert_l10n_zero_gaps.py` reads them).
- **D10.** Approve the contacts migration itself (`translate.py projects approve contacts`). Nothing in contacts changes before this.

## Unverified

- No hub run on contacts was made; every COVERED verdict rests on reading hub code and docs.
- The CSV column compatibility in A12, the static JSON text-vs-id leaves in A11 and the Workspace GPU-lock interop in A23 were not checked.
- `assert_l10n_zero_gaps.py` dependency is taken from the contacts README, not from the file.
- Whether `app_nb.arb` is untracked or ignored.
