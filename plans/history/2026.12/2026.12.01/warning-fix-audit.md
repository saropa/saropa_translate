# Warning-fix audit of the dashboard tabs

Nine agents audited every dashboard tab against the rule in `docs/UI_STYLE_GUIDE.md` 7.11 (no warning without its fix in the same card; states nothing can clear become neutral information) and listed 149 warning sites across the Benchmark, Issues, Overview, Reports, Review, Translate, Engines, Settings and Problems tabs. All nine tabs' changes are in place (Overview's already committed in HEAD, the other eight in the working tree). The Problems tab's changes, swept into `stash@{0}` (commit `52857b5`) by another session's `git pull --rebase --autostash`, were restored by a per-file three-way merge; the stash itself was left in place. A follow-up pass fixed the shared approval and save lines (see Shared kit fixes).

## Recovery of the audit changes

A `pull --rebase --autostash` at 5:54 PM moved every uncommitted file, the audit's included, into `stash@{0}` and could not re-apply it. The finish step restored the audit files of Benchmark, Issues, Reports, Review, Settings, Translate and the Engines controller test from that stash with a three-way patch (each file was clean at HEAD, so nothing in the tree was overwritten). The Overview changes were already committed in HEAD. The Engines source changes were already back in the tree. The Problems changes were restored in a second pass. The stash's base commit (`98c2f77`) is on the pre-rebase history, so each Problems file was merged with `git merge-file` (base `stash@{0}^`, ours the working file, theirs `stash@{0}`), which leaves the index untouched (another process held `index.lock`, so `git apply --3way` could not run). Results: `problems.ts`, `problemsModel.ts`, `problems.js`, the two Problems unit tests, `problems.fixtures.test.ts` and the `refused` screen fixture merged; `problems.css` and the other six fixtures were already equal to HEAD. Two blocks merged in twice, because commit `26c6c0c` had already committed them: the `translateMissing` op case in `problems.ts` and the "Missing view" describe block in `problems.screen.test.ts`; the stash copies were removed and the committed ones kept (the committed `translateMissing` refusal names Check Again). One conflict in `problems.en.json` (`problems.meaning.maybe_used`) kept the committed text from `4a216d7`, which already names the fix; the stash's new screen test was changed to assert that committed sentence.

## Review findings fixed

| File | Finding | Fix |
|---|---|---|
| `dashboard/js/screens/tabs/benchmark.js` | `nextStep()` said "Ratings are filled in. Write the report" whenever the report counted any rating. `judged` comes from the report, so the branch was reached only when some models were still unrated, and the sentence was wrong there. | Once judging sheets exist, one sentence ("Fill in the judging sheet, then write the report.") with Open Judging Sheet and Write Report. The unused `benchmark.next.report` string was removed and the test updated. |
| `extension/src/screens/tabs/settings.ts` | The comment on the `helper_stopped` group note said no control starts the helper, but the Start Background Helper button now does. | Comment corrected: the badge inside the group carries the warning beside its button, and the group is drawn only for tool developers, the same gate as the button and its op. |

No other medium-depth findings: no nested warning markers, no repeated text within a card, every new screen key is in its `en.json` bundle, every new op the screens send (`recheckReports`, `helperStart`, `helperStop`, `restoreOpen`, `pastOpen`, `switchTab`) is handled, and every changed block carries a comment.

## Per-tab results

Counts are the warning sites each agent listed. "Fix added" means a button or a plain sentence was added in the same card. "Neutral" means the marker was downgraded or removed because nothing on screen can clear it. "Had fix" means the site already met 7.11 and was left unchanged.

| Tab | Found | Fix added | Neutral | Had fix | In tree |
|---|---|---|---|---|---|
| Benchmark | 14 | 5 | 5 | 4 | yes |
| Issues | 11 | 4 | 3 | 4 | yes |
| Overview | 19 | 4 | 6 | 9 | yes (committed in HEAD) |
| Reports | 21 | 9 | 3 | 9 | yes |
| Review | 12 | 3 | 3 | 6 | yes |
| Translate | 21 | 6 | 5 | 10 | yes |
| Engines | 17 | 6 | 2 | 8 (plus 1 already neutral) | yes |
| Settings | 11 | 4 | 2 | 5 | yes |
| Problems | 23 | 7 | 5 (plus 1 notice dropped) | 10 | yes (restored from `stash@{0}`) |

### Benchmark
- Fix added: Install in Engines for a ticked missing model, the "Not complete" next step (Make Judging Sheets, Open Judging Sheet, Write Report, or run the comparison again), and retry sentences on `no_results`, `no_count`, `not_counted` and `step_failed`.
- Neutral: an unticked missing model, the Change Models header level, the translation-off setup card and note, and a failed gate.

### Issues
- Fix added: the summary pointer to the list, a list-card hint toward the detail card, a retry sentence on failed changes, and an Open Report sentence on the developer card.
- Neutral: refused and gone notes, and the "Not checked yet" and "No automatic check" report pills.

