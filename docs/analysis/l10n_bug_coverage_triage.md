# L10N bug coverage triage: 34 bug files against the hub and extension

Read-only survey. Evidence is by grep of `scripts/.shared/hub/` and `extension/src/` (paths relative to `D:\src\saropa_translate`). Nothing was run. Earlier cross-project analysis: `docs/analysis/l10n_errors_cross_project_2026.11.30.md`.

Classes: A = hub should detect (check/rule), B = hub should fix (auto-fix or button), C = hub-internal defect, D = only the owning project can fix, E = already covered.

Counts (primary class): A 3, B 1, C 9, D 10, E 11. Total 34.

## Summary table

Hub gap = the hub or extension lacks a check, fix or UI the bug calls for. Hub-bug files are in this repo's `bugs/`; contacts files are `contacts/bugs/l10n/`; saropa.com files are `saropa.com/bugs/l10n/`.

| # | Bug | Class | Hub gap | One-line action |
|---|---|---|---|---|
| 1 | configcheck_false_positive_lists_disagree_deliberate_subset | C | yes | Rule must stay silent for a deliberate subset; keep firing on a list that lost a language |
| 2 | engine_ollama_vram_check_ignores_resident_and_offload | C | yes | `offload_models` bypasses the pre-load check only after its speed is measured (owner ruling) |
| 3 | engine_output_literal_backslash_n_wrong_script_and_word_loops | E | no | Covered by the new hard checks; only the model-run proof is open |
| 4 | engine_qwen4_llamacpp_8gb_open_items | C | yes | Owner PC checks, refresh the checks file, default-model decision D7 |
| 5 | infra_created_static_json_file_turns_arrays_into_objects | C | yes | New `static_json` file must keep the English shape or be refused |
| 6 | infra_doctor_cli_one_rule_crash_ends_check | C | yes | Pass `failures` in `doctor_findings` so one raising rule becomes one note |
| 7 | infra_focused_tests_miss_sibling_and_guard_tests | C | yes | Test selection must add sibling files and source-scanning guards |
| 8 | infra_keyscan_removal_unreported_writes_without_undo | C | yes | Every removal outcome reports what was deleted and offers Undo |
| 9 | infra_problems_tab_no_ai_export_and_unclear_fix | E | partial | Export exists; "Fix" wording near the button not verified |
| 10 | infra_run_failure_causes_gaps | C | yes | Remove doubled outcome text; word dashboard helper rows with the cause |
| 11 | infra_translate_one_form_written_from_english_other | E | no | Code and guard done; one owner-approved run judges the model answers |
| 12 | proposal_extension_rating_prompt | C | no | Not a translation feature; `extension/src/ratePrompt.ts` exists; outside the l10n scope |
| 13 | contacts BUG_l10n_baselines_and_report_only_gates | A | yes | Rules for empty required-keys guard, growing baselines, report-only gate |
| 14 | contacts BUG_l10n_brand_and_glossary_protection_gaps | E | partial | Brand check and empty-glossary rule exist; NLLB input masking absent |
| 15 | contacts BUG_l10n_ios_android_locale_declarations_missing | E | no | Detected by two rules; shipping decision is the owner's |
| 16 | contacts BUG_l10n_new_garbled_translations_do_not_block | A | yes | Rule: project garble gate is report-only by default |
| 17 | contacts BUG_l10n_owner_run_gate_only_blocks_agent_sessions | E | no | `gate.owner_run_agent_only` detects it; the fix is the owner's |
| 18 | contacts BUG_l10n_plural_singular_text_dropped_by_redo | E | partial | Prevention in place; recovery of 306 dropped `=1` texts not verified as one click |
| 19 | contacts BUG_l10n_pt_variant_and_locale_resolution_gaps | E | no | `locales.pt_without_variant` with fix; Dart resolution map is the project's |
| 20 | contacts L10N_CONSISTENCY_REMAINING_UNTRANSLATED_KEYS | D | no | Owner pipeline run and baseline decision; detection exists |
| 21 | contacts L10N_PER_APP_LANGUAGE_DEVICE_CHECK | D | no | Device builds and tests the owner runs |
| 22 | contacts L10N_PUBLISH_OWNER_COMMANDS | D | no | One test command for the owner |
| 23 | saropa.com engine_qwen_hardcoded_settings_and_long_functions | D | no | Project's own `i18n_qwen.py`; hub already has matching rules |
| 24 | saropa.com infra_article_links_to_pages_gated_by_coverage | D | no | Site generator logic |
| 25 | saropa.com infra_autocommit_takes_other_sessions_page_edits | D | no | Project's commit scoping; hub already commits by explicit path |
| 26 | saropa.com infra_deploy_article_guard_scope | D | no | PowerShell deploy script |
| 27 | saropa.com infra_no_blocking_integrity_or_placeholder_gate | E | partial | `hub/guard` installs a pre-commit hook; TM integrity inside it unverified |
| 28 | saropa.com mt_tm_broken_placeholder_tokens | B | yes | Detected; no safe repair for broken `[[x]]` pairs, only retranslation |
| 29 | saropa.com mt_tm_foreign_script_text | E | partial | Detected by `script.foreign_letters`; no bulk "drop and retranslate" for TM files |
| 30 | saropa.com mt_tm_prompt_echo_and_repetition | A | yes | `length.ratio` is soft only; extreme blowups are not hard |
| 31 | saropa.com seo_english_articles_not_linked_to_translations | D | no | Site generator and sitemap code |
| 32 | saropa.com ui_active_nav_link_on_localized_pages | D | no | Project TypeScript |
| 33 | saropa.com validator_jsonld_translation_unchecked | D | no | Project's JSON-LD generator |
| 34 | saropa.com validator_placeholder_gate_counts_only | E | partial | Hub check is order-aware; project's `_same_tokens` is its own |

