# Overview notes wall on the hub's own repo

The Overview "Project settings" card listed 18 notes about the tool's own engine files and build scripts when the active project was the hub repository, because the settings rules read the repo as a user project. The Translate "Add Regional English" button only opened Overview, so a click led to that wall of notes the user could not act on.

## What changed

- `check.py`: new `HUB_REPO` constant and `_is_hub_repo()`; `run()` and `_add_settings()` skip the settings check for the hub repo and set `settings_notes` to `None` ("not checked", never an empty list that reads as a pass). Skipping also sends `doctor=False` to issue sync, so no settings issues are created for the hub repo.
- `health.py` (CLI): prints nothing for a `None` summary.
- `types.ts`: `settings_notes` allows `null`. The Overview screen already hides the card for non-arrays (`Array.isArray`); the dashboard notes card already returns null for hidden notes; issue sync reads `settings_notes or []`.
- `overview.en.json`: `overview.notes.next` reads "Each card says what to change and where. After changing it, click the refresh icon in the header to check again."
- Translate: button "Open Overview" (`translate.regional.add`) and card text say regional languages are added on Overview (already in the tree from an earlier commit).
- `docs/contracts/project-check.v1.md`: `settings_notes` documents `null` for the hub repo.
- CHANGELOG: two Fixed bullets under 0.2.6 (already present).

## Files

scripts/.shared/hub/health/check.py, scripts/.shared/hub/cli/health.py, scripts/.shared/hub/tests/test_health.py, extension/src/checks/types.ts, dashboard/strings/overview.en.json, extension/test/unit/overview.screen.test.ts, docs/contracts/project-check.v1.md.

## Tests run

- `D:\Tools\Python\Python314\python.exe -m pytest hub/tests/test_health.py -q` (cwd scripts/.shared): 48 passed.
- `npx tsc -p .` in extension: no errors; `node --test out/test/unit/overview.screen.test.js out/test/unit/translate.screen.test.js`: 69 passed, 0 failed.
- No string key was renamed; the old footer text has no remaining references; extension l10n bundle needs no change (dashboard strings are English JSON keyed by id).

## UI warning audit

- Overview, settings notes card: each note carries its fix in the same card (per-note `fix` text, Add to Settings and Add All buttons); the footer points to the refresh icon. Hub repo: card absent, no warning.
- Overview, other warnings: unchanged by this change.
- Translate, Regional English empty card: neutral information with the "Open Overview" button; no warning marker.
- No warning without a fix on either screen.

## Hardening

- Hub detection: the path comparison against the module's own checkout (`HUB_REPO`, `parents[4]`) was replaced by a marker-file check, `scripts/.shared/hub/health/check.py` under the resolved project folder (`HUB_MARKER`). The marker is the module that holds the check, so it cannot drift from the code, and it exists only in a hub checkout. A renamed folder, a symlinked checkout and a second clone are all skipped. The `parents[4]` counting in `check.py` was removed.
- One helper, `_skip_hub_settings`, decides the skip and sets `settings_notes` to null; the early states (`_add_settings`) and the full check (`run`) both call it. Without `--doctor` it decides nothing, so the notes keep their normal empty list.
- Issue sync: only the full (ok) check syncs issues, and the skip sets `doctor` to False before the sync. The settings source is then not marked as run, so existing settings issues of the hub repo are left open, neither closed nor updated. No code change was needed. Early states never sync issues.
- Tests added in `scripts/.shared/hub/tests/test_health.py`: null notes for a hub copy in the no-files, only-English, failed and ok states; a symlink to a hub copy (skipped where links cannot be created); a normal project still checked; no decision without `--doctor`.
- Run: `D:\Tools\Python\Python314\python.exe -m pytest hub/tests/test_health.py hub/tests/test_issues.py -q` (cwd scripts/.shared): 98 passed. No TypeScript touched.

## Explanation line on the hub repo

- Problem: after the skip, the notes card vanished on the hub repo with no explanation.
- `check.py`: `_skip_hub_settings` (the one helper that decides the skip) now also sets `hub_repo: true` on the document. The field is absent otherwise and without `--doctor`. Typed as `hub_repo?: boolean` in `extension/src/checks/types.ts`; documented in `docs/contracts/project-check.v1.md`.
- Extension state: `OverviewState.hubRepo` from `hubRepoOf()` in `overview.ts`, read from the same document as the notes; false when the gear option "Include the project settings check" is off, so a hidden settings part stays silent.
- Dashboard: `notesBlock` in `dashboard/js/screens/tabs/overview.js` returns `hubRepoNotice` when notes are null and `hubRepo` is true. Every place that draws the notes card (no files, only English, failed, result) therefore shows it. The notice is a neutral card (no warning marker, pill or colored border) with one sentence and one button, Choose Project, which sends the existing `vscode.openFolder` command (the one the no-folder card uses). No second project-selection mechanism was added.
- Strings: `overview.notes.hub_repo` and `overview.notes.choose_project` in `dashboard/strings/overview.en.json`.
- Tests: `test_health.py` (hub copy sets the field; normal project and no-`--doctor` do not), `overview.controller.test.ts` (state flag and gear option), `overview.screen.test.ts` (line once, one button with its command, no notes card, nothing for hidden-notes or normal projects).
- Warning audit, Overview: no new warning. The added line is neutral information with its own action. Existing warnings are unchanged.