### Overview
- Fix added: a warnings-only headline gets Open N Warnings (Problems filtered to warnings). Suggestion cards, the Save to Project bar and held project settings each get Allow Changes.
- Neutral: only-English when nothing can be added, read-only and translation-off cards, the Suggestions header without a fix, and three result lines.

### Reports
- Fix added: Check Again on a blocked release with no rows, on release rules, the commit check, the README table and past reports. Open Problems on "Would block", and fix sentences on refused and failed export notes and on other refusals.
- Neutral: a gone export, the commit check Off with no control, and a stopped past run.

### Review
- Fix added: Read Backup Again and Read Redos Again on read failures, and the Allow Changes location in the refused restore line.
- Neutral: backup rows that cannot be put back, undecided earlier redos, and 14 "nothing to do" notices.

### Translate
- Fix added: a retry sentence on stopped and failed-without-log results, Count Again on an unknown result, the "Allow Changes at the top of this tab" sentence on the regional and text-list cards, and the settings row note pointing to this tab.
- Neutral: the headline with translation off, read-only regional and text-list cards, texts with no spelling rule, and a helper that cannot be started here.

### Engines
- Fix added: model-row fixes (Download, Re-check, or the too-big sentence), Re-check on a failed key check, a sentence on the NLLB picker note, the pinned-model banner sentence, Look Online Now on a failed or offline lookup, and next steps on the blocked unused-files sentences.
- Neutral or rescoped: the setup chart level now comes from its own steps only (a low disk no longer marks it), and the stale model list is plain information.

### Settings
- Fix added: every group note names the act and where. The override line gets a sentence when the tool sends no command, save and drive-speed retries name their button, and "Nothing was chosen" says to use the button again. Earlier in the same session, the developer helper section gained Start and Stop Background Helper (shared `helperClick.ts` with the Translate tab).
- Neutral: the This PC header when Ollama or Python is missing (Setup carries that warning) and the unreadable Change History. The top notice now uses a neutral icon.

### Problems
- Fix added: sentences on the refused-fix notice ("edit it or mark it as fine"), the "cannot be removed here" notice (check the code, delete by hand only if nothing reads it), the two row errors (the write was refused; the difference cannot be allowed), the approval notice (names the place when no button can be drawn, and its refusal line now says "Press Allow Changes on this line first"), plus the Remove primary when only unused texts remain. The "Maybe still used" group keeps the committed sentence from `4a216d7`.
- Neutral: 5 notice kinds with nothing to fix (nothing to undo, text no longer on the list, no translation to remove, Check Meaning without model runs, no open issue). The stash's sixth, a language with nothing left to translate, stays the committed yellow line that names Check Again. The approval notice is dropped once changes are already allowed.

## Shared kit fixes

| Place | Before | After |
|---|---|---|
| `approvalRefusal` (`extension/src/screens/approval.ts`) | "Use Allow Changes first" without saying where the button is. | Takes `where`: "top" (default) says "Press Allow Changes at the top of this tab first" (Overview, Translate and Review draw it in their headline); "here" says "Press Allow Changes on this line first" (the Problems notice, which carries the button). Review's two inline copies of the old sentence now call the shared function. |
| `notAllowedLine` (`extension/src/screens/tabs/projectSettings.ts`) | "Allow Changes on the Overview tab first", shown on the Translate tab, which has its own Allow Changes at the top. | "Press Allow Changes at the top of this tab first", matching `translate.settings.reason.not_allowed`. |
| `kit.approvalLine` (`dashboard/js/screens/kit.js`) | The read-only line drew the yellow warning icon with no button. | Read-only draws the untoned info icon (neutral); "needed" keeps the warning beside Allow Changes. |
| `kit.saveNote` (`dashboard/js/screens/kit.js`) | Every level other than ok or problem drew the warning icon, so a `neutral` line looked like a warning. | `level: "neutral"` draws the info icon with class `kit-note-neutral`. |

`extension/src/screens/tabs/settings.ts` line 896 ("Allow Changes on the Overview tab first") was left as is: Setup > Settings has no Allow Changes button, so the Overview tab is the right place to name. Two tests were added in `screens.kit.test.ts` (read-only approval line, neutral save note) and four controller tests were updated for the new refusal wording (Overview, Translate, Review, Problems).

## Tests

