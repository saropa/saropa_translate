# Contacts migration: hub config and read-only audit

Phase 1 of the contacts migration. Owner approved D10 (migration), dropped D8 items (speed profile, garble V4/V11, ICU restore), and approved D9 (repoint the zero-gaps check to hub reports; not done yet). Nothing in `D:\src\contacts` was edited. No model, translation, engine or `SAROPA_TRANSLATE_OWNER_GO` was used.

## 1. Approval

`translate.py projects list` already shows `contacts: D:\src\contacts (migration approved)`; `migration_approved: true` is in `%LOCALAPPDATA%\saropa-translate\registry.yaml`. `projects approve` (a typed yes by the owner, not an agent action) was not run, so nothing was re-approved.

## 2. Hub-side config

Where settings live (`hub/cli/projconf.py`): the tool's copy `<data>\project_configs\<name>.json`, then the project file, then detection. For contacts the project holds `.saropa-translate\config.yaml` (the hub's folder name) and an older twin `.saropa\translate\config.yaml`; both are identical apart from the order of the last five languages. The hub data folder had no `contacts.json`.

| Item | Before | After |
|---|---|---|
| `project_configs\contacts.json` | absent | created by `projconf D:\src\contacts change --op set-source --value lib/l10n/app_en.arb` |
| Resources | `app` = `dependency_overrides/arb_translate/example_l10n` (pl, bg, fi, el, nb, sv only) and `app_2` = `lib/l10n` | one resource, `app_2`, source `lib/l10n/app_en.arb`, pattern `lib/l10n/app_{file_tag}.arb`, all languages |
| Languages (`locales`) | 28 (bg, el, fi, sv, nb already listed) | 28, unchanged |
| `after_run` | 2 steps: `regen_l10n.py`, `setup_arb_translate.py --run-mode publish` | same 2 steps, unchanged |
| Registry `locales` (background-run limit) | 24: ar bg bn de es fa fil fr he hi id it ja ko pl pt ru sw th tr uk ur vi zh | 28 (adds el, fi, nb, sv) via `projects set-locales contacts ...` |

Notes:
- No command renames a resource, so the surviving resource is named `app_2`, not `app`. It points at the canonical folder (D3). Renaming needs a hand edit of the config.
- `projconf ... save --apply` (writes into the project) was not run. The project's own `config.yaml` still holds the old `app` resource; the project's file wins over the tool's copy when it exists (`hub/project_config/schema.py:load`). Until contacts' `.saropa-translate\config.yaml` is saved or edited, commands that load the project by name still read the old resources (see variants and manifest below).

## 3. Audit commands and results

Update 2026-12-14: the blocker is gone. `app_bn.arb` was resolved with Resolve Conflict (run `resolve-conflict-20261214T060022Z-aa09bbc5`), and `translate.py audit contacts --out D:\tmp\contacts_audit.json` now reads the live project (no snapshot) and ends with no invalid-JSON error: 28 languages x 27,236 template keys, 140,548 missing, 92,509 findings, 4 config-level findings (all `audit.orphan_key`). A first run at 1:05 AM was stopped by its 15-minute limit with no output; the second run took about 7 minutes (1:20 AM to 1:27 AM). Both were read-only: no model, no translation. The Command table below is from the earlier snapshot run; `catalog_check`, `health`, `manifest` and `variants` were not re-run.

