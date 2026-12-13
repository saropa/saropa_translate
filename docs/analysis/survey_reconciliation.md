# Survey reconciliation: five survey docs against the changelog and git history

Read only. Nothing was run, edited (apart from this file), installed or written to git. The five survey docs are unchanged.

## What was covered

| Source | Covered |
|---|---|
| `CHANGELOG.md` | All 1,015 lines read in full, every section from [0.3.0] to [0.9.0] - Unreleased (16 sections). `CHANGELOG_HISTORY.md` (older than 0.3.0) was not read |
| `git log main` | 1,210 commits (2026-11-29 to 2026-12-13). All 168 commits of the last 3 days listed by subject. Whole history filtered by subject for guards, repair, restore, publish, after_run, glossary, provenance, RTL, plural, placeholder, static_json, html_tm, hook, baseline, brand, variant (about 120 subjects scanned). Drilled into: `72422ea3`, `829cd895`, `df74db71`, `13d5bdf9`, and the added-file list of the last 3 days (`--name-status`). Diffs of the other commits were not read; `git log --stat` was not read in full |
| Code spot checks | `hub/configcheck/rules_gates.py` and `rules_locales.py` (rule list and names only), `hub/validate/leaks.py:36` (control-token regex) |

No commit or changelog line in the 1,210 commits touches R2 or CDN publish, zip packaging, `flutter gen-l10n` or Dart codegen, HTML extraction or page build, a web or paid MT engine, or sitemap and hreflang output. Every "publish" hit is the hub's own release script (`publish.py`, `publish_flow.py`), not the contacts or saropa.com publish.

Verdict rule used: COVERED, PARTIAL, MISSING as in each survey. A hub step that only runs the old script (`after_run`, "Before a commit") is wiring, not a port, so it does not raise a verdict. The doc 4 labels (UNVERIFIED, RULED) are kept and mapped.

Version label correction: surveys cite "0.8.1" for `length.blowup`, the stray `[[ b ]]` check and the `static_json` list refusal. No 0.8.1 section exists; those lines are in [0.9.0] - Unreleased.

## Corrected counts

| Survey | Old COVERED / PARTIAL / MISSING | New COVERED / PARTIAL / MISSING | Other (unchanged) | Rows |
|---|---|---|---|---|
| 1. contacts_setup_arb_translate_decommission | 21 / 14 / 14 | 23 / 14 / 12 | NOT TRANSLATION 7 | 56 |
| 2. contacts_pipeline_missed_duties | 1 / 19 / 39 | 1 / 21 / 37 | none | 59 |
| 3. saropa_com_pipeline_decommission | 19 / 20 / 30 | 19 / 23 / 27 | NOT TRANSLATION 6 | 75 |
| 4. changelog_missed_duties (duty rows A1-A34) | 5 / 7 / 3, plus UNVERIFIED 15, RULED 4 | 5 / 12 / 2, plus UNVERIFIED 12, RULED 3 | rows B, C, D not verdict rows (see section 4) | 34 verdict rows (77 total) |
| 5. issues_vs_problems_pages (15 finding and recommendation rows) | 1 / 1 / 13 | 1 / 5 / 9 | S1-S9 are inventory rows, no verdict | 15 (+9 inventory) |

## 1. contacts_setup_arb_translate_decommission

Rows not listed keep their verdict. Evidence for the unchanged rows was re-checked; nothing in the changelog covers them.

Verdict changes:

| Row | Old | New | Evidence |
|---|---|---|---|
| A19 `--resume-last`, checkpoint | PARTIAL | COVERED | [0.4.3] Added "A running translation has a Pause button: the texts already written are kept and the run waits ... also after the editor restarts" and Internal "Kept paused runs are v 2 (args as first started)", which keeps the locale filter; [0.6.0] Added `redo run` takes `--pause-file` and `--started-at`; [0.8.0] Added "Translated texts are no longer lost when a run stops" |
| B21 English regional packs | PARTIAL | COVERED | [0.4.3] Internal "Regional varieties (WS27 task 3)": project config `varieties` with `keep_base_keys` and `protected_phrases` (`varieties.en` is `english_variants`); task 11 `add-keep-base`, `add-variety-phrase`. The destination for contacts' keep-US-keys and protected-phrases files exists; only the one-time data import remains (same standing as B18, B23) |
| B4 two-folder merge, drift report | MISSING | PARTIAL | [0.7.0] Added "The tool finds which files the app actually reads (such as contacts' `assets/l10n`, copied from `lib/l10n`)", `after_run app-files`, and Updated "App files not updated now compares the app's files with the translation files text by text". Drift report and Run Update covered; three-way merge, `sync_arb_placeholder_meta` and restore-from-assets are not |
| B27 garble signals | MISSING | PARTIAL | [0.5.0] Added "Check > Problems finds more damaged translations, ported from the Saropa Contacts checks" and Internal `hub/validate/garble.py` (validator version 7). Key-name fabrication V4 and one-template V11 are still not ported |

