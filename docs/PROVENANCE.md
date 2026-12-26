# Provenance of files copied from saropa_lints

Every file below was copied from the committed blob in saropa_lints (never
from its working tree) with `git show <commit>:<path>`. saropa_lints was not
modified. The `sha256` is of the copied source blob, before any adaptation
here; a file marked **adapted** has since been edited in this repo (see the
notes after the table).

Source repository: `d:\src\saropa_lints`
Source commit: `77846a46e513abc7d211893bd4c78e01f4ff0620` (Release v17.11.0)
Copied: 2026-11-29

## Adaptations

All path and safety changes go through one module,
`scripts/.shared/i18n/target_paths.py` (new):

- **Target:** modules no longer derive the extension root from their own file
  location (in saropa_lints `EXT = HERE.parent.parent` pointed at the lints
  `extension/` folder). The target comes from `SAROPA_TRANSLATE_TARGET`; when
  unset, modules fall back to `workspace/no_target_configured` inside this repo
  (git-ignored, never created). Entry points call `require_target()`, which
  exits loudly when the target is unset, missing, or protected.
- **Protection:** any path with a `saropa_lints` component is refused as a
  target or output (`is_protected`). `SAROPA_TRANSLATE_PROTECTED` adds roots.
- **Owner go-ahead:** `require_owner_go()` / `owner_go_given()` gate every model
  start, pull, download or MT run: `qwen_engine._ensure_ready` (`ollama serve`,
  `ollama pull`), `nllb_engine --setup/--probe`, `semantic_check`,
  `generate_locales`, `translate.py run`. Requires
  `SAROPA_TRANSLATE_OWNER_GO=run-it` for that run.
- **Cache:** `mt_fallback._CACHE_DIR` and `nllb_engine._config_path()` use
  `target_paths.CACHE_DIR` (`SAROPA_TRANSLATE_CACHE_DIR`, default `.cache`
  beside the package, git-ignored).
- **Tests:** new `tests/_isolation.py` (imported first by every test file) and
  `tests/conftest.py` set a temporary cache dir and remove the go-ahead and
  target variables before any pipeline import; import order is enforced.
  The per-test path redirection of `test_parallel_prefetch.py` is kept. The
  shipped-catalog audits in `test_invented_guard.py` and `test_mt_echo_guard.py`
  scanned the lints catalogs via `parents[3]`; they now scan the read-only root
  in `SAROPA_TRANSLATE_TEST_CATALOGS` and skip when it is unset.
  `test_qwen_process_hygiene.py` patches the new `_owner_go_given` gate.