| Command | Result |
|---|---|
| `translate.py audit contacts --doctor` | Exit 1: `app_bn.arb` invalid JSON (above). |
| `translate.py audit <snapshot> --doctor --out audit.json` | OK. 28 languages x 27,236 template keys. 142,013 missing, 91,801 findings, 4 config findings (all `audit.orphan_key`). 19 config checks listed. |
| `translate.py catalog_check <snapshot> --fail-on any --fail-on-missing --fail-on-orphans --format json` | ok=false. 7,684 failing hard findings, 142,013 missing, 12 orphan keys, 0 repeated, 0 settings. No baseline exists. |
| `translate.py health <snapshot> --json` | state ok. 27,236 texts, 7,119 broken, 94,439 warnings, 142,013 missing, 0 unused. |
| `translate.py manifest contacts --check --arb-dir assets/l10n --template lib/l10n/app_en.arb` | Out of date: `templateKeys` and every locale listed (ar bn de en_AU en_CA en_GB en_IE en_NZ es fa fil fr he hi id it ja ko pl pt ru sw th tr uk ur vi zh). Nothing written. bg, el, fi, nb, sv have no file in `assets/l10n`, so the manifest cannot list them. |
| `translate.py variants contacts --dry-run --json` | 0 locales, 0 writes. The project's old config lists no `en_*` locale, so the five regional English packs in `assets/l10n` are not seen. Needs the config change saved into the project, or a resource for `assets/l10n`. |
| `translate.py import_overrides contacts <gap csv> --dry-run` | Cannot import: the file must be JSON with an `overrides` list. Contacts' gap CSVs (`scripts/l10n/import/_archive_auto/*/*_all_gaps_NN.csv`, columns `row_type,locale_code,message_key,locale_value`) are not readable. A CSV-to-overrides converter does not exist in the hub. |
| `levels detect` | Not run. The old per-key provenance in `assets/l10n/provenance/` is not read by the hub. |
| Model-starting commands (`run`, `semantic_check`, `engines`, `redo run`) | Skipped. |

### Per-language counts (live audit of D:\src\contacts, 2026-12-14)

Findings = all audit findings (hard and soft). `catalog_check` failing counts are not re-run; the earlier snapshot values are in git history.

| Language | Template keys | Present | Missing | Findings (audit) |
|---|---|---|---|---|
| ar | 27,236 | 27,088 | 148 | 932 |
| bn | 27,236 | 26,608 | 628 | 1,077 |
| de | 27,236 | 26,107 | 1,129 | 1,332 |
| es | 27,236 | 26,214 | 1,022 | 1,715 |
| fa | 27,236 | 26,651 | 585 | 1,430 |
| fil | 27,236 | 26,026 | 1,210 | 2,248 |
| fr | 27,236 | 21,944 | 5,292 | 2,316 |
| he | 27,236 | 17,778 | 9,458 | 1,343 |
| hi | 27,236 | 26,192 | 1,044 | 1,105 |
| id | 27,236 | 21,091 | 6,145 | 1,398 |
| it | 27,236 | 20,166 | 7,070 | 2,587 |
| ja | 27,236 | 26,501 | 735 | 1,987 |
| ko | 27,236 | 26,501 | 735 | 2,283 |
| pl | 27,236 | 16,635 | 10,601 | 1,538 |
| pt | 27,236 | 21,376 | 5,860 | 1,826 |
| ru | 27,236 | 15,880 | 11,356 | 1,529 |
| sw | 27,236 | 12,270 | 14,966 | 1,604 |
| th | 27,236 | 26,447 | 789 | 1,827 |
| tr | 27,236 | 15,882 | 11,354 | 1,082 |
| uk | 27,236 | 18,295 | 8,941 | 1,599 |
| ur | 27,236 | 25,018 | 2,218 | 1,184 |
| vi | 27,236 | 15,152 | 12,084 | 960 |
| zh | 27,236 | 26,501 | 735 | 4,188 |
| bg | 27,236 | 27,041 | 195 | 26,642 |
| el | 27,236 | 26,517 | 719 | 26,209 |
| fi | 27,236 | 26,181 | 1,055 | 209 |
| sv | 27,236 | 4,376 | 22,860 | 79 |
| nb | 27,236 | 25,622 | 1,614 | 280 |
| Total | | 622,060 | 140,548 | 92,509 |

Orphan keys (in a locale, not in English): `fixTidyActionHideContact`, `fixTidyMenuHideMonth`, `messageRestartAppToSeeChanges` in each of bg, el, fi, nb (12).

### Mismatches versus the old tool

- Template: hub 27,236 non-metadata keys in `lib/l10n/app_en.arb` versus old audit 26,691 (+545). The hub reads the file as it is now; the old numbers are from an earlier run. Cause of the 545 is unverified.
- he: 9,458 vs 8,900 (+558). pl: 10,601 vs 10,437 (+164). sw: 14,966 vs 14,436 (+530). he and sw differ by about the template growth; pl differs by 164 only. Unverified why.
- bg and el: 195 and 719 missing; findings 26,642 and 26,209, almost all `script.wrong`: the values are not in Cyrillic or Greek script, so those files hold English stand-ins. "Present" (27,041 and 26,517) counts them as present. A key-present count therefore overstates real coverage for bg and el. Old tool numbers for these two were not supplied.
- sv: 4,376 present, 22,860 missing; the largest gap.
- ja, ko, zh each show exactly 735 missing.