Evidence refinements, no verdict change:

| Row | Note |
|---|---|
| B14 | Detection is `loop.echo` and `loop.run` hard checks ([0.8.0] Fixed "Answers that said a word twice ... are now refused"), chat reply and code "never written" ([0.5.0]), plus Remove Bad Translations with Undo ([0.5.0] Updated). English-passthrough strip at commit is still detection only; stays PARTIAL. `loop.repeat` named in the survey is the soft check for unspaced languages |
| B16 | [0.8.0] Fixed "A project cleanup that its commit check needs can now run before the commit" covers the cleanup-before-commit tail; CRLF normalization, lint-baseline regeneration and every-N-locales commits are not in any entry. Stays PARTIAL |
| B17, B26 | [0.8.0] Added "every answer is stored first, checked with no model, and only then written" strengthens COVERED |
| A17 | [0.8.0] Added Setup > Engine Ollama folder Clean Up and Move; extra evidence |
| A11 | [0.9.0] Fixed "A new `static_json` language file is refused when the English file contains a list" documents one limit; text-versus-id leaves still unverified. Stays PARTIAL |
| A23 | [0.6.0] Fixed "One model run at a time" covers the in-tool lock; Workspace extension lock-name interop is still not in any entry. Stays PARTIAL |
| A18 | [0.5.0] Added "Try on This Project's Texts" previews 10, 20 or 50 texts per model; no per-locale speed ranking. Stays MISSING |

## 2. contacts_pipeline_missed_duties

Verdict changes:

| Row | Old | New | Evidence |
|---|---|---|---|
| Q5 required keys | MISSING | PARTIAL | [0.9.0] Added "The Issues tab now reports a required-keys guard file with an empty list ..." (commit `829cd895`, rule `gate.required_keys_empty`). The hub reads the guard file and flags a broken one, and missing-key detection (`catalog_check --fail-on-missing`, [0.4.3]-era health rows) flags every key absent in a locale, which includes the required ones. No separate required-key class that must not fall back to English |
| D12 toolchain checks | MISSING | PARTIAL | [0.5.0] Added "each runs with a Python chosen on this PC from the installs found with their versions (`after_run <folder> interpreters` ...)", Python version requirement stops a script before it starts; [0.8.0] Fixed "a missing Python package is named in plain words with a Copy Command button". Dart and Flutter discovery, `arb_translate` fork version and zip libraries are still not covered |

Evidence refinements, no verdict change:

| Row | Note |
|---|---|
| D1 `regen_l10n.py` | [0.8.0] "Before a commit" timing and [0.5.0] project scripts as steps wire the old script in; wiring only, no port. Stays MISSING |
| Q1 | Orphan `l10n.<key>` call sites map to keyscan "texts the code uses that the English file lacks" ([0.5.0] Fixed, Reports) and baseline ratchet to `catalog_check --init-baseline` ([0.5.0] Internal) plus `validator.baseline_grew` ([0.9.0] Added first bullet). Remaining gaps: dev-only-path rule, cross-locale placeholder type. Stays PARTIAL |
| D9, D10 | `locales.lists_disagree` (`hub/configcheck/rules_locales.py`) scans project text files for locale lists and, since [0.9.0] Fixed "A language list the project marks with a `l10n: subset` comment", honors deliberate subsets. Whether it reads `saropa_supported_locales.dart` and the Gradle list is unverified. Stay PARTIAL |
| D11 | [0.5.0] auto-commit "commits only the files of the languages the tool wrote" plus push; no release hook. Stays PARTIAL |
| Q22 | [0.4.2] Fixed "asks the model for the next text while the previous one is being checked" and bench of 1, 2, 4 concurrent requests are static; no wall-clock Ollama restart watchdog, no hill-climb governor. Stays PARTIAL |
| Q6 | `hub/l10n/hardcoded.py` scans the hub itself. [0.5.0] Fix Literal Text is a project-settings fix, not a Dart literal scan. Stays MISSING |
| P1-P21 (except P2, P3, P5) | No entry anywhere. P20 (rollback) has nothing to port |
| Q3, Q8, Q9, Q11, Q14, Q16, Q17, Q20, Q21, Q24 | No entry |

