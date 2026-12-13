# PC check: Failed translations report on Check > Problems

Work: the "Failed translations" card (owner, 2026-12-13: an easy place to see reports, made by themselves, to give to
an AI or a person for translation and fixing). Unit tests cover the tool (`failed_report`, 13 tests) and the card's
logic and drawing on Linux; these steps check the real extension, clipboard and import on the owner's PC. Use a project
that allows changes and has a broken translation (a damaged `{placeholder}` is enough: edit one value by hand in a
language file and save).

## Steps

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

Every step behaves as written. Note anything else (wording, slow checks on a big project such as contacts) below.

## Results

| Step | OK / what happened |
|---|---|
| | |

When all pass, delete this file.
