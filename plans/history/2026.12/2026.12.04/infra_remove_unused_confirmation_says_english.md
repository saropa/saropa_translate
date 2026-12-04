# BUG: The remove-unused confirmation says English is changed, but it is not

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-11-30
Area: Tooling
File: `extension/src/screens/tabs/problems.ts` (lines ~841-842)
Locales: all
Severity: Medium

---

## Summary

In a project with other languages, the confirmation for removing unused texts says "from English
and every language file", for one text and for several. The removal never writes the English file:
only the translations are removed. The confirmation should say that English keeps the text and
must be edited by hand.

---

## Attribution Evidence

```bash
grep -rn "from English and every language file" extension/src/screens/tabs/problems.ts
# problems.ts:841 (one text), problems.ts:842 (several)
```

---

## Reproducer

Code reading only; not run in VS Code. On the Problems tab of a project with other language files,
select an unused text and choose Remove. The confirmation names English. The run
(`translate.py keyscan remove`) removes the translations and leaves the English file unchanged.

---

## Root Cause

- `scripts/.shared/hub/keyscan/remove.py`: `apply_removal` skips every source file
  (`if change.ref.is_source: continue`) and returns it in `source_edits`. The module docstring
  states that C6 never writes the English source.
- `scripts/.shared/hub/cli/keyscan.py`: `_write` only prints a manual-edit line for each of those files.
- `extension/src/screens/tabs/problemsModel.ts`: `removeUnusedArgs` runs that command and nothing else.
- The comment at `extension/src/screens/tabs/problems.ts` (the `removeUnused` run, line ~687) says the
  tool removes a text "from that file and every translation of it", which is also wrong.

---

## Suggested Fix

Reword both sentences to name only the language files and to say the English line is deleted by hand,
update the matching entries in `extension/l10n/`, and correct the comment.

---

## Changes Made

- Both confirmation sentences (shown only by a host without one-click tokens) now read "Remove ... from every
  language file? English keeps it/them for a hand edit. A backup is kept." The comment on the removal run is corrected.
- The result line after a removal now says the texts were removed from the language files and to delete them from
  the English file by hand.
- Found while fixing: the next check lists the text again (English still holds it) with Remove. A second press wrote
  nothing and still said "1 unused text removed". When the preview names no translation file to change, nothing
  runs and a warning says to delete the text from the English file by hand.
- The English file in the preview is no longer declared as written (writesLocales) for the run or its Undo.

---

## Tests Added

- `extension/test/unit/problems.controller.test.ts`: new result wording; preview with only the English file writes
  nothing and warns; English left out of the declared languages.

---

## Commits

---

## Environment

- saropa_translate commit: `cdd15f7`
- Python version: 3.14.5