## 3. saropa_com_pipeline_decommission

Verdict changes:

| Row | Old | New | Evidence |
|---|---|---|---|
| C6 sentence-level split | MISSING | PARTIAL | [0.6.2] Added "a plural form or a long text split into sentences also sees its whole English message" (the hub splits long texts into sentences); [0.8.0] Fixed "they are sent again one line at a time and put back together with the original line breaks". Per-sentence provenance lists are still not written (one value per key) |
| A5 `--pages` scope | MISSING | PARTIAL | [0.4.3] Added "`translate.py run <project> --resource <file>` to run one language file only"; resources are per-catalog in the config. The default exclusion of `articles-generated` is not set for saropa.com |
| A9 `--diff` snapshot | MISSING | PARTIAL | [0.6.0] Added Translate language table "the change since the last check and Progress over time". Per language only; no page-by-locale matrix |

Evidence refinements, no verdict change:

| Row | Note |
|---|---|
| C11 | `length.blowup` is in [0.9.0] Fixed ("A translated value longer than 4 times its English plus 10 characters"), validator version 15 |
| B5 | Flush cadence question is answered by [0.8.0] Added (every answer stored first); stays COVERED |
| B10 | `hub/validate/leaks.py:36` matches `</?think>`, `<\|..\|>`, `[INST]` and `/no_think`, with `test_validate_leaks.py` |
| C12 | [0.9.0] `validator.baseline_grew` concerns a project's baseline file; the saropa.com rewritten-every-run stub is separate. Stays PARTIAL |
| E11 | `locales.lists_disagree` can detect drift among hand-copied lists; no single source. Stays PARTIAL |
| E2 | [0.6.0] Added right-to-left layout of held-card texts is a display feature, not output `dir`. Stays MISSING |
| B1, B3, B13, D1-D7, E1, E3-E10, E13, E15, A4, A10, A15-A17, A19 | No entry |

## 4. changelog_missed_duties

Rows A1-A34 carry verdicts. Rows B (limits), C (guards) and D (UI reach) are statements and test wishes; they were re-checked and are noted at the end of this section.

Verdict changes:

| Row | Old | New | Evidence |
|---|---|---|---|
| A7 repeat check on Bengali, Hindi, Thai | UNVERIFIED | PARTIAL | [0.5.0] Fixed "Garble warnings no longer flag correct doubled words, Indic words that differ by a vowel sign"; commit `72422ea3` adds `NoSpaceLanguageTests` (Chinese, Japanese, Thai, Lao, Khmer, Burmese) in `test_validate_loop_hard.py`; its body records an open Thai and Indic combining-mark gap for the hard `loop.echo` check |
| A9 resume keeps mode | UNVERIFIED | PARTIAL | [0.4.3] Internal "Kept paused runs are v 2 (args as first started)": a resume reuses the first args. `--preview` resume specifically is untested |
| A19 list-valued provenance | UNVERIFIED | PARTIAL | `html_tm` reads string, list and object provenance per survey 3 row C10 (`html_tm.py:72-172`) and [0.7.0] Added made-by record. No regression test named in any entry |
| A20 prune provably wrong entries | RULED | PARTIAL | [0.5.0] Updated "Remove Bad Translations (Undo leaves texts saved again since)"; [0.9.0] Added "Revert N Texts to English ... wrong-script translations ... one run with one backup and Undo". User-triggered bulk removal exists; the old script's automatic prune before a fill does not |
| A21 control tokens | MISSING | PARTIAL | `hub/validate/leaks.py:36` flags `/no_think`, `<\|im_end\|>`, `<\|endoftext\|>` shapes with `test_validate_leaks.py`; [0.5.0] "a chat reply or program code in place of the translation ... never written". No changelog bullet, and no strip-before-write. Stored values are listed on Problems |

