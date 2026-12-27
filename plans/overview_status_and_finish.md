# Status page and Finish

Status: PLAN ONLY, December 26, 2026. Nothing below is built. Four rulings are recorded, one each in sections 1 to 4.

The owner's problem: translations never finish, numbers fluctuate, fixes are scattered over screens and fail silently, and no page shows the overall status.
Finish means: translate everything, review, redo, auto fix, commit, hand over to an AI, hand over to a person.

Facts about contacts: [docs/analysis/2026.12.26_contacts_finish_blockers.md](../docs/analysis/2026.12.26_contacts_finish_blockers.md).
Binding: `CLAUDE.md`, `docs/UI_STYLE_GUIDE.md`. TypeScript paths below are under `extension/src/`, Python paths under `scripts/.shared/`.
Build order: 5, 1, 4, 3, 2. Section 5 comes first because its first bug keeps contacts from ever finishing.

## 1. Status page
**Today**
- The Translate home has a language table (bar, percent, status, one fix per row), a closed Progress over time chart, the last run and the Translate button (`dashboard/js/screens/tabs/translate.js:22-31`, `overview.js:830-870`, `:1961-1979`). It covers the open project only.
- This PC > Projects lists every project with background on or off and priority, but no percent and no problem count (`screens/tabs/projects.ts:1-15`).
- Check Every Project exists for developers only (`screens/tabs/reports.ts:132`).
- Five places count five ways: Translate counts texts to translate without regional English (`screens/tabs/translate.ts:578-582`, `:2657`); the project check counts missing with regional English, broken and warnings (`hub/health/document.py:367-370`); Problems and the status bar count broken, plus warnings when an option is on (`screens/tabs/problems.ts:1172`, `statusBar.ts:608`); Review counts rows waiting for a person (`screens/tabs/reviewModel.ts:580`); Commit counts changed files (`screens/tabs/finish.ts:727`).

**Change**
- New first sidebar entry, **Status**: one row per project, the open project first. Status, percent, links. No detail.
- One count everywhere. A translation is one text in one language, and it is in exactly one state: **done** (translated and passes every must-pass check), **broken** (translated and fails one) or **missing**.
- **Percent = done / all**, rounded down, so 100% means finished. **Left = broken + missing.** Regional English is included everywhere. Held answers are a reason a text is left, never an extra number.
- The project check works this out once and saves it. Status, Translate, Problems, the sidebar and the status bar read that saved result. Review and Commit keep their own units, always named ("12 texts to review", "28 files to commit").
- A row shows its last saved check and the time. Opening Status never starts a slow command. A project never checked is gray, with no percent.
- While a job runs, the row says "Translating" and opens Activity, which stays the only place with live progress. The percent changes only after a check, so it does not jump about.
- Progress over time moves here from Translate, for the open project, closed. The language table stays on Translate, and the row's Languages button opens it.
- Row buttons: Languages, Setup, Logs, Reports, Handover. For another project, Setup and Languages open its folder in a new window. Logs, Reports and Handover open files directly. A button with nothing to open is not drawn.
- In the sketch below, the contacts figures are real and the other row is an example.
- The style guide needs an edit in 2.1 to 2.3: Status becomes the first entry and a second list of all projects. Projects keeps only background and priority.

```
Saropa Translate · Status                          Checked 2:03 PM  (refresh)
 contacts (this window)   ! 132,383 left                85%    [ Finish ]
     Languages   Setup   Logs   Reports   Handover
 ---------------------------------------------------------------------------
 jupiter-tablet           o Waiting: 4 GB memory free, needs 8           91%
     Languages   Setup   Logs   Reports   Handover
 ---------------------------------------------------------------------------
 > Progress over time: contacts                              [ 3 languages ]
```
**Ruling:** A text that passes hard checks but has a warning counts as done. Warnings are shown as a separate number.

**Done when:** For one check of contacts, Status, Translate, Problems, the sidebar and the status bar show the same left and percent. Every registered project has a row; Status draws from saved results in under one second. Every button opens something, and every warning has its fix in its row.

## 2. Finish
**Today**
- Translate ends with the safe rule fixes and a file of what still fails (`hub/cli/run.py:1463`, `:1473`). It does not redo, review, commit or hand over.
- Fix All runs rule fixes, redo, translate and an AI brief (`screens/tabs/problemsFixAll.ts:1-14`). It does not make regional English, commit or write the report for a person. Its progress is kept in memory, so a reload loses it.
- A project setting commits after each run, and texts listed on Review no longer hold it (`git/autoCommit.ts:1-18`). It is off by default (`git/finishModel.ts:650`).
- The AI handover is copy and paste. No online translation engine is built.

**Change:** one **Finish** button on the open project's row. The click is the go-ahead for that project's local model runs, once. It extends the Fix All chain; it is not a second one.

1. Check the project.
2. Make regional English by rules. No model.
3. Fix by rule.
4. Translate what is missing with the local model.
5. Redo what is still broken, once per text. A text that fails again is left for steps 8 and 9, never retried in a loop.
6. Fix by rule again, then check. This is the review: every new text must pass.
7. Commit the translation files Finish wrote. Never push.
8. Write one AI file with everything left. The row offers Copy for AI and Import Answers. Imported answers are checked, then steps 6 and 7 run again.
9. Write one report for a person: what is still left, by language, with the reasons.

