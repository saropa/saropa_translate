# PC checks: Check > Problems on a real project (broken translations and the failed-translations report)

Merged on 2026-12-13 from `ALWAYS_REMOVE_BROKEN_PC_CHECKS.md` and `FAILED_TRANSLATIONS_REPORT_PC_CHECKS.md`: both need the
same setup, a project that allows changes and has one broken translation (edit one `{placeholder}` by hand in a
language file and save). An agent on the PC runs these; no model run is needed. Do `FIRST_RUN_GOLDEN_PATH.md` first.

## A. Always remove broken translations, Removed translations card, Reject Meaning

Work: contract C12 points 1-2 and 3 (owner rulings 2026-12-13). Unit tests cover the tool and the screens' logic on
Linux; these steps check the real extension on the owner's PC. Use a project that allows changes and has a broken
translation (a damaged `{placeholder}` is enough: edit one value by hand in a language file and save).

- [ ] Setup > Settings: the group "Broken translations" shows "Always remove broken translations", off.
- [ ] With it off, open Check > Problems: the broken text is listed and stays after a few minutes (only a click removes it).
- [ ] Turn the setting on. The inline confirm appears; confirm it.
- [ ] Save the language file again (or use Refresh on Problems). Within a minute a notice says "Removed 1 broken
      translation in ...". The language file no longer holds the key; a backup is listed under Logs.
- [ ] Problems: the "Removed translations" card counts 1 text, says the setting is on, and "Change in Settings" opens Settings.
      The text is now a missing row with "Removed before: Removed 1 time before."
- [ ] Break the same text again and let it be removed again. The card now says 1 text keeps breaking, with Show Text
      (jumps to its row) and Choose Another Model (opens Setup > Engine). The row says it keeps breaking.
- [ ] Turn the setting off. Break a text: nothing is removed by itself.
- [ ] A project that does not allow changes, with the setting on: nothing is removed and no failed run bar appears.
- [ ] Translate > Review: on a translated row, the menu has "Reject the Meaning of This Text". It asks first; after
      confirming, the translation leaves the file (backup kept), and Problems' card counts it with "a rejected meaning".

## B. Failed translations report

Work: the "Failed translations" card (owner, 2026-12-13: an easy place to see reports, made by themselves, to give to
an AI or a person for translation and fixing). Unit tests cover the tool (`failed_report`, 13 tests) and the card's
logic and drawing on Linux; these steps check the real extension, clipboard and import on the owner's PC. Use a project
that allows changes and has a broken translation (a damaged `{placeholder}` is enough: edit one value by hand in a
language file and save).

- [ ] Open Check > Problems. Within a minute of the check, a "Failed translations" card shows above "Removed
      translations": "N translations failed, in M languages", the first texts, and "Report made just now".
- [ ] Open Report opens the Markdown page in an editor tab. It lists each text with File, US English, Failed translation,
      Why it failed, placeholders to keep, glossary terms and "In the file now", and ends with an "Answer format" JSON block.
- [ ] The report lives in the tool's data folder (`failed_reports\<project>\`), not in the project: `git status` in the
      project shows nothing new.
- [ ] Copy for AI: the card says "Copied the report of N failed texts...". Paste into an AI chat (any) and ask it to answer.
- [ ] Copy the AI's whole answer (prose around the JSON block is fine), then Paste Fixes. The check runs first, then the
      answers are written; the result line and its Undo show inside the card. Problems no longer lists the fixed texts.
- [ ] Undo on that line puts the old values back.
- [ ] Paste Fixes with an empty clipboard, and with plain text: the card says why, nothing runs.
- [ ] Import Fixes...: pick the report's JSON with its `overrides` filled in by hand. Same check, write and Undo.
- [ ] Save the language file again without a change: no new report is added (Earlier reports count stays the same).
      Break another text: a new report is made and the previous one moves under "Earlier reports".