## Per-bug detail

### Hub-owned bugs (1-12)

1. C. Rule `locales.lists_disagree` (`hub/configcheck/rules_locales.py:311`, `_check_lists_disagree`; registered line ~511). It sees only a list's name (`_SUBSET_NAME`, line 92) and tags (`_MIN_SHARE`, line 76). Extension must show no finding for a deliberate subset. Check exists, false positive remains. No UI work.
2. C. `hub/engines/ollama.py:772` (`offload_ok`) gates the post-load check only. The owner ruled the pre-load bypass waits on a speed measurement. Check exists; nothing to build until measured.
3. E. `newline.escaped` (`hub/validate/format.py:102`), `tag.invented`, `script.foreign_letters` (`hub/validate/script.py:182, 299`), `leak.commentary` (`hub/validate/garble.py:105`), `loop.doubled` (`garble.py:336`). All listed in `hub/validate/findings.py` `HARD_IDS`/`SOFT_IDS`. Fix path: `line_break_fix` (`hub/repair/fixes.py:609`), `collapse_repeat` (`:632`); wrong-script goes to Retranslate (`hub/repair/retranslate.py:30`). Status is Fix Ready; no hub work left except closing after review.
4. C. Engine work: `hub/engines/llamacpp/`, `extension/src/screens/tabs/enginesLlamacpp.ts`. Open items are owner PC checks, a stale checks file, and default selection D7. Hub must update the checks file steps; the owner runs them.
5. C. `hub/write/create.py:53-60` `empty_catalog` returns an object for every adapter; `hub/write/commit.py:446, 661` uses it for a new file. The `static_json` adapter (`hub/adapters/_jsontext.py`, node kinds at line 41) then inserts object keys `"0"`, `"1"` where English has arrays (line ~377 notes a scalar or array in the way cannot be inserted). Needed: seed the new file from the English file's shape, or refuse. High severity: silent shape corruption of a created file. No check exists.
6. C. `hub/cli/audit.py:71` `doctor_findings` calls `configcheck.run(root, name)` without `failures`; `hub/configcheck/runner.py:156-168` isolates rules only when `failures` is passed; `hub/cli/doctor.py:52-56` catches `FileNotFoundError` only. `health` already passes `failures`. Fix: one line plus a note row. The extension reads `config_findings`, so one bad rule hides every rule's findings.
7. C. `scripts/.shared/test_select.py` (selection rules in its header). Does not add sibling test files that import the same module, nor guards that read sources with `fs`/parser (`steps.guard.test.ts`). Fix in the selector: select guard tests by the folder they scan; add "tests that import the same module as a changed test".
8. C. Gaps a-e in `hub/cli/keyscan.py` `_write` (line 428 `except BaseException`, 433 `_record_file_run`, 467-490 `BackupError` branch), extension `problems.ts:2700` `removalWritten`, `problemsModel.ts:1310`, and `hub/daemon/hub_backend.py` (path in the bug is `scripts/.shared/daemon/hub_backend.py:313`, unreviewed). Needed: report and Undo for partial, failed-backup and unreadable-answer endings. High severity (deleted translations).
9. E (partial). Export exists: `hub/problems_export/build.py:260`, `extension/src/screens/tabs/problems.ts:145` ("Export for AI"). The bug's Fix wording ("a fixed-rule edit, not a new translation") was not found in `dashboard/strings/problems.en.json` by grep; whether HEAD says it is unverified.
10. C. `extension/src/screens/tabs/issues.ts`, `problems.ts`, `overview.ts` set a note from `outcome.summary` that the run bar also shows; `dashboard/js/app.js` job rows lack the `saropa-cause:` wording. Cause logic exists (`hub/causes.py`, `extension/src/causes.ts`). Low severity.
11. E. `hub/prompts/units.py:177-287` (`source_other`, `_swapped_exact`, `_swapped_hint`) builds the swapped form from the English `=N` body; `hub/write/singular_guard.py:70` `lost_singular` refuses a value that drops the singular. Remaining step is a model run (owner "run it").
12. C, out of l10n scope. `extension/src/ratePrompt.ts` (181 lines) is wired in `extension/src/extension.ts:66`. Not part of this triage's ranking.

