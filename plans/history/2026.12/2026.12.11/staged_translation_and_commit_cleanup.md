# Staged translation and commit cleanup

Three defects are closed. A project cleanup that its commit check needs ran only after the commit, so the commit changed nothing it should have; differently worded plural pairs and two causes of texts staying untranslated were not resolved; and engine answers were written with no holding area and no hard check against looped or repeated words.

## What changed, per commit

- `6b252058` before-commit after-run step. An after-run step can be set to "Before a commit" (Setup > Languages). It runs right after translations are written, the automatic commit waits for it, and a failed step stops the commit. The Saropa Contacts ready-made step uses it; earlier steps keep "After translations are written". Touches `extension/src/git/autoCommit.ts`, `extension/src/services/afterRunAuto.ts`, `scripts/.shared/hub/cli/after_run.py`, `presets.py`, `schema.py`, `docs/contracts/after-run.v1.md`, strings in en/ar/fr.
- `93ef70da` plural pairs and untranslated texts. Where `one` serves exactly 0 and 1 and the English has `=1` and no `=0`, Fix Plural Texts turns `one` into `=0`; the validator accepts that added `=0` (validator version 13). The ladder splits at line breaks when the model lost them and rejoins byte for byte. A text with nothing to translate (placeholders and punctuation) is written as it is instead of parked as an English copy (`has_words`).
- `783e9301` plan for staged translation with a holding database and CPU audit (`plans/history/2026.12/2026.12.13/staged_translation_cpu_audit.md`).
- `aa7132e7` holding database and loop checks. Every engine answer is stored in a per-project holding database, judged by the write path's own checks with no model, and written only when it passes, pinned to the text on disk. A stopped run's answers are saved by the next run, a background job, or Save Them Now on Translate (`holding --write`, backup and Undo). An unreadable holding file stops the run before any model call and is moved aside, never deleted (Set Aside and Start Fresh). New hard checks `loop.echo` and `loop.run` (validator 14, prompt version 10); a text held for repeated words appears on Problems with Write by Hand, Accept as Is and Translate Again. Adds the `holding` command, `holding.v1` contract, the holding check kind and Translate card, causes `repeated_words_held` and `holding_damaged`.
- `2fbb3799` loop allowance. English that repeats a word of the same length may be sounded out one copy longer ("Knock knock!" as "Toc, toc, toc !"); English that repeats nothing gets no allowance.
- Review-round test repairs (this report's commit): `test_backend_builders.test_run_dispatch_builds_backend` passed a bare `object()` as plan, and `_dispatch` now reads `plan.run_id`; the stub plan now carries `run_id`. `test_validate_engine_output.DoubledWordTests.test_hindi_double_is_soft` pinned the old soft result for "No" as "नहीं नहीं"; that text is now the hard `loop.echo`, pinned in a new test, and the soft case is kept with a longer sentence.

## Review result

No code defect found in the five commits' production code. CHANGELOG has one Unreleased section, each group once, one line per bullet. No new file in the `scripts/` root. New tests (`test_holding_flow`, `test_holding_store`, `test_cli_holding`, `test_validate_loop_hard`) import `_isolation`.

## Tests run

Each Python file in its own process from its folder, cache isolated, owner go-ahead unset. Result: all passed except the known pre-existing failure `test_accept_held_pins.test_newer_answer_than_the_one_shown_is_refused` (1 failure, left alone).

- Passed: test_daemon_skipped_languages, test_after_run (55), test_app_files, test_causes, test_cli_holding, test_cli_levels_preview, test_cli_run_locale, test_duplicate_keys, test_engine_element_notes, test_engine_followups, test_engine_ladder, test_engine_prompts, test_engine_run, test_health_speed, test_held_reasons, test_holding_flow, test_holding_store, test_llamacpp_setup, test_manifest_create, test_nearby_texts, test_plural_forms, test_plural_literal_keyword, test_plural_number_hardening, test_progress, test_prompt_locale_names, test_redo, test_retranslate_selection, test_run_preview, test_runaway_refusal, test_saropa_com_support, test_singular_one_source, test_translate_idle_gap, test_validate_contract, test_validate_garble, test_validate_locale_script, test_validate_loop_hard, test_validate_soft, test_variants_script, test_write_commit, test_write_source_scan, test_project_mode, test_entry_dispatch (53, 1 skipped).
- Failed before the repair, passed after: test_backend_builders (4), test_validate_engine_output (25).
- `test_select` is a helper module with no tests (exit 5, not a failure).
- Extension: `tsc -p .` with the project's installed TypeScript, exit 0. `node --test out/test/unit/<name>.test.js` passed for afterRun (19), finish.controller (34), finish.git (17), problems.held (38), problems.controller (117), problems.reasons (4), causes (26), inventory (20), activity (7), translate.controller (126), translate.screen (85), checks.scheduler (46), repair.status (34), overview.kinds (13), languages.tab (47). The known `steps.guard` failure was not in these files and was not run.
- `scripts/build.py check`: PASS (syntax, US spelling, changelog).

## Warnings on touched screens and their fixes

- Translate, holding card, unsaved texts: Save Them Now; when changes to the project are not allowed the card offers Allow Changes. Result, progress and Undo show in the same card.
- Translate, holding card, unreadable holding file: Set Aside and Start Fresh; the file is a link and the old file is kept, never deleted.
- Problems, text held for repeated words: Write by Hand (starts from the suggestion with the repeat removed), Accept as Is (refused with the reason and what to do when both loop checks fail), Translate Again.
- Finish and Setup > Languages, before-commit step: a failed step stops the commit and the card states the step's own error; the step is retried by the next run. Per-screen wording was not re-audited in this pass: unverified.

## Known gaps

- ar and fr locale strings for the new text (holding card, repeated-words rows, before-commit wording where new) are not written; they come from a translation run that needs the owner's go-ahead.
- `loop.run` allows one extra copy beyond the English's own repeat.
- The Ollama-log work is not part of this report.

## Hardening

A second read covered the parts of `6b252058` and `aa7132e7` the first review skipped (Finish, Languages and Translate screens, `afterRunAuto.ts`, `autoCommit.ts`, schema, presets, holding card).

- Fixed: a refused push on Finish with no push target had no button. `finish.js` now draws Open Source Control beside it; a screen test pins it.
- No-space languages (Chinese, Japanese, Thai, Lao, Khmer, Burmese): `loop.echo` returns nothing for them by design (`_NO_SPACE`). `loop.run` needs a separator between copies, so an ordinary unspaced sentence is not held; an unspaced loop stays the soft `loop.repeat`; the repair returns nothing instead of failing. `NoSpaceLanguageTests` in `test_validate_loop_hard.py` pins these with fake text.
- Open gap, unchanged: the word-run pattern uses `\w`, which does not match combining marks, so a spaced loop in Thai or an Indic script with vowel marks ("บันทึก บันทึก บันทึก") reads as the soft `loop.doubled`, not the hard `loop.run`. This holds fewer texts, never more. Closing it needs a validator version bump and a decision on the false-hold risk: unverified.
- Warnings on Finish and Setup > Languages were listed; each has its button or a plain sentence saying what to do and where. The holding card's Set Aside button is drawn only on a host that issues one-click tokens; the VS Code panel always does.
- Tests: the Python files covering the touched modules (52 files plus `test_entry_dispatch`) passed, each in its own process; `test_accept_held_pins` passed in this run. Extension: `tsc -p .` clean; afterRun, finish.controller, finish.screen, languages.tab, style.guards, problems.held, translate.controller, translate.screen, causes, inventory passed. `scripts/build.py check` PASS.
