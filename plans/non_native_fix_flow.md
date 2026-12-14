# Fix flow for developers who cannot read the language

Status: PLAN ONLY, decisions recorded in (g), Phase 0 done except the warning itemization. Nothing below is built. No model run, translation or install was done to write it.

Owner ruling (the requirement): most users are developers who do not read the target language. Manual native-editor tools (Edit by hand, accept-as-fine on language judgment) leave the main flow completely and live in their own area that most developers never open. The main flow is, in order: (1) automatic fixes by rule or tool, with backup and Undo; (2) for what auto-fix cannot solve, handovers: a ready-to-paste brief (and file) a developer gives to their own AI coding tool, which does the fixing; Retranslate (queue for next model run) stays, each run needs the owner's go-ahead (`SAROPA_TRANSLATE_OWNER_GO`).

Rules this plan obeys: CLAUDE.md (scope, scripts/ root clean, no self-install/update, warnings need fixes, errors explain and link), `docs/UI_STYLE_GUIDE.md` 7.3 (one click then Undo), 7.11 (no warning without its fix), 7.14 (results in the clicked card), 7.15 (errors explain, paths clickable), 7.16 (nothing moves by itself); memory: every-cli-function-has-ui, results-must-say-what-to-do, reversible-actions-undo-not-confirm, hide-nothing, one-container-one-signal, hub-manages-everything, no-unrequested-features, research-and-plan-before-ui.

## (a) Current state

Facts come from `docs/analysis/issue_fixability_303.md` (303 issues in `bugs/lints.json`): 2 get a rule fix, 50 a dismiss, 6 a revert-to-English, 245 have no correcting button (brand dnt.count 36, parity.count placeholders 55 = 23 extra + 32 lost, markup 2, english.leftover/bracketed 68, label.infinitive 50, length.ratio 27, script.wrong 7).

Where it lives today (all Problems tab, section "audit", `extension/src/screens/tabs/problems.ts:3884`):

- Row buttons are decided by `problemActions` (`problemsModel.ts:733-774`): fix, edit, fine, keepText, keepWord, allowDiff, glossary, revertEnglish, remove, where, meaning. Edit and It's Fine sit on every row beside the fix, so a developer meets language-judgment tools first.
- Control inventory `problems.ts:114-175`: Fix Texts by Rule (:116), Fix N Problems (:118), Retranslate (:120, queues only), Edit (:129), It's Fine (:130), Accept This Text (:132), Dismiss All (:134), Revert to English (:138), Always Keep in English (:140), Allow This Difference (:142), Add to Glossary (:143), Write by Hand (:158), Accept as Is (:160), Check Meaning with Model (:146).
- Rule repairs that exist: `scripts/.shared/hub/repair/fixes.py:51-65` (restore_placeholder_name, restore_lost_placeholder, add_plural_form, restore_line_break, remove_control_token, restore_markup_token, reorder_markup_pair, restore_singular_form, collapse_repeat). Lost placeholder is skipped when more than one is gone or English uses it more than once (`fixes.py:206-213`, AMBIGUOUS_POSITION); an extra placeholder is never removed (`fixes.py:203-206`, NO_SAFE_FIX).
- Brand check `dnt.count`: `scripts/.shared/hub/validate/brands.py:19-29`; matching is byte-exact, so a transliterated or translated brand is "not found". No repair kind exists for it.

An AI handover already exists and is built on, not duplicated:

| Piece | Where | What it does today |
|---|---|---|
| Export for AI | `problems.ts:162` (control), `doExport` :1422, `exportArgs` :1391; hub `scripts/.shared/hub/problems_export/build.py`; contract `docs/contracts/problems-export.v1.md` | Every problem (or ticked/filtered rows) as one JSON file: instructions (catalog `hub/l10n/locales/en/problems_export.json:21-29`), glossary, register, per row english/current/suggested/skip_reason, and an empty `overrides` list for the answers. Read only. |
| Failed translations card | `extension/src/screens/tabs/problemsFailed.ts` (Copy for AI, Open Report, Paste Fixes, Import Fixes); hub `hub/failed_report/{build,markdown,store}.py`; contract `docs/contracts/failed-translations.v1.md` | Markdown page for an AI chat, ends with a prefilled answer JSON block. Only run-failed texts (held, removed, repeats), not the 303 lint kinds. |
| Import Corrections | `scripts/.shared/hub/cli/import_overrides.py` (`--origin person\|ai`, `--accept-english`, `--dry-run`); `problems.ts` importCorrections :1771-1874 | Checks every answer with the same validators, writes with a backup run, offers Undo. |
| Undo | `restore --run` (`problems.ts` :2165-2234) | Puts back a run's files. |

