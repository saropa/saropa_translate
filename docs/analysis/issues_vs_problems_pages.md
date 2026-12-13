# Issues vs Problems: every screen that lists what is wrong

Read-only survey. Evidence is by reading code and strings; nothing was run. Paths are relative to `D:\src\saropa_translate`.

## Verdict

Issues and Problems are two screens over the same findings. Both sit in the sidebar section "Check" (`extension/src/sidebarModel.ts` lines 60-70), side by side. They are not byte-for-byte duplicates, but to a user they are duplicates: for texts, unused texts, and bad saved translations the Issues row has no fix of its own. Its button is a link into Problems ("Fix in Problems", "Show in Problems", `issues.action.problems`). The difference is one layer: Problems is the live list with row fixes; Issues is the tool's remembered record of the same findings (numbers, open/fixed/back-again/ignored, history, notes). That layer does not need its own screen.

## Screens that list problems

| # | Name (label) | Where reached | Data source | What it shows | Fix buttons | Overlap |
|---|---|---|---|---|---|---|
| 1 | **Problems** (Check > Problems; tab id `problems`; command `saropaTranslate.openFindings` "Show findings"; error icon; carries the sidebar badge) | Sidebar Check section; status bar item "Saropa: N problems"; notifier tally rows; hover; deep links. UI: `dashboard/js/screens/tabs/problems.js`, strings `dashboard/strings/problems.en.json`, model `extension/src/screens/tabs/problemsModel.ts` | Check kind `project` (`translate.py health --json`, `project-check.v1`) plus check kind `repairs` (`repair.v1`, bad saved translations) plus held texts (`flutter.ts`) and settings catalog rows | Chips Must Fix / May Be Wrong / Not Translated / Unused; per-text rows grouped by kind or language; step list (1 fix by rule, 2 check plural suggestions, 3 write by hand); Bad saved translations card; Hidden Known Problems | Fix by Rule (bulk, backup, Undo); Accept/Edit/Reject suggestion; It's Fine; Allow This Difference; Add to Glossary; Remove Unused Text; Translate Again; Write by Hand; Accept as Is; Remove Bad Translations; Export for AI | Same findings as Issues sources `texts`, `unused`, `saved`. Links each row to its Issues number |
| 2 | **Issues** (Check > Issues; tab id `issues`) | Sidebar Check section. UI: `dashboard/js/screens/tabs/issues.js`, strings `dashboard/strings/issues.en.json`, model `extension/src/screens/tabs/issuesModel.ts` | Check kind `issues` (`translate.py issues list --json`, `issues.v1`): SQLite record at `<hub root>/issues/issues.db`, synced from each `project-check.v1` result (`plans/history/2026.12/2026.12.01/issues_page_per_project.md`) | One issue = one kind of problem in one language. Sources: texts, settings (project files), unused, extra, saved, manual. Status Open / Back Again / Fixed / Ignored; examples with file and line; history; note; trend strip; Report an Issue form; developer card "Reported bugs" (QA-queue reports) | Texts/unused/saved: link only ("Fix in Problems", "Translate N Texts" opens Translate). Own writes: Add Ignore Lines, Add to Requirements, Apply Portuguese Name, Add to Settings (3 file rules, `FIX_LABELS`), Fix N Issues Automatically (`issues.fix_all`, preview then write, gated by Allow Changes), Mark Fixed (manual only, Undo), Ignore / Stop Ignoring (Undo), Update Issue List, Save Note | Texts, unused, saved overlap Problems 100%. Settings and extra are unique to Issues (Problems has no list of them; settings notes live on Setup > Languages) |
| 3 | **Reports** (Check > Reports) | Sidebar Check section. `dashboard/js/screens/tabs/reports.js` | `project-check.v1` blockers | Release readiness: "N texts block a release", blocker kinds (placeholder_changed, plural_broken, ... missing, unused), Export Report, past reports, README progress table | Export Report, gate options; none that fixes a text. "Open Languages" / "Choose Languages" for the empty states | Third list of the same blockers; read-only summary, not a fix surface |
| 4 | **Review** (Translate > Review) | Sidebar Translate section. `review.js`, `reviewModel.ts` | Check kinds `review`, `reviewAll`, `holding` | Translations that need a person's eye (flagged for review, made-by filters), grouped by language | Redo N Texts, Approve N Texts, Restore From Backup | Different question (is this translation good?) but its flagged texts also appear as Problems rows (May Be Wrong) |
| 5 | **Languages: project settings notes** (Setup > Languages, "Project settings: N notes") | `overview.js` notesPart, `overview.ts` | `project-check.v1` settings notes | Notes on the project's settings, each with a fix | Add All N to Settings; per-note fixes | Same underlying configcheck rules as Issues source `settings` |
| 6 | **Translate home: language table and Repairs needed card** | Translate tab. `overview.js` | `project-check.v1`, `repairs` | Per-language completeness bar, status icon, one fix button per language; Repairs needed card | One fix per language row; repair card actions | Per-language roll-up of the same counts |
| 7 | **Commit: Check Before Every Commit** | Translate > Commit. `finish.js`, `commitCheck.ts` | Same check, release gate rules | Pass/fail before a commit | Fix links | Gate on the same blockers |
| 8 | **Sidebar badge, status bar, notifier, hover, diagnostics file** | Check view badge (`BADGE_VIEW` in `sidebarModel.ts`), `statusBar.ts`, `notifier.ts`, `hover.ts`, `.saropa/diagnostics/translate.json` (`envelope.ts`, max 500 broken texts) | `project-check.v1` | Counts only, no list | None (all open Problems) | Counts "problems", never "issues". The Issues tab has its own badge number (open broken issues) |
| 9 | **Findings page of the standalone report/dashboard** (`dashboard/js/pages.js`, `strings.en.json` "Findings", "Also on the Problems screen") | Static `report.html` and the loopback daemon dashboard, not the extension sidebar | Audit JSON from `hub.report` | Validator findings by check, project, language; second part "Also on the Problems screen" | None (read-only report) | Third word for the same list; text already points readers to Problems |

