# Engines tab: Free up disk space section and warning audit

The Engines tab showed the unused-Ollama-files scan as an untitled card between status cards, and nine warnings on the tab had no fix in their own card or repeated a fact. The scan now has its own titled section drawn last, each of the nine warnings has its fix or is neutral, and one defect found in review (the section staying on screen when Python goes missing) is fixed.

## Warning table

| Warning | Trigger | Where | Fix | Action |
|---|---|---|---|---|
| Ollama not running, no start command | Ollama stopped and the tool sends no start command | Ollama step of the setup chart | Sentence "Start it from its app or with ollama serve, then use Re-check." | Re-check button beside it |
| Service needs no key | A service (for example LibreTranslate) needs no key | Engines list service row | Neutral fact, no warning marker | None needed |
| Set Model Folder note | Folder not picked or refused | NLLB row note | Warning icon added so the level is not color only; the note names the pick | Set Model Folder |
| Environment-keys widening confirm | Switch "service keys from environment variables" turned on | Settings card on the tab (anchor `settings`) | Question opens in the settings card after all parts are drawn, not in a top banner | Confirm button in the card |
| Low disk repeated on Models header | Free disk below the model size | Models header and change-folder card | Header follows its rows only; the change-folder card is the one marker, and its toggle is not drawn while the help is open | Change folder |
| About section hidden warning | Online lookup failed or offline | About section | Section opens by itself while the lookup has not got through | Look Online Now |
| Free up disk space blocked | Scan blocked (tool or Ollama state) | Free up disk space card | Plain sentence naming the act | Retry button |
| Free up disk space failed | Scan did not finish | Free up disk space card | "Run Find Unused Ollama Files again" sentence | Find Unused Ollama Files |
| Duplicate heading and intro | Section title drawn in the part and again in the card | Free up disk space section | Title and intro drawn once, in the part | None needed |

The section itself: heading, one-sentence intro, neutral rule above it (`.engines-part-blobs`), rendered last; its card is green unless blocked or failed.

## Review finding fixed

| File | Finding | Fix |
|---|---|---|
| `dashboard/js/screens/tabs/engines.js` | The blocked branch of `draw()` (Python unavailable) cleared every part except `blobs`, so a Free up disk space card drawn earlier stayed with live Delete and Move buttons whose scripts cannot run. | `"blobs"` added to the cleared parts; test added. |

Review findings outside this task's changes (pre-existing code in `enginesBlobs.ts`, not edited): `runBlobsPending` does not compare the pending ask with the current ask; a null-size model row prints "0 MB"; the Move destination is not checked as an absolute path; `blobsScan` has no guard while a Delete or Move runs; `RECHECK_LOCAL` goes online without the online gate.

## Files changed

- `dashboard/js/screens/tabs/engines.js`
- `dashboard/strings/engines.en.json`
- `dashboard/css/tabs/engines.css`
- `extension/src/screens/tabs/engines.ts`
- `extension/test/unit/engines.screen.test.ts`
- `extension/test/unit/engines.settings.test.ts`
- `extension/test/unit/engines.controller.test.ts`
- `CHANGELOG.md` (Fixed and Updated bullets in the single Unreleased section)

## Tests

Command, from `extension/`: `npx tsc -p .` then `node --test out/test/unit/<suite>.test.js` per suite.

| Suite | Tests | Pass | Fail |
|---|---|---|---|
| engines.screen | 56 | 56 | 0 |
| engines.settings | 11 | 11 | 0 |
| engines.controller | 70 | 70 | 0 |
| engines.blobs | 16 | 16 | 0 |

New or changed assertions: blocked state clears the Free up disk space card; title and intro appear once; failed scan has its retry sentence; About opens while the lookup failed; settings confirm anchored to `settings` (engines.settings); stopped Ollama without start command carries the sentence and Re-check. `node tools/l10n.js --check`: bundle up to date (the bundle is generated from `t()` calls in `src/`, not from `engines.en.json`; no locale catalog or machine translation involved).

`tsc -p .` ended with one error in `test/unit/engines.screen.test.ts` line 413 (TS2352, a cast of `state` to a type with `engines`); the compiled output still ran and all four suites passed. Earlier compile errors in `test/unit/engines.blobs.test.ts` line 135 (`ask!.say.key` where `say` is `Say | null`, typed in commit 5ed1636) no longer appeared in the final compile.

## Not triggerable here