Gaps against the ruling (verified by reading, not by running):

1. The AI brief is only reachable as a JSON export or the failed-run card. No per-kind brief: every kind gets the same nine generic instructions. Brand, placeholder, script and untranslated rows carry no kind-specific rules (do-not-translate list, exact placeholder names, target script).
2. The return path is only "AI answers in an overrides list, person pastes it". An AI coding tool (Claude Code, Copilot agent) edits files directly; nothing snapshots before, and nothing says afterwards which handed-over items are now fixed.
3. Language-judgment tools (Edit, It's Fine, Accept as Is, Dismiss All, Write by Hand) sit on the same row as the fixes.
4. The Failed card says "Copy for AI" and Problems says "Export for AI": two names for one idea.
5. Naming clash: `handOver()` in `overview.ts:1670` means "navigate to Translate" and is unrelated. The new feature must not reuse that name in code; the screen label is "Brief for AI Tool".
6. Dashboard parity: `dashboard/js/screens/tabs/problems.js` has the same row actions and AI labels (Phase 0 measurement); the dashboard warnings were not itemized.

## (b) New flow per issue kind

Main flow on the Problems tab, top card "Fix Problems", three steps in one numbered list (7.11 list pattern, only the first unmet step blue):

1. Fix by rule: N texts. Button "Fix N Problems" (exists). One click, backup, Undo in the card.
2. Hand to AI tool: M texts in K briefs. Buttons "Copy Brief" and "Save Brief as File" per brief; line says what the brief is and why ("These texts need someone who writes {language}. Give this brief to your AI coding tool; it edits the language files, then this screen checks the result.").
3. Check result: runs by itself (7.1) when a language file changes after a brief was made; shows fixed / still failing (see (d)).

Retranslate stays as a row and bulk action, labeled "Queue for Next Run", with its line: "Marks the text. Nothing runs until you start a translation run, which needs your go-ahead." It never runs a model.

Per kind (count from the 303):

| Kind (count) | Step 1 auto fix | Safe or ambiguous | Step 2 brief | Other main-flow actions |
|---|---|---|---|---|
| garbage loop.echo/adjacent, fixable (2) | collapse_repeat (exists) | safe, re-validated | none | none |
| garbage loop, repeat incomplete (3), length.blowup (3) | Revert This Text to English (exists, `--revert-repeats`, backup, Undo) | safe: text goes to English, nothing invented; loses partial translation, Undo returns it | optional brief "retranslate these" | Queue for Next Run |
| short_label label.suspicious (50) | none (Dismiss All leaves the main flow; it is a language judgment) | n/a | brief "Short labels": AI decides keep or fix per label | Queue for Next Run |
| garbage label.infinitive (50, French button labels) | none | no rule: needs grammar | brief "Button labels" with the rule stated (French action buttons use the infinitive) | Queue for Next Run |
| garbage length.ratio (27) | none | no rule | brief "Length", each row with ratio and English | Queue for Next Run |
| brand_changed dnt.count (36: ar 13, fr 23) | NEW repair "restore_brand_term" (below) | see below | brief "Brand names" for the remainder, listing the terms to keep byte-exact in Latin script | Always Keep in English (stays: a developer knows what a brand is) |
| placeholder_changed, extra in value (23) | none | ambiguous: removing text is never a rule (`fixes.py:203-206`); the extra may be a renamed placeholder or a stray one | brief "Placeholders" | none |
| placeholder_changed, lost from value (32) | existing restore_lost_placeholder where unique (today: all 32 skipped) | ambiguous: position in a translated sentence cannot be verified by a person who cannot read it; a wider rule (edge-anchored: first or last in English goes first or last) is NOT recommended, it breaks in reordered and right-to-left text | brief "Placeholders" | none |
| markup_broken parity.count domain span (2) | none | no safe fix (`MARKUP_TOKENS`) | brief "Placeholders and markup" | none |
| english_left english.leftover (65, 2 "identical to English") + english.bracketed (3) | none | n/a | brief "Untranslated texts" | Always Keep in English for words that are meant to stay English (a developer decision); Queue for Next Run |
| script_wrong script.wrong (7) | Checker fix for 5 false positives; rule restore for the translated subcommand (1); Revert to English only for a truly wrong-script text (1) | safe: the checker fix changes no text; the restore copies English's command words | brief "Wrong script" for the rest | Queue for Next Run |

New rule repairs, with the safe/ambiguous split (all re-validated by `engine.revalidate` before offered, as every repair is; both marked needs_review=false only in the safe case):

- restore_brand_term. Per-language noun table: the value holds one brand fewer than English and exactly one occurrence of the language's generic tool noun (`l'outil`, `الأداة`): replace that noun with the brand. An extra brand English lacks, between two words and not before final punctuation, is deleted. Ambiguous, never auto: a brand that was transliterated or translated, or a sentence rewritten so the clause is gone. Those go to the brief.
- Placeholder restore. No new kind. Unique-anchor restore already exists. Widening it is rejected above. Extra-only placeholder removal is rejected (removes text).
- Anything the rules touch keeps today's guarantees: one backup run, Undo in the card, re-validate before write.

What the developer sees and clicks, by example (French, 1 repair + 58 handover rows): card "Fix Problems": step 1 "Fix by rule: 12 texts" blue "Fix 12 Problems"; after it, step 2 turns blue: "Hand to AI tool: 58 texts in 4 briefs" with "Copy Brief" per brief row. The developer clicks Copy Brief, pastes into Claude Code, Claude Code edits `app_fr.arb`; the card shows "Checking..." then the result (d).

## (c) Separate native-editor area

Where: a new tab "For Translators" (tab id `translators`, label via `tabLabel`, `registry.ts:45-54`) in section "audit", last in `TABS` (`registry.ts:32`) and last in `SECTION_TABS`. It is the one place for tools that need someone who reads the language.

How it is reached: only by an explicit click: the sidebar entry (last under Check, no badge, no count, never in status-bar or notification counts), and a neutral sentence under the handover step: "A person who reads {language} can fix these by hand. Open For Translators." Never opened by itself, never a warning, never a notification (7.16).

What moves in (each stays reachable, hide-nothing rule; nothing is deleted):

- Edit (`problems.ts:129`), Write by Hand (:158), It's Fine (:130), Accept as Is (:160), Accept This Text (:132), Dismiss All (:134), Allow This Difference (:142), Add to Glossary with a translation (:143), Check Meaning with Model (:146).
- The tab lists the same problem rows (the same check result, no second scan) with only those buttons, grouped by language, and states at the top, once: "For people who read the language. Most projects do not need this page."
- Stay in the main flow because a developer can decide them: Always Keep in English (brand and technical words), Remove Translation, Where, Queue for Next Run, Revert to English.
- Allow This Difference on a placeholder difference: moves in (needs reading the sentence). On "identical to English": moves in (needs knowing if the language uses the same word).

Row actions after the change: `problemActions` returns only main-flow actions; a second function `translatorActions` returns the moved ones. Control inventory entries move with their handlers; the `CONTROLS` inventory test (owner rule R34) is updated, not loosened.

Review tab (section "run", `review.ts:2201` Edit, Keep As Is): same class of tools, different stage (approval). Left as is in this plan; see decision 4.

## (d) Handover design

Name on screen: "Brief for AI Tool". The old "Export for AI" and "Copy for AI" labels become entries of this one feature (decision 5).

Contents of a brief (Markdown for pasting, JSON companion for tools, both saved in the tool's data folder as failed reports are, `failed_report/store.py`):

1. Task in one paragraph, with the target language and its register (formal/informal), plain words.
2. Kind-specific rules (the new part, from catalog keys in a new `handover.json` under `hub/l10n/locales/en/`): placeholders exact names and counts; brand and do-not-translate terms byte-exact in Latin script (the project's `dnt_terms` plus shared list); keep-in-English words; target script only; plural forms the language needs; glossary entries; for labels the grammar rule of the check.
3. Item list: absolute file path, line, key, locale, source English, current value, why it fails (the check's own sentence), rule-made suggestion and skip reason when present (reuse `problems_export` row fields).
4. How to edit: "Change only the listed keys' values in the listed files. Do not reformat, reorder or touch other keys." Plus the alternative: "If you cannot edit files, return the answer block below" (existing Import Corrections format, prefilled like `failed_report/markdown.py:_answer_rows`).
5. How to verify (for the AI tool and the developer): list the exact checks that will run and that the hub re-checks by itself; the AI is told not to run the translation tool or any model.
6. Leave-out note: items the AI judges already correct go in a separate list with a reason (existing instruction 8); imported as accepted findings with origin "ai", shown in the result and Undoable (decision 3).

Granularity: one brief per language per kind group (groups: Brand names; Placeholders and markup; Untranslated texts; Wrong script; Labels and lengths). Cap 40 items per brief, split beyond; each brief is self-contained so a small AI context works. "Copy All Briefs" is not offered (a developer pastes one at a time; the list of briefs is the progress list). Reason: a brief with mixed rules gets mixed results; a per-file brief mixes kinds. Two files in one language: the item list names each file.

Builder: new package `scripts/.shared/hub/handover/` (builder, grouping, snapshot store) importing `problems_export.snapshot`, `failed_report.markdown/store` helpers and the repair engine. A new subcommand of an existing entry script (`translate.py handover ...`, read only apart from the saved brief and snapshot). Nothing is added to the `scripts/` root.

Backup before the AI edits: creating a brief takes a restore point of the language files it lists (the existing `hub.write.backup` run, as import does, `import_overrides.py:48,83-88`). Whether a backup run can be made without a write is unverified; Phase 1 checks it. If it cannot, a projects under git say "git can undo these edits" and the hub keeps a copy of the listed files in its data folder.

Verification after the AI tool edits (automatic, 7.1; check writes nothing, 7.10):

- The hub stores a manifest per brief: problem ids, key, locale, file, from_value, file hash.
- When a listed file changes (file watcher already used by checks), the project check re-runs for that project and the manifest is joined to the result. Each item becomes one of: fixed (no problem left), still failing (same check, new value shown), changed but a different problem now (new check named), untouched, key removed by the AI tool.
- The card shows the verdict first and the next action: "Fixed 54 of 58. 4 still fail." with per-reason lines and buttons: "Copy Brief for the 4 Left" (a new brief with the AI's last value and the reason it failed), "Queue for Next Run", "Undo AI Edits" (restores the backup; one click, 7.3), "Open File" per path (clickable). Raw check output collapsed (results-must-say-what-to-do).
- Answers returned through the paste route use the existing Import Corrections check, write, refusals and Undo unchanged.
- The check cannot tell that an AI wrote correct words, only that the validators pass. The card says so once, plainly, with the result: "Checks passed. They cannot confirm the meaning." and offers Check Meaning with Model (model run, own button, go-ahead needed) as a neutral option.

Retranslate: unchanged mechanism (`levels queue`, `problems.ts:3394`). The run needs the owner's go-ahead; the card never starts it. Agents building this never set `SAROPA_TRANSLATE_OWNER_GO`.

## (e) Warnings on the affected screens and their fixes

Existing Problems-tab warnings (tone "warn" sites in `problems.ts`, listed by line; each already carries its fix in its own text; Phase 0 re-lists every one on the actual screen before building, since this list comes from a grep, not a run):

| Warning | Site | Fix shown |
|---|---|---|
| Changes not allowed in this project | :1366, :2933-2935 (`approvalRefusal`) | "Allow Changes" button in the same card (`projects.approve`) |
| Window out of date | :1379 | "Reload Window" named in the sentence (the sentence names where) |
| Plural texts not written, file open | :620 | "Close or save that file, then press the fix button again" |
| Fix had texts needing review | :1247 | review list in the same card |
| Import/Accept stopped, result unreadable | :1705, :1826 | "Open Review, Restore From Backup" named with the run id |
| Not undone, text changed again | :2165 | "Undo the newer change first" |
| Some rows refused | :2040, :2072 | each refused row says why and keeps its remaining buttons |
| Removal stopped or unreadable | :3129-3182, :3246 | Undo button and "Click Refresh" |
| Not written, checks held it back | :2650 | after the move: "Open For Translators" replaces "Write it with Edit" in the sentence |
| Cannot mark as fine here | :2347 | same change: names For Translators |

New warnings introduced by this plan, each with its fix:

| Warning | Fix in the same card |
|---|---|
| Brief made, files changed after: "N items still fail" | "Copy Brief for the N Left" (blue), "Undo AI Edits" |
| An AI edit removed a key or changed other keys than listed | "Undo AI Edits" and "Open File" for the changed file |
| A listed file changed before the brief was used (brief is stale) | "Make New Brief" |
| Languages whose rule fix needs approval (changes not allowed) | "Allow Changes" |
| Brief cannot be saved or copied (clipboard refused, folder not writable) | the 7.15 error: what failed, why, "Save Brief as File" or "Copy Path"; path clickable |

Neutral info, not warnings (no icon, no badge count): "N texts wait for the next translation run" (Queue state; fix is the Translate tab link); the For Translators tab itself; "Checks cannot confirm the meaning."

Screens affected: Problems tab (main flow card, rows), new For Translators tab, Failed translations card (relabel and route through the brief builder), sidebar (one entry, no badge). Each Phase lists the warnings it touches in its hand-over (guide section 8).

## (f) Phases (nothing built yet)

- [ ] Phase 0, read-only research, no code. Output: `docs/analysis/non_native_flow_measurements.md`. Owner reviews it with the first screen design (research-and-plan-before-ui).
  - [x] Brand rows measured on the 36 `dnt.count` rows: 0 case/spacing/joiner variants, 30 term absent from the value (11 ar, 19 fr), 3 value has the term but English has none, 3 count differs but not zero. The safe brand-restore rule fixes 0 of the 36. Split of the 30 into transliterated versus dropped is by eye only: unverified.
  - [x] Backup run needs a write: yes, into the hub's backup root (`write/backup.py:104-130,145-151`), never into the project. Confirmed by reading; not executed.
  - [x] Dashboard `problems.js` read for parity: it has the same row actions and AI labels (counts in the measurements file); Phase 5 applies.
  - [x] `docs/UI_STYLE_GUIDE.md` sections 2, 5, 7 read in full; constraints listed in the measurements file.
  - [ ] Every Problems warning listed from the actual screen: the extension has 50 and the dashboard 12 `"warn"` sites by grep; the 10-row table in (e) is from the extension and was not re-itemized, the dashboard warnings were not itemized. Not done.
  - [x] Candidate words by frequency from the English source strings (59 files, 7,105 strings): 377 distinct capitalized mid-sentence words (195 with 3+ uses, mostly ordinary UI words), 245 identifier-like tokens (62 with 3+ uses). Recognition by "no language" is unverified: no ordinary-word list is available offline.
- [x] Phase 1, hub (built and tested by `hub/tests/test_handover.py`, 18 tests; brief shown on a real project and the real backup folder are unverified): `hub/handover/` builder, kind groups, per-kind catalog rules, snapshot manifest, result join; `translate.py handover` subcommand; contract `docs/contracts/handover.v1.md`; focused tests under `scripts/.shared/hub/tests/` importing `_isolation` first (no real `.cache/`).
- [ ] Phase 2, hub: rule repairs from `docs/analysis/more_auto_fixes.md` (extra placeholder deletion, label tail placeholder, brand noun table restore and extra brand deletion, French infinitive labels, English gloss removal, mangled file name, translated subcommand) with revalidation; checker fixes for `script.wrong` (done by the checker work); focused tests per case, including the ambiguous cases refusing.
- [ ] Phase 3, extension: Fix Problems card (three steps), Brief for AI Tool buttons, automatic result check and verdict card, Undo AI Edits; relabel Export for AI and Copy for AI; control inventory updated.
- [x] Phase 4, extension: For Translators tab; move the controls in (c); `translatorActions`; registry, sidebar, `tabLabel`, inventory, guard tests (no badge, no auto-open).
- [ ] Phase 5, dashboard parity for the same screens (every CLI function reachable from UI), if Phase 0 shows the dashboard has them.
- [ ] Phase 6, docs and changelog: CHANGELOG (single Unreleased section, one-line bullets under Added/Updated/Internal), UI_STYLE_GUIDE entry for the three-step card and the translators area, DEVICE check list. Real-window screenshots are the owner's LOCAL step, not claimed done.

- [ ] Phase 7, hub then UI: the editable brand and do-not-translate list (decision 8). Plan only; builds on section (h), no second list.
  - [x] Read-only: settle whether the tool-wide `do_not_translate` setting reaches the checks (gap 3; it did not, now fixed through `hub/spans/brand_list.py`); pick the one stored list (project `dnt_terms` plus tool-wide, with the shipped default shown as editable entries the project can switch off).
  - [x] Hub: suggestion builder that scans the project's English source strings and ranks candidates by frequency (identifier-like tokens, capitalized words not at a sentence start, words no language word list recognizes), minus terms already listed and terms the developer rejected; stores accepted and rejected decisions (rejections remembered so a word is not offered twice); no model; read only apart from the stored decisions.
  - [ ] Hub: wire the single list into `dnt.count` and `restore_brand_term`; focused tests importing `_isolation` first.
  - [x] Hub: brand contracts `docs/contracts/brand-list.v1.md` (stored file, merge order), `brand-list-view.v1.md`, `brand-change.v1.md`, `brand-suggestions.v1.md`; `hub/tests/test_brand_contracts.py` checks their schema ids against the code constants; `hub/tests/test_brand_layer_name.py` proves one stored name per project.
  - [x] Extension: Problems main flow, a card "Suggested brand names" with one row per candidate (word, uses, an example text) and Keep in English / Not a Brand Name per row, Undo; Setup > Languages list shows the shipped defaults and lets them be switched off.
  - [x] Dashboard parity for the same card and list.
  - [ ] Warnings introduced and their fixes listed in the hand-over (guide section 8); changelog, UI_STYLE_GUIDE entry.
  - [ ] Brand masking (Decision 2; design `docs/analysis/brand_masking_design.md`), same single list:
    - [x] M0, read-only: the 36 `dnt.count` rows came from the hub ladder with Ollama qwen3.5:9b in 3 runs whose config had `dnt_terms`; the tool-wide `do_not_translate` did not reach the parser (fixed in M1); `tm.sqlite` holds 0 rows (memory wiring landed 2026-12-13, after the runs), so a retranslate reaches the model today, but once the memory stores a value a retranslate returns it without the model (the prompt version is not in the lookup key), so it must bypass or mark that value bad; see design file section 1.
    - [ ] M1 (resolver `hub/spans/brand_list.py` built and tested; `restore_brand_term` not built yet; per-project call sites not wired), hub: one brand-list resolver feeding the parser, `mt_fallback.py`, `generate_locales.py`, `sourcelint` and `restore_brand_term`; marker form unchanged; focused tests importing `_isolation` first.
    - [ ] M2 (term named in the prompt element line built and tested, prompt version 13, `hub/prompts/catalog.py`; marker-form setting and the residue pattern for a new frame not built, `<x1/>` stays), hub: marker form behind one setting (default `<x1/>`), the term named in the prompt element line, a residue pattern for any new marker frame; source files and `validate/brands.py` untouched.
    - [ ] M3, benchmark of marker forms per language (ar, fr, others; not Hebrew, not NLLB): needs the owner's "run it" for that run; agents never set `SAROPA_TRANSLATE_OWNER_GO`.
    - [ ] M4, hub: the measured winner becomes the default; nothing retranslated without a go-ahead.
    - [ ] M5, UI: the brand list card shows which terms are masked; a lost-brand row names its fix.

Status of every item: not started. Acceptance (measurable, all unverified until built): of the 303 rows, the count the main flow resolves or hands off with no language skill is 303; rows corrected by rule rises from 2 by 0 (measured safe brand rows) plus the single-script script.wrong rows (figure unverified); zero rows whose only button is Edit or It's Fine.

Brief for every build agent repeats: scripts/ root stays clean (code in `scripts/.shared/`); no new feature beyond this plan; no self-install or update; UI warnings need fixes and `docs/UI_STYLE_GUIDE.md` 7.11; errors explain and link; no translation, model run or `SAROPA_TRANSLATE_OWNER_GO`; focused tests by path only; comment every function, conditional and fix with the why; American English; commit by explicit path.

## (g) Decisions

1. Native-editor tools live in a new last tab "For Translators" under Check, no badge, opened only by click.
2. Brand restore rule is a per-language noun table: the generic "the tool" wording (`l'outil`, `الأداة`) is replaced by the brand, and an extra brand absent from English is deleted (rule, Undo, needs review); the table lives in one data file and reads the effective brand list; transliterated and rewritten brand rows go to the AI brief. Brand terms are masked before the model call and restored after it (already built in the hub: `<x1/>` stand-in, `hub/prompts/encode.py`; legacy `ZZ<n>ZZ` in `mt_fallback.py`); the marker lives only in the engine request and response, never in a stored file or the English source; stored values hold the real brand and `dnt.count` reviews them unchanged. Post-check is count and identity per marker, no order check; a lost marker is never restored by appending: the text is parked or the stored row is flagged with its fix path. Brand list is one resolver (Decision 8) feeding the parser, the legacy shield, `generate_locales`, source lint and `restore_brand_term`. Marker form (nameless `<x1/>` versus a named `{keyword:Term}`) is decided by a benchmark the owner starts. Design: `docs/analysis/brand_masking_design.md`.
3. An AI tool's "this text is already right" verdict is recorded as an accepted finding (origin "ai", shown in the result, Undoable). Default adopted: recommended option, owner may override.
4. Review tab Edit and Keep As Is stay in Review for now (approval stage); revisit after the Problems split ships. Default adopted: recommended option, owner may override.
5. One label "Brief for AI Tool" replaces "Export for AI" and "Copy for AI".
6. One brief per language per kind group, cap 40 items. Default adopted: recommended option, owner may override.
7. `script.wrong` rows get the checker fix (Latin command text, flags and placeholders are left out of the letter count) and a rule restore for the one row whose subcommand was translated (`models الجدول` back to `models table`); Revert to English stays only for rows that are truly the wrong script, with backup and Undo; script-variety languages go to the brief.
8. The hub keeps an editable list of brand and do-not-translate words. It ships with a default list. The tool suggests additions: very frequent words that no language recognizes, and frequent capitalized words found across the source strings. The developer accepts or rejects each suggestion in the main flow (no language skill needed). The list feeds the brand checks (`dnt.count`) and the brand-restore rule. It builds on the existing list (section (h)); no second list.

## (h) Existing brand list (what decision 8 builds on)

Found by reading; nothing run.

| Piece | Where |
|---|---|
| Shipped default list `DEFAULT_DNT` (17 terms: Saropa products, VS Code, pub.dev, GitHub, Flutter, Dart, Drift, SQLite, Ollama, Google, Logcat), case-sensitive | `scripts/.shared/hub/spans/profiles.py:21-29` |
| The parser joins default list and the project's terms into `dnt` spans | `scripts/.shared/hub/spans/parser.py:229` |
| The brand check `dnt.count` compares span counts per term, byte-exact | `scripts/.shared/hub/validate/brands.py:19-29` |
| Project list `dnt_terms` in the project config (schema, parse, load) | `scripts/.shared/hub/project_config/schema.py:481,618,648` |
| Add or remove one term (`projconf change --op add-dnt \| remove-dnt`) | `scripts/.shared/hub/cli/projconf.py:1625-1632` |
| Detection of terms from a site project | `scripts/.shared/hub/project_config/detect.py:199,332-363` |
| Import of an old project's BRANDS table into `dnt_terms` | `scripts/.shared/hub/imports/brands.py:38,90-112` |
| Source-text brand lint uses default plus project terms | `scripts/.shared/hub/health/sourcelint.py:126-129,203` |
| Tool-wide shared setting `do_not_translate` (default empty list), copied into projects | `scripts/.shared/hub/settings/fields.py:294,323`; `settings/catalog.py:80,333`; `settings/store.py:168` |
| Extension UI: Setup > Languages name list (add, remove, Undo) | `extension/src/screens/tabs/languages.ts:284-327,600` |
| Dashboard UI for the same | `dashboard/js/screens/tabs/languages.js:339-362` |
| Row action "Always Keep in English" offers words of the English text and adds one with `add-dnt` | `extension/src/screens/tabs/problemsModel.ts:625-640,746`; `problems.ts:2499,3551`; dashboard `problems.js:2462,3069` |
| Tool-wide list in Settings | `extension/src/screens/tabs/settings.ts:1934`; `dashboard/js/screens/tabs/settings.js:626-631` |

Gaps against decision 8 (verified by reading): (1) no suggestion source: terms are only added by hand, by site detection or by legacy import; (2) the default list is code, not an editable list: a project can add terms but cannot remove a default one; (3) whether the tool-wide `do_not_translate` setting reaches the checks is unverified (the parser reads `DEFAULT_DNT` plus the project's `dnt_terms` only, `parser.py:229`); Phase 7 settles it before building; (4) the row action offers any word of one text with no frequency or accepted/rejected memory.

Phase 0 measurement for the suggestion source is in `docs/analysis/non_native_flow_measurements.md` section 6.

## Finish Report (2026-12-14)

### Defect

Developers who do not read the target language had no automatic fix for 245 of the 303 problems in `bugs/lints.json`. Editor diagnostics carried hash codes and a spaced owner name.

### What changed

- Diagnostic codes: readable rule codes, one source name, `[code]` message prefix (125cbfa6).
- Brand list: one resolver shared by masking, the legacy shield and the checks (8b6b6b76, 74e1470f); project passed at every call site (eff1d0f1, 5035fa99); suggestion engine with suggest, accept and reject (67f23ece); Brand words screen on Setup > Languages (a5f95cf2, a9ffdd45, f72ff828, 3cd6f6ee).
- Checker false positives: 7daa08e4; review fixes ea0e5855, 02e8d8e2.
- Rule repairs: a5984adf, 415b635d.
- Handover backend (`translate.py handover`): 90fe5f88, 89d51161, e504065a, 27d81e32; fixes d8635ffb, ef2960ee, 52a11eea.
- For Translators tab: aa55c021, baacfd0d, f517f5b3, 169d7841; fixes 5984339c.
- Brief for AI Tool screen: ecec9f6b, 8363e7b4, 65392e4e; fixes bde81f3e, bf387318, 7569605c.
- Test and inventory fixes: 2cf2a5f9, ae58634e.
- Analysis docs: 85f70964, 0cab7480, dc8ec511.

### Verification

- Clean origin/main at 65392e4e: 13 Python test files, `build.py check`, `tsc` and 16 extension test files passed.
- Later fixes ran focused tests: `test_handover` 22, `test_problems_export` 17, `test_import_overrides` 45, `test_entry_dispatch` 53, extension 9 files 357/357, brand and rule fix files 10.

### Known limits and unverified

- Marker form `<x1/>` unchanged; the `{keyword:Term}` benchmark was not run (needs the owner's go-ahead).
- 36 stored brand rows are not retranslated.
- Undo for a brief is withheld after any later edit, by design.
- The restore reply shape for brief runs was read, not run end to end.
- No UI run and no screenshots.
- Rule `label.infinitive` trade: plain noun labels such as "File size" are judged as buttons.
- Brand JSON formats have no contract docs.
- Per-locale dashboard strings for relabeled keys are not regenerated by the tool yet.
- A worktree removal emptied `extension/node_modules`; it was restored with `npm ci` under owner approval.
- Plan stays active: masking marker work M1-M5 (needs the benchmark), retranslate everywhere, native-editor leftovers.