Developer-only: the Issues tab's "Reported bugs (developer)" card lists QA-queue bug reports that the tool checks itself (Close Fixed Reports, Reopen, Open Report). It is a different record (hub bug reports), shown on the same page, so a user sees two meanings of "issue".

## Where the two screens disagree or confuse

- Two names for one thing: the badge, status bar, notifications, hover and style guide all say "problems"; only the Issues tab says "issues". One unit means "a bad text in a language" in Problems and "one kind of problem in one language" in Issues, so the counts differ ("162 problems" vs "6 issues"). Issues' own copy has to explain this ("One issue is one kind of problem in one language.").
- Issues' first button for text problems is "Fix N Texts in Problems", a navigation link. A screen whose fix is "go to the other screen" is a defect under UI_STYLE_GUIDE 7.11 in spirit: the warning card has no fix of its own.
- The record layer (Fixed, Back Again, Ignored, history, number) is valuable but it is bookkeeping about problems, which the owner's memory rule "Setup is tooling plus Languages / no bookkeeping pages" argues against giving its own tab.
- Problems "It's Fine" / Hidden Known Problems and Issues "Ignore" are two ways to say "accept this on purpose", stored in different places.
- Problems already shows "Fix by rule ... a backup is kept, and Undo appears here". So the fix-with-Undo engine exists on one screen; Issues has a second one (`issues.fix_all`, `issues.undo`) for project files. Two fix engines, two Undo mechanisms.

## UI_STYLE_GUIDE 7.11 check

7.11: no warning without its fix in the same section: a button named for the act, or one plain sentence saying what to do and where; otherwise neutral info.

- Issues: the top block shows red/yellow status ("N open issues need repair") with a lead button, but for text, unused, extra and saved issues the lead is a link to another tab or a sentence ("Remove these texts from the language file, or add them to English", `issues.next.extra`). `issues.next.settings` ("Change the file listed below") is a sentence plus Open File to Fix. Only the three file rules and manual issues have a real one-click fix. The "Fix N Issues Automatically" button covers only those mechanical rules.
- Problems: step 3 "Write the rest by hand" lists texts with no automatic fix; each row says why there is no fix (`problems.step.hand_hint`). Meets 7.11 by sentence; the owner wants more of these turned into buttons.
- Reports: "N texts block a release" carries no fix button; its detail says "Release after every listed item is cleared" (a sentence, not an act). Candidate for neutral info or a button that opens the merged screen filtered to blockers.