- Compile: `tsc -p .` reported 13 errors, none in the audit's files. Eight are in `src/extension.ts`, because no local `node_modules` exists, so a sibling project's older `@types/vscode` was borrowed through `--typeRoots`. The other five are in files outside this work. The `FakeElement.find` error some agents saw in `test/unit/reports.tab.test.ts` is gone: the final file uses `findAll`, and the Reports agent, the only one that edited that file, reported a clean compile at its end. Nothing to fix.
- Scoped unit run: 29 files (the tab tests for Benchmark, Issues, Overview, Reports, Review, Translate, Engines and Settings, plus `project.settings`, `inventory`, `markers.guards`, `markers.screen`, `strings.keys`, `contract`, `style.guards`, `inline.anchors`, `screens.kit` and `helper.service`). 770 tests ran: 767 passed and 3 failed. None of the 3 failures is in a file or assertion this work changed:
  - `project.settings`: "Overview says the tool keeps the choices while changes are not allowed" expects Allow Changes inside the `.ov-setting-note` paragraph. The committed Overview layout draws it in the actions row right under that paragraph.
  - `engines.controller`: "anchors every control to its own card" expects a `null` anchor for `setting`. An `engines.ts` change outside the audit returns `"settings"`.
  - `style.guards`: "new manifest strings use plain words" flags three `tool.openFinding.param.*` manifest strings.
- `contract.test` needs the `typescript` package (`tools/l10n.js`). With the global install on `NODE_PATH` it passes.
- Problems tests were not run in the first pass. Before the stash the agent ran 88 tests: 86 passed and 2 failed, including its own new test "7.11: with only unused texts left" (2 primary buttons where 1 was expected).
- Second pass (Problems restore and shared kit fixes): compiled with the throwaway `D:\tmp\st_build\tsconfig.json` (types borrowed from saropa_lints and saropa_drift_advisor, global TypeScript on `NODE_PATH`); 2 compile errors, both in `test/unit/engines.screen.test.ts` line 413, outside this work. Scoped run of 18 files (`problems.controller`, `problems.screen`, `problems.fixtures`, `project.settings`, `engines.controller`, `style.guards`, `screens.kit`, `overview.controller`, `overview.screen`, `translate.controller`, `translate.screen`, `review.controller`, `review.screen`, `settings.tab`, `markers.guards`, `strings.keys`, `contract`, `inline.anchors`): 590 tests, 586 passed, 4 failed. Every Problems test passed, including "7.11: with only unused texts left". The `project.settings` and `engines.controller` failures of the first pass no longer occur. The 4 failures are outside this work:
  - `style.guards` "new manifest strings use plain words": the three `tool.openFinding.param.*` strings ("catalog", "key", "finding") came from commit `02477f1`, which moved them into `package.nls.json`; not a UI change of this audit.
  - `style.guards` "screen string fragments use plain words": `engines.engine.service.stored` and `engines.engine.service.missing` say "key"; uncommitted Engines string edits outside this work.
  - `settings.tab` "draws every screenshot fixture" (`missing-string:settings.reason_note.draft`) and `inline.anchors` "Settings: ... name their place" (null anchor where `save` was expected): both from uncommitted `settings.ts` edits outside this work.

## Localization

`node tools/l10n.js` regenerated `extension/l10n/bundle.l10n.json` (731 texts), and `--check` reported it up to date, with no missing strings. The bundle changed in 4 entries: the Settings "Nothing was chosen", save-retry and drive-speed-retry sentences, and the Engines NLLB picker sentence. The second pass regenerated it again (737 texts, `--check` up to date) for the restored Problems sentences and the new approval refusal lines.

## Changelog

`CHANGELOG.md`, `## [0.2.6] - Unreleased`, under Fixed: one umbrella bullet plus six tab bullets (Benchmark, Overview, Issues and Reports, Review and Translate, Settings, Engines). The second pass added a Problems bullet and a shared approval and save lines bullet. The separate "Checked projects" bullet under Updated was folded into the Settings bullet. The helper-button bullet stays under Updated. `changelog_guard.py` and `spelling_guard.py` pass.

## Unverified

14 items:
1. None of the nine tabs was rendered in a real VS Code window. Every check ran in the fake DOM.
2. Issues: the "no hint when nothing warns" test is vacuous (the list is empty in that fixture).
3. Benchmark: the retry notes give their fix as a sentence only, and the note slot sits between the setup and results cards.
4. Settings: whether a disabled row's `view.reason` and the tool's refusal text name an act (both come from tool data).
5. `kit.saveNote` can now draw a neutral note, but no caller passes `level: "neutral"` yet; no caller was found that sends a read-only or protected-folder line through it with `attention`.
6. "At the top of this tab" assumes the tab's approval line is showing; Translate's project choice rows can be off while the approval is unknown, when no top line is drawn.
7. Overview: the "Listed, no translation file yet" row note has no action (green row).
8. Engines: whether removing and downloading a model again clears the unreadable-manifest case.
9. Engines: Look Online Now sits inside the About fold, which is closed by default.
10. Engines: the `.engines-stale` rule in `engines.css` and its allow-list entry in `markers.guards.test.ts` are now unused and were not removed.
11. Translate: no test exercises a refused settings save, and the unavailable states' "Open Settings" wording was not reviewed.
12. Review: the gray neutral notice was not seen rendered.
13. Review: notices that show the tool's own failure text (refused start, unreadable import, failed export, refused redo) have no fix sentence of their own.
14. Reports: no check confirmed that the reports check refreshes the past-reports listing, and an export refused for missing approval shows no Allow Changes line.