Unchanged with a note: A5 stays RULED ([0.8.0] "Before a commit" is wiring). A6 stays PARTIAL (Remove Bad Translations exists; no bulk cleanup of old repeats by default). A24 stays MISSING: [0.9.0] token repair concerns spacing inside `[[ a ]]`, not spaces around a token. A23, A25, A26 (no endonym handling found in `hub/validate`), A22, A30, A31, A34, A1-A4, A15, A18 stay UNVERIFIED or MISSING with no entry found.

Rows B, C, D:

- B1-B14 all still hold. B5 and the top-gap list cite "0.8.1"; read "0.9.0 Unreleased". B9: [0.9.0] Added first bullet now reports a garble gate that blocks only with a flag.
- C rows: C7 now has `72422ea3` (unspaced-language fixtures), Indic combining-mark gap open. C13: [0.5.0] "`repair --json` and every other JSON command now print UTF-8" only. C19 covered by [0.6.5]. All other C rows: no test entry found.
- D rows rest on `extension/src/inventory.ts`, not on the changelog; no changelog line changes them.
- Top-gap list changes: 2 (A21) falls to detection-only; 8 (A6/B1) falls to a cleanup choice, not a missing tool.

## 5. issues_vs_problems_pages

This survey is a screen inventory plus a recommendation, not a duty matrix. Row ids assigned here: S1-S9 screens (inventory, no verdict), X1-X5 "where the two screens disagree" bullets, W1-W3 the 7.11 check bullets, M1-M7 recommendation parts (M1 one screen named Problems, M2 one header unit, M3 one Fix N Problems button, M4 History filter, M5 report form and developer card to the bottom, M6 trend strip into the filter, M7 `issues` tab id as an alias). Old verdicts follow the survey's own statement of the state.

No entry or commit merges Issues into Problems. The survey's "Work this implies" list is still not started.

| Row | Old | New | Evidence |
|---|---|---|---|
| X1 two names, two units | MISSING | PARTIAL | [0.5.0] Updated "The Problems and Issues tab badges name their unit in the tooltip ('9 broken texts'; '3 open issues: one per kind of problem in one language')". Names still differ |
| X5 two fix engines, two Undos | MISSING | PARTIAL | [0.5.0] Internal "`issues fix --apply` records a whole-file Undo of its backup ... so `restore --run ID --apply` undoes it file by file" and "Shared Undo for reversible actions". One Undo mechanism at the backup layer; two screens still own fix buttons |
| W3 Reports without a fix | MISSING | PARTIAL | [0.8.0] Fixed "The Commit, Reports and Logs screens read more plainly: ... warnings carry their fix and log button" (commit `95f84ce2`). The "N texts block a release" row was not re-read |
| M3 one Fix N Problems button | MISSING | PARTIAL | Problems has "Fix N Texts by Rule" with Undo ([0.5.0] Updated); Issues has "Fix N Issues Automatically" ([0.8.0] Fixed). Two buttons, not one |
| W1 Issues 7.11 | PARTIAL | PARTIAL | More sentences: [0.9.0] Added first bullet (guard-file rows say what the owner decides and where); [0.4.0] Fixed "Audit > Issues shows what to edit, with a link to the file". The link-only lead for text, unused and extra issues remains |
| W2 Problems 7.11 | COVERED | COVERED | [0.9.0] Added Problems Fix for `[[x]]` token spacing, or one sentence naming that no automatic fix is safe |
| X2, X3, X4, M1, M2, M4, M5, M6, M7 | MISSING | MISSING | No entry. [0.5.0] Updated made tab-opening buttons text links; the lead is still a link to Problems |

Inventory rows with an update only: S1 gained token repair and revert-to-English ([0.9.0]); S2 gained gate, baseline and garble-gate rules ([0.9.0]); S3, S4, S5 had wording fixes ([0.8.0], commits `36cd52f3`, `95f84ce2`); S8 notice wording fixed ([0.9.0] Fixed "more texts translated wrongly" notification, `688b65c4`); S6, S7, S9 no change.