- [ ] A project with nothing broken: the card is not shown (or shows "No translation fails now" with earlier reports).
- [ ] The tab still has one blue button (the card's buttons are gray), and the card's lines never jump to the top.

## Expected

Every step behaves as written. Note anything else (wording, a second blue button, a slow check on a big project such
as contacts) in the table.

## Results

| Part and step | OK / what happened |
|---|---|
| | |

When every step passes, delete this file.

## C. Problems page redesign and the run's own clean-up (PRs 43-49, 2026-12-13/14)

Work: owner asks of 2026-12-13/14 ("HELP ME" on the errors and Setup pages; "too detailed for a dashboard"; reports
handed to an AI by file path; "why doesn't translation auto fix"; "There is no person! The tool has to fix these").
Unit tests (npm test, 2,907) and Contacts data in a cloud copy cover the logic; these steps check the real extension.
Needs a new `.vsix` built from main (`python3 scripts/build.py package`) and installed.

- [ ] Contacts, Check > Problems: the page is not blank. The headline counts problems; "Problems by cause" is folded
      with one line ("7,354 broken texts (6 causes). 40,520 warnings (5 causes)." or the current numbers).
- [ ] Open "Problems by cause": each cause has one gray button, "Fix N by Rule" or "Hand Over". A plural row says what
      it found in plain words and offers Fix and Edit (no Accept or Reject).
- [ ] Setup > Settings: the top lists only sections that need attention, one line each with Show Fix, or says Ready.
- [ ] Translate a few texts in one language (Translate > Run with a small limit). When it finishes, the result line and
      the finish notification say how many texts were fixed by rule after the run and name the hand-over file's full
      path. Copy Path puts that path on the clipboard (paste it into Notepad to check).
- [ ] Problems > Failed translations: "Hand-over file:" shows the same full path with Copy Path.
- [ ] Problems > Hand Over on a cause: the result line names the whole path of the file written, with Copy Path.
- [ ] Write the run's extra time at the end here: ______ (cloud copy of Contacts: about 8 minutes for all 23 languages).

## C. The numbers add up, and Export for AI comes back in

Work: one count of what is left, split into parts (owner, 2027-01-02: "1800 open issues but only 45 problems and 450 to
translate"). Unit tests hold the numbers together on Linux, and the tool's own project was checked; these steps check
the owner's project. Install the new extension first. An agent on the PC runs these; no model run is needed.

- [ ] Open the project and wait for the check. The header line under "Saropa Translate" says "N left" and names its
      parts. The parts add up to N, and the first one is the number beside Problems in the sidebar.
- [ ] Translate > Status: the project's row says the same N, then up to two lines that add up to N.
- [ ] Press each line. Problems (or Regional English) opens with a filter and lists that many texts.
- [ ] Translate: the numbers in the Languages table add up to N. Translate's number (in the menu) is the "for Translate"
      line, plus the texts named under the button as having changed US English.
- [ ] Status: press Export for AI. The row shows the full path. Copy Path gives that path.
- [ ] Fill in `new_value` for two texts in the file, save, and press Import Filled File. The row says "Imported: 2", and
      after the check N is 2 lower everywhere. Press Undo: N is back.
- [ ] Translate > Languages: open one language, then its "..." menu, then Export Open Texts for AI. Status opens with
      a file for that language only.
- [ ] Write the project's N and its parts here: ____

## D. One main button, second tries, the end time, and languages ready to ship

Work: owner, 2027-01-02, "Do them all" (five suggestions to help users). Unit tests cover the logic with a fake model;
these steps need the real extension, and steps 3 to 7 a real translation run, which needs the owner's go-ahead.

- [ ] 1. Translate shows one blue button, Finish, and no blue Translate. The screen's menu has Translate N Texts, which
      asks before it starts. With one language handed over from another screen, Translate is blue instead.
- [ ] 2. Status says "X of Y languages are ready to ship". Open "Languages not ready": each language has a reason, and the
      texts named add up to the number left. Press Finish This Language: the blue button now names that language.
- [ ] 3. Press Finish on Translate. Status opens and shows the step. Translate says Finish is working, with Show Progress.
- [ ] 4. Status shows how many texts are done and when the run ends. Note the time here and the real end: ____ / ____
- [ ] 5. The run ends with a line that says how many held-back texts were tried again and how many are now translated.
      The number on Status and on Translate are the same before and after the run. Run again: none is tried a second time.
- [ ] 6. With a second model named for a language and installed, it loads once, after the main model, and the graphics
      card's memory is freed in between. Press Pause during the second tries, then Resume: the run goes on.
- [ ] 7. Close VS Code while a background job runs and let it end. Open VS Code: one notice says it finished. Do the same
      with a PC restart during a job: one notice says it was cut off, with Open Activity.
- [ ] 8. Stop the background helper, start a translation, and close VS Code while it runs. Open VS Code: one notice says
      how many texts were done, with Open Activity. Resume goes on from there. Open VS Code once more: no notice.
