# Finish review: extension and dashboard changes after 2a65aa17 and the new-user walk

Scope: `git diff 2a65aa17 origin/main -- extension dashboard` and commits 881bb65a..1854305a (walk notes in
`docs/analysis/ui_new_user_walk.md`). Priorities: one-click writes without a working Undo, Undo on the wrong
project, stale confirm wording, warnings without a fix (7.11), repeated result lines (7.12).

## Fixed

1. Problems, Remove Unused Text wording (bug `infra_remove_unused_confirmation_says_english`, now closed). The
   confirm sentences said "from English and every language file"; the tool never writes English. They now name the
   language files and say English keeps the text for a hand edit. The result line says to delete the English line by
   hand. The comment on the removal run is corrected.
2. Problems, Remove Unused Text dead end. After a removal the next check lists the text again (English still holds
   it), with Remove. A second press wrote nothing and still said "1 unused text removed". Now, when the preview
   names no translation file to change, nothing runs, the rows stay, and a warning says to delete the text from the
   English file by hand.
3. Problems, the English file in the removal preview was declared as written (run and Undo `writesLocales`). It is
   left out now.
4. Undo asked for approval it did not need. Overview's Remove Language, Add to Settings and Add All, and Issues'
   Add to Settings, change only the tool's settings copy and run on an unapproved project. Their Undo answered
   "Allow changes to this project first", although `restore` needs no approval for such a run
   (`file_undo.touches_project`). New `UndoOffer.toolCopyOnly` skips the extension's approval gate for those offers.
5. Overview safe fixes: the result line "N safe fixes written. A backup is kept." sat above the Undo line "The
   texts before the fixes are kept as a backup." (7.12). The result line now gives the count only.

## Checked, no change needed

- Undo memory and one-click tokens are cleared on a project change (`screenPanel.ts`), and a write that ends after
  the switch writes into the old, detached memory, so no Undo line can act on another project.
- Every Undo offer names the project the write used (registered name or `projectArg`); engines' per-language Undo
  and Overview's bad-translation Undo use their own commands.
- Overview read-only project: the row Translate button and menu item are already hidden (walk open item is stale).
- Remaining confirm bars (Overview retranslate, Problems meaning check and model runs, remove-unused on hosts
  without tokens) are model runs or the fallback path. Each one still has a reason to ask.

## Warnings touched in this change and their fix

- Problems "No translation of {id} is left to remove": the fix sentence is in the line (delete it from the English
  file by hand).
- Problems result after removal: success line; the hand edit is said in the same line.

## Tests

Run by path, in the background with a time limit, free RAM checked first (5.9 GB and 11 GB free): problems.controller,
overview.controller, issues.controller, style.guards, contract, overview.screen, problems.screen (374 pass), and
translate.controller, reports.tab, review.controller, engines.controller (277 pass). No watchdog kill.

## Unverified

- Nothing was seen in a real VS Code window.
- French bundle (`bundle.l10n.fr.json`) still has the old sentences under the old keys; the new ones show in
  English until a translation run.
- The second-press warning depends on the preview listing only the English file; checked by code reading of
  `hub/keyscan/remove.py` and a unit test, not against a real project.

## Owner checklist for 0.5.0 in a running VS Code window

- Problems: press Remove Unused Text on an unused text. The line should say it was removed from the language files
  and to delete it from the English file by hand. Press Undo: the translations come back.
- Press Remove Unused Text again on the same text after the list refreshes: the line should say no translation is
  left and to delete it by hand, and nothing should change.
- On a project that does not allow changes, remove a language on Overview, then press Undo: the language should
  come back with no "Allow changes" line.
- Overview: write safe fixes for a language. The result should say "N safe fixes written." once, with the Undo line
  under it naming the backup.
