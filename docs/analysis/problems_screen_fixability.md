# Problems screen: can every problem be fixed from its card?

Rule: UI_STYLE_GUIDE 7.11 (no warning without its fix) and 7.20 (no instruction to do what a button can do). Screen: Check > Problems (`extension/src/screens/tabs/problems.ts`, `problemsModel.ts`, `problemsFailed.ts`, `problemsGuided.ts`, `problemsHandover.ts`; drawn by `dashboard/js/screens/tabs/problems.js`; failure words in `extension/src/causes.ts`, codes from `scripts/.shared/hub/causes.py`).

Method: read the card builders and every `setNotice` call in `problems.ts`, every warning or problem marker in `problems.js`, all strings in `dashboard/strings/problems.en.json`, and every cause in `causes.ts`. Compared the hub's cause codes with the `causes.ts` cases: every code the hub sends has a case (the rest of the diff is dictionary keys, not codes). Unverified: no screenshot pass and no live project run were made; the table is from code and tests.

## Before and after

| # | Problem (where it shows) | Fix before | Fix after |
|---|---|---|---|
| 1 | Text rows: placeholder changed, plural broken, markup broken, damaged text, brand changed, wrong alphabet, English left, outdated, short label | Fix by rule, Revert to English, Keep in English, Allow This Difference, Remove This Translation (Problems); Edit, It's Fine, Glossary (For Translators, reached by an Open For Translators button on the row) | Unchanged: every row has a button |
| 2 | Missing texts | Translate These (opens Translate), Keep in English | Unchanged |
| 3 | Unused texts, English-only project | Remove Unused Text (or the file link plus a sentence when only English holds the text) | Unchanged |
| 4 | Maybe-used texts, checker-updated note | Neutral info, no warning marker | Unchanged |
| 5 | Held texts, doubled plural forms, long texts, bad saved translations, removed translations | Edit, Translate Again, Accept as Is, Fix Plural Texts, Accept This Text, Remove Bad Translations, Choose Another Model | Unchanged |
| 6 | Language file not valid JSON / unresolved merge conflict | Open File at the line, Resolve Conflict. Sentence said "then check again" | Open File and Resolve Conflict kept; sentence now says the check runs again when the file is saved (no "check again" instruction) |
| 7 | Check failed (error card) | Cause button when the cause has one, Try Again, Open Log | Unchanged |
| 8 | Out-of-date window | Reload Window button on the tab | Unchanged |
| 9 | Fix refused: out-of-date window (notice) | Sentence only: "Use Reload Window at the top of this tab" | Notice carries the Reload Window button |
| 10 | Failed translations card: report could not be made | Open Log only | Open Log and Try Again |
| 11 | Failed translations card: held answers or removed record unreadable | Sentence only | Sentence with Try Again beside it |
| 12 | Failed translations card: report older than the last check | Sentence: "Refresh to make a new one" | Sentence with Make New Report beside it |
| 13 | Removed translations card: record unreadable | Sentence: "Use Refresh" | Sentence with Try Again beside it |
| 14 | Fix or write refused because the list went stale (removal list changed, kept word not in the text, language already done) | Sentence: "Press the button again" / "Use Refresh List" / none | Notice carries Check Again |
| 15 | Removal finished but its answer could not be read | Sentence: "Click Refresh at the top of this screen" (plus Open Log) | Check Again beside Open Log |
| 16 | Translate These with no cross-tab opening | Sentence: "Open Translate, then press Translate" | Notice carries Open Translate |
| 17 | "No safe fix" and "cannot be marked fine here" notices, held text written back and held again | Sentence naming For Translators | Notice carries Open For Translators |
| 18 | A repeat write that ended with a cause (writes refused, nothing to send) | Cause words, no button | Cause words with the cause's own button (Open Review, Open Problems) |
| 19 | Run cause: another background helper is running | Sentence naming Stop Background Helper on This PC > Background Helper | Same sentence plus Open Background Helper |
| 20 | Run causes whose cure is outside the tool: graphics memory, system memory (Choose a Size is offered for system memory), disk full, PC memory, file missing, file locked, Git, network, GPU job by another program, Saropa files missing, no go-ahead, assistant session | Plain sentence saying what to do and where, plus the failure card's Try Again | Unchanged: no button can clear these (the tool never installs, updates or closes other programs) |
| 21 | Every other cause (Ollama, models, changes not allowed, protected project, settings, duplicates, conflicts, unused list old, resource unknown, backup, Python, key, held texts, languages skipped, no projects) | Named button (Start Ollama, Open Engine, Open Models, Open Project Settings, Open Folder, Open File, Remove Duplicate Texts, Resolve Conflict, Check Again, Open Settings, Copy Command, Open Review, Open Problems, Open Translate, Open Projects) | Unchanged |

Rows 1 to 5 and 21 were checked by reading the action tables (`problemActions`, `translatorActions`, `causeText`); the guard tests listed below cover the rest.

## Files changed

- `extension/src/screens/tabs/problems.ts`: `checkAgainFix` and `openTabFix` helpers, fixes attached to the notices in rows 9, 14 to 18.
- `extension/src/causes.ts`: Open Background Helper for the running-helper cause.
- `dashboard/js/screens/tabs/problems.js`, `dashboard/strings/problems.en.json`: Try Again and Make New Report in the failed-translations and removed-translations cards; the two broken-file sentences.
- `extension/l10n/bundle.l10n.json`: regenerated.
- Tests: `extension/test/unit/problems.controller.test.ts`, `problems.screen.test.ts`, `causes.test.ts`.

## Left without a button, by design

Row 20: the cure is an act outside the tool (free memory, free disk, restore a file, close another program). Each says what to do and where in one sentence, and the failure card adds Try Again.
