# Engines and UI overhaul: finish report

Two defects were found in the range 624422f..6d1ef2b. The background helper starter launched a second helper process when Start was clicked twice before the first process reported "spawn", and the changelog carried a drive path that the changelog check refuses.

## What changed in the range

- Setup > Engines errors, progress and confirmations render inside the owning card on every tab; duplicated text is removed; each status carries one signal and boxes are flattened.
- Every warning has a fix (NLLB neutral, Hide, Set Model Folder).
- Translate: run narrowing (`--limit`, `--key`, `--model`), regional language ticks (`variants --locale`), manifest folder and template pickers (`manifest --arb-dir --template`), and a background helper card (`extension/src/services/helper.ts`, inventory row `daemon.serve`).
- Review: narrow-the-list filters (`reviewFilters.ts`), redo "Made by" and "Found in" filters, earlier redos card (`redo review`).
- Audit > Reports: optional report pages and page language (`reportsInclude.ts`), release-check rule ticks (`gateOptions.ts`), inline Allow Changes.
- Settings: Ollama model folder row (B61, catalog `Group("ollama")`), publish dry run on the developer view.
- The Ollama folder detection, NLLB detection and unused-files finder (`scripts/.shared/hub/pc_profile/active_store.py`, `engines/nllb.py`, `engines/blobs.py`) were committed before this range; only the UI that drives them is in it.

## Review result

Reviewed manually (the /code-review skill was not invoked).

- `engines/blobs.py`: a blob is an orphan only when no readable manifest names it; one unreadable manifest, a partial file or a blob changed within 15 minutes blocks delete and move; both rescan at the moment they act; a move copies to a `.moving` name, checks the size, then removes the original; the destination may not be inside or above the store; same-drive and other-drive free-space floors apply; whole-store actions refuse the active store, project folders and overlaps. No defect found.
- Go-ahead gate: `helper.ts` builds its environment with `childEnvFor(..., false, false)`, which removes the owner go-ahead in any letter case; no new path sets it. No model, NLLB or Ollama command was added; redo and run commands still go through the existing gated runner.
- Arguments from the webview are re-validated in the controllers (limit integer, model must be installed, key and run ids from known sets, `--key=`, `--old-model=` and `--run=` forms).
- Fixed: `HelperService.start()` set its handle only on the "spawn" event, so a second click in that window started a second helper. A pending-start promise is now shared (`helper.ts`, test in `helper.service.test.ts`).
- Fixed: `CHANGELOG.md` line 139 named a drive path and failed `build.py check`.

## Tests

- `build.py test hub`: PASS, 141 suites, 2176 tests.
- `build.py test i18n`: PASS, 26 suites, 332 tests.
- `build.py check`: PASS after the changelog fix (syntax, US spelling, changelog).
- Extension unit tests (`npm test`): 1110 pass, 0 fail (1109 before the new helper test).

## Known gaps (not fixed)

- `extension/src/screens/tabs/settings.ts` `ollamaCommand` and `scripts/.shared/hub/cli/engines.py:631` put the folder inside double quotes on non-Windows; a folder name with `$` or a backtick runs as shell code if pasted. Both places must change together.
- `extension/test/unit/settings.tab.test.ts` (lines 1322 to 1375) and `scripts/.shared/hub/tests/test_engines_upgrade.py` (lines 728 to 742) use unescaped backslashes in string literals (`"D:\ollama"`), which evaluate to different paths than written; the assertions pass because both sides share the literal. Python emits SyntaxWarnings.
- `HelperService.stop()` during a pending start reports "elsewhere".
- Test audit: the range already updates the tests of every changed screen and controller; no stale assertion was found by the suite runs.

## Hardening and preview

- Reviewed: the unused-Ollama-files delete path (`engines/blobs.py`, `cli/engines.py`, `enginesBlobs.ts`, `engines.js`) and the model-folder shell command.
- Fixed: delete requires the target to be listed by the scan, refuses symlinks and Windows junctions, re-checks the files against every manifest immediately before removal, and requires the click token from the page. The model-folder command is quoted safely for the shell.
- Added: Delete moves files to the Recycle Bin through `engines/trash.py` (`SHFileOperationW` with undo; capacity read with `SHQueryRecycleBinW` and the registry). `--permanent` is used only when the bin cannot take the total.
- Added: a per-file origin preview (`engines/blob_origin.py`) built from the same scan data as the delete list, using the other stores' manifests and the server log. Fields are added to each orphan; none are replaced.
- Trash limits: files in the bin still use disk until it is emptied; Windows deletes permanently when an item exceeds the bin's free room, the drive is not fixed, or the bin is off for that drive; the default bin size (5 percent of the drive) is an assumption; non-Windows platforms always report permanent.
- Integration: both branches merged into one line; conflicts were limited to imports, test setup and test patches, and both sides were kept.
- Results after the merge: extension unit tests 1114 pass, 0 fail; hub 2211 tests pass; i18n 332 pass (two or more skipped by design); `build.py check` pass.
- Unverified: a real Recycle Bin delete (tests use a fake bin); behavior on a drive with a custom or disabled bin; origin preview against a real Ollama log; the page in a live VS Code window.
