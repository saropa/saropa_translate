# Translation pipeline decommission and UI density

The hub was extended to own the whole translation pipeline (translate, check, fix, commit) so that the per-project scripts `D:\src\contacts\scripts\l10n\setup_arb_translate.py` and `D:\src\saropa.com\scripts\setup_arb_translate.py` can be retired, and the extension screens were reduced in density without removing any information. Most of the pipeline and density work was built and tested at the Python and extension-test level; the extension TypeScript was never compiled and nothing was viewed in a real VS Code window.

## Objective

- Retire the two per-project scripts by making the hub own translate, check, fix and commit. Publish, Dart codegen and toolchain steps stay project-specific scripts hooked through `after_run` presets.
- Reduce UI density without hiding information. Information is never removed from screens; it is moved behind info tooltips and labeled expanders.

Rulings recorded:

- D1 and D2: paid Gemini and free web translators removed; local models only.
- D3: languages nb, bg, el, fi and sv are kept. The contacts hub config is fixed (resource `app` pointed at the arb_translate example folder) and then migrated.
- D4: superseded. The hub hooks into bespoke publish and codegen scripts via `after_run`.
- D5: the extension fixes problems itself, with backup and Undo.
- D6: English-source whitespace lint built.
- D7: checkpoint commits, CRLF normalization and lint-baseline regeneration built behind "commit after review".
- saropa.com D1: the hub owns extraction and page build. Not yet built.
- `CLAUDE.md` scope rule rewritten accordingly.

## What changed

Surveys (in `docs/analysis/`):

- `contacts_setup_arb_translate_decommission.md` (56 rows)
- `contacts_pipeline_missed_duties.md` (59)
- `saropa_com_pipeline_decommission.md` (75)
- `changelog_missed_duties.md` (77)
- `issues_vs_problems_pages.md`
- `ui_density_audit.md`
- `survey_reconciliation.md` (corrected counts; 23 de-duplicated remaining gaps)

Pipeline and UI built:

- After Translating Setup step: per-project, off until allowed, with a picker and a Details fold.
- Issues merged into Problems with one Fix N Problems button. A History toggle holds the Issues record. Retranslate only queues.
- Density limits applied: Translate (27 to 5 controls), Languages (9 to 5), Settings (19 to 5), Review (17 to 6), Engine (headline plus 4 sections, about 6 controls per section). Settings sections reopen on a new warning.
- Repeated and runaway text repair: `repair --revert-repeats` (collapse, or revert to English, with one Undo), plus a Thai/Indic `loop.run` fix.
- English whitespace lint, required-keys class, brand scan, length hints, untracked-translation sample.
- Per-language checkpoint commits, CRLF normalization, lint-baseline step.
- Run-start and run-end placeholder cleanup with backup, Undo and protection guards.
- Validator guards: `markup.spacing` hard check, empty edge pair, relaxed masking for more than 18 stand-ins, endonyms, echo names, passthrough terms, control-token stripping, legacy provenance protection, subprocess decode. Validator version 17.

## Review findings and fixes

Six important findings fixed:

1. Passthrough tokens were too broad.
2. A Joiner key was skipped.
3. Repeat collapse failed for unspaced languages.
4. Placeholder cleanup bypassed guards and touched all languages.
5. ICU branch deletion.
6. `after.js` showed a warning without a plain-view fix.

Nits fixed: OEM decoding, CSV formula injection, lazy loop table, parity punctuation, spelling "labelled", echo key patterns moved to project config.

## Tests

- 27 hub Python test files pass, one process each (listed in the survey run).
- `build.py check` passes.
- About 21 extension test files pass through the type-stripping loader.
- New tests: `after.tab`, `problems.fixall`, `translate.density`, `languages.density`, `engines.density`, `review.screen` additions, `settings.tab` additions, `test_repair_repeats`, `test_health_sourcelint`, `test_run_placeholder_cleanup`, `test_markup_token_spacing`, `test_review_fixes_py`, and others.

## Not verified

- Extension TypeScript never compiled (the `typescript` package is not installed; nothing was installed).
- `style.guards.test.ts` never run.
- `screens.host` fails to load in the loader (`child_process` `SpawnOptions`).
- Inventory registry suites need a compile of `extension/out`; failures 1 and 2 are not confirmed gone.
- Nothing viewed in a real VS Code window.
- fr and ar strings for the new keys fall back to English.
- Placeholder cleanup does not route through `commit_value`, so it cannot edit `@key.placeholders`.

## Open items

- Owner decisions: D8 (garble signals, per-locale speed profile), D9 (old report paths such as `assert_l10n_zero_gaps.py` reads), D10 (approve the contacts migration). Nothing in contacts or saropa.com was edited.
- Contacts Idrettsdag value `Helse- og idrettsdag\nIdrettsdag` is not flagged by hub repeat detection (line-break separated). The QA-queue report `bugs/qa_queue/contacts_mt_nb_taiiku_no_hi_name_repeat_loop.md` is owned by the tool.
- saropa.com extraction, page build, SEO and sitemap not built.
- R2 publish rewiring through `after_run` and the contacts config fixes are pending approval.
- Model-dependent tools (back-translation audit, SubQ, glossary round trip) need the owner's "run it".
- `origin/main` was history-rewritten by another process during the work; local hashes differ.
- Leftover worktrees `agent-a76c279b195f55a7f` and `agent-af9e82f6649468546` and branch `wt-validators` still exist locally.