### contacts (13-22)

13. A. Existing: `ci.l10n_check_unwired` (`hub/configcheck/rules_hooks.py:193`), `validator.baseline_cites_missing_file` (`rules_qa_data.py:407`), `gate.owner_run_agent_only`. Missing rules: a required-keys guard file that is empty; a baseline file that grew; a gate whose default is report-only. Hub can report; baseline contents are the owner's decision (D).
14. E, with a gap. Brand check: `hub/validate/brands.py`, `dnt.count` (hard, `findings.py`), kind `BRAND` (`hub/health/kinds.py:25`). Empty glossary: `dictionary.glossary_empty` (`rules_qa_data.py:401`). Gap: no NLLB input masking (`hub/engines/nllb.py`); no new NLLB runs per owner rule, so deferred. Contacts' second brand list and Gemini prompt line are D.
15. E. `platform.ios_locales_undeclared` (`hub/configcheck/rules_catalogs.py:217`) and `platform.android_locale_config_missing`. No auto-fix: the contacts note says declaring languages changes which language a free user can pick, an owner decision.
16. A. Hub's own checks already block: hard findings stop a write and move a value to `failed` (`hub/validate/findings.py:60`). Missing: a rule that detects a project whose garble gate returns 0 unless a flag or `SAROPA_L10N_FAIL_ON_GARBLE=1` is set (nothing in `hub/configcheck/`). The owner's A/B choice on blocking is D.
17. E. `gate.owner_run_agent_only` (`hub/configcheck/rules_qa_code.py:259`). The fix is blocked by a project hook; the owner or main session applies it.
18. E (partial). Prevention: `hub/write/singular_guard.py:70`, `hub/prompts/units.py`. Recovery: `plural_fix` (`hub/repair/fixes.py:514`) with `_keyword_from_exact` (`:429`) rebuilds a form from the exact `=N` text; `REPAIRABLE` is `{PLACEHOLDER, PLURAL}` (`hub/health/fixes.py:19`). Whether Fix Plurals restores the 306 dropped `=1` texts from the old (HEAD) text is unverified.
19. E. `locales.pt_without_variant` and `locales.zh_traditional_to_simplified` (`rules_locales.py`); a button fix exists for pt with choices `br`/`pt` (`hub/issues/setting_fixes.py:16, 191`). Dart `_resolveLanguages` is the project's.
20. D. Needs the owner's pipeline and baseline growth decisions. Detection exists: `english.leftover` (soft), `loop.doubled` (soft), `loop.run` (hard). Retranslate on these needs an owner "run it".
21. D. Native builds and device checks.
22. D. One command for the owner.

### saropa.com (23-34)