| What stops it | What the row shows |
|---|---|
| PC busy or low on memory | "Waiting", with the reason and Open Background Helper. Continues by itself. |
| Setup missing (Ollama, model, permission to change files) | The fix button. Continues after the fix. |
| A step fails | What failed, why, the log, and Finish to continue. |
| The AI step | "120 texts left for AI", with Copy for AI. Everything else is already committed. |
| Person presses Stop | "Stopped at step 4 of 9", with Finish to continue. |

**Resume:** the step reached is saved in the tool's data folder. Finish starts at the first unfinished step, also after a reload or restart. Written texts are kept, and each writing step has a backup and Undo.

**Ruling:** A click on Finish commits only the translation files the tool wrote, with no separate setting. Never pushes.

**Done when:** One click takes a small test project from missing texts to committed files, an AI file and a report. This run needs the owner's "run it". Closing VS Code during step 4 and pressing Finish continues without translating a finished text again. Every row of the table above has been seen on screen with its fix.

## 3. Fixing
**Today:** bulk fixes sit in several places: Fix All, Fix N Problems, Fix Texts by Rule, Fix This Language, Remove Bad Translations, Retranslate and Queue for Next Run on Problems (`screens/tabs/problems.ts:136-201`), Redo Texts and Mark for the Next Run on Review (`screens/tabs/review.ts:2212`, `:2228`), and one fix per language row on Translate.

**Change:** Finish is the one button for whatever is left.

| Now | Becomes |
|---|---|
| Fix All, Fix N Problems, Fix Texts by Rule, Remove Bad Translations, Fix Plural Texts, Remove Duplicate Texts | Steps inside Finish; the buttons go |
| Fix This Language, and the fix on a language row | Finish for that language: same chain, one language |
| Redo N Texts, Retranslate, Queue for Next Run, Mark for the Next Run (bulk) | Step 5 of Finish; the buttons go |
| Brief for AI Tool, Failed translations, Import Fixes | Handover on Status |
| Fix, Edit, Accept, Redo on one text | Stay on that text |
| Setup fixes (Start Ollama, Allow Changes, Download Model) | Stay beside their warning |
| Translate | Stays, for translating only |

A warning about leftover texts on any screen carries the same Finish button, so no warning loses its fix. No ability is dropped; each command stays available to Finish and the command line.

**Ruling:** Remove the separate bulk fix buttons (Fix All, Fix N Problems, per-language Repair) once Finish does their work. Single-text fixing stays. **Done when:** each row of the table is true on screen; no screen has a bulk fix button other than Finish; each removed button's work is covered by a Finish step with a test.

## 4. VS Code Problems tab
**Today:** the tool lists one line per text, language and failed check (`problemsPanel.ts:563`), up to 500 per severity and 25 per file (`:34`, `:36`). The default shows broken texts and warnings (`:58`), plus unused texts and settings notes. The setting `saropaTranslate.problemsPanel.level` already has an Off choice.

**Change:** the default becomes Off. Status shows the count, and Check > Problems keeps the full list. A choice someone saved is kept. The setting's description says what each choice lists.

**Ruling:** The tool adds no entries to the VS Code Problems tab unless turned on in settings. Off by default. **Done when:** a new install with contacts open adds 0 lines to that tab; turning the setting on brings them back without a reload.

## 5. Silent failures
**Today and change** (each is a bug):

| Bug | Where | Fix |
|---|---|---|
| The background job is given regional English, sets all of it aside, and is queued again: 130,718 texts in contacts | `daemon/idle_jobs.py:294-317`; `hub/translate/jobs.py:328` | Leave out the same languages as Translate does (`hub/cli/run.py:179`), and make them by rules |
| Such a job ends as "done" with 274 translated and 131,253 failed | `daemon/status.json`, run ended December 25 | A job that set texts aside says how many, why, and the fix |
| Fix All shows "done" after a step throws: the step stays "running" and nothing marks it failed | `screens/tabs/problemsFixAll.ts:168-169`, `:306` | Mark the running step failed, with the reason and log |
| An error while another run is going is not shown in the clicked card; it appears only as a notification and in the log | `screens/screenPanel.ts:748`; `screens/runService.ts:1456-1459` | Keep the running line and add the error to the clicked card |
| Clicks that only redraw, with no reason given | `screens/tabs/overview.ts:1711`, `:1731`; `screens/tabs/review.ts:2178`; `screens/tabs/problems.ts:2863`, `:3289` | Say in the card what changed, for example "Already translated. The list is updated." |
| Rows keep spinning when the temporary file cannot be written | `screens/tabs/problems.ts:2127-2128`, `:2198-2201`, `:2624-2626` | Write the file inside the guarded part, and release the rows on failure |
| `status progress` and `handover list` gave no answer in 60 seconds on contacts | `hub/cli/status.py`, `hub/cli/handover.py` | Find the cause, then fix it; it is not known yet |

**Decision:** none needed. **Done when:** each bug has a focused test that fails before the fix and passes after; a background job for contacts plans no regional English; every click in the table ends in a visible sentence.