## Items in [0.9.0], [0.8.0] and earlier that map to old-script duties and that no survey mentioned

| Changelog item | Old duty it maps to |
|---|---|
| [0.4.3] Pause, Pause After This Language, Resume after an editor restart, `--pause-file` | contacts `--resume-last` and checkpoint (survey 1 A19), saropa.com Ctrl-C resume (survey 3 B5) |
| [0.5.0] Added "Check > Problems finds more damaged translations, ported from the Saropa Contacts checks" | contacts garble audit signals (survey 1 B27), commit-pass guards (B14) |
| [0.5.0] Added project steps and Python scripts with `requires_python`, `interpreters` | toolchain checks (survey 2 D12), wiring for regen and publish scripts |
| [0.7.0] Added `after_run ... app-files`, "App files not updated" | contacts drift between `lib/l10n` and `assets/l10n` (survey 1 B4) |
| [0.4.3] Regional varieties config: `keep_base_keys`, `protected_phrases`, `varieties.en` | contacts keep-US-keys and protected phrases (survey 1 B21) |
| [0.6.2] Added "Each text is now translated with up to three finished texts from the same screen" and placeholder notes and app description | contacts glossary and context duties for the local model (survey 4 A11, no hub reach cited) |
| [0.6.2] Fixed "A long text split into sentences also sees its whole English message" and [0.8.0] line-by-line resend | saropa.com sentence split (survey 3 C6) |
| [0.6.5] Remove Duplicate Texts, unreadable file skips one language | duplicate-key handling in old pipelines (no survey row) |
| [0.5.0] `catalog_check --init-baseline` with Undo; [0.9.0] `validator.baseline_grew` | contacts baseline ratchet (survey 2 Q1), saropa.com `integrity_baseline.json` (survey 3 C12) |
| [0.5.0] `run --preview` and `--accept-preview` | contacts trial runs and `--profile-keys` (survey 1 A18) |
| [0.6.0] One model run at a time, refused with Show It | contacts single-instance and GPU lock (survey 1 A23) |
| [0.7.0] Added made-by files committed beside language files; Texts kept in English by the site's tool count as missing | saropa.com provenance and commit scope (survey 3 B2, B15) |
| [0.9.0] Added `restore --singular`; singular guard | contacts and saropa.com plural drops (survey 4 A17 covers plurals, not recovery) |
| [0.9.0] Fixed `doctor` isolates a crashing rule | old scripts' preflight (`log_arb_translate_preflight`, survey 2 Q10) exit semantics |

## Final list of real remaining gaps (de-duplicated)

Decisions first, then build or wire items. Each cites the rows it merges.

