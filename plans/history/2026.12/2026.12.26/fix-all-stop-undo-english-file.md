# Fix All: Stop, Undo and counts; Use This File kept only one settings entry

Review of Check > Problems "Fix All" and the English file choice found that Stop, Undo and the reported counts could be wrong in Fix All, and that Use This File cut the settings file list to the picked file, dropping the `package.nls.json` entry. Both are corrected.

## Fix All

- Stop on the run bar now ends Fix All as the card's Stop does. Before, later steps were skipped silently and could read as failed or done.
- Stop during the removal of unused texts records its Undo. `unstepped()` passed only one layer of the stepped context, so the recording run was skipped.
- The list read before step 1 runs on the flow's context, so Stop reaches it.
- Failed texts are sent to the model unless step 1 wrote or removed them. Before, a newer check's cut list could drop them.
- A count that fails after a translation run is said as unknown; the number from before the run is no longer shown.
- Step 1 reports Fix N Problems' own total, so project file fixes and bad translation removals count.
- Pressing Fix All again keeps the earlier run's Undo of each model step and adds the new backup runs in front of it.
- The translation step offers its Undo also when a run or a count throws.
- A failed redo run says "missing texts were not translated" only when texts are missing, and a repeated count failure is said once.
- A counted problem group with no listed rows no longer says its texts are being listed once the whole list is read.

## Use This File

`set-source` replaces the other English catalogs and entries whose English file is gone. The manifest and every other entry stay; a name clash gets a number.

## Checked, unchanged

- The model-run go-ahead: only the click's redo and translation runs carry it, per run; nothing stores or sets it.
- The translation loop ends: it repeats only while the planned count goes down.
- Other tabs while Fix All runs: its writes are declared like the Translate button's run, so no new collision class exists. The write path holds no file lock, and a Review edit during any translation run remains possible.

## Limits

- The Undo of step 1 (on its result line) is refused as "changed since" while the model steps' writes to the same files stand; Undo This Run of the model steps comes first.
- Run Again on an older run bar of the Problems screen does not pass the flow's button gate.
- A model run paused inside Fix All and resumed later writes backup runs that the card's Undo does not list.

## Tests

`problems.fixEverything` and the other Problems, steps, undo, style and marker test files; `test_projconf*`, `test_arb_manifest`, `test_handover_e2e`; `tsc -p .`; `scripts/build.py check`. No model ran.

## Hardening

- A removal stopped part-way, a newer check that cuts the list and the "being listed" note each have a test.
- A paused model run resumed in the same window joins the step's Undo, which is hidden while the resumed part writes.
- Step 1's Undo takes the model's later writes back first, newest first, and says so on its line. Without this the removal of unused texts could not be undone, since its Undo restores whole files. A test proves the files return byte for byte.
- Every catalog value write (`commit_value`) and the run-end check hold a per-project lock, so a Review edit and a translation run on one file lose nothing. A writer that waits past 60 seconds is refused in words.
- Run Again of an older run ends in the tab's confirmation, which the flow's gate already refuses; the earlier limit that said otherwise was wrong, and a test pins it.
- Use This File names the English files it takes off the list and offers Undo (`set-source` answers `removed` and `backup_run`).
- A job the background helper ends at its limit is no longer reported as stopped by the person.

### Limits

- After an editor restart a resumed run has no Fix All card to join; the run panel's own Undo covers it.
- The lock covers single-value writes. Whole-file repairs (conflicts, duplicates, plural forms) do not take it.
- A hand-added English set that has translation files is still replaced by Use This File; it is named and can be undone.

### Tests

The extension test files for Problems, the overview, the run service, undo, steps, translate, languages, style and markers; the Python test files that write through the catalog path, and `test_projconf*`; `tsc -p .`; `scripts/build.py check`. No model ran.

## Follow-up hardening

- Whole-file repairs (merge conflicts, duplicate keys, plural forms) run under the per-project write lock; a busy lock is that repair's own refusal.
- Use This File judges a listed English file without translations by the keys it shares with the picked file (more than half of the smaller set), not by its name. A detected set with translations is still replaced, named and undoable.
- Tests: busy lock for the three repairs; removal chain Undo byte for byte on ARB; Resume through the helper's queue; unrelated and matching `en.json`.
