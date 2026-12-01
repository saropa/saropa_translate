# Ollama folders list: in-place confirm, folder dates, disk labels

The Ollama folders list on Setup > Engines confirms Move, Delete, Ignore and Use This Folder for Ollama on the clicked button, shows each folder's created and updated days with a disk label per platform, and no longer renders a raw string key. A review of the change found six defects, all fixed and covered by tests.

## Report

### Defect

- The button label `engines.blobs.trash_confirm` rendered as a raw key because the key was absent from `dashboard/strings/engines.en.json`; the permanent-delete sentences were also absent.
- Review of the change found: a confirm button armed without a one-click token (the confirmed click only refreshed, silently); document-level Escape and click-elsewhere listeners that could outlive the part and send `blobsCancel` for nothing; Windows creation time read from `st_ctime` only (documented to change meaning from Python 3.12); a network (UNC) folder labeled `drive \\server\share`; a second stat pass over every file to compute the Updated day; a string-key test whose pattern omitted `text`, `detail`, `word` and `fixText` although its comment named `text:`; a redundant branch in the Ignore handler; a fallback test that never exercised the fallback on Windows.

### What changed

- `extension/src/screens/tabs/enginesBlobs.ts`: Move, Delete, Remove become in-place confirm buttons (key `engines.blobs.sure`); Ignore and Use ask first through host state. A button with no token stays unarmed. The Ignore handler settles once.
- `dashboard/js/screens/tabs/engines.js`: armed-button rendering, Escape and outside-click disarm; the listeners act only while an armed button is on screen.
- `dashboard/strings/engines.en.json`: missing strings added, unused confirm keys dropped.
- `scripts/.shared/hub/engines/blobs.py`: store rows carry `created`, `updated` and `where`; one stat per file (`_walk`); `folder_created` tries `st_birthtime` first, then `st_ctime` on Windows, then the modification time; `where_label` returns kind `none` for a network path.
- Tests: `extension/test/unit/engines.blobs.test.ts`, `extension/test/unit/strings.keys.test.ts` (pattern now covers `text`, `detail`, `word`, `fixText`), `scripts/.shared/hub/tests/test_engines_blobs.py` (birth-time, fallback and UNC cases use fake stat results so they run on any host OS).

### Tests run

- `D:\Tools\Python\Python314\python.exe -m unittest discover -s scripts/.shared/hub/tests -p test_engines_blobs.py`: 95 run, 95 passed.
- `npx tsc -p .` in `extension`: clean after fixing a null-safety error in `engines.blobs.test.ts`.
- `node --test out/test/unit/engines.blobs.test.js out/test/unit/strings.keys.test.js out/test/unit/engines.screen.test.js`: 69 run, 67 passed, 2 failed. The two failures (model licenses wording, collapsed model groups) are outside the Ollama folders list.
- String keys: every key referenced by the Ollama folders part exists in `dashboard/strings/engines.en.json` (strings test passes). All `t("...")` strings in `enginesBlobs.ts` are in `extension/l10n/bundle.l10n.json`.
- Locale coverage: the dashboard string catalogs and the hub catalog hold English only; no other locale files exist, so the missing-locale count against existing locales is 0. Translating the new English keys into other languages is an owner action and was not run.

### Unverified

- Rendering in a live VS Code window (armed label, Escape, outside click) is unverified; only unit tests ran.
- Windows `st_birthtime` and macOS volume labels are unverified on real disks; behavior is covered by fake stat results.
- `node extension/tools/l10n.js --check` reports the bundle out of date; the stale entries do not come from `enginesBlobs.ts`. Regenerating the bundle was not done.