- A host that issues no one-click token (the Delete button then keeps its own label) is covered only by the blobs suite, not by a live run.
- Visual rendering of the rule above the section and the warning icon: unverified, no live screen check; tested through the fake DOM only.
- Python missing while a scan is armed: covered by the new test through a state message, not with a real missing interpreter.

## Follow-up: hardening and the Disk space row

### Hardening

`npx tsc -p .` from `extension/` now ends with no errors. The TS2352 error in `test/unit/engines.screen.test.ts` came from casting `state` to `{ models }` and then to `{ engines }`; `state` is now typed once as `{ models; engines }`, with no `any` or blanket cast.

The earlier report named five findings in `enginesBlobs.ts` and `engines.ts`; those five are fixed. No other unfixed finding is listed in the report, so the "nine" in the request matches the nine warnings of the audit table (already fixed above), not nine code findings.

| Finding | Result | Fix | Test |
|---|---|---|---|
| `runBlobsPending` does not compare the pending ask with the open ask | Fixed | The confirm runs only when the open question is the same action on the same target (action, store, model tag, permanence) and no run is working; the run uses the folder held with the question, never one carried by a token | `engines.blobs`: stale token after Cancel, after another question, token with another folder |
| Unused model with no size prints "0 MB" | Fixed | The row carries `sizeText: null`; the screen prints the tag alone | `engines.blobs`: null size; row text in the screen suite |
| Move destination not checked as an absolute path | Fixed | A picked folder that is not absolute is refused with the outcome sentence "The folder to move to must be a full path. Choose the folder again." (attention level, no question opens) | `engines.blobs`: relative folder refused |
| `blobsScan` has no guard while a Delete or Move runs | Fixed | A scan, and a new question, only redraw while a run is in progress | `engines.blobs`: scan and question ignored while a delete is in flight |
| `RECHECK_LOCAL` goes online without the online gate | Fixed | It is now the card-scoped read-only check (`recheckCard`, kind `engines`; the Files step uses kind `project`), which never runs the online lookup | `engines.controller`: failed key row carries `recheckCard`, no gate, and a click starts no run |

Test literals in the Undo Move tests of `engines.blobs.test.ts` that had single backslashes (`"E:\kept"` is `E:kept`, `"G:\two"` contains a tab) were doubled, because the absolute-path check and the run-uses-the-shown-folder rule exposed them.

### Disk space row (feature)

A plain row at the top of the Engines tab (part `diskSummary`, above the setup chart; the Free up disk space section stays last). Its data is `BlobsView.summary`, derived from the scan already held by the blobs view model; no new Python command and no model run.

| State | Row | Button |
|---|---|---|
| No scan yet (or the scan was spent by a change) | "Unused Ollama files have not been looked for yet." | Find Unused Ollama Files: sends the existing read-only `blobsScan` op, scrolls to the section and focuses its heading |
| Scan running | Spinner and "Scanning the drives..." | None |
| Scan found unused files or models | "{size} of unused Ollama files can be freed." (unused blobs plus models with a reported size; no size shown when none was reported) | Show Unused Files (link): scrolls to and focuses the section, runs nothing |
| Scan found nothing | "Nothing to free up." | None |

Warnings and attention states on the row: none. It carries no level, status frame, badge, icon or yellow; there is nothing to fix on it. The row is cleared with the other parts when Python is missing. Strings: `engines.diskrow.*` in `dashboard/strings/engines.en.json`; style: `.engines-disk-row` in `dashboard/css/tabs/engines.css` (tokens only, no border or fill). The size also appears once in the card below ("N unused files, size"), because the row summarizes the same scan; the row does not repeat the section heading or intro.

### Files changed (follow-up)

- `extension/src/screens/tabs/enginesBlobs.ts`
- `extension/src/screens/tabs/engines.ts`
- `dashboard/js/screens/tabs/engines.js`
- `dashboard/strings/engines.en.json`
- `dashboard/css/tabs/engines.css`
- `extension/l10n/bundle.l10n.json` (regenerated with `node tools/l10n.js`)
- `extension/test/unit/engines.blobs.test.ts`, `engines.screen.test.ts`, `engines.controller.test.ts`, `fakeDom.ts` (`querySelector` on the fake document)
- `CHANGELOG.md` (one bullet in Added, one in Fixed)

### Tests (follow-up)

