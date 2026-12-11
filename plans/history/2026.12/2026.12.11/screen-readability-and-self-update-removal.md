# Screen readability, error wording and removal of the extension self-update

Screens grouped unrelated controls without titles, labeled buttons and menu items without naming their object, and showed errors as exit codes, IDs and unclickable paths, often far from the button that caused them. The extension could also build, package and install itself, which the owner ruled the tool must never do.

## Finish Report (2026-12-11)

Range: `1414a902..e03635a1`, plus the review fixes listed below.

### What changed

- **Setup > Engine:** every item sits under a titled section; the step cards lost the arrow that looked like an expander and the oversized values; an **Explain** link replaces the (i) icons; a model with no backup says so in one sentence; every "..." menu item names its object.
- **Self-update:** removed entirely (`extension/src/selfUpdate.ts`, `extension/tools/stamp.js`, the command, the sidebar row, the header card, `cmd_package.py --local` and the tests). Released changelog history still describes it.
- **Errors:** shown in the card of the control that caused them, in words, with what to do. `extension/src/pathLinks.ts` finds existing paths in every screen state and notification and makes them links; a link opens a file in the editor or shows a folder in the file manager, and never executes anything. The screen sends back a token issued by the extension, not a path. Guard test `errorWords.guards.test.ts`; rule in `docs/UI_STYLE_GUIDE.md` 7.15.
- **All screens:** section titles, indented sub-parts, buttons named for what they act on, repeated text removed, warnings given fixes.
- **Project folder:** `.saropa-translate/` became `.saropa/translate/` (`hub/project_folder.py`, `extension/src/projectFolder.ts`).
- **Background helper:** one project check at a time, fixing memory growth during idle runs.

### Review findings fixed

- A `.gitignore` with `.saropa/*` or `.saropa/**` left moved history files ignored.
- History stores created in a project that ignores `.saropa/` were never un-ignored; only saving settings did that. The first write of each store file now does, once.
- **Commit** did not list history files deleted from the old folder.
- "Nothing opened" messages were drawn in the wrong card for **Open Log** and file buttons, because only path links recorded the clicked control.
- The blocked idle runs card's **Change Tool Location** opened all VS Code settings; it now opens the tool folder picker.
- Two "log folder could not be opened" warnings had no fix; each now says what to do.
- Merge damage: three messages quoted the removed labels "Read List Again" and "Remove Translation".
- Fallback errors that read "It did not work" now name what did not happen, that no reason came, and what to do.
- The missing Python package message held the pip command in its sentence; the command is now on a **Copy Command** button, and none is offered without a plain package name.
- Status bar and sidebar tooltips showed paths as text; they are now command links. A chosen folder in a list on Setup > Settings has an **Open Folder** button. A drive root shown as a value, a one-name Flutter text folder and a folder name ending in a parenthesis are linked correctly (the last one opened its shorter sibling). The shared failure card's log path, protected folders and drive speeds were already linked by the screen host.
- Messages naming old buttons or screens ("Start", "Enable", "Overview", "the tool's copy", "history files") now use the current labels.
- Path linking was timed with its disk checks: 0.7 to 6.5 ms on the four largest screen fixtures (at most 28 lookups); 3000 distinct missing paths, which no screen sends, took 197 to 328 ms. No cache was added.

### Review findings not fixed

- **Reading a project moves its folder.** `project_folder()` calls `migrate()`, so a health check on a project the owner never approved renames its folder and may edit its `.gitignore`. This conflicts with the rule that other projects are edited only after approval. It is the designed behavior of the folder change, so changing when the move happens is an owner decision.
- **Both folders present.** A same-named history file left in the old folder is never read again and nothing reports it; old protection records can be ignored this way. Merging append-only records needs an ordering decision.
- **Commit** does not list the `.gitignore` edit the tool makes.

### Verification

- Extension: compiled with `npx tsc -p .`; 75 test files covering the touched code, 2318 tests passed, 0 failed. After the label fixes, 13 affected files rerun: 349 passed, 0 failed.
- Python: 60 covering test files, one isolated process each, 1239 tests, no failures.
- Follow-up fixes: 52 covering extension test files, 1850 tests, 2 failures (bundle order, one old sentence), both corrected and their files rerun with 0 failures; 13 Python test files, one isolated process each, 365 tests, no failures.
- `scripts/build.py check`: syntax, US spelling and changelog passed.
- Duplicate keys: none in 150 string and manifest files.
- No screen was checked visually, and no vsix was built or installed.

### Warnings on the screens touched by the review fixes

| Warning | Fix in the same card |
| --- | --- |
| Setup > Settings, idle runs blocked: tool files missing | **Change Tool Location** button |
| Setup > Settings, log folder could not be opened | Sentence: start the background helper, then press **Open Log Folder** again |
| Setup > Languages, after-run log folder could not be opened | Sentence: run a step, then press **Open Log Folder** again |
| Check > Problems, empty translation typed | Sentence: type one, or use **Remove This Translation** |
| Check > Problems, language has nothing left | Sentence: use **Refresh List** |
| Any screen, Python package missing | **Copy Command** button; without a package name, **Open Settings** |
| Setup > Languages, a step change failed with no reason | Sentence: try again; **Open Log** when a log was written |
| Setup > Languages, a step is not allowed or changed | Sentence: click **Allow Step** |
| Setup > Settings, background helper did not start | Sentence: press **Start Background Helper** again |
| Setup > Engine, translation files check failed | Re-check button on the step |
| Setup > Engine, no translation files | **Choose English File…** button |
| Translate > Commit, settings copy damaged | **Open Settings Copy** button |

### Open items

- The screen header's project name still shows the full folder as a plain hover text, and Python paths inside the after-run step's Python list are not links.
- French and Arabic strings are stale for the new wording.
- Nothing is verified visually.