## Recommendation: one screen

**Name: Problems.** Reasons: it matches the VS Code Problems panel, the activity-bar badge, the status bar text, the sidebar error icon, the notification wording and the style guide; "Issues" collides with GitHub issues and with "Report an Issue" (the manual form and QA-queue reports). The Check section becomes Problems, Reports, Logs. The tab id may stay `problems`; `issues` is retired as a tab id (it is a contract in saved state, links and `package.json` modelDescription enums at line 759-781, so keep it as an alias that opens Problems).

Contents of the merged screen, top to bottom:

1. Header status: one line, one number in one unit (texts that are wrong). "162 problems: 40 can be fixed now." Counts of "Needs you" and "Left alone on purpose" beside it. Same unit as the badge.
2. One primary button, **Fix N Problems**, with a one-line explanation of what it changes and that Undo is kept (see below).
3. List grouped by kind (Must Fix, May Be Wrong, Not Translated, Unused, Extra texts, Project files, Saved translations), as today's Problems. Each row has its own fix button or the sentence naming why no fix exists.
4. A "History" filter (Open / Back Again / Fixed / Ignored / All) taken from the Issues record, so Fixed and Ignored are a view of this list, not a screen. Row detail keeps examples, note, history and Ignore. The issue number becomes a small gray ID on the row.
5. Report a Problem form and the developer "Reported bugs" card move to the bottom, developer card gated by the existing developer option.
6. Trend strip moves into the History filter's header.

Reports and Commit then point to this screen with a filtered link ("Show the 12 that block a release"), and the Findings page keeps its text pointing to Problems.

## What the fix action does

The extension fixes, not only lists. One primary button, **Fix N Problems**, runs a preview then a write, in this order, stopping at the first thing that needs a person:

1. Gate: writes go through Allow Changes (existing approval line, `issues.approval.needed`). If not allowed, the fix is the Allow Changes button in the same card.
2. Preview in the card: counts per rule ("12 plural forms, 6 placeholders restored, 3 project file lines"), no model, no network. Nothing is written until the click that follows the preview (one click then Undo, style guide 7.3: act on the one click, keep Undo; the preview is inline, no dialog).
3. Write by fixed rules only: the rule fixes Problems already does (`Fix by Rule`: placeholders, markup, plural shapes, whitespace), the three project-file fixes (ignore lines, requirements, Portuguese name), Add to Settings for unlisted files, removal of unused texts and bad saved translations (backup first, they are destructive).
4. One backup set per click, one **Undo** on the same card that restores every file from it (the existing backup-and-Undo mechanism of Problems; Issues' `issues.undo` is retired in favor of it). The result card says what changed and how many remain.
5. The tool re-checks itself automatically, and rows that the check no longer finds are marked Fixed in the record (`check_passed`), as the record does today.
6. Everything left is a row with its own named button or its one sentence: Translate N Texts (model run, separate button per 7.4, never part of Fix), Accept / Edit / Reject suggestion, Write by Hand, It's Fine / Ignore, Open Language File. Problems for which nothing can be done by the tool are neutral info with the sentence of what to do and where (7.11).

Not part of Fix: any model run or translation (needs its own button and the owner's go-ahead), and anything that changes meaning (plural wording suggestions are Accept / Reject per row, never bulk-silent).

## Work this implies (not started)

- Fold `issues.js` list, filter, detail and form into `problems.js`; move `issues.fix_all` into the primary button; unify Undo; retire the `issues` tab id as an alias; update `sidebarModel.ts`, `protocol.ts` (`SECTION_TABS.audit`), `registry.ts`, `package.json` enum, the style guide section 2.1, and the dashboard strings. The `issues.v1` record and its backend stay as they are (it is the memory behind Fixed/Ignored).
- Per-screen warning list for the hand-over (7.11): every warning on the merged screen and its fix, written when it is built.