`npx tsc -p .`: no errors. Per suite: `engines.blobs` 29 of 29, `engines.screen` 63 of 63, `engines.controller` 70 of 70, `engines.settings` 11 of 11, plus `markers.guards` 4, `strings.keys` 1, `screens.kit` 62, `webviewHtml` 6 (all pass). `node tools/l10n.js --check`: up to date.

### Live render check

Not done. `dashboard/screens.html` needs the VS Code webview API (`acquireVsCodeApi`) and an `init` message from the extension; no preview script, dev server or static harness exists for it (the daemon serves `index.html` only). No harness was built. Rendering of the rule, the green card, the warning icon and the new row is unverified in a browser; it is checked through the fake DOM only (63 screen tests).

### Disk space row: scan age and Scan Again (follow-up)

The Disk space row now says how long ago the held scan ran ("Scanned 3 days ago.", plural strings `engines.diskrow.age_*`) once per scan, after the size line; the card below does not repeat it. The scan time is recorded in the blobs view model (`scannedAt`, in memory like the scan itself, cleared whenever the scan is spent) and the age and the old flag are computed in `blobsView` from an injectable clock (`setBlobsClock`). A scan at or past `SCAN_OLD_DAYS` (7, exported from `extension/src/screens/tabs/enginesBlobs.ts`, the only place the number lives) is old: the row then adds a plain Scan Again button that sends the same read-only `blobsScan` op, scrolls to the section and focuses its heading. The row stays neutral: no level, badge, icon or yellow; an old scan is info with its verb, not a warning. While scanning the row shows the spinner and "Scanning the drives..." with no age and no button. The age text updates on the next redraw, not on a timer.

Tests: `engines.blobs` 31 of 31 (clock edges at one millisecond under and at the threshold, future clock, spent scan), `engines.screen` 69 of 69 (fresh, plurals, old, old with nothing found, scanning, no scan), `engines.controller` 70, `screens.kit` 62, `markers.guards` 4, `strings.keys` 1; `node tools/l10n.js --check` up to date.

### Saved scan: the Disk space row and card survive panel reloads (follow-up)

The last unused-Ollama-files scan and its time are now saved, so the row and the Free up disk space card show the real age after a reload or restart without a new scan. Mechanism: VS Code global state, the store that already keeps the section folds, reached through a new optional `TabContext.kept` (host dependency `kept`, wired in `extension/src/extension.ts` under the prefix `screenKept.`). Nothing was added to `scripts/`, other projects or the hub cache; no Python and no model run.

| Rule | Behavior | Why |
|---|---|---|
| Unreadable data, another record version (`SAVED_VERSION`), or a scan missing the lists the card reads | Discarded silently; the "no scan yet" state shows | A half-read result could show wrong sizes |
| Saved age at or past `SCAN_OLD_DAYS` | Stays shown with the existing Scan Again | The age says how old it is; the person decides |
| Ollama model folder setting differs from the one in force when the scan was saved (compared without case or edge spaces, read from the Settings check) | Discarded, saved copy removed | The listed files belong to a folder Ollama no longer uses |
| Files or folders that no longer exist | The backend has no existence check without a scan, so the restored result is marked "from an earlier session" (one neutral sentence in the card); the first Delete, Move, Remove, Ignore or Use click runs the ordinary read-only scan instead of arming anything, and a token reaching a restored scan runs nothing | A restored result can never act on stale paths; the fresh scan replaces it and the next click asks as usual |
| Delete, Move, Undo Move or Keep finishes; a new scan arrives | Saved copy removed or replaced (model removal and Ignore re-save the trimmed scan) | The copy never outlives a change |

Warnings added: none. The restored sentence ("Saved from an earlier session. The first Delete or Move click looks at the drives again.") is a neutral note, once per card.

Tests: `engines.blobs` 41 of 41 (nine new: save on scan, restore with injected clock, old restored scan, bad data and version and throwing store, folder change, rescan before asking, stale token, clear after Delete or Move or Keep or Undo, replace on new scan), `engines.screen` 70 of 70 (restored note once, absent otherwise), `engines.controller` 70, `engines.settings` 11, `settings.tab` 112, `screens.host` 35, `screens.kit` 62, `strings.keys` 1, `markers.guards` 4. `npx tsc -p .` no errors. `node tools/l10n.js --check` up to date.

Unverified: the real VS Code global-state round trip and the live rendering of the note (fake store and fake DOM only); the folder rule reads the Settings check, so it compares only once that check has loaded.