23. D. `i18n_qwen.py` is the project's. Hub detects the pattern: `engine.ollama_url_hardcoded`, `engine.num_ctx_missing` (`rules_engine.py`).
24. D. `generate_pages.py` / `i18n_generate_articles.py`. Hub has no page generation.
25. D. `_is_run_output` is the project's. Hub rule `git.add_all_in_autocommit` (`rules_publish.py:133`) covers the add-all pattern; hub commits only by explicit path (CLAUDE.md).
26. D. `deploy-iis.ps1`.
27. E (partial). `hub/guard/hookfiles.py` writes the pre-commit hook and check script; extension surface `extension/src/screens/tabs/commitCheck.ts`. `ci.l10n_check_unwired` flags an unwired check. Whether the hook runs the `html_tm` markup checks against TM files is unverified. The project's baseline being count-only is D.
28. B. Detection: markup spans parse in the `html_tm` profile (`hub/spans/profiles.py:79`, `parser.py:386`), judged by `parity.count` and `parity.pair_order`. Repair: none (`REPAIRABLE` excludes `MARKUP`), so tag-mismatch (249) and placeholder (22) can only be retranslated. Needed: either a safe repair when only order or spacing differs, or a bulk "Retranslate flagged" that is one click and owner-gated.
29. E (partial). `script.foreign_letters` is general (`hub/validate/script.py:299`). Hebrew with Hangul or Kana lands in the Problems tab as `script_wrong`. Gap: no bulk "drop these TM entries" (revert to English) for 588 entries; Retranslate (`hub/repair/retranslate.py`) needs a model run. The project's own validator lacking a Hangul/Kana detector is D.
30. A. `leak.prompt`, `leak.commentary` (`garble.py:105`), `loop.echo`, `loop.run` are hard. `length.ratio` is soft (`format.py:121`, band 0.3-3.0 line 18). Gap: an output several times longer than English (4x + 10 characters in the project's rule) is only soft, and the bug lists a shorter-echo case as not covered. Promote an extreme ratio to a hard id (new id; severities never move between lists, per `findings.py`).
31. D. No hreflang or sitemap code in the hub (grep: none).
32. D. Project TypeScript.
33. D. No JSON-LD code in the hub (grep: none).
34. E (partial). Hub's markup check is order-aware (`parity.pair_order`). Project's `_same_tokens` is its own code. Unverified: a stray `[[ b ]]` left after valid tokens; one test would settle it.

## Shared root causes

| Root cause | Bugs | Hub/extension answer today |
|---|---|---|
| Weak or missing blocking gate in the project (report-only, baselined, count-only, agent-only) | 13, 16, 17, 27 | Rules `ci.l10n_check_unwired`, `validator.baseline_cites_missing_file`, `gate.owner_run_agent_only`; `hub/guard` hook. No rule for report-only defaults or growing baselines |
| Bad MT output reaches the files (typed `\n`, foreign script, loops, echo, broken tags) | 3, 28, 29, 30, 20 | Hard checks in `hub/validate/`; Problems tab; Retranslate. Gaps: soft-only length ratio, no repair for broken `[[x]]` pairs, no bulk drop |
| Plural singular lost or rewritten from English `other` | 11, 18 | Guard and prompt fix done; recovery unverified |
| Brand, glossary, variant, locale-resolution gaps | 14, 19 | Brand check, `dictionary.glossary_empty`, pt fix. NLLB masking absent |
| Native locale declarations | 15, 21 | Two detection rules; no fix by design |
| Site generator and deploy logic (hreflang, nav, JSON-LD, article links, deploy guard, qwen settings, auto-commit scope) | 23-26, 31-33 | Not translation; D |
| Hub write/undo and reporting integrity | 5, 8, 10 | Each has a defect; see ranking |
| Hub rule runner robustness and false positives | 1, 6 | Defects; see ranking |
| Hub tooling (test selection) | 7 | Defect |

## Ranked hub and extension work

1. Bug 5: seed a created `static_json` file from the English shape, or refuse (`hub/write/create.py:53`, `commit.py:446`). Silent structural corruption, High severity.
2. Bug 8: every keyscan removal ending reports what was removed and offers Undo (`hub/cli/keyscan.py:428-490`, `problems.ts:2700`, `hub_backend.py:313`). Deleted translations with no Undo, High severity.
3. Bug 6: pass `failures` in `doctor_findings` (`hub/cli/audit.py:71`) so the Issues tab shows all other rules when one raises.
4. Bug 1: stop `locales.lists_disagree` firing on a deliberate subset (`rules_locales.py:311`). Directly noisy in the Issues tab.
5. Bugs 13 and 16: new configcheck rules for report-only garble gate, empty required-keys guard and growing baselines. Closes the largest A-class gap across projects.
6. Bug 28: a repair or one-click Retranslate for `markup_broken` rows in `html_tm` catalogs; extend `REPAIRABLE` only where the fix is safe.
7. Bug 30: add a hard check for extreme length blowup (new id), keep `length.ratio` soft.
8. Bug 29: a bulk "revert flagged TM entries to English" action with Undo, so a wrong-script batch does not need a model run to clear.
9. Bug 18: verify Fix Plurals restores a dropped `=1` text from the old value; add the case to a focused test if it does not.
10. Bug 7: test-selection additions in `test_select.py`.
11. Bug 10: single outcome note per tab; cause wording for dashboard helper rows.
12. Bug 9: confirm the Fix button states "fixed-rule edit, not a new translation".
13. Bug 14: NLLB input masking, deferred until the Hebrew benchmark and an owner "run it".
14. Bugs 2 and 4: wait on owner measurement and PC checks.
15. Bug 34 edge: add one test for a stray `[[ b ]]` left after valid tokens in an `html_tm` value.

## Not hub work (owner or project)

Bugs 20-26, 31-33, plus the decisions inside 13, 15, 16, 17, 19: baseline contents, whether a free user may pick a language, blocking on garble, hook changes. Bug 12 is a separate extension feature outside this scope.