## 4. What the hub cannot read or do yet

- `lib/l10n/app_bn.arb`: resolved (Resolve Conflict, run `resolve-conflict-20261214T060022Z-aa09bbc5`); project-wide hub commands on contacts read it again. The git merge step that left it is the owner's.
- `assets/l10n` (ARBs for en regional packs, manifest, `cognate_patterns.json`, `identical_allowed_values.json`, `provenance/`): no resource points there; the hub config covers `lib/l10n` only (D3).
- Contacts gap CSVs (import): format not accepted.
- Old provenance and known-bad ledger: need the one-time imports (decommission doc, migration step 3).
- `levels detect`, `redo`, any run: not run (model gate; levels file is the contacts project's own).

## 5. Contacts-side edits still needed (none made)

| # | File | Change |
|---|---|---|
| 1 | `D:\src\contacts\.saropa-translate\config.yaml` and `D:\src\contacts\.saropa\translate\config.yaml` | Replace the two resources with the one in the hub copy (`app_2`, `lib/l10n`). Easiest: `translate.py projconf D:\src\contacts save --preview` then `--apply` (writes into the project; approved now). Add a resource for the `assets/l10n` regional English packs if `variants` should see them. |
| 2 | same config, `after_run` step 2 | Remove `scripts/l10n/setup_arb_translate.py --run-mode publish` when the script is retired, or point it at the replacement publish script (D4). Step 1 `scripts/l10n/regen_l10n.py` stays. |
| 3 | `D:\src\contacts\scripts\audit\reports\assert_l10n_zero_gaps.py` lines 4, 24, 39 | Stop loading `scripts/l10n/setup_arb_translate.py` by path and calling `log_arb_translate_preflight`. Read the hub's audit/catalog report for contacts instead (D9) and exit 1 when missing is above 0, or call `translate.py catalog_check contacts --fail-on-missing`. |
| 4 | `D:\src\contacts\scripts\audit\ci\ci_guard_l10n_consistency.py` line 132 | `from regen_l10n import _word_tokens`: keep `regen_l10n.py` or move `_word_tokens` into a module under `scripts/audit/ci/` and import it there. Same for `scripts/audit/ci/test_githooks_l10n.py` (lines 86-88) and `test_ci_guard_l10n_indic_tokenizer.py`. |
| 5 | `D:\src\contacts\scripts\audit\hooks\hook_block_l10n_subagent.py` lines 20, 106, 126 | Drop `setup_arb_translate` from the allow-list and regex once the script is gone; update `D:\src\contacts\scripts\audit\tests\test_hook_block_l10n_subagent.py` (lines 35, 54-56, 82-89, 126). |
| 6 | `D:\src\contacts\.githooks\pre-commit` line 29 and `pre-merge-commit` line 31 | Trigger regex `scripts/(l10n|\.shared/(l10n|arb_translate))/.*\.py` goes with the retired scripts; `assert_l10n` stays if item 3 keeps the file. |
| 7 | `D:\src\contacts\scripts\audit\ci\ci_guard_l10n_manifest_fresh.py` | Reads `generate_l10n_manifest.py` by path; keep that tool, or switch to `translate.py manifest contacts --check`. The manifest is now reported out of date for every locale (section 3). |
| 8 | `D:\src\contacts\lib\l10n\app_bn.arb` | Done: markers resolved. Finish or abort the git merge and stage the file. |
| 9 | Docs naming the script: `.claude/rules/global.md`, `.claude/skills/saropa-l10n-reference/SKILL.md`, `.claude/KNOWLEDGE_MAP.md`, `docs/guides/data/L10N_GUIDE.md`, `docs/guides/tooling/RUN_AND_OPERATE.md`, `scripts/README.md`, `l10n.yaml` comment | Update after the script is removed. |
| 10 | bug stub for the `nb/bg/el/fi/sv` guard advice ("fix it in both assets/l10n and lib/l10n") in `ci_guard_l10n_consistency.py` lines 864-866 and 1161-1165 | Open from the earlier survey; with D3 (`lib/l10n` canonical) the advice text itself needs rewording. |

Not done: D9 repointing, any contacts edit, any run.