1. Paid and free web MT engines (Gemini, deep-translator chain, MyMemory, Lingva, LibreTranslate, Argos, Google). No hub entry. Rows: survey 1 A4-A7, A9, A10, B2, A24; survey 3 C3; survey 4 B11. Owner decision.
2. New Hebrew and any NLLB-dependent text. Rows: survey 4 A16, B2; survey 1 A1 note; survey 3 C2.
3. R2 publish stack: ARB and static publish, zip, upload, verify, probes, secrets, aws bootstrap, scoped publish, rollback, health gate, upload record. Rows: survey 2 P1, P4, P6-P16, P18, P20, P21; survey 1 A13, A14, B10, B30. P2, P3, P5 partial (filter, cleanup, filtered manifest).
4. Dart codegen and toolchain: `regen_l10n.py` steps, lookup split, arg strip, remote class, sync lock, hook, `l10n.yaml` ownership, Dart and Flutter discovery, `arb_translate` fork wiring. Rows: survey 2 D1-D8, D12 (Dart part), D13; survey 1 B15, B1.
5. Two-tree merge and canonical ARB folder (D3 decision). Rows: survey 1 B4 remainder, survey 2 D11 release hook.
6. Contacts commit and CI gates: dev-only-path and placeholder-type guards, HEAD-relative staged judging, pre-merge hook, literal escapes, hardcoded-literal ratchet, guard runner, CDN URL drift, Claude policy hooks, retired-keys test, orchestrator guard, manifest freshness hook. Rows: survey 2 Q1-Q4, Q6-Q9, Q11, P19, D7, Q10 import dependency.
7. Required keys that must never fall back to English (class distinct from missing keys). Rows: survey 2 Q5.
8. Placeholder cleanup at the start and end of every run, so a dropped English placeholder cannot break `flutter pub get`. Ruling (validators never repair) stands; only wiring through steps exists. Rows: survey 1 B7; survey 4 A5, C1.
9. Contacts quality tools without a hub equivalent: English-source whitespace lint, length hints, English-source brand scan, untracked-translation sample, back-translation audit, glossary round trip, SubQ, restore ICU from English, garble V4 and V11, per-locale speed profile. Rows: survey 1 B12, A15, A18, B27, B28, B29; survey 2 Q14-Q17.
10. One-time data imports into the hub: known-bad ledger, manual overrides, allowed-identical and cognate lists, variants keep-base and phrases, glossary, brands. Rows: survey 1 B13, B18, B21, B23; survey 4 A13.
11. Commit extras: CRLF normalization, lint-baseline regeneration, checkpoint commit every N locales. Rows: survey 1 B16; survey 4 B13, C15.
12. Static JSON bundles: text-versus-id leaves, per-dataset scope, list-valued English files (refused, no converting button), bundle value-gate key shape, gap-report format, static en_GB, emergency sync. Rows: survey 1 A11; survey 2 Q18-Q21; survey 4 B5, D7.
13. saropa.com extraction: HTML block walk, `md5[:12]` key scheme, catalogs write side, emergency, articles, previews, carousel, English-change refresh. Rows: survey 3 D1-D7, A10.
14. saropa.com page build and SEO output: localized HTML, `lang` and `dir`, hreflang, switcher, legal disclaimer, emergency, article and carousel pages, sitemap, publish-readiness gate, curated strings in code, locale metadata single source, page-build commands, English page markers. Rows: survey 3 A4, A17, A19, B13, E1-E10, E13, E15, E11.
15. saropa.com manual-entry audits and gates: manual and staleness audits, pre-commit snapshot gate, `publish.py` lock and coverage warning, branch and merge-back. Rows: survey 3 A15, A16, B1, F1, F3, B9.
16. Validator gaps from old fixes, each unverified or missing: spaces around `[[x]]` tokens (including RTL), empty pair at a segment edge, relaxed-masking retry, endonyms in the cross-script check, grammar fragments, name initials, acronyms and measurements, echoed landmark names, protection of old `manual`, `dictionary` and `cognate` labels on read, skip markers (`translate="no"`, `data-i18n-skip`), `index.lock` handling, subprocess decode. Rows: survey 4 A1-A4, A18, A22-A26, A30-A32, C3-C6, C8-C14, C16.
17. Existing damage the hub lists but does not clean by default: repeated words and runaway answers already written, Thai and Indic combining-mark gap in `loop.echo`, bad stored values. Rows: survey 4 A6, A7, A20, B1.
18. Dev-only reach: `semantic_check` and whole-estate checks. Rows: survey 4 D1, D2.
19. Variants unverified for `html_tm` en-GB; regional rule lists unreviewed by a native reviewer. Rows: survey 3 B16, D5; survey 4 B7.
20. No recorded verified hub run or completed migration for contacts or saropa.com; the site's retire condition (German test run) is unmet. Rows: survey 3 D12; survey 4 A34, B12.
21. Run-safety and interop: Workspace GPU lock name, Ollama stall watchdog, adaptive concurrency, exit-code set. Rows: survey 1 A23; survey 2 Q22; survey 3 B3, B9.
22. Issues and Problems merge: one name and unit, one fix button, History filter, form and developer card placement, `issues` tab alias, accept-on-purpose stored twice, record layer as its own tab. Rows: survey 5 X2-X4, M1, M2, M4-M7, remainder of X1, X5, M3.
23. Contacts defects to file in `bugs/`: hub config resource `app` points at the `arb_translate` example folder; `app_nb`, `bg`, `el`, `fi`, `sv` have no `assets/l10n` side while the guard tells people to fix both folders. Rows: survey 1 stale-path finding.