- **Layout:** `extension/scripts/i18n/` -> `scripts/.shared/i18n/`;
  `extension/scripts/generate_translations.py` -> `scripts/translate.py`, now
  `scripts/.shared/commands/cmd_translate.py` (subcommand `translate.py run`, retired
  2026-11-29: the hub engine's `translate.py run` replaces it); the
  thin entry points that ran the modules via `scripts/.shared/launch.py` are now rows
  of the command table in the new `scripts/translate.py` (see "Entry point layout" below).
- Docstring usage lines inside copied modules still name the saropa_lints
  paths (`extension/scripts/i18n/...`); behavior does not depend on them.
- **Color:** `scripts/.shared/us_spelling.py` honors `NO_COLOR` and non-terminals
  (plain text, through `i18n/term_color`).

## Entry point layout

`scripts/` holds three entry points and `scripts/README.md`: `scripts/translate.py` (the
translation tools, numbered menu or subcommands), `scripts/build.py` (checks, then
tests; publish-style menu and modes, shaped like saropa_lints `scripts/publish.py`) and
`scripts/publish.py` (the extension release, ported from saropa_lints; see "Publish flow" below). The
new `scripts/translate.py` is not the old disabled one, which moved. Former locations,
moved with `git mv` or folded into the command table of `scripts/translate.py`:

| Former path | Now |
|---|---|
| `scripts/check.py` | `scripts/.shared/commands/cmd_check.py` (`build.py check`) |
| `scripts/test.py` | `scripts/.shared/commands/cmd_test.py` (`build.py test`) |
| `scripts/translate.py` | `scripts/.shared/commands/cmd_translate.py` (retired 2026-11-29; `translate.py run` is now the hub engine) |
| `scripts/bench_run.py` | `scripts/.shared/commands/cmd_bench_run.py` (`translate.py bench_run`) |
| `scripts/bench_blind_export.py` | `scripts/.shared/commands/cmd_bench_blind_export.py` (`translate.py bench_blind_export`) |
| `scripts/bench_report.py` | `scripts/.shared/commands/cmd_bench_report.py` (`translate.py bench_report`) |
| `scripts/verify_locales.py`, `check_locale_garbage.py`, `bad_translations.py`, `semantic_check.py`, `coverage_report.py` | command table rows running `scripts/.shared/i18n/<same name>.py` via `launch.run_i18n` |
| `scripts/qwen_status.py`, `scripts/nllb_status.py` | command table rows running `scripts/.shared/i18n/qwen_engine.py`, `nllb_engine.py` |
| `scripts/models.py` | command table row calling `scripts/.shared/hub/models/models_cli.py` `main` |
| `scripts/profile_storage.py` | command table row calling `scripts/.shared/hub/storage.py` `main` |
| `scripts/hooks/changelog_guard.py`, `scripts/hooks/spelling_guard.py` | `scripts/.shared/hooks/` (called there by `.githooks/pre-commit`) |

The `cmd_` prefix keeps the command files from shadowing a flat-imported module of the same
name (`scripts/.shared/` is on `sys.path`).

## Publish flow (ported 2026-11-30)

`scripts/publish.py` and `scripts/.shared/publish_flow.py` are **adapted** from the
saropa_lints release script, read from its working tree, which matched the commit below for
these files. saropa_lints was not modified.

Source commit: `522ad102e0b131ccdb385ddbc62c4f38f59a7a22` (last change to these files:
`94128627d0044eca631c47722747be3ecb1f9a4d`).

| Source | Ported as | Kept |
|---|---|---|
| `scripts/publish.py` | `scripts/publish.py` | entry with modes (dry run, full), non-interactive runs, exit codes |
| `scripts/modules/_extension_publish.py` | `publish_flow.publish_marketplace`, `publish_open_vsx`, `marketplace_credential` | `vsce publish --packagePath`, `vsce verify-pat <publisher>` for a stored login, Marketplace then Open VSX |
| `scripts/modules/_git_ops.py` | `publish_flow.tag_and_push`, `github_release`, `commit_and_push` | annotated `v<version>` tag, `gh release create` with a notes file, commit by explicit path |
| `scripts/modules/_version_changelog.py` | `publish_flow.rename_unreleased`, `unreleased_body`, `next_version` | line-anchored Unreleased heading renamed to the version, patch bump default |
| `scripts/modules/_timing.py` | `publish_console.Run` (was `scripts/publish.py` `Progress`) | per-step timing and summary |

Changes from the source:

- Checks, tests and packaging are not repeated: they run through `scripts/build.py full` and
  `scripts/build.py package` (which also checks the `.vsix` content).
- Left out: pub.dev, Dart format and analyze, rule audits, CI wait, locale coverage gate, store
  propagation polling, major-version tag, post-release version bump.
- Open VSX reads `OVSX_PAT` from the environment; the source passed it as `-p <token>` on the
  command line, where other processes can read it.
- With `.github/workflows/release.yml` committed, Open VSX is published by that workflow from the
  GitHub release with trusted publishing, and the local upload and its token are not used.
- The store uploads run before the commit, so a failed upload leaves nothing pushed.
- Progress lines show done of total, percent, the 12-hour start time and the elapsed time.

Failure prompts (added 2026-12-01, `scripts/.shared/publish_console.py`): every failure asks
[I]gnore, [R]etry or [A]bort. Patterns were read, not copied, from the sibling projects; none of
them was modified:

| Sibling file | Pattern used |
|---|---|
| saropa.com `scripts/modules/publish/step_failure_prompt.py` | the prompt text, no default answer, end of input and Ctrl+C abort, a run without a console aborts |
| saropa_drift_advisor `scripts/modules/utils.py`, `pipeline.py` | an ignored step is recorded and listed in the summary |
| saropa_drift_advisor `scripts/modules/ext_publish.py` | a hidden `getpass` paste for `OVSX_PAT`; an upload the store refuses with "already exists" or "already published" counts as done (the hub keeps the paste in memory and never saves it, and counts the refusal as done only when the line names this extension ID and exact version, never an npm `EEXIST`) |
| saropa_workspace `scripts/modules/_utils.py` (`run`) | a once-a-second elapsed timer while a captured child runs, stdin closed, `GIT_TERMINAL_PROMPT=0` and `GH_PROMPT_DISABLED=1` |
| saropa_lints `scripts/modules/_git_ops.py`, saropa_drift_advisor `scripts/modules/github_release.py` | a tag already on the release commit and an existing GitHub release count as done on a rerun |

Added beyond the siblings: a token missing from the environment is read from the Windows user and
system environment settings (registry), so one set with `setx` after the terminal opened is found
on Retry; the release commit names its paths so nothing else staged is committed.

## Unadapted entry points (fail loudly)

| Entry point | Why it is disabled |
|---|---|
| `scripts/.shared/i18n/generate_locales.py` (`main`) | Still shaped for the saropa_lints extension: curated dictionaries are lints product strings, catalog layout `package.nls*.json` + `src/i18n/locales`, reports under the target. The hub engine API is not designed yet. Its `--show/--set/--unset` cache commands are disabled with it. |
| `scripts/.shared/i18n/audit_coverage.py` | Scans lints view folders (`src/views`, `src/vibrancy/views`) and writes into the target's `reports/`. |
| `scripts/.shared/i18n/migrate_manifest_nls.py` | One-off lints manifest migration that rewrites `package.json` in place. |

Adapted and usable against a configured target: `verify_locales`,
`check_locale_garbage`, `bad_translations` (report, `--check`, `--purge` of the
local cache), `coverage_report` (`--readme` writes the target repo's README),
`locale_catalog_check`, `vram_report`; `semantic_check`, `nllb_engine`
setup/probe and Qwen start/pull also need the owner go-ahead.

The unified project check (`hub/health/`) also calls the copied checks: `verify_locales` and
`check_locale_garbage` on every translation it reads, and `bad_translations.judge_saved` for its count of
bad saved translations. For this, `bad_translations.py` gained `judge_saved` (one judge for `--check`,
`--purge` and the project check), and `check_locale_garbage.py` skips script tests for ASCII values and
uses one pattern per script. Both differ further from their saropa_lints originals.
`check_locale_garbage.expected_locales` adds the locales recorded in the target's `locale_coverage.json`
to those on disk (used by `verify_locales` too), and `qwen_engine` and `semantic_check` take the local
Ollama port from `ollama_url.py` (hub-only, not copied).

## Lints-product data kept

`dictionaries.py`, `manual_translations*.py`, `invented_repairs/*.json`,
`followup_repairs.json`, `english_allowed.json`, `invented_phrases.json` and
`bad_translations_blocklist.json` hold saropa_lints curated translations and
quality lists. They were copied because the pipeline and its tests import
them; they are translation memory, not shipped locale catalogs, and are the
input for the hub's planned shared translation memory.

## Left out

| Item | Reason |
|---|---|
| `extension/scripts/i18n/.cache/` (MT cache, provenance) | Machine-local cache; excluded by instruction. |
| Lints locale catalogs (`package.nls.<lang>.json`, `src/i18n/locales/*.json`) | Product catalogs; excluded by instruction. |
| `extension/scripts/i18n/.pytest_cache/` | Generated. |
| `extension/scripts/check_l10n_keys.py`, `test_check_l10n_keys.py`, `verify-manifest-nls-keys.mjs` | Check `l10n()` call sites in the lints TypeScript sources and manifest; not part of translation. |
| `extension/scripts/build-token-matrix.ts`, `copy-codicons.js`, `verify-tsconfig-types.mjs` | Extension build helpers. |
| `scripts/modules/_publish_*.py`, `_parallel*.py`, and the pub.dev, Dart, audit, CI-wait and locale-gate parts of `scripts/publish.py`, `_extension_publish.py`, `_git_ops.py`, `_version_changelog.py` | Dart and pub.dev release steps; the extension release parts were ported (see "Publish flow"). |
| `scripts/modules/_audit*.py`, `_tier_integrity.py`, `_rule_*.py`, `_analyze_pubspec.py`, `scripts/checks/*`, `scripts/generators/*`, `scripts/historical/*`, `scripts/dev/*`, `scripts/triage/*`, `scripts/tools/*` | Dart rule, tier, extension and pub.dev tooling. |
| `scripts/hooks/changelog_guard.py` pubspec/tag drift guard | No pubspec.yaml or release tags here; only the single-Unreleased check was kept from the source. The hub's guard also checks the open heading's form (`## [X.Y.Z] - Unreleased` or `## Unreleased`) and holds the `[log]` link check, which `build.py check` and the release run. |
| `.githooks/pre-commit` Dart gates (dart fix, recommended.yaml, category map, doc links) | Dart-only. |
| `.github/workflows/*` | All eight workflows build, test or publish Dart/extension artifacts (not copied when no remote existed; a CI proposal is WS01's job). |
| Lints plans/bugs about `l10n()` key diagnostics (`audit-scope-picker-i18n`, `l10n-checker-and-type-resolution-fixes`, `fix-l10n-param-extraction-regex`, `l10n-diagnostic-test-exclusion`, `fix-l10n-opaque-params-false-positive`, `remove-orphaned-config-suggestions-l10n-keys`, `infra_check_l10n_keys_dead_key_report_overcounts_...`) | Concern the lints extension's key checker, not translation. |
| Lints plans about locale-related Dart lint rules (`require_number_format_locale...`, `avoid_hardcoded_locale...`, `prefer_l10n_yaml_config...`, US spelling rule plans) | Lint rules for user code, not translation. |

## Ported from Saropa Contacts (2026-12-04)

Source repository: `D:\src\contacts`, commit `7bed49cc7923d72162facb9884fff4cf4a00289c`, read only (nothing run there; the four source files were clean against that commit). Patterns and thresholds were copied and the code rewritten for the hub's validator contract; no file was copied whole. The full inventory, with what was left out and why, is `docs/analysis/contacts_l10n_checks.md`.

| Hub file | Contacts source | What was taken | Adaptation |
|---|---|---|---|
| `scripts/.shared/hub/validate/garble.py` | `scripts/.shared/l10n/mt_value_gate.py` (V7/V12, V13, V14, V15, V16, V17) | Mojibake lead and continuation sets, doubled-phrase and adjacent-word rules, short-label sentence rule, comma-alternatives rule, bracketed-English rule with its name-gloss exception, one-word English rule | Soft except mojibake; no allow-list file (do-not-translate terms and "It's fine" instead); judged on translatable text runs; plural values left out of the word-count checks; English that is itself a repeat skips the doubled check |
| `scripts/.shared/hub/validate/garble.py` | `scripts/.shared/l10n/mt_output_validator.py` | Markdown bold and chat-opening patterns | Hard only when the English lacks them |
| `scripts/.shared/hub/validate/garble.py` | `scripts/audit/ci/ci_guard_l10n_icu_syntax.py` | Code-artifact and stray-fragment patterns | One check, `leak.code`, hard only when the English lacks them |
| `scripts/.shared/hub/configcheck/rules_catalogs.py` (`arb.template_placeholder_unused`) | `scripts/l10n/tools/sync_arb_placeholders.py` | Declared placeholder names versus names in the template text | Reported with a fix sentence instead of rewritten, because removing a name changes the generated code and its callers |

## Third-party packages shipped in the install file

| Package | Version | Source | License | Shipped files |
|---|---|---|---|---|
| `@vscode/codicons` | 0.0.46-24 | npm registry (integrity in `extension/package-lock.json`) | CC BY 4.0 (Microsoft) | `dist/codicon.css`, `dist/codicon.ttf`, `LICENSE`, unmodified |
| `flag-icons` | 7.6.0 | npm registry tarball (`npm pack`), https://github.com/lipis/flag-icons | MIT (Panayiotis Lipiridis) | 49 files of `flags/4x3/*.svg` and `LICENSE`, unmodified, in `dashboard/flags/`; the list is in `dashboard/js/screens/flags.js`. `au.svg`, `ie.svg` and `nz.svg` in the same folder are not from this package: they were drawn for this project (the Union Jack paths are those of its `gb.svg`) |
| Unicode CLDR / ICU data (derived tables, no files) | CLDR 49, 47 (Node.js ICU 77.1), 38.1 (Windows ICU 68.2) | see each module's docstring | Unicode License v3 | category and ordinal tables in `hub/validate/cldr_plurals.py` (full notice) and `hub/validate/ordinal_forms.py` (points to it; added in the WS19 license review, `docs/RELEASE.md`) |

## Copied files

All files under `scripts/.shared/i18n/tests/` also gained the `import _isolation` line (not marked individually).

| Destination | Source path | sha256 (source blob, first 16) | State |
|---|---|---|---|
| `scripts/.shared/i18n/README.md` | `extension/scripts/i18n/README.md` | `22af58cbe164abed` | verbatim |
| `scripts/.shared/i18n/audit_coverage.py` | `extension/scripts/i18n/audit_coverage.py` | `dc757692cf45fb55` | adapted |
| `scripts/.shared/i18n/bad_translations.py` | `extension/scripts/i18n/bad_translations.py` | `47e4cf42acf4e3cc` | adapted |
| `scripts/.shared/i18n/bad_translations_blocklist.json` | `extension/scripts/i18n/bad_translations_blocklist.json` | `779e68f89a630470` | verbatim |
| `scripts/.shared/i18n/check_locale_garbage.py` | `extension/scripts/i18n/check_locale_garbage.py` | `30106d3e35080e3f` | adapted |
| `scripts/.shared/i18n/coverage_report.py` | `extension/scripts/i18n/coverage_report.py` | `ff152de54150717d` | adapted |
| `scripts/.shared/i18n/dictionaries.py` | `extension/scripts/i18n/dictionaries.py` | `94f9423a12ce589e` | verbatim |
| `scripts/.shared/i18n/english_allowed.json` | `extension/scripts/i18n/english_allowed.json` | `29ce37553f752da6` | verbatim |
| `scripts/.shared/i18n/followup_repairs.json` | `extension/scripts/i18n/followup_repairs.json` | `f27efcadd935a369` | verbatim |
| `scripts/.shared/i18n/generate_locales.py` | `extension/scripts/i18n/generate_locales.py` | `dbf12e5a3a333277` | adapted |
| `scripts/.shared/i18n/invented_phrases.json` | `extension/scripts/i18n/invented_phrases.json` | `e70a970dae47f7f0` | verbatim |
| `scripts/.shared/i18n/invented_repairs/ar.json` | `extension/scripts/i18n/invented_repairs/ar.json` | `abb3a97d6a9a72ef` | verbatim |
| `scripts/.shared/i18n/invented_repairs/bn.json` | `extension/scripts/i18n/invented_repairs/bn.json` | `0a4be19f6e274dae` | verbatim |
| `scripts/.shared/i18n/invented_repairs/de.json` | `extension/scripts/i18n/invented_repairs/de.json` | `ef2198fee99b6e25` | verbatim |
| `scripts/.shared/i18n/invented_repairs/es.json` | `extension/scripts/i18n/invented_repairs/es.json` | `475559186a7ffec0` | verbatim |
| `scripts/.shared/i18n/invented_repairs/fa.json` | `extension/scripts/i18n/invented_repairs/fa.json` | `e4062aeb2fe50051` | verbatim |
| `scripts/.shared/i18n/invented_repairs/fil.json` | `extension/scripts/i18n/invented_repairs/fil.json` | `25dc6cf9921426c8` | verbatim |
| `scripts/.shared/i18n/invented_repairs/fr.json` | `extension/scripts/i18n/invented_repairs/fr.json` | `b597e94baf973061` | verbatim |
| `scripts/.shared/i18n/invented_repairs/he.json` | `extension/scripts/i18n/invented_repairs/he.json` | `3d6ab736f591b9fe` | verbatim |
| `scripts/.shared/i18n/invented_repairs/hi.json` | `extension/scripts/i18n/invented_repairs/hi.json` | `c22db24f8c0a524e` | verbatim |
| `scripts/.shared/i18n/invented_repairs/id.json` | `extension/scripts/i18n/invented_repairs/id.json` | `b0d858f3bff724b8` | verbatim |
| `scripts/.shared/i18n/invented_repairs/it.json` | `extension/scripts/i18n/invented_repairs/it.json` | `d66764558db7741a` | verbatim |
| `scripts/.shared/i18n/invented_repairs/ja.json` | `extension/scripts/i18n/invented_repairs/ja.json` | `caa981a6da403944` | verbatim |
| `scripts/.shared/i18n/invented_repairs/ko.json` | `extension/scripts/i18n/invented_repairs/ko.json` | `1bbad9ffe75111db` | verbatim |
| `scripts/.shared/i18n/invented_repairs/nl.json` | `extension/scripts/i18n/invented_repairs/nl.json` | `22f37c2c51c82819` | verbatim |
| `scripts/.shared/i18n/invented_repairs/pl.json` | `extension/scripts/i18n/invented_repairs/pl.json` | `f623641cd7691523` | verbatim |
| `scripts/.shared/i18n/invented_repairs/pt.json` | `extension/scripts/i18n/invented_repairs/pt.json` | `521f0b3379e3fd8a` | verbatim |
| `scripts/.shared/i18n/invented_repairs/ru.json` | `extension/scripts/i18n/invented_repairs/ru.json` | `52c50034be1dc03d` | verbatim |
| `scripts/.shared/i18n/invented_repairs/sw.json` | `extension/scripts/i18n/invented_repairs/sw.json` | `1f84c4c32a87f6d1` | verbatim |
| `scripts/.shared/i18n/invented_repairs/th.json` | `extension/scripts/i18n/invented_repairs/th.json` | `8a79aa685b1372ce` | verbatim |
| `scripts/.shared/i18n/invented_repairs/tr.json` | `extension/scripts/i18n/invented_repairs/tr.json` | `1e998a53282dbc1f` | verbatim |
| `scripts/.shared/i18n/invented_repairs/uk.json` | `extension/scripts/i18n/invented_repairs/uk.json` | `38f0c876e0f2701a` | verbatim |
| `scripts/.shared/i18n/invented_repairs/ur.json` | `extension/scripts/i18n/invented_repairs/ur.json` | `4aaa67e037a1f6e6` | verbatim |
| `scripts/.shared/i18n/invented_repairs/vi.json` | `extension/scripts/i18n/invented_repairs/vi.json` | `866997f59b1f1805` | verbatim |
| `scripts/.shared/i18n/invented_repairs/zh.json` | `extension/scripts/i18n/invented_repairs/zh.json` | `f8161605c25a8f86` | verbatim |
| `scripts/.shared/i18n/json_io.py` | `extension/scripts/i18n/json_io.py` | `7ee880a7e752d30c` | verbatim |
| `scripts/.shared/i18n/locale_catalog_check.py` | `extension/scripts/i18n/locale_catalog_check.py` | `01aa3c05f834be65` | verbatim |
| `scripts/.shared/i18n/manual_translations.py` | `extension/scripts/i18n/manual_translations.py` | `f59197d01426a35a` | verbatim |
| `scripts/.shared/i18n/manual_translations_followups.py` | `extension/scripts/i18n/manual_translations_followups.py` | `941f6b6cd162cfbe` | verbatim |
| `scripts/.shared/i18n/manual_translations_gaps.py` | `extension/scripts/i18n/manual_translations_gaps.py` | `84facaed31472fcd` | verbatim |
| `scripts/.shared/i18n/manual_translations_invented.py` | `extension/scripts/i18n/manual_translations_invented.py` | `549e172acaa6a32f` | verbatim |
| `scripts/.shared/i18n/manual_translations_mt_leaks.py` | `extension/scripts/i18n/manual_translations_mt_leaks.py` | `7ea76781dfca7981` | verbatim |
| `scripts/.shared/i18n/manual_translations_surfaces.py` | `extension/scripts/i18n/manual_translations_surfaces.py` | `310e226f6ddc1d78` | verbatim |
| `scripts/.shared/i18n/migrate_manifest_nls.py` | `extension/scripts/i18n/migrate_manifest_nls.py` | `a458faa884145eb7` | adapted |
| `scripts/.shared/i18n/mt_fallback.py` | `extension/scripts/i18n/mt_fallback.py` | `2b9c55a476f95f91` | adapted |
| `scripts/.shared/i18n/nllb_engine.py` | `extension/scripts/i18n/nllb_engine.py` | `65102dec40e10ec5` | adapted |
| `scripts/.shared/i18n/qwen_engine.py` | `extension/scripts/i18n/qwen_engine.py` | `f3b1f09ce3ae44d3` | adapted |
| `scripts/.shared/i18n/requirements.txt` | `extension/scripts/i18n/requirements.txt` | `63c8c5a1d32f86af` | verbatim |
| `scripts/.shared/i18n/semantic_check.py` | `extension/scripts/i18n/semantic_check.py` | `08d6902119107656` | adapted |
| `scripts/.shared/i18n/term_color.py` | `extension/scripts/i18n/term_color.py` | `04d613d45980545b` | verbatim |
| `scripts/.shared/i18n/tests/test_bad_translations.py` | `extension/scripts/i18n/tests/test_bad_translations.py` | `6da4b6aa9c0cf9c7` | verbatim |
| `scripts/.shared/i18n/tests/test_cache_only_mapping.py` | `extension/scripts/i18n/tests/test_cache_only_mapping.py` | `35f0ad74f33a82d4` | verbatim |
| `scripts/.shared/i18n/tests/test_coverage_report.py` | `extension/scripts/i18n/tests/test_coverage_report.py` | `0266a895c5dae7d1` | verbatim |
| `scripts/.shared/i18n/tests/test_english_fallback_guard.py` | `extension/scripts/i18n/tests/test_english_fallback_guard.py` | `a79bf26294b02826` | verbatim |
| `scripts/.shared/i18n/tests/test_existing_translations.py` | `extension/scripts/i18n/tests/test_existing_translations.py` | `a7f6889188e121b8` | verbatim |
| `scripts/.shared/i18n/tests/test_invented_guard.py` | `extension/scripts/i18n/tests/test_invented_guard.py` | `012d722f56fab733` | adapted |
| `scripts/.shared/i18n/tests/test_locale_catalog_check.py` | `extension/scripts/i18n/tests/test_locale_catalog_check.py` | `c5a649b883df07e7` | verbatim |
| `scripts/.shared/i18n/tests/test_mt_echo_guard.py` | `extension/scripts/i18n/tests/test_mt_echo_guard.py` | `511b64f67e928bcc` | adapted |
| `scripts/.shared/i18n/tests/test_mt_fallback.py` | `extension/scripts/i18n/tests/test_mt_fallback.py` | `f73d42d19d532df7` | adapted |
| `scripts/.shared/i18n/tests/test_mt_provenance_modes.py` | `extension/scripts/i18n/tests/test_mt_provenance_modes.py` | `889d1d7518e0cfc0` | verbatim |
| `scripts/.shared/i18n/tests/test_nllb_engine.py` | `extension/scripts/i18n/tests/test_nllb_engine.py` | `ae3d3133b701dea9` | verbatim |
| `scripts/.shared/i18n/tests/test_nllb_wiring.py` | `extension/scripts/i18n/tests/test_nllb_wiring.py` | `9c360bd15a5bbecd` | verbatim |
| `scripts/.shared/i18n/tests/test_parallel_prefetch.py` | `extension/scripts/i18n/tests/test_parallel_prefetch.py` | `10d6767708ec0fed` | verbatim |
| `scripts/.shared/i18n/tests/test_phrase_split.py` | `extension/scripts/i18n/tests/test_phrase_split.py` | `ed2db7647e911a3b` | verbatim |
| `scripts/.shared/i18n/tests/test_progress.py` | `extension/scripts/i18n/tests/test_progress.py` | `6060ad2fa5a2dd66` | verbatim |
| `scripts/.shared/i18n/tests/test_qwen_process_hygiene.py` | `extension/scripts/i18n/tests/test_qwen_process_hygiene.py` | `9cdb1322a0244b1a` | adapted |
| `scripts/.shared/i18n/tests/test_report_path.py` | `extension/scripts/i18n/tests/test_report_path.py` | `a018f111d43d0bb8` | verbatim |
| `scripts/.shared/i18n/tests/test_semantic_check.py` | `extension/scripts/i18n/tests/test_semantic_check.py` | `98fcaff9b1fad45f` | verbatim |
| `scripts/.shared/i18n/tests/test_verify_locales.py` | `extension/scripts/i18n/tests/test_verify_locales.py` | `2fdfac094e81b53e` | verbatim |
| `scripts/.shared/i18n/tests/test_vram_report.py` | `extension/scripts/i18n/tests/test_vram_report.py` | `8f4d500f63dfe78c` | verbatim |
| `scripts/.shared/i18n/translator.py` | `extension/scripts/i18n/translator.py` | `743d2fde214d1e7d` | verbatim |
| `scripts/.shared/i18n/tree_translate.py` | `extension/scripts/i18n/tree_translate.py` | `feb279a453086af7` | verbatim |
| `scripts/.shared/i18n/verify_locales.py` | `extension/scripts/i18n/verify_locales.py` | `761a4d9e197930d8` | adapted |
| `scripts/.shared/i18n/vram_report.py` | `extension/scripts/i18n/vram_report.py` | `b11b061dbf8f82a0` | verbatim |
| `scripts/.shared/commands/cmd_translate.py` (retired 2026-11-29, file removed) | `extension/scripts/generate_translations.py` | `acf7d465ebadbe71` | adapted |
| `scripts/.shared/hooks/spelling_guard.py` | `scripts/hooks/spelling_guard.py` | `d41f32c471afcf9e` | adapted |
| `scripts/.shared/us_spelling.py` | `scripts/modules/_us_spelling.py` | `1e5291894c412981` | adapted |
| `scripts/.shared/tests/test_us_spelling.py` | `scripts/modules/tests/test_us_spelling.py` | `afba09632cf56b2b` | adapted |
| `scripts/.shared/commit_msg_trailers.py` | `scripts/modules/strip_commit_msg_trailers.py` | `1a3116caa5adca9b` | adapted |
| `.githooks/commit-msg` | `.githooks/commit-msg` | `aaaae9c1bb047b14` | verbatim |
| `.githooks/prepare-commit-msg` | `.githooks/prepare-commit-msg` | `52fefcf507b1a9da` | verbatim |
| `LICENSE` | `LICENSE` | `92c2f5bf48feb8d8` | verbatim |
| `CODE_OF_CONDUCT.md` | `CODE_OF_CONDUCT.md` | `b75e2fa505d67152` | verbatim |
| `.github/ISSUE_TEMPLATE/config.yml` | `.github/ISSUE_TEMPLATE/config.yml` | `a8cf692e43ccd596` | adapted |
| `.github/ISSUE_TEMPLATE/bug_report.yml` | `.github/ISSUE_TEMPLATE/bug_report.yml` | `dc6cf2abef018280` | adapted |
| `.github/ISSUE_TEMPLATE/feature_request.yml` | `.github/ISSUE_TEMPLATE/feature_request.yml` | `e3d5edc87fa77d80` | adapted |
| `bugs/ISSUE_REPORT_GUIDE.md` | `bugs/ISSUE_REPORT_GUIDE.md` | `fd4bf7ac89685b44` | adapted |
| `plans/history/2026.12/2026.12.13/porting_i18n_pipeline.md` | `plans/PORTING_i18n_pipeline_pending_signoff.md` | `08ed538795b441f5` | verbatim; archived 2026-12-13 with a note |
| `plans/history/2026.12/2026.12.13/add_15_programmer_locales.md` | `plans/deferred/ADD_15_PROGRAMMER_LOCALES.md` | `0fc68df0206606b4` | verbatim; archived 2026-12-13 with a note |
| `plans/history/2026.12/2026.12.13/ext_translation_status_screen.md` | `plans/deferred/ext_translation_status_screen.md` | `62cc429707f72213` | verbatim; archived 2026-12-13 with a note |
| `plans/history/2026.12/2026.12.13/extension_localization_guide.md` | `plans/guides/EXTENSION_LOCALIZATION_GUIDE.md` | `6ec0064eaaf66785` | verbatim; archived 2026-12-13 with a note |
| `plans/history/2026.06/2026.06.10/extension-translation-pipeline-nllb-i18n.md` | `plans/history/2026.06/2026.06.10/extension-translation-pipeline-nllb-i18n.md` | `b376ec7415b17d9d` | verbatim |
| `plans/history/2026.06/2026.06.10/i18n_brand_identifier_shield_and_nllb_phrase_split.md` | `plans/history/2026.06/2026.06.10/i18n_brand_identifier_shield_and_nllb_phrase_split.md` | `21da5f03ef7d02cf` | verbatim |
| `plans/history/2026.06/2026.06.10/i18n-manual-gap-fill-bn-fa.md` | `plans/history/2026.06/2026.06.10/i18n-manual-gap-fill-bn-fa.md` | `2c4e1f20fa553c08` | verbatim |
| `plans/history/2026.06/2026.06.10/publish-audit-only-no-translate.md` | `plans/history/2026.06/2026.06.10/publish-audit-only-no-translate.md` | `f305f515b45f3689` | verbatim |
| `plans/history/2026.06/2026.06.11/extension_language_coverage_gating.md` | `plans/history/2026.06/2026.06.11/extension_language_coverage_gating.md` | `e5a36f82881defb5` | verbatim |
| `plans/history/2026.06/2026.06.11/i18n_audit_report_datetime_stamped_paths.md` | `plans/history/2026.06/2026.06.11/i18n_audit_report_datetime_stamped_paths.md` | `6c19016862e8dae5` | verbatim |
| `plans/history/2026.06/2026.06.11/i18n_dashboard_tooltip_mt_cleanup.md` | `plans/history/2026.06/2026.06.11/i18n_dashboard_tooltip_mt_cleanup.md` | `485813c516910541` | verbatim |
| `plans/history/2026.06/2026.06.11/i18n_manual_translation_fixes.md` | `plans/history/2026.06/2026.06.11/i18n_manual_translation_fixes.md` | `9ff8edb489414e80` | verbatim |
| `plans/history/2026.06/2026.06.11/i18n_phrase_split_and_progress_bar.md` | `plans/history/2026.06/2026.06.11/i18n_phrase_split_and_progress_bar.md` | `beb6596e2ddbf5e3` | verbatim |
| `plans/history/2026.06/2026.06.12/i18n-manual-locale-translation-fixes.md` | `plans/history/2026.06/2026.06.12/i18n-manual-locale-translation-fixes.md` | `0e0a33ba5a781f35` | verbatim |
| `plans/history/2026.06/2026.06.13/i18n_translation_tooling_free_threaded_and_menu.md` | `plans/history/2026.06/2026.06.13/i18n_translation_tooling_free_threaded_and_menu.md` | `5f2a64e845f0157b` | verbatim |
| `plans/history/2026.06/2026.06.14/i18n_curated_passthrough_de_fa_coverage_gaps.md` | `plans/history/2026.06/2026.06.14/i18n_curated_passthrough_de_fa_coverage_gaps.md` | `a75cf73a8347aac9` | verbatim |
| `plans/history/2026.06/2026.06.14/SHARED_INFRA_VSCODE_I18N.md` | `plans/history/2026.06/2026.06.14/SHARED_INFRA_VSCODE_I18N.md` | `b0d19542141be6d1` | verbatim |
| `plans/history/2026.06/2026.06.14/translation_generator_cancel_finishes_locale.md` | `plans/history/2026.06/2026.06.14/translation_generator_cancel_finishes_locale.md` | `69d04abe96f3a537` | verbatim |
| `plans/history/2026.06/2026.06.18/i18n-brand-shield-and-skip-heuristic.md` | `plans/history/2026.06/2026.06.18/i18n-brand-shield-and-skip-heuristic.md` | `6be6365473c5f038` | verbatim |
| `plans/history/2026.06/2026.06.24/quiet-publish-locale-audit-and-crlf-warnings.md` | `plans/history/2026.06/2026.06.24/quiet-publish-locale-audit-and-crlf-warnings.md` | `e791b5b59c7b7fa8` | verbatim |
| `plans/history/2026.07/2026.07.29/i18n_nllb_to_qwen_migration.md` | `plans/history/2026.07/2026.07.29/i18n_nllb_to_qwen_migration.md` | `8a5dd2d832eb8405` | verbatim |
| `plans/history/2026.08/2026.08.07/i18n-false-positive-missing-translations.md` | `plans/history/2026.08/2026.08.07/i18n-false-positive-missing-translations.md` | `7e516155bcd7526e` | verbatim |
| `plans/history/2026.08/2026.08.07/i18n-placeholder-template-skip.md` | `plans/history/2026.08/2026.08.07/i18n-placeholder-template-skip.md` | `704eb4bf6bc392f9` | verbatim |
| `plans/history/2026.08/2026.08.15/extension_mt_fallback_manual_translation_fix.md` | `plans/history/2026.08/2026.08.15/extension_mt_fallback_manual_translation_fix.md` | `74f20882fe713b18` | verbatim |
| `plans/history/2026.08/2026.08.16/fil-analyzer-plugin-mt-regression.md` | `plans/history/2026.08/2026.08.16/fil-analyzer-plugin-mt-regression.md` | `b02d824780eae371` | verbatim |
| `plans/history/2026.08/2026.08.16/mt-cache-save-memory-error.md` | `plans/history/2026.08/2026.08.16/mt-cache-save-memory-error.md` | `84c8d4fc8628fafe` | verbatim |
| `plans/history/2026.08/2026.08.28/i18n_deferred_qwen_provisioning.md` | `plans/history/2026.08/2026.08.28/i18n_deferred_qwen_provisioning.md` | `2c3677e5950ccc1f` | verbatim |
| `plans/history/2026.08/2026.08.31/generate-translations-auto-commit.md` | `plans/history/2026.08/2026.08.31/generate-translations-auto-commit.md` | `5d32b9fb8f160948` | verbatim |
| `plans/history/2026.09/2026.09.02/i18n_close_translation_gaps.md` | `plans/history/2026.09/2026.09.02/i18n_close_translation_gaps.md` | `8cc6e92e82de7d48` | verbatim |
| `plans/history/2026.09/2026.09.05/fix-stale-i18n-dictionary-keys.md` | `plans/history/2026.09/2026.09.05/fix-stale-i18n-dictionary-keys.md` | `ce8453c6445af3ce` | verbatim |
| `plans/history/2026.09/2026.09.05/i18n-dictionary-keyword-passthroughs.md` | `plans/history/2026.09/2026.09.05/i18n-dictionary-keyword-passthroughs.md` | `68bb8f1e246becea` | verbatim |
| `plans/history/2026.09/2026.09.05/infra_translation_engine_orphans_llama_server_processes.md` | `plans/history/2026.09/2026.09.05/infra_translation_engine_orphans_llama_server_processes.md` | `ce58b6f56905fd25` | verbatim |
| `plans/history/2026.09/2026.09.07/i18n_cognates_approval_list.md` | `plans/history/2026.09/2026.09.07/i18n_cognates_approval_list.md` | `b6abe801d6e6307b` | verbatim |
| `plans/history/2026.11/2026.11.20/bad_translation_detector_and_l10n_key_gate.md` | `plans/history/2026.11/2026.11.20/bad_translation_detector_and_l10n_key_gate.md` | `1245e3a752e6fc61` | verbatim |
| `plans/history/2026.11/2026.11.24/i18n_pubguard_manual_translations.md` | `plans/history/2026.11/2026.11.24/i18n_pubguard_manual_translations.md` | `ed75978546d46d7f` | verbatim |
| `plans/history/2026.11/2026.11.26/accepted_findings_f5_translations_and_baseline_date.md` | `plans/history/2026.11/2026.11.26/accepted_findings_f5_translations_and_baseline_date.md` | `815dc334104d71b1` | verbatim |
| `plans/history/2026.11/2026.11.27/infra_translation_hand_repairs_remaining_quality.md` | `plans/history/2026.11/2026.11.27/infra_translation_hand_repairs_remaining_quality.md` | `02d0d2afd77622b0` | verbatim |

New files (no saropa_lints source): `scripts/.shared/i18n/target_paths.py`, `scripts/.shared/i18n/tests/_isolation.py`, `scripts/.shared/i18n/tests/conftest.py`, `scripts/.shared/launch.py`, `scripts/.shared/commands/cmd_check.py`, `scripts/.shared/commands/cmd_test.py`, `scripts/translate.py` (current file: replaces the thin entry points), `scripts/build.py`, `scripts/.shared/entry_console.py`, `.githooks/pre-commit`, `scripts/.shared/hooks/changelog_guard.py` (reduced rewrite), `CONTRIBUTING.md`, `SECURITY.md`, `scripts/README.md`, `docs/INTEGRATION_saropa_lints.md`, `.gitattributes`.
