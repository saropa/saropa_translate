# Extension UI: new-user walkthrough and reorganization plan

> **Archived 2026-12-13.** A plan, not an analysis snapshot, so it moved from `docs/analysis/`. Built; finish reports are the `ui_reorganization_finish_*.md` files in this folder.

Written 2026-12-04. Read from the code, the owner's four screenshots, and a read-only list of the tool's running
processes and file times in `D:\src\contacts`. The UI was **not rendered** and nothing was run. Anything not
confirmed in code is marked **unverified**.

The pieces exist and work. The problem is order, weight and noise. Every proposal below moves, merges, renames,
re-ranks, collapses, restyles or removes an existing element. The few items that need new behavior are listed
separately in section 9.

---

## 0. Straight answers first

**Where are the target languages chosen today?** In three places on screen, backed by three different stores, with no single home:

1. **The project's own list.** This is `.saropa-translate/config.yaml` > `locales`, which lists 23 languages in contacts.
   - Its only editor is **Audit > Overview**: "Add {language}" (`extension/src/screens/tabs/overview.ts:1461-1470`, via `change(ctx, "general", "add-locale", …)`), plus the language row menu's "Remove Language" and "Add to Project Languages".
   - **Setup > Settings > This project** shows a "Languages" row whose only button is "Open Overview" (`dashboard/js/screens/tabs/settings.js` ~893-956).
2. **An app-wide list.** This is **Setup > Settings > App-wide settings > "Languages and words"**, setting B2 (`scripts/.shared/hub/settings/catalog.py:313`). Its help text reads "Choose which languages every project is translated into."
   - How B2 and the project's own list combine is **unverified**.
3. **Per run.** The "Languages" ticks on **Run > Translate** (`extension/src/screens/tabs/translate.ts:315-345`). The section is closed by default (`dashboard/js/screens/tabs/translate.js:1070, 242`).

On the command line the same choice is `run --locale X`.

**How the lists combine (verified by search):**
- The app-wide list B2 (`shared.languages`, default `["fr"]`, `scripts/.shared/hub/l10n/picker.py:12-15, 34`) is read only by the settings and picker code.
- A search of `scripts/.shared` (tests excluded) found no run, plan or health code that reads it. **So ticking a language in Settings > "Languages and words" changes nothing a translation does.**
- What runs use is the project's list.
  - Its home is the project's own `.saropa-translate/config.yaml` once changes to the project are allowed.
  - While they are not allowed, the tool keeps a copy on its own side (`scripts/.shared/hub/settings/store.py:18-22, 425-430`, ruling O-S2).
- Each run then narrows that list with the Translate ticks.

**Owner ruling (settled):** exactly one language setup page, "Setup > Languages". It replaces all three places. See 4.3a.

The app-wide list is **made to work, not dropped** (owner ruling: dead controls are made to work). It becomes "Default languages for new projects". It fills a new project's list on the Languages page, where that list stays editable. This is new behavior (9.5).

**Where can a translation be started today?** From eight buttons on four tabs:

- Run > Translate "Translate {n} Texts". This is the only one that uses the language ticks and model choice.
- Seven buttons on Audit that start a run directly and bypass the Translate tab:
  - Overview language row "Translate {n} Texts"
  - Overview row menu "Translate Missing Texts"
  - Overview row menu "Retranslate Wrong Translations"
  - Overview "Repair {n} Texts" (row and card)
  - Overview Suggestions card "Translate {n} Texts"
  - Problems row "Translate Again"
  - Issues card "Translate {n} Texts"

  Code: `overview.ts:793-868, 972-979`; `problems.ts:1382-1395`; `issues.ts:844-872`.
- Three more "Translate" buttons only switch to Run > Translate: the Overview headline, Problems "Translate These", and the Reports next step.

**What makes "Translate when the PC is idle" work?** Nothing on screen. The switch is hard-disabled:
- The catalog row is `read_only="not_available_yet"` (`catalog.py:265-266`).
- The gear option is disabled with "Not available yet" (`extension/src/sidebarModel.ts:356`).
- Both wait on open owner ruling O3.

The real mechanism is the background helper's job queue. A queued job waits for 300 seconds of PC idle time (`scripts/.shared/daemon/admission.py`). No extension control creates such a job (unverified end to end). Its section still shows a green "OK".

**Is there a Git step?** No. The tool writes translation files and leaves them uncommitted. The only Git-related pieces are:
- the "Check Before Every Commit" hook on Reports (`extension/src/screens/tabs/reports.ts:133-136`);
- read-only git calls (`scripts/.shared/hub/write/arb_manifest.py:66-88`).

There is no list of changed files, no diff and no commit. This is the one real workflow gap (section 9).

---

## 1. Walkthrough: a new user, as built today

### Step 1: Install and open the sidebar

What the user sees in the sidebar (`extension/src/sidebarModel.ts:32-51`, `package.json` views):

| Section | Entries |
|---|---|
| Setup | Engines, Settings |
| Audit | Overview (with a blue "start here" dot), Problems, Issues, Reports |
| Run | Translate, Review, Benchmark |

That is nine entries in three sections. Where the user gets stuck:

- The order does not match the job. The job is: set up, choose languages, translate, review, finish. The sidebar puts checking before translating, and nothing finishes the job.
- The blue dot says "start here" on **Overview** (`sidebarModel.ts:270`), not on Setup.
- **"Audit" is a banned word** in our own style guide (3.3: "audit … say instead: check"). It is used as a section name (`sidebarModel.ts:38`, `screens/registry.ts:42`).
- The **Settings icon is always yellow**. This is a bug, explained in section 2.1.
- **Spinners never stop.** This is a bug too, explained in section 2.2.
- Numbers sit beside entries with no unit. Translate "190,740", Problems "7,199", Review "9,712" and Issues "93" each count a different thing (section 2.3).
- **Two rows look selected at once.** Each of the three tree views keeps its own selection, and `extension/src/sidebar.ts` never clears it.
- The "Get Started" walkthrough is hidden in the Run section's "…" menu (`sidebarModel.ts:391`). It lists Overview, Engines, Translate, Review, which is yet another order.

### Step 2: Setup > Engines

Top to bottom (`dashboard/js/screens/tabs/engines.js:1455-1475`):

1. A disk line: "Unused Ollama files have not been looked for yet." It has a "Find Unused Ollama Files" button. Housekeeping comes before setup.
2. "Setup steps": 1 Ollama, 2 Model, 3 Translation files, 4 Ready.
   - Without Ollama, the primary is "Install Ollama" (good, `engines.ts:445-449`).
3. "Start Ollama when this PC signs in".
4. Upgrade card and notices (when they apply).
5. "Engines" group (closed). Keys and hidden engines.
6. Model folder card: "Change folder".
7. "Models" (open), "Too big for this card" (closed), "Other models" (closed).
8. "About the model list" (closed). It shows green "OK" unless the lookup failed.
9. "Ollama program folder" (Windows): **"Choose New Folder…"**.
10. "Free up disk space": "Find Unused Ollama Files" again.

Where the user gets stuck:

- Once setup is complete, the Ready card has no button. **"Choose New Folder…" is then the only blue text button on the tab.**
  - It is drawn with `kind: "action"` whenever no move is ready (`engines.js:1076-1077`).
  - So the optional "move Ollama's program" step outranks everything.
- Other blue controls on the tab:
  - every "…" menu on a model row;
  - every (i) icon;
  - every close "×";
  - the header Refresh.

  All are blue because `kit.iconButton` is the filled blue button (`dashboard/js/screens/kit.js:410-414`). Style guide 5.2 orders this.
- "Find Unused Ollama Files" appears twice, at the top and the bottom.
- Some parts are fixed cards and some fold. The rule is per card, not per kind of content (section 2.6).
- Ready says "Run > Translate starts a translation." It is a sentence, not a button.

### Step 3: Setup > Settings

Top to bottom (`dashboard/js/screens/tabs/settings.js:1483-1629`):

1. A search box "Find a setting" and a "Needs attention" checkbox.
2. "This project: {name}" (open):
   - the approval line with "Stop Allowing Changes" or "Allow Changes";
   - "Languages" with only "Open Overview";
   - "What assistants may do in this project".
3. "App-wide settings" (closed), holding 14 closed groups. In order:
   - Languages and words
   - When translation runs
   - Limits for each run
   - Notifications
   - Folders
   - Ollama
   - Assistants and other Saropa tools
   - Screens and checks
   - Updates and developer tools
   - Automatic actions
   - Set on this PC
   - This PC
   - Setup check
   - Change History
   - developer groups after these

Where the user gets stuck:

- **(i) icons look like alerts.**
  - Each row's name has a filled blue (i) button (`settings.js:251-256`, class `btn is-icon set-info`, CSS `dashboard/css/buttons.css:23-26`).
  - Dozens of filled squares on one page read as markers, not help.
  - The opened help text also gets a colored left edge, `--state-info` (`dashboard/css/tabs/settings.css:105`).
- **"Not changed on this screen yet."** appears on 15 rows, 12 of them in "When translation runs" (`extension/src/screens/tabs/settings.ts:728-740`, strings `settings.where.later` and `settings.where.project`).
  - It is a developer note ("this setting has no control here yet") shown to users as row text.
- **Idle translation**:
  - "Translate when the PC is idle" is a dimmed switch with "Not available yet."
  - The section header is green "OK", with the note "Background runs not available yet" (`settings.ts:1170-1171`).
  - The one setting that needs explaining gets a green tick and no way forward.
- Languages appear twice with different meanings: the app-wide "Languages and words" and the project's "Languages" (which only links away).
- Settings duplicates the sidebar gear menus. Rows A13 to A20 are the same options as the Setup, Audit and Run gears (`catalog.py:255-266` against `sidebarModel.ts:338-358`).
- When everything is fine there is **no primary button and no headline**. The only filled blue control left is an (i) icon.

### Step 4: Audit > Overview (where the user is told to start)

Top to bottom (`dashboard/js/screens/tabs/overview.js:1487-1490`; owner screenshots 3 and 4):

1. Headline: "23 languages, 26,520 texts each", a red "Problem" pill, three counts and a change line.
   - The primary is **"Open 7,199 Wrong Translations"**. It goes to Problems, but the label does not say so.
   - Below it, the approval line with a **blue "Disallow Changes"**. With changes allowed, these are the two most prominent buttons on the page.
2. "Languages" (open): one card per language, **always fully open, no collapse** (`overview.js:580-603`).
   - Each card has three count lines and up to a dozen bordered gray buttons:
     - cause counts ("Plural forms broken: 1", "Formatting broken: 126", …), which look exactly like actions;
     - "Repair 131 Texts", "Review 1,520 Texts", "Show Texts", "Translate 11,730 Texts";
     - a blue "…".
   - With 23 languages this is hundreds of buttons.
3. "Progress over time": a chart with 23 language chips, beside the list.
4. Project settings, Translation file settings, Suggestions, settings notes, Developer (all folds).

The header says "Checking again: Looking for unused text" with a spinner. That is the only sign of what the tool is doing.

Where the user gets stuck:

- Translating is possible from here (row "Translate 11,730 Texts"), but it **bypasses** the Translate tab's language and model choice. This is why the owner "can only translate from the audit screen".
- "Review 1,520 Texts" goes to **Problems** filtered to warnings, not to Run > Review (`overview.js:517-535`). Two different things are both called "Review".
- In one state the headline translate button disappears (`overview.js:349-362`). That happens when any language is at least 90% done and others are not. The page then has **no blue button**, and the remaining "Translate" sits in the closed "Suggestions" fold.
- Red "Problem" shows on the headline pill, the "Languages" section pill, the left edge of both, and the tab badge. That is one fact shown five times.
- This is where languages are added, and nothing says so.

### Step 5: Audit > Problems, Issues, Reports

- **Problems:** a headline (no counts), chips, search and grouped lists.
  - The primary changes with the state; there is often none (`dashboard/js/screens/tabs/problems.js:1384-1457`).
  - It has its own "Translate Again" and "Translate These".
- **Issues:** the same project problems shown again as tracked issues, with seven blue "action" buttons per card.
  - It has no single primary button (`dashboard/js/screens/tabs/issues.js:696-838`).
  - Its "Translate {n} Texts" starts a run with no model and no limit (`issues.ts:870`).
- **Reports:** "Release readiness", "Past reports and logs", and "Keep the project in step".
  - The commit hook lives here, far from where commits happen.

### Step 6: Run > Translate

Top to bottom (`translate.js:1091-1094`):

1. Headline: "{count} texts are waiting to be translated", then the approval line with **blue "Disallow Changes" first**.
2. Last run's result card (after a run).
3. **"Translate {count} Texts"** (primary), "Preview Texts", "Try a small batch first", "Model for this run".
4. Engine (fold), **Languages (closed)**, Regional English or Varieties, Regional differences, Flutter text list, **Background helper (open when stopped)**, Project settings.

Where the user gets stuck:

- Two blue buttons, and Disallow comes first.
- The language list, which decides what the button does, is closed. Only the status line "Covers {n} languages." says what is ticked.
- The tab badge (499 in screenshot 1) and the sidebar count (190,740 in screenshot 2) use different sources:
  - the tab badge is the run plan's missing + changed + broken (`translate.ts:1034`);
  - the sidebar is the health check's "missing" (`sidebarModel.ts:244-245`).

  They count different things under the same name.
- The Background helper card opens itself as a warning when the helper is stopped (`translate.js:806-813`).
  - Its only purpose is background jobs, which the user cannot create from the UI.
  - So a warning appears for a feature the user cannot use.
- "Choose Folder…", "Choose File…" and "Find Them Automatically" (project file setup) are buried at the bottom.

### Step 7: Run > Review (owner screenshot 1)

Top to bottom (`dashboard/js/screens/tabs/review.js:264-265`):

1. Red headline "116 texts need a look" with a red "Problem" pill, then the approval line with **blue "Disallow Changes"**.
2. "Projects: This project".
3. Seven filter chips. Five of them show "0" and still look like buttons: English changed, Made by an old engine, Redone not accepted, Fails a newer check, Approved, Locked.
4. Hint line, Model picker, "Old text found in", then **"Redo 116 Texts"**, detached from the rows.
5. Language groups. Each shows a red bar, a red name, the count, "zh · **Maker not recorded**" and a red **"Problem"** pill.
6. "More actions 2" (closed), "Restore From Backup", "Earlier redos".

Where the user gets stuck:

- **Red stamped seven times for one fact.** The chip's level is computed once (`review.js:1082`, `rowLevel` at 101-107) and then drawn on:
  - the headline and its pill;
  - the tab badge;
  - the chip;
  - each group's edge bar, name and pill.
- **The "Problem" pill on a group has no fix on the row.** The fixes exist only inside an expanded text:
  - inline: Keep, Edit, Redo;
  - menu: Keep As Is, Approve, Lock, Unlock, Use English Instead, Add to Glossary.

  Code: `review.js:809-868`. A closed group shows a problem and no action, which breaks style guide 7.11.
- **"Maker not recorded"** on every group:
  - `madeByText` returns it whenever the record's engine is "unknown" (`review.js:64-78`);
  - it is shown once per group when all rows share it (`review.js:1085-1086`);
  - it is a missing-data note that nobody can fix from the screen.
- **No button says "Approve".** The primary is "Redo 116 Texts" (`review.js:687-701`). Approve is only in each text's menu, or in a bulk button that appears after ticking rows.
- **"Open Warnings"** at the top right is a header button that expands collapsed sections (`dashboard/js/screens/frame.js:65-68`). Its label reads as "open the warnings", not "expand sections".
- "Save to Project" after a glossary change switches to **Overview** (`review.js:1021-1022`), another tab.

### Step 8: Repeat runs and idle runs

- A repeat run is the same Translate button. The paused bar offers Resume (good).
- Idle or overnight runs cannot be set up from the UI (Step 3). The Background helper card asks the user to start a helper that has no jobs to run.

### Step 9: Finish the job

There is no step 9. The translated files sit uncommitted in the project. Nothing lists them, shows the diff, or commits them.

---

## 2. Root causes, verified in code

### 2.1 The Settings sidebar icon is always yellow (bug)

- `extension/src/screens/tabs/settings.ts:2588`:
  `level: (ctx) => (openItems(ctx).some(... "problem") ? "problem" : "attention")`.
  It returns **"attention" even when there are no open items**.
- The host puts that level in every frame (`extension/src/screens/screenPanel.ts:848-858`).
- The sidebar takes a tab's own level whatever the count is (`sidebarModel.ts:259-262`: `if (own?.level) judged = …`).
- So Settings is yellow for as long as the setup list is readable, even with zero open items.
- The screen's own tab badge hides at zero (`frame.js:224-228`), so the page looks green while the sidebar is yellow.
- **Fix:** return `null` when `openItems` is empty (as `engines.ts:1349-1352` does).

### 2.2 Sidebar spinners never stop (bug)

A spinner means "a check of this row's kind is running" (`sidebarModel.ts:267`). The rows map to checks in `ENTRY_CHECKS` (`sidebarModel.ts:71-81`):

| Sidebar rows | Check they follow |
|---|---|
| Overview, Problems, Translate | the same `project` check |
| Translate | also `flutter` |
| Reports | `reports` |
| Review | `review` |

Observed on contacts, read-only, at 8:28 to 8:36 AM:

- The project check (`translate.py health d:\src\contacts --json --incremental --doctor`) ran from **8:28:02 to about 8:35:01, about 7 minutes**. A new one started at **8:35:02**.
- At the same moment, `run --dry-run`, `levels preview`, `repair --preview`, `coverage_report` and `bad_translations` checks were all running.
- `.saropa/diagnostics/lints.json` was rewritten at **8:31:48** and again at **8:36:07**, both while a project check was running.
- `lints.json` is a trigger of the project check (`extension/src/checks/kinds/project.ts:27`).
- A trigger during a run sets "run once more" (`extension/src/checks/scheduler.ts:228-230`), which runs at the end (`scheduler.ts:456-458`).
- So each 7-minute check queues the next, and the spinners never stop.
- Every project success also starts `flutter`, `history`, `issues`, `repairs`, `reports` and `review` (their `after: ["project"]` triggers). `reports` also goes stale after 15 seconds (`extension/src/checks/kinds/reports.ts:137`).

Contributing causes:

- **The extension writes into the same folder after every project check.** `.saropa/diagnostics/translate.json` is written by `suiteHost.ts:203-231`. Its file time (8:28:02, 8:35:03) matches each project check's end and start.
  - Checked in Saropa Lints' code (read-only): it does not watch `translate.json` (its only sibling watch is `log-capture.json`). It rewrites `lints.json` on every settled `vscode.languages.onDidChangeDiagnostics` event for any file, always with a new `generatedAt`, and never skips an unchanged write (`saropa_lints/extension/src/extension.ts` diagnostics refresh, `suite/envelope.ts` `writeLintsEnvelope`). So there is no direct loop through `translate.json`; `lints.json` changes whenever any diagnostics change in the window. Whether a `translate.json` write sets off a diagnostics event (for example from a JSON language server) is unverified. Work item 1 breaks the loop either way: `lints.json` is no longer a trigger, and no check watches `translate.json`.
- A background run, or a run in a terminal or another window, writes `.arb` files without suspending the watch. Only runs started by this extension suspend it (`extension/src/screens/runService.ts:1088`, `extension/src/checks/watch.ts:141-144`). That also re-triggers the 7-minute check.
- The two spinner colors: the icon is `loading~spin` in `progressBar.background` (`extension/src/screens/status.ts:66`). In a selected row VS Code draws it in the selection color (VS Code behavior, unverified).

**Fix (first work item):**
- Drop `lints.json` from the trigger list. Read it at the next natural check instead.
- Make a file change during a running check mark the kind stale rather than queue a rerun when the change is only to `.saropa/`.
- Spin only the row whose own check is running (one kind per row), and show the step in one place (section 5.6).

### 2.3 What the sidebar numbers mean

| Entry | Source | What it counts |
|---|---|---|
| Problems 7,199 | health `totals.broken` (+ warnings if the gear option is on), `sidebarModel.ts:237` | Texts translated wrongly |
| Translate 190,740 | health `totals.missing`, `sidebarModel.ts:244-245` | Missing translations summed over all 23 languages (26,520 texts × 23 languages = 609,960 slots) |
| Translate tab badge 499 | run plan missing + changed + broken, `translate.ts:1034` | What the next run would do (a different number from the sidebar) |
| Review 9,712 / 116 | `waiting()` over five review groups, `extension/src/screens/tabs/reviewModel.ts:473-475` | Texts waiting for a person. The screenshots are two projects: contacts and jupiter-tablet |
| Issues 93 | issues summary | Tracked open issues |

Nothing on screen says which unit each number is.

### 2.4 Why "Disallow Changes" is the most prominent button

- `kit.approvalLine` draws "Disallow Changes" as `kind: "action"`, which is blue (`kit.js:1487-1496`). Its comment reads: "Owner ruling: Stop Allowing Changes is a real action and stays blue."
- Style guide 5.2 also lists "Stop Allowing Changes on a project row" as a blue button.
- The line is placed in the **headline card** of Overview, Translate, Review and Problems (`translate.js:259-264, 303`; `review.js:556-571`). So it sits above every real action.
- The owner's new ruling removes it from those headers (section 4).

### 2.5 Why "Choose New Folder…" is the most prominent button on Engines

- `engines.js:1076-1077`: `programButton(ctx, p.choose, p.move ? "secondary" : "action")`. It is blue whenever no move is pending, which is nearly always.
- The Ready card has no button (`engines.ts`, flow step 4), so nothing outranks it.

### 2.6 Why some sections collapse and others do not

- There is no rule. Each tab decides per card.
- Engines mixes fixed cards (disk row, setup steps, sign-in, model folder, program folder, disk cleanup) with folds (Engines, Models, About), per card.
- Settings folds every group, nested two deep ("App-wide settings" > group > "N things are fine").
- Overview language cards never fold. Review and Problems groups fold, with the first open (`review.js:1086`).
- Folds open by themselves on warnings (Engines `engines.js:1384-1390`, Translate Background helper, Settings "Setup check"). So the same section is open on one visit and closed on the next.

### 2.7 Why info icons read as errors

- `kit.iconButton` is the filled blue `.btn` (`kit.js:410-414`). Style guide 5.2 says icon-only buttons are blue.
- A filled colored square at the end of every row name is the same weight as an alert badge.
- Native VS Code draws toolbar and info icons with no fill (memory ruling "Native VS Code look").

### 2.8 Where "Not changed…" comes from

- `settings.ts:728-740`, `whereOf()`. Rows with no control on this screen get `settings.where.later` ("Not changed on this screen yet."), or `settings.where.project`.
- 15 rows (by the Settings trace):
  - the glossary;
  - the overnight start, stop and days;
  - the nine "Pause when the PC is busy" thresholds;
  - two translation-memory rows.

### 2.9 Why idle translation is disabled and shows green

- It is disabled by catalog row A20, `read_only="not_available_yet"` (`catalog.py:265-266`), pending owner ruling O3.
- Its group's status ignores read-only rows. The group reads "OK" with the note "Background runs not available yet" (`settings.ts:1170-1171`).
- What actually runs idle work: background-helper jobs, admitted after 300 seconds idle (`daemon/admission.py`).
  - Jobs are created by the helper's own browser page or by assistants (`daemon/service.py:277-285`).
  - No extension control creates one. Review's "Mark for the Next Run" records a review mark, not a job (`hub/cli/levels.py:34-35`).

---

## 3. Where the style guide and earlier rulings cause the problems

| Rule | What it causes | Proposed change |
|---|---|---|
| Style guide 2.1 and 2.2: three screens Setup, Audit, Run | Checking comes before translating. "Audit" breaks the guide's own banned-word rule (3.3) | Order by the job (section 4.1). Rename Audit to Check |
| Style guide 5.2: icon-only buttons are blue; "Stop Allowing Changes" is blue; memory "every button uses blue" | Dozens of blue squares; Disallow outranks the work | Icon buttons use VS Code's toolbar look (no fill). Allow/Disallow becomes a switch in Settings |
| Style guide 5.4 and memory "status colors everywhere": border **and** icon **and** word | One fact is drawn as edge + pill + icon + colored name at every level | Use memory "one container, one signal": one marker per fact, on the outermost element only |
| Memory "setup is tooling only" (no Project page) | Languages and permission live on Overview headers and row menus | Superseded by owner ruling: one Setup > Languages page holds the project's languages, permission and file setup (4.3a). The memory ruling needs updating |
| Style guide 7.1: checks run by themselves | With a 7-minute check and file triggers, "by itself" means "forever" | Keep auto-checks. Cap reruns and spin only the row being worked on |
| Kit fold default "open on warning" | Layout changes on every visit | One collapse rule (section 5.3) |

---

## 4. The corrected order

### 4.1 Sidebar

**Rules.** One section per stage of the job, in job order. The blue dot sits on the first stage that is not done. One number per row, always the same unit, named in the tooltip.

| # | Section | Entries, in order | Was |
|---|---|---|---|
| 1 | **Setup** | Engine, Languages, Compare Models (optional), Settings, Projects | Setup: Engines, Settings. Languages is new as a page but merges existing controls (4.3a). Compare Models is the Benchmark tab, moved. Projects is new: the one tool-wide list of projects with on/off and priority (4.3b) |
| 2 | **Translate** | Translate, Review, Finish | Run: Translate, Review (+ Finish, new, section 9) |
| 3 | **Check** | Overview, Problems, Issues, Reports | Audit: same four |

**Why Benchmark moves to Setup.** Verified in code:
- It compares models on this PC ("Run Comparison").
- Its one lasting effect is "Send Results to Engines", which runs `models quality-import` (`extension/src/screens/tabs/benchmark.ts:388, 417`).
- That stores measured quality, which Engines and reports then show beside each model (`scripts/.shared/hub/models/models_cli.py:182-200`, `scripts/.shared/hub/cli/engines.py:394`).
- No code found sets the default model from it. Choosing the model stays a click on Engines ("Make {version} the Default").
- So the comparison is a setup step: optional, after a model is installed and languages are chosen, and before the first translation.
- Its result screen gets one forward button, "Use {model} as Default". That button reuses the Engines action that already exists, so no new behavior is needed.
- The tab is removed from Run.

- **Counts:**
  - Translate: texts the next run would translate (the tab's number), tooltip "{n} texts to translate in {k} languages".
  - Review: texts waiting.
  - Problems: wrong translations.
  - Issues: open issues.
  - Nothing else gets a number.
- **Colors:**
  - Yellow or red only when the row's own tab shows the same level with its fix.
  - Settings is yellow only with open setup items (bug 2.1).
- **Spinners:** only on the row whose own check or run is going. One kind per row: Overview "project", Translate "flutter", Review "review", Reports "reports".
- **Selection:** after a click, clear the row's selection (reveal-then-refresh), so only one row looks active.
- Move "Get Started" from the Run "…" menu to the Setup "…" menu. Reorder its steps to Engine, Languages, Compare Models (optional), Translate, Review, Finish.

### 4.2 Setup > Engine (renamed from "Engines")

| Order | Section | Shape | Primary |
|---|---|---|---|
| 1 | Headline: "Engine ready" / "Setup is not finished" | Fixed | The next unfinished step's button ("Install Ollama", "Download Qwen 3.5 9B, 6.6 GB", "Start Ollama"). When all are done: **"Choose Languages"** (opens Setup > Languages) |
| 2 | Setup steps 1 to 3 (Ollama, Model, Translation files) | Fixed card, steps as rows | |
| 3 | Models | Fold, closed when ready | |
| 4 | Start Ollama when this PC signs in | Fold, closed | |
| 5 | Online engines and keys | Fold, closed | |
| 6 | Folders and disk | Fold, closed. Merges: model folder card, "Ollama program folder", "Free up disk space", the top disk line, "About the model list" | |

- Remove the top disk line. It merges into section 6, so it appears once.
- Step 4 "Ready to translate" becomes the headline's state. Its sentence becomes the primary button.
- "Choose New Folder…" becomes **secondary** and moves into the closed "Folders and disk" section.
- All icon buttons ("…", (i), ×, Refresh) use the no-fill toolbar look.

### 4.3a Setup > Languages (the one language page; owner ruling)

This page holds the project's setup. It is not a tool setting. It sits second in Setup, after Engine and before Compare Models and Translate.

| Order | Section | Shape | Contents |
|---|---|---|---|
| 1 | Headline: "{project}: translated into {k} languages" | Fixed | Primary when no language is chosen: **"Add a Language"**. Primary when done: **"Translate {n} Texts"** (goes to Translate) |
| 2 | **Languages** | Fixed list, one row per language: flag, name, code, completeness %, remove × | "Add a Language" pick list. Moved from: Overview "Add {language}"; row menu "Remove Language" and "Add to Project Languages"; Settings "Languages" row; Translate "Languages" ticks |
| 3 | **Changes to this project's files** | Fixed card | A native switch "Allowed" / "Not allowed", with "Every change keeps a backup." Moved from the approval line in the Overview, Translate, Review and Problems headers, and from Settings > This project |
| 4 | **Translation files** | Fold, open only when no file is found | "Choose File…", "Choose Folder…", "Find Them Automatically", "Use This File", "Add to Settings". Moved from Translate's Project settings card and Overview's "Translation file settings" |
| 5 | Regional English and varieties | Fold, closed | Which regional versions are made. Moved from Translate. The "Create …" run buttons stay on Translate |
| 6 | How this project is translated | Fold, closed, no status pill | Tone per language, Online services, Reuse translations (and per language). "Background runs: On / Off" read-only with "Change on Projects" (edited on Setup > Projects only, 4.3b). Moved from Translate's "How this project is translated" card |

| 7 | **Git** | Fixed card | "After review, commit the translation files: Off / On" (default Off) and "Push after committing: Off / On" (default Off). The tool's own history files are listed separately and unticked by default in the commit step. See 9.1 |
| 8 | **After translation finishes** | Fixed card | The project's own after-run steps (9.6), each with its command, "Run automatically after a run: Off / On" (default Off) and "Run Now". Saropa Contacts' commands are in 9.6 |

Behavior:
- This page writes the project's own list, through the existing project-config change (`add-locale` and its remove). While changes are not allowed, it writes the tool-side copy (`store.py:425-430`).
- A project with no list of its own starts from "Default languages for new projects" (B2, made to work, 9.5). B2 is edited in Settings > App-wide > "Languages and words", which says what it is for.
- Each language row has "Include in runs: On / Off". This keeps the per-run choice of which languages translate (today the Translate ticks) inside the one page, so the feature is kept and not dropped.
- **Other screens show the selection read-only and link here:**
  - Translate: one line under the headline, "French, German and 21 more · Change Languages".
  - Overview: the headline's language count links to this page.
  - Settings: no language row.
- The per-run ticks on Translate are removed (owner ruling).
  - A one-off "only this language" run from an Overview or Problems row stays a scope of that one run. It shows as "This run: French only · Translate All Languages" and changes nothing here.
- **Allow / Disallow appears on no screen header.** A screen whose action is blocked shows "Allow Changes" inline, in the blocked card, as its fix (7.11). That button is the same one-click act as this page's switch.

### 4.3 Setup > Settings (tool-wide only)

| Order | Section | Shape | Contents |
|---|---|---|---|
| 1 | **This project: {name}** | Fixed card | Only "What assistants may do in this project". Languages, approval and files move to Setup > Languages |
| 2 | **Background and idle runs** | Fixed card | "Translate when the PC is idle: Off / On" (owner approved: make it work, 9.2), the overnight window, and the Background helper switch, moved from Translate's card. Off is neutral, not green |
| 3 | App-wide settings | Fold, closed | The 13 remaining groups, each a fold, closed. "Languages and words" keeps words and glossary, and B2 renamed "Default languages for new projects" (9.5) |

- The 15 rows that say "Not changed on this screen yet." get real controls, so the note goes away because the row now works (owner ruling: make it work):
  - glossary: a list editor;
  - overnight start, stop and days: time and day pickers;
  - the nine pause thresholds: the existing "Sooner / Recommended / Later" segments, which need their word-to-number match fixed (`settings.ts:714-716`);
  - translation-memory file and sharing: "Change…" with the path.

  This is new behavior (9.7).
- Remove the duplicate gear options from the sidebar gear menus (rows A13 to A20 already live here). The gear opens Settings instead (decision D4).
- With all green, the headline reads "Settings are complete" with no primary. That is correct (nothing to do), and the (i) icons no longer look like actions.

### 4.3b Setup > Projects (owner ruling: one central page)

**Ruling (owner, 2026-12-04).** The user focuses on one project. A project screen never sets another project's options. One central, tool-wide page lists the projects with only two things per project: on/off for background and idle runs, and the sort order (priority). Every granular setting stays inside its own project, so the user opens that project to set it up. Single-project focus is the default everywhere.

**Survey: every element that touches more than one project, as built before this change.** Kind: UI, setting or CLI. Decision: where it lives under the ruling.

| # | Element | Where (file:line) | Kind | Decision |
|---|---|---|---|---|
| P1 | "Include this project in background runs", registry `active` (row E1). Default was on: `registry.py:106` read a missing value as true, `register.py:178` wrote true, `catalog.py:469` defaulted true | `scripts/.shared/hub/settings/registry.py`, `register.py`, `catalog.py`; CLI `projects set-active` `cli/projects.py:60-62,109-117`; switch on Translate `projectSettings.ts:489,966-969`, `translate.js:965` | setting, CLI, UI | Default off (done, item 32). Edited only on Setup > Projects. Project screens (Translate today, Languages after 6a) show it read-only: "Background runs: On / Off · Change on Projects" (link to tab `projects`) |
| P2 | Readers of `active`: idle planner `daemon/idle_jobs.py:85`; `scan` without `--project` `cli/scan.py:57-58`; `levels --all-projects` `cli/levels.py:203-211`; `status` `cli/status.py:74`; `settings show` `settings/store.py:186`; MCP `hub_status` `mcp/tools.py:209` | as listed | CLI | Kept. `active` now means "on in Setup > Projects"; the every-project commands cover those projects only |
| P3 | Project priority: none. Every job had priority 0 (`daemon/schema.py:16,125`); idle jobs were queued in name order (`registry.py:82`, `hub_backend.py:397-409`), and the helper tries only the first queued job (`service.py:236-252`), so a run the owner started behind an idle job waited for idle time | `daemon/queue.py:204-212,350-357` | setting | New registry `order` list, set on Setup > Projects (`projects move NAME up/down`). Idle jobs get priority 100 plus the project's place; waiting idle jobs move when the order changes (done, item 33) |
| P4 | Languages that background runs cover, registry `locales` (row E3) | `register.set_locales` `register.py:146`; CLI `projects set-locales`; UI `projectSettings.ts:881-889`, `overview.js:1402` | setting, CLI, UI | Granular: stays inside the project (Setup > Languages, 6a). Not on the central page |
| P5 | "Translate when the PC is idle" (A20), one switch for all projects | `catalog.py:267`, `extension.ts:238`, `services/idleRuns.ts` | setting, UI | Tool-wide: stays on Setup > Settings. Setup > Projects says whether it is on, with Open Settings |
| P6 | Idle skip reasons per project, listed on Settings under the idle switch; "not included" told the user to go to Translate | `settings.js:603-633`, `dashboard/strings/settings.en.json:38` | UI | Each project's reason is shown on its own row of Setup > Projects; the Settings line for "not included" points to Projects (done in item 34) |
| P7 | Review "Projects" picker: "This project / Every project"; Every project runs `levels ... --all-projects` and writes into every approved project from one project's screen | `review.ts:19-20,270,797-799,1317-1318,1553`, `reviewModel.ts:828-852`, `review.js:7,190,253`, `checks/kinds/reviewAll.ts` | UI, CLI | One project's screen changes others: the scope goes behind "Show tool developer functions" (style guide 2.8 already lists all-projects tools there). Review is this project only by default. The flag stays reachable (item 36) |
| P8 | "Check Every Project" (`scan`) and "All Projects Report" (`report --projects all`) | `overview.ts:651,1177-1185`, `reports.ts:133,409-428`, `cli/report.py:28,34,118` | UI, CLI | Already developer-only; read-only. Kept |
| P9 | Settings developer card "Checked Projects": every project with Allow Changes / Revoke, so this window approves another project | `settings.ts:1755-1784`, `settings.js:845-887` | UI | The approval is granular: each project's own Languages page owns it (its switch). The card keeps the list, drops Allow / Revoke for other projects, and links to Setup > Projects (item 37). `projects approve` / `revoke` stay reachable from every project's own screens |
| P10 | Reuse across projects: shared memory (B56, B57 tool-wide) and per-project share mode (C6, C7) | `catalog.py:396-399,440-443`, `memory/tm_settings.py:45-54`, `tm_client.py:418-443` | setting | Kept: tool-wide rows on Settings, the project's own share choice inside the project. Neither sets another project's options |
| P11 | Assistants access: B59 tool-wide, C8 narrows it for the open project only | `catalog.py:403`, `mcp/tools.py:623-635`, `settings.ts:960,1129-1131` | setting | Kept: C8 changes only the open project |
| P12 | Silent registration on a project's first check | `health/project.py:96-110`, `cli/projconf.py:1127-1132` | none | Kept; with P1 the new project starts off, so it never joins unattended runs by itself |
| P13 | Helper job commands (priority, move) over every project's jobs | `extension.ts:1388-1389,1718-1725`, `api.py:58-70` | UI (command palette) | Kept: the queue is tool-wide. A job's own priority is a per-job act, not a project option |
| P14 | Every-project reads that are developer or CLI only: `engines old-strings` without `--project` (`cli/engines.py:700`), the repairs check in the tool's own folder (`checks/kinds/repairs.ts:53-55,178`), the old browser dashboard lists (`dashboard/js/pages.js:171,701`), the level queue over every project (`hub_backend.py:189-210`) | as listed | CLI, dev UI | Kept as they are: read-only or developer-only |

**The page.** Tab id `projects`, in Setup after Settings (sidebar icon `list-ordered`, no number). Its data is the `settings` check (`projects list --json`, which carries each project's `rank`).

| Order | Section | Shape | Contents |
|---|---|---|---|
| 1 | Headline: "{n} projects · {k} in background runs" | Fixed | No primary: nothing on this page is a next step of the job. With idle runs off, a neutral line "Translate when the PC is idle is off" with **Open Settings** |
| 2 | **Projects** | Fixed list in priority order, one row per project | Place number, name (this window's project marked "This window"), folder path small and gray, native switch "Background runs: On / Off", toolbar icons Move Up and Move Down, and **Open** (opens the project's folder in a new VS Code window). When idle runs are on, the row also says that project's idle state from the helper: waiting, nothing to translate, changes not allowed (fix: Open, where its Languages page has Allow Changes), cannot be read (fix: Open) |

- The page sets nothing else. No languages, approval, files, tone or reuse choices: those are opened with **Open** and set inside the project.
- Every change is one click with no confirm (it writes only the tool's own list and is undone by the same click). The switch shows "Saving..." at once; a refusal says why in the row, with Try Again.
- Empty list: "No projects yet. A project is added when it is opened in VS Code and checked." (neutral; the way out is opening a folder, with **Open Folder**).
- Warnings and fixes on this page (7.11): a failed read (Try Again, Open Log); a refused save (the tool's reason in the row, Try Again); a project whose idle job cannot be made (Open). Nothing else is a warning: "off" is neutral.
- **One stored value with Setup > Languages.** "Include in background runs" is registry `active` (E1). It is edited here only. Setup > Languages (6a) and, until 6a removes it, Translate show it read-only with "Change on Projects", which opens tab `projects`.
- **Single-project focus.** Every other screen shows the open project only. All-projects tools stay behind "Show tool developer functions".

### 4.4 Translate > Translate

| Order | Section | Shape | Primary |
|---|---|---|---|
| 1 | Headline: "{n} texts to translate in {k} languages" | Fixed | **"Translate {n} Texts"** |
| 2 | Languages, read-only: "French, German and 21 more · Change Languages" | One line, with each language's count in its tooltip | "Change Languages" goes to Setup > Languages |
| 3 | Model in use: "Qwen 3.5 9B (French: Gemma 3 12B) · Change Model" | One read-only line | "Change Model" goes to Setup > Engine. The per-run model pick and "Try a small batch first" leave this tab (4.8). "Preview Texts" stays |
| 4 | Last run | Fixed after a run | "Review {n} Held Back" becomes primary only after a run |
| 5 | Regional English or Varieties, Regional differences, Flutter text list | Folds, closed | |
| 6 | Engine | Fold. Opens only when it blocks, and then its fix is the primary | |

- Remove the approval line, including "Disallow Changes", from the headline (owner ruling). When writes are blocked, the primary becomes "Allow Changes", in place, with one sentence.
- The Background helper card moves to Settings 4.3 section 2.
- The project file card and the regional-variety choices move to Setup > Languages.

### 4.4b Translate: further findings from owner screenshots 5 and 6

| Seen | Verified cause | Change |
|---|---|---|
| Screen title "Run" while the sidebar has no "Run" | Header uses the section label (`registry.ts:41-44`, `frame.js:72`); sidebar title from `sidebarModel.ts:45` | Screen titles equal the sidebar section names: Setup, Translate, Check (owner ruling) |
| Language rows "61 missing · 2 broken" with no fix | The row is a tick plus counts (`translate.js:165-226`) | Ticks go away (one language page). Each row with broken texts gets "Fix 2 Broken Texts", which opens Problems filtered to that language (the existing Problems focus hand-over) |
| "Update Flutter Text List" and "Start Background Helper" gray beside a yellow warning | Both drawn secondary unless picked as the tab primary (`translate.js` pickPrimary 982-996) | Rule 5.1: the safe button that clears a card's warning is blue. "Update Flutter Text List" asks first and writes only the text list file, with no model (`translate.ts:799-813`), so it qualifies. The Background helper card moves to Settings, where its Start button is that card's blue fix |
| "How this project is translated" green OK while every Tone is "Not set" | The card is "ok" unless a save was refused (`translate.js:961`) | Choices that are not set or turned off are neutral: no pill. A card gets a level only from a state with a fix |
| "Online services may receive this project's texts" off, section green | Same cause | Same: off is neutral |
| Tone has only per-language picks | The project file has only `register` per language (`projectSettings.ts:474-476`, `set-register`) | One project-wide tone with per-language exceptions is **new behavior** (9.4). Until then the picks move to Setup > Languages, one per language row |
| "Reuse per language: Same as above" | Option string `translate.settings.reuse.same` (`translate.js:926`) | Rename to "Same as Reuse Translations From Other Projects" |
| (i) icons filled blue | `kit.iconButton` (2.7) | Rule 5.2: borderless toolbar look |
| "They are shown on the Translate screen, beside the run they change." while on that screen | Hub string `settings.group.project_run.about` (`scripts/.shared/hub/l10n/locales/en/settings.json:45`), shown on Translate and Settings | Remove the sentence. The choices move to Setup > Languages, so nothing needs to point elsewhere |
| "Regional languages are added on Overview." | `translate.regional.none` (`dashboard/strings/translate.en.json:129`) | Regional languages are added on Setup > Languages. The line becomes "Add Regional English on Languages" (a link) |
| "Found automatically" without the path | `translate.list.place.auto` (`translate.en.json:153`) shown instead of the found folder and file | Show the found path, and use "Found automatically" as its muted note |
| Brazilian Portuguese with the Portugal flag | The project's language is `pt`, named "Brazilian Portuguese". The flag table maps `pt` to Portugal and only `pt-BR` to Brazil (`dashboard/js/screens/flags.js:25`) | Bug: take the flag from the displayed variety. Simplest fix: a `pt` named Brazilian gets `br`. The real fix is the tag (`pt-BR`) on the language page |

### 4.4c Translate: no detours, and paths shown

- **No translation task sends the user to Check** (owner ruling). Today Translate sends users away:
  - "Open Overview" (`translate.js`, regional card);
  - "Regional languages are added on Overview.";
  - "Save to Project" switching to Overview from Review (`review.js:1021-1022`).

  Each is done in place, or on Setup > Languages, which is part of the setup flow, not Check.
- **Text list place (owner screenshot).** Today it shows "Translation files folder: Found automatically [Choose Folder…]" and "English file: Found automatically [Choose File…]".
  - It becomes: "Translation files folder: `lib/l10n` (found automatically). Used to build the Flutter text list. [Change…]".
  - The English file row works the same way.
  - The path comes from the flutter check facts, which already know the folder and file (`translate.ts:637-640, 710`; the found value is unverified for every project kind).
  - These rows move to Setup > Languages, "Translation files".

### 4.8 One model choice for runs and comparisons; small batch

**Verified today. The model is chosen in four places:**
1. Engines: the default model, and "Use {version} for one language" (settings B3 and B4, `catalog.py:316-317`).
2. Translate: "Model for this run", which narrows one run (`translate.ts:158-161`; `run --model`). The empty choice means "each language's own".
3. Review: a Model picker for Redo (`review.js:719-742`).
4. Benchmark: its own model selection, "Size" plus chosen models (`dashboard/js/screens/tabs/benchmark.js`). Its results do not set the default; they only store quality scores (`models quality-import`).

Engines also has "Try {version} on 20 Texts". It runs `engines trial --size 20`, compares against the default, and saves nothing to any project (`engines.ts:996-1000, 1153-1155`).

**Verified today. "Try a small batch first"** is `run --limit N` (`translate.ts:18, 742, 1116`). It is a real translation of the first N texts and **writes them into the project**. It is not a comparison, so it does not match Benchmark exactly. Its purpose, seeing real output before a long run, overlaps with "Try on 20 Texts".

**Merged design:**
- **One model setting, on Setup > Engine:** the default model plus per-language exceptions (B3 and B4). Translate, Review's Redo, idle runs and Compare Models all read it.
  - Translate and Review show it read-only, with "Change Model".
  - The per-run model pick is not lost. "Use another model for one language" is the per-language exception. "Try another model" is Compare Models.
- **Setup > Compare Models** holds every trial:
  - the Benchmark comparison;
  - Engines' "Try {version} on 20 Texts", moved here;
  - "Try on This Project's Texts", which is the small batch: "Preview the first {n} texts of this project with {model}". It is preview only (new behavior): it shows the translations and writes nothing to the project until the user accepts them. Accepting writes them with a backup and Undo (section 6b).
  - The result offers "Use {model} as Default", which writes the one model setting.
  - Built (work item 16): `run <project> --preview --limit N --model TAG` keeps the answers in the tool's data folder and writes nothing (no translation file, level, provenance or park record); `run <project> --accept-preview ID` writes the kept answers through the write path with a backup, skipping any whose English or text changed since the preview, and the card offers the shared Undo (`restore --run`). The CLI's `run --limit` stays: the preview uses it, and no screen sends a write-immediately batch any more.
- Benchmark's "Size", variants and speed settings stay inside Compare Models as the comparison's own options. They describe what to compare, not which model runs.

### 4.5 Translate > Review

| Order | Section | Shape |
|---|---|---|
| 1 | Headline: "{n} texts need a look" | Fixed, **one** status marker (the left edge). No pill |
| 2 | Group chips | Only chips with a count above 0. Empty chips go under one "Other groups (0)" link |
| 3 | Language groups | Collapsed rows (section 5.3) |
| 4 | More actions, Restore From Backup, Earlier redos | Folds, closed |

Each **closed** language group row shows:
- name, count and a plain icon;
- the group's own fix as one button on the row: "Redo 54 French Texts" (held back) or "Approve 54 French Texts" (other groups);
- the "…" menu for the rest.

Inside, each text keeps Keep, Edit, Redo and its menu.

- The tab-wide **"Redo 116 Texts"** stays as the headline primary. It moves up beside the headline and loses the detached action row.
- "Model" and "Old text found in" move into "Narrow the list".
- Remove "Maker not recorded". When the maker is unknown, say nothing.
- Remove the per-group red pill, the red name and the red bar.
- Rename the header "Open Warnings" to "Expand All". It is neutral and shown only when something is folded.
- Remove the approval line (Settings owns it).

### 4.6 Check > Overview

| Order | Section | Shape | Primary |
|---|---|---|---|
| 1 | Headline: "23 languages, 26,520 texts each", three counts | Fixed, one marker | The next job step, named with its destination: "Translate 190,740 Missing Texts" (goes to Translate), "Fix 7,199 Wrong Translations in Problems", "Review 116 Waiting Texts" |
| 2 | Languages | **Collapsed rows** | |
| 3 | Progress over time | Fold, closed, below the list (not beside it). Chart shows the 3 worst languages by default | |
| 4 | Suggestions, project settings notes, developer | Folds, closed | |

Each closed language row: flag, name, completeness bar and %, one plain status icon and word, and one fix button: "Repair 131 Texts" or "Translate 11,730 Texts".

Opened, the row shows:
- the three count lines, with cause counts as **plain text links** ("Formatting broken: 126"), not bordered buttons;
- the actions;
- the "…" menu.

Button changes:
- **Split by type (owner approved):**
  - Plain translating of missing texts hands over to Translate with that one language as this run's scope (Translate's hand-over exists, `translate.ts:329-336`). This covers the row's "Translate {n} Texts", Suggestions "Translate {n} Texts" and Issues "Translate {n} Texts".
  - Fixes of existing texts stay where the problem is shown, as direct runs that name their language and the model in use. These are "Retranslate Wrong Translations", "Repair {n} Texts" and Problems "Translate Again".
- "Review 1,520 Texts" becomes "Show 1,520 Doubtful Texts". It opens Problems, so the word "Review" stays with the Review tab.

### 4.7 Check > Problems, Issues, Reports

- **Problems:** lists collapse by group (rule 5.3). Cause chips become filter chips (`.pick`), not buttons. The primary is always the current step of the guided path (4.7b): "Fix {n} Texts by Rule", "Check {n} Plural Suggestions", "Edit the First of {n}", or "Nothing to Fix". The full Problems design is 4.7a (export for an AI, Fix, Undo) and 4.7b (totals, guided path, thousands of rows, critical state).
- **Issues:** "Translate {n} Texts" is handled like Overview's (D5). Of the seven blue "action" buttons per issue card, only the issue's fix stays blue; the rest become gray.
- **Reports:** "Check Before Every Commit" moves to Translate > Finish (section 9.1). It is a commit step. "Export Report" gives the same counts as the Problems screen, or names what it leaves out (4.7a, R-P12).

### 4.7a Check > Problems: export for an AI, what Fix does, Undo (bug report `plans/history/2026.12/2026.12.13/infra_problems_tab_no_ai_export_and_unclear_fix.md`)

Owner's words: "there are known issues with my translations. i want to give it to an AI. where it the report. What does "fix" do - is it Re-translate?" Every requirement of that report is listed here as R-P1 to R-P16 and lands in a work item (section 8, items 22 to 28). Nothing on the tab is dropped: every row button, menu item, selection action, Hide Known Problems, Translate These and Translate Again stay.

**Verified in code today (read-only, 2026-12-04, at `7f8740ba`):**
- No export or copy control on Problems: `CONTROLS` in `extension/src/screens/tabs/problems.ts:73-97` has none; the row menu (`dashboard/js/screens/tabs/problems.js:832-854`) and the action bar (`problems.js:1384-1457`) have none. No `problems_export` command exists.
- The Fix confirmation is "Write {count} fixes to {languages}? A backup is kept." (`problems.ts:641-653`). No string says Fix uses fixed rules and does not translate again; "no model" is only in the command-line help (`scripts/.shared/hub/l10n/locales/en/repair.json:2`).
- The Fix result line names the backup and has **no Undo** (`reportFix`, `problems.ts:729-745`). Problems' Undo covers only It's Fine and Keep in English (`problems.ts:155-158, 1017-1083`). (Corrects the earlier line in 6b that said Problems shows Undo after a fix.)
- Every plural repair is `needs_review=True` (`scripts/.shared/hub/repair/fixes.py:583`); `askFix` filters only on "has a repair" (`problems.ts:642`), so the bulk button writes flagged fixes too.
- Skip reasons exist (`repair/engine.py:227-238, 267`; sentences in `repair.json:10-15`), but `skipped[]` holds only `problem_id` and `reason_key`, and `buildRows` never reads it (`extension/src/screens/tabs/problemsModel.ts:446-466`).
- `repair --json` writes through `_common.print_json` with no UTF-8 reconfigure (`scripts/.shared/hub/cli/_common.py:138-140`, `cli/repair.py:106-108`); `health` forces UTF-8 (`cli/health.py:154-159`).
- `health` rows are capped at `ROW_LIMIT = 500` per severity (`scripts/.shared/hub/health/document.py:30`); the audit block copies only `findings`, not `old_findings` (`document.py:72, 299-303`), so Reports' export has fewer warnings than the screen.
- Import Corrections exists on Review (`review.ts`, `scripts/translate.py:244` `import_overrides`) and records imports as `manual` (`write/import_overrides.py:237`).
- No code compares the running extension's version with the installed one (search of `extension/src` for a reload or version-compare: none). `tool.json` records the installed tool (`extension/src/extension.ts:732`, `project.ts:110`).
- Unverified: the exact rows each Reports format prints; whether `restore --run <id> --apply` can be limited to the texts one Fix wrote when other texts of the same files changed since.

**Requirements and design:**

| # | Requirement (from the report) | Design on screen and in the tool | Item |
|---|---|---|---|
| R-P1 | Hand the problem list to an AI with one click, no dialog | Gray button **"Export for AI"** in the Problems action bar (secondary; the tab keeps one blue button). With rows ticked it reads **"Export {n} Selected for AI"**. Runs on click (read-only, writes no translation file, no model) | 26 |
| R-P2 | Scope with a default | A two-way segment beside it, **"Shown problems / All problems"**. Default: Shown when any chip, language, kind, search or known filter is on; else All. A selection overrides both | 26 |
| R-P3 | Result line in the action bar card | "Exported {n} problems ({scope}) to {file}." with **"Open File"** and **"Import Corrections…"** (R-P10). Counts in the line equal the chips for that scope | 26 |
| R-P4 | No cap, same snapshot | Built from uncut rows of every severity, never the 500-row screen list. Problems, suggestions and skip reasons come from one read of the files by one tool version. If a limit is ever added, the file and the line name the limit and the number left out | 22 |
| R-P5 | The file | One UTF-8 JSON file in `<project>\reports\` (the tool's own reports folder when changes to the project are not allowed). Fields as listed in the report: `generated_at`, `tool_version`, `validator_version`, `project`, `scope`, `filters`, `counts` (texts and rows per severity), `instructions`, `problems[]` (`id`, `language`, `locale`, `key`, `file`, `line`, `kind`, `severity`, `checks`, `detail`, `english`, `current`, `suggested`, `needs_review`, `skip_reason`), `glossary`, `register`, and an empty `overrides` list in the import format. Unused texts listed with ID and file. Project-relative paths only; no absolute path, secret or owner detail | 22 |
| R-P6 | Instructions for the AI, in the file | Keep every placeholder, tag and plural block; give each plural form the language needs, with the right endings; never keep both `=1` and `one` (or `=0`/`zero`, `=2`/`two`); follow the project's register and glossary; answer only in `overrides`; leave out texts already right and say why separately; one answer applies to every file holding that ID in that language unless `resource` is given | 22 |
| R-P7 | One command does the same | `translate.py problems_export <project> --out FILE [--severity S] [--kind K] [--locale TAG] [--search TEXT] [--include-known]`, a subcommand of the existing entry script (code in `scripts/.shared/`). The button runs this command. The same filters give a byte-identical problem list (timestamp aside). It does not save a new check | 22 |
| R-P8 | UTF-8 output | `_common.print_json` forces UTF-8 on stdout (as `health` does), so `repair --json` and every JSON command are UTF-8 from any console | 22 |
| R-P9 | Answers come back in | The exported file, once `overrides` is filled, is accepted by Import Corrections as it is (extra top-level fields ignored) | 23 |
| R-P10 | Import from Problems, with origin and full refusals | **"Import Corrections…"** on the Problems result line, the same control and handler as Review's (no trip to Review). It reads the file and checks it at once (read-only `--dry-run`, auto-check), lists in its card what will change, and lists refused, drifted and conflicting rows **by ID with the reason**. A picker **"Answers written by: AI / A person"** (default AI) sets the provenance; AI answers get their own origin, not `manual`/owner. **"Write {n} Corrections"** writes with a backup and shows **Undo** (6b). Optional `resource` per override row | 23, 26 |
| R-P11 | Say what Fix is, before the click | One line under the primary: "Fix edits the text by fixed rules. It does not translate again. A backup is kept, and Undo appears here." The row button's tooltip and accessible name say the same in short. The primary is renamed **"Fix {n} Texts by Rule"**; it is step 1 of the guided path (4.7b) | 25, 30 |
| R-P12 | Reports export matches the screen | Reports > Export Report counts equal the Problems chips: the audit block gains the old checks' warnings, missing text IDs and unused texts. Where any kind is still left out, the report and the result line name it and its count | 27 |
| R-P13 | Undo after Fix | **Undo** on the Fix result line, beside the backup name. It restores exactly that run (`restore <project> --run <id> --apply`, limited to the texts written) and keeps working after the next check, until the next change to the same texts. No confirm before Fix (6b: reversible, backup + Undo) | 25 |
| R-P14 | A suggestion that must be checked is never written blind | The primary writes only fixes with `needs_review` false. Flagged fixes are step 2 of the guided path, **"Check {n} Plural Suggestions"** (blue only when it is the current step). The tag "Read before writing" is removed (owner feedback, 4.7b): each such row says "Check that each plural form has the right word for its numbers." and has **Accept**, **Edit** and **Reject**. Step 2 walks through them one at a time, or as a ticked list ("Show as List", then **"Accept {n} Ticked"**). Accept writes with a backup and Undo; Reject leaves the text and moves it to step 3. This is reading the content, not a confirm | 24, 25, 30 |
| R-P15 | Rows with no safe fix say why and what next | `skipped[]` carries `reason_key` and its sentence into the row, shown as "Why: {sentence}" with the next step as a button: **Edit**, and for `plural_needs_words` also a gray **Translate Again** button, with an inline confirm that names the language and model (D8). The line "{n} more wrong translations have no safe fix" becomes a link, **"Show {n} Without a Fix"**, that filters to those rows | 24, 25 |
| R-P16 | Old window protection | When the running extension is older than the installed one, the Problems critical block shows "This window runs Saropa Translate {old}; {new} is installed." with a blue **"Reload Window"** (the warning's fix, 5.1; while shown it takes the place of the step button as the one blue button). Every control with `fn: repair.apply` (Problems Fix, bulk Fix, Accept in the plural check, and Overview's Repair where it calls the same command) is disabled with that reason until reload | 28 |

**Acceptance (from the report, kept whole):** one click writes the export and the result line shows scope, counts, file name and Open File; text counts equal the four chips (no filter) or what the screen shows (filter or selection); more than 500 rows of one severity all export; every row has the fields of R-P5, with a skip reason for each broken row without a suggestion; the file is UTF-8 for every script, holds instructions, glossary and register and no absolute path; the filled file imports through Import Corrections with preview, backup, refused rows by reason and the chosen origin; the command writes a byte-identical list for the same filters, no translation file and no model; Problems says Fix does not translate again before the click; Fix results offer Undo; no single click writes a flagged fix unseen; every broken row without a fix shows why and what to do; every new string is in the string bundle in plain words and passes the banned-word test; every warning on the tab is listed with its fix; the control inventory test covers the new controls; tests import `_isolation` and use fixtures, focused files only.


### 4.7b Check > Problems: totals, guided path, thousands of rows, critical state (owner feedback, screenshots 7 and 8)

Owner's words: "It is entirely unclear how I should move forward and how to fix: do we have 110 issues, 110+465+21+3? And why show a list of some issues - what if there are thousands? And what is 'read before writing' - what should I do with that information? The failure state is CRITICAL and so we need to treat it better."

**Verified in code (read-only, at `9dff93b0`):**
- **The four chips do not overlap, except Unused.** Per language, every text is counted in exactly one of broken, warnings, missing and English kept on purpose: `hard` excludes English kept on purpose, and `soft` excludes `hard` (`scripts/.shared/hub/health/document.py:140-153`). So 110 + 465 + 21 = 596 (text, language) pairs, each counted once, under its worst problem. **Unused (3) counts English text IDs, not pairs** (`totals.unused`, `document.py:262-266`): a different unit, and an unused text can also be broken or doubtful in some language. No sum that includes Unused is meaningful.
- **The group counts are a different unit from the chips.** Groups count rows (one per text, language and kind), so a text with two problems is in two groups. The report measured 119 broken findings on 110 texts, and 485 warning rows against 465 warning texts. The warning side also has groups that are not in `totals.warnings`: texts not in the Flutter text list and held texts (`extension/src/screens/tabs/problemsModel.ts:605-613`). Whether those are inside the 465: unverified. Today nothing on screen explains either gap.
- **The headline ignores the chosen chip (screenshot 7).** `drawHead` picks the worst of `state.totals` and never reads `view.severity` (`dashboard/js/screens/tabs/problems.js:401-429`). With Warnings chosen, it still says the broken verdict, while the action bar line under it ("No safe fixes here. Edit each text, mark it as fine or remove it.") speaks about the warnings view. Two parts of one card describe two different lists.
- **The headline has no count.** HEAD strings are "Some texts are translated wrongly" / "Some texts may be wrong" (`dashboard/strings/problems.en.json:26-29`). The installed 0.4.2 shows "Broken texts need fixing". Either way, the counts live only on the chips.
- **Tab badges.** Problems 110 = `totals.broken`, plus warnings only when the option `audit.warningsAsProblems` is on (`extension/src/screens/tabs/problems.ts:484-490`). **Issues 8 = open broken issues** (`issues.ts:309-312`, `summary.broken`), where one issue is one kind of problem in one language (`issuesModel.ts:477-484`). Both badges are drawn with the same red error icon, so 110 texts and 8 issues read as two counts of one thing.
- **Lists today.**
  - The check lists at most 500 rows per severity (`document.py:30`). When it was cut, one line says "Not every text is listed. Fix the listed ones, then check again to see more." (`problems.en.json:59`, `problems.js:634`). The group counter shows the full count while fewer rows are listed, with no "X of N". This is the partial list the owner saw.
  - Every listed row is built as a full card, with English, translation, suggestion and up to six buttons, all at once. There is no paging in the grouped list (`kit.groupedList`, `dashboard/js/screens/kit.js:843-891`).
  - Only the Missing view pages: 50 rows per language with Show More, and the line "{listed} of {count} are listed here." (`problems.js:54, 1126-1145`; `problems.en.json:195`).
- **"Read before writing"** is the row tag `problems.row.needs_review` (`problems.en.json:101`), set on every plural suggestion (`fixes.py:583`). It gives no instruction and no action of its own.
- **Red, repeated (screenshot 8).** One fact (broken texts exist) is drawn as: the red tab badge icon, the Issues badge icon, the red headline title, the headline "Problem" pill, the headline's red edge, the red chip icon, each group's red title, red edge and "Problem" pill, and each row's "Broken" word. That is ten markers for one fact.

**Design rules for this tab (and 5.7 for every tab):**

1. **The top block states the whole project, always.** It never changes with the chips. The list header states the chosen filter in its own words.
2. **Numbers reconcile.** Every number is in the unit its label names. Any two numbers that might be added are either disjoint or come with one line saying why they are not.
3. **Broken is a guided path, not a headline plus a list.** The path has ordered steps whose counts add up to the broken total, with one blue button (the current step), progress as done of total, and what is left after the current step.
4. **Lists page, never cut silently.** Groups start closed and show a text count. An open group shows 50 compact rows with "Showing 1–50 of N". Bulk actions name the number they apply to.

**Totals (requirement 1).** Under the critical block, or as the headline when nothing is broken, one line per kind, each in its own words:

| Line | Unit | Shown as |
|---|---|---|
| Must fix | (text, language) pairs, broken | "110 broken texts must be fixed: the app shows them wrongly or cannot build them" |
| May be wrong | pairs, warnings | "465 texts may be wrong; not required, check them after the broken ones" |
| Not translated | pairs, missing | "21 texts are not translated · Translate These" |
| Unused | English text IDs | "3 English texts are used nowhere in the code · Remove" |

- A muted note under the lines: "Each text in each language is counted once, under its worst problem. Unused counts English texts."
- No grand total is shown.
- The chips use the same four names, so a chip label equals its line: Must Fix, May Be Wrong, Not Translated, Unused.
- Group headers count **texts**. When a kind's groups add up to more than its chip, the list header says so: "Some texts have more than one problem, so the groups add up to more than 465."
- The warning groups for texts not in the text list and for held texts either count inside the chip, or are listed under the chips as their own kind with their own count (work item 29 settles it from the code).
- **Tab badges** show the count with no color (5.4), with a tooltip that names the unit: Problems "110 broken texts"; Issues "8 open issues: one per kind of problem in one language". The Issues badge counts issues, not texts, and the tooltip says so. When the option `audit.warningsAsProblems` is on, the Problems tooltip reads "110 broken + 465 may be wrong".

**Guided path when anything is broken (requirement 2).** Each broken text in each language belongs to exactly one step: the first step that can finish it. So the step counts add up to the Must Fix count.

| Step | Contains | Current-step button (the tab's one blue button) | Other steps |
|---|---|---|---|
| 1 Fix by rule | Texts whose every broken row has a rule fix that needs no checking (`needs_review` false) | **"Fix {n} Texts by Rule"**: writes at once, with a backup and Undo (R-P11, R-P13) | Gray "Start" when it is not current |
| 2 Check suggested plural words | Texts with a plural suggestion (`needs_review` true) and no row without a fix | **"Check {n} Plural Suggestions"**: opens the walk-through in the block | Same |
| 3 Write the rest by hand | Texts with any broken row that has no safe fix, plus suggestions rejected in step 2 | **"Edit the First of {n}"**: opens the walk-through with Why, then **Edit** and **It's Fine**, and gray **Translate Again** for `plural_needs_words` (D8) | Same |

- **Progress:** "{done} of {total} fixed · {left} left". The total is the broken count when the path first appeared; it is kept in the tab's memory until broken reaches 0 (new behavior).
- **What is left after the current step**, in one line: "After step 1: 90 left (57 to check, 33 by hand)".
- A step with 0 shows a plain check icon and "Done". The path ends with "Nothing broken" and the block turns into the warnings path or the clean headline.
- **Walk-through** (steps 2 and 3): one text at a time inside the block, "3 of 57", with language, ID, issue link, English, current and suggested text, and the changed part marked.
  - Step 2: the instruction "Check that each plural form has the right word for its numbers." with **Accept** (blue inside the walk-through; the step button gives way to it), **Edit** and **Reject**, then Previous and Next.
  - Step 3: Why, then **Edit** (blue), **It's Fine**, and gray **Translate Again** for `plural_needs_words` (D8).
  - Accept and Edit write with a backup and an Undo line in the block. Reject sends the text to step 3.
  - "Show as List" turns the step into a ticked list (all ticked) with **"Accept {n} Ticked"**. This is the bulk route for thousands, and it still shows every suggestion.
- **"Read before writing" is removed** (requirement 4). The row line and actions above replace it, in the walk-through and on the row in the list.
- **A chip chosen while broken texts exist (screenshot 7).** The block stays and shrinks to one line, keeping its blue button: "(x) 110 broken texts must be fixed · step 1 of 3 · 0 of 110 fixed [Fix 20 Texts by Rule]". The list header says what is shown: "Showing: May be wrong · 465 texts. Not required; check them after the broken ones." Lines about a filtered view (for example "no safe fix") sit in the list header, never in the top block.
- **Nothing broken, warnings left.** The same block in the warning level (yellow icon, one marker). The steps are the warning groups by size, each with its own first action: "English left untranslated: Keep in English or Translate Again" and "Check {n} Texts". The walk-through offers **It's Fine**, **Edit**, **Allow This Difference** and gray **Translate Again**. Progress reads "{done} of {total} checked".
- **Only missing or unused left.** The block has one step: "Translate {n} Texts" (goes to Translate; the plan's hand-over) or "Remove {n} Unused Texts" (backup and Undo).

**Lists for thousands of rows (requirement 3).**
- The list reads the uncut snapshot of work item 22 (the same rows as the export), not the check's 500-row list. The 500 cap stays only for the sidebar's light check. The line "Not every text is listed…" goes away, because every row can be reached.
- Groups start closed (rule 5.3). Each header shows name, text count and languages ("Plural forms broken · 4,812 texts in 12 languages"), plus one gray group action that names its number ("Check 4,700 Suggestions", "Mark 228 as Fine…").
- An open group shows 50 **compact rows**, one line each: tick, flag, language, ID, a short problem, and the row's first action. A click opens the row's full card (English, current, suggestion, Why, all buttons, "…").
- Under the rows: "Showing 1–50 of 4,812" with **Show 50 More** and page Previous and Next. The Missing view's paging is reused, so both lists work the same way.
- **Selection across pages:** "Select All 4,812 in This Group" (or "in This View" for a filter). Bulk buttons then name the full number: "Fix 4,100 by Rule", "Mark 4,812 as Fine…", "Export 4,812 Selected for AI". A bulk write keeps its backup and Undo (6b).
- Search, language, kind and group-by filters apply before paging. The counts in the list header are counts after filtering.

**Critical state (requirement 5).** The broken state is the most important thing on the tab: the block is first, under the tab strip, with its action beside its title. There is **one marker**: the block's left edge plus one `error` codicon in `--vscode-errorForeground`. The title is in the normal foreground color, as in VS Code's own error notices and problem views. The following are removed: the "Problem" pills (headline and groups), red titles, red group edges, the chip's red icon, the row's "Broken" word, and badge colors. Rows and groups use plain icons (5.4). The same pattern applies on every tab (5.7).

**Layouts (ASCII; counts are examples that add up).**

Broken (default view):

```
Saropa Translate · Check                              jupiter-tablet · Checked 3 min ago  [refresh]
 Overview   Problems 110   Issues 8   Reports
+------------------------------------------------------------------------------------------------+
|(x) 110 broken texts must be fixed                                    [ Fix 20 Texts by Rule ]  |
|    The app shows them wrongly or cannot build them.   0 of 110 fixed                          |
|    1  Fix by rule (no checking needed) ........... 20   <- now                                 |
|    2  Check suggested plural words ............... 57   Accept, Edit or Reject each   [Start]  |
|    3  Write the rest by hand ..................... 33   Each says why there is no fix [Start]  |
|    After step 1: 90 left (57 to check, 33 by hand).                                            |
|    Fix edits the text by fixed rules. It does not translate again. A backup is kept;           |
|    Undo appears here.                                                                          |
+------------------------------------------------------------------------------------------------+
 Also found (not required): 465 may be wrong · 21 not translated · 3 English texts unused
 Each text in each language is counted once, under its worst problem.
 [Must Fix 110] [May Be Wrong 465] [Not Translated 21] [Unused 3]   [Search texts]   Group: Kind v
 Showing: Must fix · 110 texts. Some texts have more than one problem, so the groups add up to more.
 > Plural forms broken · 105 texts in 4 languages                     [Check 57 Suggestions]
 > Formatting broken · 4 texts in 2 languages                         [Edit First Text]
 > Placeholder changed · 1 text in 1 language                         [Fix 1 by Rule]
                                                      [Export for AI]   [Hide Known Problems]
```

Broken, step 2 walk-through open:

```
+------------------------------------------------------------------------------------------------+
|(x) 110 broken texts must be fixed  ·  step 2 of 3  ·  20 of 110 fixed                           |
|    Check suggested plural words: 3 of 57                                                       |
|    French · filesCount                                                        Issue 43         |
|    English    {count, plural, one{1 file} other{{count} files}}                                |
|    Now        {count, plural, other{{count} fichiers}}                                         |
|    Suggested  {count, plural, one{{count} fichier} other{{count} fichiers}}                    |
|    Check that each plural form has the right word for its numbers.                             |
|    [ Accept ]  [Edit]  [Reject]                 < Previous   Next >          [Show as List]     |
|    Accept writes it, with a backup and Undo. Reject leaves it and moves it to step 3.          |
+------------------------------------------------------------------------------------------------+
```

Warnings chip chosen while broken texts exist (the screenshot 7 case):

```
+------------------------------------------------------------------------------------------------+
|(x) 110 broken texts must be fixed · step 1 of 3 · 0 of 110 fixed     [ Fix 20 Texts by Rule ] |
+------------------------------------------------------------------------------------------------+
 [Must Fix 110] [May Be Wrong 465]* [Not Translated 21] [Unused 3]  [Search texts]  Group: Kind v
 Showing: May be wrong · 465 texts. Not required; check them after the broken ones.
 Some texts have more than one doubt, so the groups add up to more than 465.
 > English left untranslated · 228 texts in 9 languages              [Keep 228 in English...]
 > ...
```

Warnings only (nothing broken):

```
+------------------------------------------------------------------------------------------------+
|(!) Nothing is broken. 465 texts may be wrong                    [ Check 228 English Texts ]    |
|    Not required for the app to work.   0 of 465 checked                                        |
|    1  English left untranslated ............... 228   <- now                                   |
|    2  Different from the glossary ............. 140   [Start]                                  |
|    3  Other doubts ............................  97   [Start]                                  |
|    After step 1: 237 left.                                                                     |
+------------------------------------------------------------------------------------------------+
 Also found: 21 not translated · 3 English texts unused
 [Must Fix 0] [May Be Wrong 465] [Not Translated 21] [Unused 3]  [Search texts]  Group: Kind v
 > English left untranslated · 228 texts in 9 languages              [Mark 228 as Fine...]
 > ...
```

Thousands of rows (one group open):

```
 Showing: May be wrong · 18,406 texts
 > Plural forms doubtful · 4,812 texts in 12 languages               [Check 4,700 Suggestions]
 v English left untranslated · 12,340 texts in 23 languages          [Mark 12,340 as Fine...]
     [ ] Select All 12,340 in This Group
     [ ] DE  German   avatarArtAstronaut   "Astronaut" is the same as English       [It's Fine]
     [ ] DE  German   avatarArtAvocado     "Avocado" is the same as English         [It's Fine]
     ... 48 more one-line rows (a click opens a row's full card)
     Showing 1-50 of 12,340      [Show 50 More]      < Previous  Page 1 of 247  Next >
 > Different from the glossary · 1,254 texts in 18 languages          [Check 1,254 Texts]
 With 12,340 selected:  [Mark 12,340 as Fine...]  [Keep 12,340 in English...]  [Export 12,340 Selected for AI]  [Clear]
```

---

## 5. One rule set

### 5.1 One blue button per tab

The blue button is the next step of the job on that tab, labeled verb + count + where it goes when it leaves the tab.

- A card may have one "action" (blue, no marker) only when it is the card's own fix and the card is the one asking.
- **The safe button that clears a warning is blue** (owner ruling). "Safe" means: no model run, no download, nothing written without its inline confirm.
  - This fits one-primary-per-tab: the tab keeps one marked primary, the next job step at the top.
  - Each warning card's own fix is the blue "action" kind, which carries no primary marker (`kit.js:379-383`). That is exactly what that kind is for.
- Everything else is gray or a link.
- "Allow Changes" is blue only where a write is blocked. "Disallow" is a switch in Settings, never a button in a header.

### 5.2 Icon buttons

"…", (i), ×, Refresh and fold toggles use VS Code's toolbar icon look: no fill, `--vscode-icon-foreground`, hover `--vscode-toolbar-hoverBackground`. This changes style guide 5.2 and `kit.iconButton`.

### 5.3 One collapse rule

- **The tab's main task is a fixed card, always open:**
  - Translate: headline + languages;
  - Review: headline + chips;
  - Overview: headline;
  - Settings: This project;
  - Engine: setup steps.
- **Every list of like items** (languages, review groups, problem groups, issues, settings groups, models) is a list of **collapsed summary rows**. Each row shows name, count, status and its own one fix button. All rows start closed. The user's open/closed choice is remembered per item.
- **Everything else** (advanced, history, housekeeping) is a fold, closed.
- **Nothing opens by itself on a warning.** The warning and its fix sit on the closed row (7.11 holds without opening it).
- One level of nesting only: no fold inside a fold.

### 5.4 Status: one marker per fact

- **The screen's level** is shown once: the headline's left edge plus one icon and word in the headline.
- **The tab badge** shows the count with no color. The headline carries the level.
- **Rows** show a plain icon (pass, warning, error) and their fix button. No pill, no colored name, no colored edge inside a colored card.
- **Red** means broken and a person must act. It is never shown for a state nothing on screen can fix.
- **Neutral gray** for "not recorded", "not available yet" and "unknown".
- **Green** only for something checked and fine. Never for a disabled or unavailable feature, an option turned off, or a choice not set.

### 5.5 Labels

- A button says what happens, and where if it leaves the tab: "Fix 7,199 Wrong Translations in Problems", not "Open 7,199 Wrong Translations".
- One word, one meaning: "Review" is the Review tab only. "Check" replaces "Audit".
- Developer notes ("Not changed on this screen yet.") never show to users.

### 5.6 Activity: one place says what is running

- The screen header's line becomes the single activity line: "Checking: Looking for unused text (3 of 7) · 2 min". It names the check, shows X of N, and the elapsed time.
- The status bar item (`extension/src/statusBar.ts`) shows the same line when no screen is open.
- A sidebar row spins only for its own kind.
- Every spinner ends in "Checked {time}" or a failure line with its fix.
- What Is Running (item 13b) is the one place that lists everything under way: checks and runs of this window, the background helper and its jobs, and the tool's and models' processes from every window. Its first line answers "is a model or translation running?".

### 5.7 Critical state: first, one marker, action beside it (owner feedback)

When a tab has something broken or failed, that state is the most important thing on the tab:
- It is one block, first, under the tab strip. Its title states the fact with its number and unit ("110 broken texts must be fixed"). One sentence says what it costs the user. Its one action (the tab's blue button) sits beside the title.
- When more than one action is needed, the block lists ordered steps whose counts add up, with done of total and what is left after the current step (the guided path, 4.7b).
- There is **one marker**: the block's left edge plus one `error` codicon (`--vscode-errorForeground`). The title uses the normal foreground, as VS Code's own error notices do. There is no pill, no red title, no red chip, group or row, and no badge color.
- Chips, filters and lists below never change the block. A filtered list states its filter in its own header.
- A failed check (`kit.failure` / `kit.stateView`, used on all nine tabs) is the same block: what failed, "Check Again" or the named fix, and "Open Log".

Where the pattern applies (each tab's own work item builds it with the kit block of item 4):

| Tab | Critical or failure state | Block and its action |
|---|---|---|
| Problems | Broken texts | Guided path, 3 steps (4.7b) |
| Overview | Languages with broken texts; red repeated five times today (section 1, step 4) | "{n} broken texts in {k} languages" · "Fix {n} in Problems" (goes to the Problems path) |
| Review | Held-back texts; red stamped seven times today (section 1, step 7) | "{n} texts were held back" · "Redo {n} Texts"; steps by group when groups differ in their fix |
| Translate | Last run failed or stopped on an error; engine blocks the run; writes blocked | "The last run failed: {reason}" · "Resume" / "Try Again" / "Open Log"; the engine block's fix ("Start Ollama"); "Allow Changes" |
| Setup > Engine | Ollama missing, model missing, Ollama not running | "Setup is not finished" with steps 1-3 counted done of 3 and the next step's button |
| Setup > Settings | Setup check items of level problem | "{n} settings need a fix" · the first item's named fix; steps when more than one |
| Issues | Open broken issues | "{n} open issues of broken texts" · the first issue's fix; the badge has no color |
| Reports | Release blockers; a failed report | "{n} things block a release" · the first blocker's next step; a failed report run is a block with "Make Report Again" and "Open Log" |
| Compare Models | Results unreadable; run failed | "These results could not be read" · "Read Again" |
| Every tab | The tab's check failed | "The check of {project} failed: {reason}" · "Check Again" · "Open Log" |

---

## 6. Warning inventory per screen (style guide 7.11)

"Fix shown" means a control in the same card today. Every "none" breaks 7.11 and is fixed by the change named.

| Screen | Warning or problem marker today | Fix shown today | After this plan |
|---|---|---|---|
| Sidebar | Settings yellow with nothing open | none (bug) | No color (2.1) |
| Sidebar | Endless spinners | none (bug) | Spin only while that row's check runs (2.2) |
| Sidebar | "Set the translation tool location" (warning icon) | Opens picker | Unchanged |
| Engine | Setup steps yellow (Ollama missing, model missing, files missing) | Step button | Unchanged; step button becomes the headline primary |
| Engine | "About the model list" lookup failed | "Look Online Now" | Unchanged |
| Engine | Service row "key missing" (yellow) | "Store Service Key" | Unchanged |
| Engine | Model row "too big" / "not installed" (yellow) | Row "Download" or menu | Too big becomes neutral (nothing can fix it on this PC) |
| Engine | Low disk on model folder (yellow) | Help forced open, no button | "Change Folder" on the card |
| Settings | Setup check open items | "Fix", named fixes | Unchanged |
| Settings | "Translate when the PC is idle", read-only, under green OK | none | Working switch; off is neutral (9.2) |
| Settings | Paused automatic actions | "Resume Automatic Actions" | Unchanged |
| Settings | Approval "Changes not allowed" | "Allow Changes" | Becomes a switch |
| Overview | Headline red pill + section pill + edges + tab badge | Headline primary only | One marker; primary named with its destination |
| Overview | Language row "Needs repair" | Row buttons (open card only) | Fix button on the closed row |
| Overview | "Two sets of English files were found" | Only on the other file | "Use This File" on both rows |
| Overview | Read-only row badge | Sentence only | Neutral (nothing can clear it) |
| Overview | Approval needed | "Allow Changes" | Unchanged where blocked |
| Problems | Broken rows with no safe fix | Per-row buttons, sentence in action bar (count only, no reason) | Each row shows "Why: {sentence}" with Edit (and a gray Translate Again with an inline confirm for `plural_needs_words`, D8); the action bar sentence becomes the link "Show {n} Without a Fix"; the group row gets "Edit First Text" (R-P15) |
| Problems | "Not translated yet" section | "Translate These" | Unchanged |
| Problems | Fix tag "Read before writing" on a row | none (bulk button writes it anyway) | Tag removed; row says "Check that each plural form has the right word for its numbers." with Accept, Edit, Reject; step 2 of the guided path walks through them (R-P14, 4.7b) |
| Problems | Headline verdict ("Some texts are translated wrongly"), no count, ignores the chosen chip | Primary or none, plus a line about the filtered view | Critical block: count, unit, guided path, one blue step button; stays when another chip is chosen, shrunk to one line; filter lines move to the list header (4.7b) |
| Problems | Red title, "Problem" pill, red edge, red chip icon, red group titles, edges and pills, row "Broken" word | Same as above | One marker: the block's edge and one error icon (5.7) |
| Problems | Group counts larger than the chip; listed rows fewer than the group count, with "Not every text is listed…" | none | Groups count texts, with a line when groups overlap; uncut rows paged 50 at a time with "Showing X of N" (4.7b) |
| Problems, Issues | Tab badges 110 and 8 with the same red icon, different units | none | No color; tooltips name the unit ("110 broken texts", "8 open issues: one per kind of problem in one language") (4.7b) |
| Problems | Fix result "Refused: {n}" | Each refused row says why, with Edit and It's Fine | Unchanged; the written part gains Undo (R-P13) |
| Problems | (new) Running window older than the installed tool | n/a | Blue "Reload Window" in the action bar card; Fix buttons disabled with the reason until then (R-P16) |
| Problems | (new) Export or import refused rows (drifted, conflict, refused value) | n/a | Listed by ID with the reason in the import card, each row with Edit; "Write {n} Corrections" writes the rest (R-P10) |
| Reports | (new) Export left out a kind of problem | n/a | Neutral line naming what was left out and its count; nothing to fix once the audit block carries every kind (R-P12) |
| Issues | Issue cards | Seven blue actions | One blue fix, rest gray |
| Issues | Translate card under read-only project | none | "Allow Changes" in the card |
| Reports | Blocker rows | One next step for all | Unchanged |
| Reports | "Past reports and logs" red after a failed run | "Open" only | Neutral list; the failure belongs to its run card |
| Translate | Tab badge yellow (499) | Translate button | Count without color |
| Translate | Background helper stopped (opens itself, yellow) | "Start Background Helper" | Moves to Settings; neutral while no jobs exist |
| Translate | Regional and list cards needing approval | Sentence "Press Allow Changes at the top" | "Allow Changes" in the card |
| Translate | Memory warning | Sentence + "Check Again" | Unchanged |
| Review | Headline red + pill, tab badge red, chip red, group bars/names/pills red | "Redo 116 Texts" (detached) | One marker; fix button on each group row |
| Review | "Maker not recorded" on each group | none | Removed (neutral, says nothing) |
| Review | Restore refused "Use Allow Changes at the top of this tab first." | none | "Allow Changes" in the restore card |
| Review | Zero-count chips | none needed | Hidden under "Other groups (0)" |
| Benchmark | "These results could not be read." | Sentence | Unchanged (sentence names the fix) |
| Benchmark | Failure card "Press Refresh to read the details again." | none | "Read Again" button in the card |

### 6b. Every confirmation in the UI: which become backup + Undo

**Owner ruling:** a reversible action runs on its click, keeps a backup, and offers "Undo" in the same card. Only what cannot be undone keeps an inline confirm.

There are about 80 confirm calls in the extension, counted by `askConfirm`/`ask`/`maybeAsk`:

| File | Confirm calls |
|---|---|
| review | 16 |
| overview | 12 |
| problems | 12 |
| settings | 12 |
| issues | 8 |
| translateVarieties | 4 |
| benchmark + speed | 5 |
| translate | 3 |
| engines + program + settings | 4 |
| reports | 2 |
| projectSettings | 1 |
| screenPanel | 1 |
| tab | 1 |

Grouped by what they do:

| Becomes run + backup + "Undo" (no confirm) | Where |
|---|---|
| Update Flutter Text List | Translate (`translate.ts:799-813`) |
| Fix / Write Safe Fixes, Fix Plural Texts, Remove Unused Texts, Remove Bad Translations, Remember known problems, Edit / Save Text, It's Fine, Allow This Difference, Keep in English, Add to Glossary | Problems, Overview |
| Keep, Keep As Is, Approve, Lock, Unlock, Mark for Redo, Use English, Restore Old, Keep New, Import Corrections | Review |
| Mark Fixed, Ignore Issue, Add to Settings, Apply Fix, Add Ignore Lines | Issues |
| Use This File, Use This Folder, Add to Settings, Add Language, Remove Language | Overview, Translate, Settings → Setup > Languages |
| Remake / Replace With Rules (regional files) | Translate varieties |
| Add / Remove Commit Check, Write Progress Table | Reports |
| Setting changes (switches, picks, Protect This Folder, Turn On/Off sign-in entry, Use for {language}, Use the Default) | Settings, Engine |
| Allow / Disallow Changes | Already one click; unchanged |

| Keeps its inline confirm (cannot be undone, costs time or leaves the PC) | Why |
|---|---|
| Translate {n} Texts, Redo, Retranslate, Repair (model part), Translate Again, Adapt with the Model, Try {version}, Send {n} Requests, Check Meaning | Model runs: they take time and load the graphics card. The click is the owner go-ahead (style guide 7.4). The texts they write still get Undo through the backup |
| Download model, Install / Update Ollama, Move Ollama (downloads) | Network and gigabytes; cannot be taken back |
| Remove Model, Delete Key, delete unused Ollama files | No backup exists |
| Move Here (model files), Move Ollama, Finish Recovery | Moves of many gigabytes; reversing costs the same again |
| Push, after-run steps that upload (9.1, 9.6) | They leave the PC |
| Commit | Stays a click on its own button (no extra confirm). Undo = "Undo Commit" while not pushed |

Problems' Fix and Write Safe Fixes lose their confirm (`problems.ts:641-653`): what the confirm said (fixed rules, no new translation, backup) moves to the line under the primary before the click, and the result line gains Undo (4.7a, R-P11, R-P13). Suggestions that must be checked are not confirmed but walked through with Accept, Edit and Reject, or ticked in a list (R-P14, 4.7b). Import Corrections checks the file first (read-only) and lists what will change and what is refused; its write then gets Undo (R-P10).

Undo is partly in place today: Problems shows "Undo" after It's Fine and Keep in English only (not after a fix, `problems.ts:729-745, 1017-1083`), and Review has "Restore From Backup". A shared Undo for every action in the first table is **new behavior** (9.8).

### 6c. Removals rechecked: none may drop a feature

| Earlier proposal | Feature at risk | Now |
|---|---|---|
| Remove app-wide language list B2 | Default languages | Made to work: fills new projects (9.5) |
| Remove "Not changed on this screen yet." | The 15 settings with no control | Controls added (9.7) |
| Remove Translate language ticks | Choosing which languages a run covers | "Include in runs" per language on Setup > Languages |
| Remove per-run model pick | Using another model | Per-language model exception, plus Compare Models trials (4.8) |
| Remove "Maker not recorded" | Knowing who made a text | Made to work: when the review record has no engine, read it from the language's history file, `.saropa-translate/provenance/<lang>.jsonl` (written by runs). Whether that file holds the maker for these rows is unverified. Shown only when known (9.9) |
| Remove sidebar gear menus | Quick options | Gear kept; it opens Settings at that section |
| Remove duplicate disk line, empty chips, duplicate pills | None (duplicates of shown facts) | Removed |

---

## 7. Map of every current element to its new place

The controls each tab declares (`controls` in each controller, checked against `extension/src/inventory.ts` by the inventory test) move with their card. No control is deleted except the duplicates marked "removed". The command-line reachability rule therefore still holds, and the inventory test proves it after each move.

| Current place | Element | New place |
|---|---|---|
| Sidebar Setup | Engines | Setup > Engine (renamed) |
| Sidebar Setup | Settings | Setup > Settings |
| Sidebar Setup | "Set the translation tool location" | Unchanged, last in Setup |
| Sidebar Audit | Overview, Problems, Issues, Reports | Section renamed **Check**, moved third |
| Sidebar Run | Translate, Review | Section renamed **Translate**, moved second |
| Sidebar Run | Benchmark | Setup > Compare Models (third in Setup, optional) |
| (new page from existing controls) | Languages | Setup > Languages (second in Setup) |
| Sidebar gears | Setup, Audit and Run options (A13-A20) | Settings only; gear opens Settings (D4) |
| Sidebar "…" menus | Refresh, Open Tool Logs, Open Data Folder, Choose tool location | Unchanged (Setup) |
| Sidebar "…" menus | Open Report, Open Logs | Unchanged (Check) |
| Sidebar "…" menus | Stop, Pause, Pause After Language, Keep Going, Resume, Open Last Log | Unchanged (Translate) |
| Sidebar "…" menus | Get Started | Setup "…" |
| Engines | Disk line at top | Removed (duplicate); lives in "Folders and disk" |
| Engines | Setup steps 1-3 | Unchanged |
| Engines | Step 4 Ready | Becomes the headline state and its primary "Choose Languages" |
| Engines | Sign-in card | Fold, closed |
| Engines | Upgrade card, default-changed notice, after-change fold | Unchanged, under the headline |
| Engines | Engines group (keys, NLLB) | "Online engines and keys" fold |
| Engines | Model folder card, Program folder card ("Choose New Folder…", Move, Finish Recovery), Free up disk space, About the model list | "Folders and disk" fold; buttons gray |
| Engines | Models, Too big, Other models, per-language picker | "Models" fold |
| Settings | Search, Needs attention | Unchanged |
| Settings | This project: approval line | Setup > Languages, "Changes to this project's files" switch |
| Settings | This project: Languages "Open Overview" | Removed; Setup > Languages is the one place |
| Settings | This project: assistants rows | Unchanged |
| Settings | When translation runs: idle switch, overnight rows, pause thresholds | Idle switch to "Background and idle runs"; others stay in the app-wide group |
| Settings | Languages and words: B2 language list | Kept, renamed "Default languages for new projects", and made to work (9.5) |
| Settings | 15 rows with "Not changed on this screen yet." | Get real controls (9.7) |
| Settings | All other app-wide groups, developer groups | Unchanged |
| Overview | Headline primary "Open N Wrong Translations" | Renamed with its destination (4.6) |
| Overview | Headline approval line | Removed; switch on Setup > Languages; "Allow Changes" inline only when blocked |
| Overview | Language cards | Collapsed rows (4.6) |
| Overview | Row "Translate {n} Texts" | Opens Translate with that language ticked |
| Overview | Row "Review {n} Texts" | Renamed "Show {n} Doubtful Texts" |
| Overview | Row menu: Add to Project Languages, Remove Language | Setup > Languages (row menu item becomes "Change Languages", a link) |
| Overview | "Add {language}" | Setup > Languages "Add a Language" |
| Overview | Translation file settings fold | Setup > Languages "Translation files" |
| Overview | Progress over time | Fold, closed, below the list |
| Overview | Suggestions, settings notes, Developer | Unchanged folds |
| Problems | All | Unchanged; groups collapsed; cause chips as filter chips |
| Problems | Primary "Fix {n} Wrong Translations" / "Fix {n} Texts" (`repair.apply`) | Renamed "Fix {n} Texts by Rule"; writes only fixes not marked for reading; no confirm, Undo on the result line; line under it says what Fix is (4.7a) |
| Problems | Row "Fix" | Unchanged; tooltip says "Edits by fixed rules; does not translate again" |
| Problems | Row tag "Read before writing" | Removed; replaced by the row instruction with Accept, Edit, Reject and the step 2 walk-through (4.7b) |
| Problems | Headline | Critical block with totals and the guided path (4.7b, 5.7) |
| Problems | Chips Broken, Warnings, Missing, Unused | Same filters, renamed Must Fix, May Be Wrong, Not Translated, Unused; no colored icons |
| Problems | Action bar primary and its "no safe fix" line | The guided path's step buttons; filtered-view lines go to the list header |
| Problems | Grouped list of full cards | Closed groups with text counts; 50 compact rows a page with "Showing X of N", Show 50 More and paging; full card on click; Select All {n} (4.7b) |
| Problems, Issues | Tab badge colors | Count only, unit in the tooltip |
| Problems | Action bar line "{n} more … have no safe fix" | Becomes the filter link "Show {n} Without a Fix"; each such row gains "Why" (4.7a) |
| Problems | Hide Known Problems, selection actions, row "…" menu, Translate These, Translate Again, Write by Hand | Unchanged |
| (new) | Export for AI, scope segment, Open File, Import Corrections… (same control as Review's), "Answers written by" picker, Reload Window | Problems action bar card (4.7a) |
| Review | Import Corrections… | Unchanged on Review; the same control is also on Problems; gains the origin picker and the refused-rows list (4.7a) |
| Reports | Export Report | Unchanged place; counts match Problems or name what is left out (4.7a) |
| (new command) | `translate.py problems_export` | Subcommand of the existing entry script; run by "Export for AI" (4.7a) |
| Issues | All | Unchanged; one blue fix per card |
| Reports | Check Before Every Commit / Remove Commit Check | Translate > Finish (9.1) |
| Reports | All else | Unchanged |
| Translate | Approval line with "Disallow Changes" | Removed (Setup > Languages) |
| Translate | Languages fold with ticks | Read-only line with "Change Languages" |
| Translate | Background helper card | Settings "Background and idle runs" |
| Translate | Project settings card (Choose Folder…, Choose File…, Find Them Automatically) | Setup > Languages "Translation files" |
| Translate | Regional English or Varieties choices | Setup > Languages; the "Create …" run buttons stay on Translate |
| Translate | Engine, Regional differences, Flutter text list | Folds below; "Update Flutter Text List" blue when the list is out of date |
| Translate | "How this project is translated" card | Setup > Languages, section 6 |
| Review | Approval line | Removed (Setup > Languages) |
| Review | Zero-count chips | Under "Other groups (0)" |
| Review | Model, Old text found in | Into "Narrow the list" |
| Review | "Redo {n} Texts" | Headline primary |
| Review | Group "Problem" pill, red name and bar | Removed (duplicates) |
| Review | "Maker not recorded" | Maker read from the history file; shown only when known (9.9) |
| Review | Model picker for Redo | Read-only "Model in use · Change Model" (4.8) |
| Translate | "Model for this run", "Try a small batch first" | Setup > Engine (one model setting) and Setup > Compare Models (trial on project texts) |
| Engines | "Try {version} on 20 Texts" | Setup > Compare Models |
| (new) | Git card, After-translation steps card | Setup > Languages sections 7 and 8 |
| (new) | Source Control page | Translate > Finish (9.1) |
| Review | Group rows | Gain their own fix button |
| Review | Header "Open Warnings" | Renamed "Expand All" (all screens) |
| Benchmark | Whole tab | Setup > Compare Models; results gain "Use {model} as Default" (the existing Engines action) |

---

## 8. Implementation work items, in order

**Rules for every agent brief:**
- Read `docs/UI_STYLE_GUIDE.md` (7.11) and list every warning on a touched screen with its fix.
- Nothing in `scripts/` root.
- Comments on every change.
- Focused tests only, listed by path.
- Changelog: user-facing items under Fixed or Updated; tooling under Internal.
- Own files only.
- Worktrees: install dependencies on creation, remove after merge.
- Branches and worktrees the agent created may be deleted without asking.

| # | Item | Files | Parallel? |
|---|---|---|---|
| 1 | **Bug: endless check reruns.** Drop `lints.json` from the project triggers (read it at the next check); a `.saropa/**` change during a run marks stale, not rerun; one kind per sidebar row in `ENTRY_CHECKS` | `extension/src/checks/kinds/project.ts`, `extension/src/checks/scheduler.ts`, `extension/src/sidebarModel.ts`, their tests | First, alone |
| 2 | **Bug: Settings always yellow.** `level` returns null with no open items | `extension/src/screens/tabs/settings.ts`, sidebar test | Parallel with 1 |
| 3 | Sidebar order, section rename (Check, Translate), counts and tooltips, clear selection after click, Get Started move, dot on first unfinished stage | `extension/src/sidebarModel.ts`, `extension/src/sidebar.ts`, `extension/package.json`, `extension/package.nls*.json`, `extension/src/screens/protocol.ts` (SECTION_TABS), `extension/src/screens/registry.ts`, walkthrough md | After 1 |
| 4 | Style rules in the kit: toolbar-look icon buttons; one-marker status (drop nested pills and colored names); approval line removed from headers, "Allow Changes" inline only when blocked; "Open Warnings" renamed "Expand All"; the critical-state block of 5.7 (`kit.headline` / `kit.failure` with one marker, steps, done of total) and colorless tab badges with unit tooltips | `dashboard/js/screens/kit.js`, `dashboard/js/screens/frame.js`, `dashboard/css/buttons.css`, `dashboard/css/screens.css`, `dashboard/css/status.css`, `dashboard/strings/kit.en.json`, `docs/UI_STYLE_GUIDE.md` 5.2, 5.4 and the `style.guards` test | Parallel with 3 |
| 5 | Collapsed-row list component (summary row with name, count, status, one fix button; remembered state) in the kit; paging inside a group (50 a page, "Showing X of N", Show 50 More, Previous and Next), compact one-line rows that open to the full card, and "Select All {n}" across pages (4.7b) | `dashboard/js/screens/kit.js` (`groupedList`), `dashboard/css/components.css`, `dashboard/strings/kit.en.json` | After 4 |
| 6a | **Setup > Languages page** from existing controls: language list (add-locale and remove), approval switch, translation files, regional choices, project translation choices. A new tab id and controller that reuses the moved handlers from overview.ts, translate.ts and projectSettings.ts | new `extension/src/screens/tabs/languages.ts`, new `dashboard/js/screens/tabs/languages.js`, its strings and CSS; `extension/src/screens/protocol.ts`, `registry.ts`, `extension/src/inventory.ts` (controls move) | After 4 |
| 6b | Settings: tool-wide only; Background and idle runs card; remove B2 from the screen and the "Not changed" notes | `extension/src/screens/tabs/settings.ts`, `dashboard/js/screens/tabs/settings.js`, `dashboard/strings/settings.en.json`, `scripts/.shared/hub/l10n/locales/en/settings.json` | Parallel with 6a |
| 6c | Bug: Brazilian Portuguese draws the Portugal flag | `dashboard/js/screens/flags.js` | Any time |
| 6d | Screen titles equal sidebar section names | `extension/src/screens/registry.ts`, `dashboard/strings/kit.en.json` | With 3 |
| 7 | Engine: headline primary, merge folder and disk cards, Choose New Folder gray | `extension/src/screens/tabs/engines.ts`, `extension/src/screens/tabs/enginesProgram.ts`, `extension/src/screens/tabs/enginesBlobs.ts`, `dashboard/js/screens/tabs/engines.js`, `dashboard/strings/engines.en.json` | Parallel with 6 (different files) |
| 8 | Translate: languages fixed and open, helper and project-file cards removed (moved in 6) | `extension/src/screens/tabs/translate.ts`, `dashboard/js/screens/tabs/translate.js`, `dashboard/css/tabs/translate.css`, `dashboard/strings/translate.en.json` | After 6 |
| 9 | Review: chips with counts only, group rows with fixes, Redo in headline, remove "Maker not recorded" and group pills | `extension/src/screens/tabs/review.ts`, `dashboard/js/screens/tabs/review.js`, `dashboard/css/tabs/review.css`, `dashboard/strings/review.en.json` | After 5; parallel with 7 and 8 |
| 10 | Overview: collapsed language rows, cause counts as text links, chart below and closed, labels with destinations, row Translate hands over to Translate, language controls moved | `extension/src/screens/tabs/overview.ts`, `dashboard/js/screens/tabs/overview.js`, `dashboard/css/tabs/overview.css`, `dashboard/strings/overview.en.json` | After 5 and 6; parallel with 9. Done: also Overview's disabled Repair (item 28), the chart's least-complete start (`dashboard/js/progress.js` option `initial`), and style guide 5.2 allowing inline links that open what they name |
| 11 | Problems and Issues: collapsed groups, filter chips, one blue per issue card. Wraps the rows, "Why" lines and action bar from 25, 26, 28, 29 and 30 into the collapsed-row component; drops none of them; applies the 5.7 block on Issues | `problems.ts`, `problems.js`, `issues.ts`, `issues.js`, their strings and CSS | After 5, 25, 26, 28, 29 and 30; parallel with 9 and 10 |
| 12 | Benchmark becomes Setup > Compare Models (third in Setup); results gain "Use {model} as Default" (the existing Engines default action) | `extension/src/screens/tabs/benchmark.ts`, `benchmarkSpeed.ts`, `dashboard/js/screens/tabs/benchmark.js`, `extension/src/screens/protocol.ts`, `registry.ts`, `extension/src/sidebarModel.ts` | With 3 |
| 13 | Header activity line (check name, X of N, elapsed) shared with the status bar | `dashboard/js/screens/frame.js`, `extension/src/statusBar.ts`, `extension/src/extension.ts` | After 1; parallel with 3 onward |
| 13b | **What Is Running and honest new-problem alerts** (5.6, owner report 2026-12-04). What Is Running: one live list (quick pick) of this window's checks and runs, the background helper with its model and open jobs, and the tool's and models' processes on this PC from every window and tool version (what, project, X of N, started, elapsed; never an estimate); its top line says whether any model or translation runs. Reached from a pulse button on each sidebar section, the first status menu entry, and the status bar while a check runs. The new-wrong-translation alert says a check found them, since which check, what ran in between or what changed, the reasons with counts, and offers Show These Texts only; "Do not show again" removed from it and from failed-run alerts; a saved mute is marked on Setup > Settings beside its switch, and Turn Alerts Back On sits in the status menu | `extension/src/running.ts`, `extension/src/services/runningView.ts`, `extension/src/notifier.ts`, `extension/src/extension.ts`, `extension/src/statusBar.ts`, `extension/src/services/statusMenu.ts`, `extension/src/screens/tabs/settings.ts`, `dashboard/js/screens/tabs/settings.js`, `extension/package.json`, focused tests | Done (after 13) |
| 14 | Finish tab and Git setup card: list, diff, commit by path, auto-commit after review (opt-in), push (new, 9.1); CLAUDE.md rule wording | new controller + renderer under `extension/src/screens/tabs/` and `dashboard/js/screens/tabs/`, `extension/src/screens/registry.ts`, `protocol.ts`, `CLAUDE.md` | After 6a; needs D7 |
| 16 | One model setting read by Translate, Review, idle runs, Compare Models; trials moved into Compare Models (4.8) | `translate.ts`, `translate.js`, `review.ts`, `review.js`, `engines.ts`, `engines.js`, `benchmark.ts`, `benchmarkTrial.ts`, `benchmark.js`; hub `run --preview` / `--accept-preview` (`hub/translate/preview.py`, contract `run-preview.v1`) | Done (after 12): Engine's trial and the preview-only project batch are Compare Models' "Try a Model" card; Engine's upgrade card opens it with the model chosen |
| 17 | Idle translation made to work: A20 writable, helper autostart, job creation (9.2) | `scripts/.shared/hub/settings/catalog.py`, `extension/src/services/helper.ts`, `extension/src/extension.ts`, `scripts/.shared/daemon/*` (job creation) | After 6b |
| 18 | After-translation steps per project (9.6) | project-config field in `scripts/.shared/hub/project_config/`, new runner in `scripts/.shared/`, Languages page section | After 6a |
| 18b | **Project scripts** (9.6b): steps that are Python files in the project, run on demand, before a run, after it or as a check; per script a Python chosen on this PC (detected installs with versions, or a browsed path), the version requirement checked with its fix; arguments and working folder; same consent as 18. Done (unverified in a real VS Code window) | `scripts/.shared/hub/project_config/schema.py`, `scripts/.shared/hub/after_run/python.py` (new), `runner.py`, `steps.py`, `scripts/.shared/hub/cli/after_run.py`, `projconf.py`, `docs/contracts/after-run.v1.md`; UI: the Languages "After translation finishes" card files of item 18, the translation run start (before steps) | After 18 |
| 19 | Shared Undo and removal of reversible confirms (6b, 9.8) | `extension/src/screens/confirm.ts`, `runService.ts`, each tab in 6b | After 4 |
| 20 | B2 default languages (9.5), 15 setting controls (9.7), maker from history (9.9), project-wide tone (9.4) | `scripts/.shared/hub/settings/*`, `scripts/.shared/hub/project_config/*`, `settings.ts`, `settings.js`, `review.ts` | Parallel, after 6a and 6b |
| 21 | Text list paths shown with "Change…" (4.4c) | `translate.ts`, `translate.js`, `dashboard/strings/translate.en.json` (moves with 6a) | With 6a |
| 22 | **Hub: `problems_export` command** (R-P4 to R-P8): one snapshot joining the uncapped health rows (every severity, no `ROW_LIMIT`) with the repair plan and skip reasons; writes the JSON of R-P5 with instructions, glossary and register; saves no check, writes no translation file, runs no model; `print_json` forces UTF-8 | `scripts/translate.py` (one `Command(...)` registration line, no new file in `scripts/`), new `scripts/.shared/hub/cli/problems_export.py`, a builder module under `scripts/.shared/hub/` beside `health/` and `repair/`, `scripts/.shared/hub/health/document.py` (an uncapped row path), `scripts/.shared/hub/cli/_common.py`, new `scripts/.shared/hub/l10n/locales/en/problems_export.json`, focused tests with `_isolation` | Any time; hub only, parallel with everything. Before 5 and 11 |
| 23 | **Hub: Import Corrections for AI answers** (R-P9, R-P10): accepts the export file as is; origin option (AI or person) with its own provenance (AI not recorded as `manual`/owner); optional `resource` per override; refused, drifted and conflicting rows listed by ID with reason in `--json` | `scripts/.shared/hub/write/import_overrides.py`, `scripts/.shared/hub/cli/import_overrides.py`, the provenance module it uses, `scripts/.shared/hub/l10n/locales/en/` strings, focused tests | Any time; parallel with 22. Before 5 and 11 |
| 24 | **Repair data reaches the row** (R-P14, R-P15): `skipped[]` gains `key`, `locale` and the reason sentence; `buildRows` carries the skip reason and splits fixes by `needs_review` (counts for the two buttons) | `scripts/.shared/hub/repair/engine.py`, `extension/src/screens/tabs/problemsModel.ts`, their focused tests | Any time; parallel with 22 and 23. Before 5 and 11 |
| 25 | **Problems: what Fix does, Undo, reading flagged fixes, why no fix** (R-P11, R-P13, R-P14, R-P15): explanation line; primary "Fix {n} Texts by Rule" for unflagged fixes only, no confirm; the "Read before writing" tag replaced by the row instruction with Accept, Edit and Reject (Reject moves the text to step 3); Undo on the Fix result line from the run id (local `Undo` kind "fix", folded into the shared Undo by 19); "Why" line and next-step buttons (Edit; gray "Translate Again" with inline confirm for `plural_needs_words`, D8); "Show {n} Without a Fix" link | `extension/src/screens/tabs/problems.ts`, `dashboard/js/screens/tabs/problems.js`, `dashboard/strings/problems.en.json`, `dashboard/css/tabs/problems.css`, `extension/src/inventory.ts`, `scripts/.shared/hub/cli/restore.py` (only if the run restore needs limiting to the written texts), focused tests | After 24. Before 5 and 11. Not at the same time as 26, 28, 29 or 30 (same files) |
| 29 | **Problems: totals that reconcile** (4.7b requirement 1): the four total lines in their units, chips renamed, group counts in texts with the overlap line, the not-in-text-list and held groups counted inside the chip or shown as their own kind, badge tooltips with units (Problems and Issues) | `scripts/.shared/hub/health/document.py` (distinct text count per group), `extension/src/screens/tabs/problemsModel.ts`, `problems.ts`, `problems.js`, `dashboard/strings/problems.en.json`, `extension/src/screens/tabs/issues.ts` (badge tooltip), focused tests | After 25. Before 5 and 11. Not at the same time as 22 or 27 inside `document.py` |
| 30 | **Problems: guided path and critical block** (4.7b requirements 2, 4, 5): step assignment (each broken text in one step), progress kept in tab memory, "after this step" line, walk-through with Accept/Edit/Reject (step 2) and Why/Edit/It's Fine/Translate Again (step 3), Show as List with "Accept {n} Ticked", the one-line block when another chip is chosen, filter lines moved to the list header, the warnings path, one marker; uses the kit block of item 4 when present, else a local block that item 4 then replaces | `extension/src/screens/tabs/problemsModel.ts` (steps), `problems.ts`, `problems.js`, `dashboard/strings/problems.en.json`, `dashboard/css/tabs/problems.css`, `extension/src/inventory.ts`, focused tests | After 24, 25 and 29. Before 5 and 11 |
| 31 | **Problems: lists for thousands** (4.7b requirement 3): the list reads the uncut snapshot of item 22, paged with item 5's component; compact rows; Select All {n} with bulk labels that name the full number; the "Not every text is listed" line removed | `extension/src/screens/tabs/problems.ts`, `problemsModel.ts`, `problems.js`, `dashboard/strings/problems.en.json`, focused tests | After 5 and 22; with or after 11 (same files) |
| 26 | **Problems: Export for AI and Import Corrections** (R-P1 to R-P3, R-P10 UI): gray "Export for AI" / "Export {n} Selected for AI", scope segment with default, result line with Open File and Import Corrections…, origin picker, import card with refused rows and Undo; shares Review's import handler | `problems.ts`, `problems.js`, `problemsModel.ts` (filters to command arguments), `dashboard/strings/problems.en.json`, `extension/src/inventory.ts`, `extension/src/screens/tabs/review.ts` (handler made shared, no change on Review's screen), focused tests | After 22 and 23, and after 25 (same files). Before 5 and 11 |
| 27 | **Reports export matches the screen** (R-P12): audit block carries old-check warnings, missing text IDs and unused texts; any kind still left out is named with its count in the report and the result line. Done: the HTML, Markdown, CSV (`report_other_problems.csv`) and JSON reports list the old checks' warnings, missing texts, unused texts and texts the code uses that the English file lacks under "Also on the Problems screen", and name each list the audit file did not record, per project; `report_left_out` is empty | `scripts/.shared/hub/health/document.py`, `scripts/.shared/hub/audit/c5.py`, `extension/src/screens/tabs/reports.ts`, `dashboard/strings/reports.en.json`, focused tests | Any time; parallel with 22 to 26 (coordinate `document.py` with 22: one after the other). Before 5 and 11 |
| 28 | **Old window protection** (R-P16): compare the running extension's version with the installed one (`tool.json`); Problems card with blue "Reload Window" (`workbench.action.reloadWindow`); every `repair.apply` control disabled with the reason | `extension/src/extension.ts` or `extension/src/project.ts` (version compare), `problems.ts`, `problems.js`, `dashboard/strings/problems.en.json`, `overview.ts` only if its Repair calls `repair --apply`, focused tests | The version compare any time; the Problems part after 25 and 26 (same files). Before 5 and 11. Done: detection (`extension/src/outdated.ts`, extensions folder, not `tool.json`), header line with "Reload Window" on every screen, host refusal of `repair --apply`, `TabContext.outdated()`. Open: the Problems block and disabled Fix controls (Overview's disabled Repair done in item 10) |
| 32 | **Projects start excluded** from background and idle runs (4.3b P1): registry default off, `register.add` writes off, E1 default off. Done | `scripts/.shared/hub/settings/registry.py`, `register.py`, `catalog.py`, `extension/src/screens/tabs/projectSettings.ts`, focused tests | First, alone. Done |
| 33 | **Project priority order** (4.3b P3): registry `order`, `projects move NAME up/down`, `rank` in `projects list --json`, idle job priority 100 plus the place, waiting idle jobs moved on a new order. Done | `scripts/.shared/hub/settings/registry.py`, `register.py`, `scripts/.shared/hub/cli/projects.py`, `scripts/.shared/daemon/idle_jobs.py`, `hub_backend.py`, focused tests | After 32. Done |
| 34 | **Setup > Projects page** (4.3b): list in priority order, background switch, Move Up / Move Down, Open in a new window, idle state per row, Open Settings; the idle "not included" line on Settings points here. Done | new `extension/src/screens/tabs/projects.ts`, new `dashboard/js/screens/tabs/projects.js`, its strings and CSS; `protocol.ts`, `registry.ts`, `sidebarModel.ts`, `inventory.ts`, `screenPanel.ts`, `tab.ts`, `extension.ts`, `host.js`, `screens.html`, `package.json` | After 33. Done |
| 35 | **E1 read-only on project screens** (4.3b P1): Languages (6a) and Translate show "Background runs: On / Off · Change on Projects"; the Translate switch and its `projects.set_active` control go; inventory row `projects.set_active` names `projects` only | `extension/src/screens/tabs/projectSettings.ts`, `translate.ts`, `translate.js`, the Languages tab files, `extension/src/inventory.ts` | With 6a (6a's agent) |
| 36 | **Review: this project only** (4.3b P7): the "Every project" scope only with "Show tool developer functions"; `levels --all-projects` stays reachable there. Done | `extension/src/screens/tabs/review.ts`, `reviewModel.ts`, `dashboard/js/screens/tabs/review.js`, focused tests | After 9 (same files) |
| 37 | **Settings developer project card** (4.3b P9): list kept, Allow Changes / Revoke for other projects removed, link to Setup > Projects. Done | `extension/src/screens/tabs/settings.ts`, `dashboard/js/screens/tabs/settings.js`, `extension/src/inventory.ts` | After 6a (approval reachable on every project's Languages page) |
| 15 | Real screenshots of every changed tab against the score sheet, before the owner sees them | `docs/SCREEN_SCORE_SHEET.md` | After each tab |

**Count:** 42 work items (1 to 5, 6a to 6d, 7 to 37, 13b, 18b). Items 32 to 37 come from the owner's Projects ruling (4.3b); 32 to 34 are done. Items 22 to 28 come from the Problems bug report (4.7a); items 29 to 31 from the owner's Problems feedback (4.7b). Items 4, 5, 11 and 25 were extended for 4.7b; the 5.7 block is applied by each tab's own item (6b, 7, 8, 9, 10, 11, 12).

**Buildable before items 5 and 11:** 22 to 30 (31 needs item 5's paging). Order among them: 22, 23, 24 and 27 in parallel (22, 27 and 29 one after the other inside `document.py`); then 25 (needs 24); then 29; then 30; then 26 (needs 22, 23, 25); then the Problems part of 28 (the version compare can start at once; its Overview part waits for 10 if 10 has started). 25, 26, 28, 29 and 30 share `problems.ts` and `problems.js`, so they run one after another. Item 11, then 31, restyle and page the result and keep every element.

---

## 9. Needs new behavior (cannot be fixed by moving things)

### 9.1 Finish: see, compare and commit the translation files (new)

Today nothing lists the files a run changed, shows the diff, or commits. Design using VS Code's own Git:

- **Where:** a new tab **Translate > Finish**, shown after a run that wrote files. The last-run card on Translate also gets the button "Review Changes in {n} Files".
- **List:** the translation files that `git status --porcelain -- <paths>` reports changed.
  - Paths come only from the project's resources (`config.yaml` `resources[].pattern`) and the files the run service recorded as written. This is the run's `writes` list, kept in `runService.ts`.
  - The tool's own history files under `.saropa-translate/` (`levels.jsonl`, `provenance/*.jsonl`) are listed separately and unticked by default in the commit step. They are committed only when ticked.
- **Diff:** each row has "Show Changes". It opens VS Code's built-in diff with `HEAD` (git extension API `repository.diffWithHEAD` / the `git.openChange` command). No new diff screen.
- **Commit by hand:** one button **"Commit {n} Translation Files"**.
  - The message is prefilled and editable in the card, for example "Translate 574 texts (French)".
  - It commits only those paths: `git commit -m <message> -- <path> …`. This leaves anything else staged untouched.
  - The git extension API's `commit()` takes no paths, so the explicit-path command is the safe choice.
  - "Undo Commit" stays offered until the commit is pushed.
- **Commit automatically (owner ruling: a setup choice).**
  - Setup > Languages > Git: "After review, commit the translation files" (default **Off**). When On, the same commit runs by itself once a run has finished and **Review has nothing waiting for that run's texts**.
  - The Finish page shows what was committed, with Undo Commit.
- **Push lives:**
  1. on Finish as "Push to {remote}/{branch}", shown after a commit;
  2. in setup as "Push after committing" (default Off). It only applies when automatic commit is On, and it pushes the commit the tool just made.
  - A push failure shows in the Finish card with the git message and "Push Again".
- **Commit check:** "Check Before Every Commit" moves here from Reports.
- "Open Source Control" opens VS Code's own view for anything beyond this.
- **CLAUDE.md rule change.** "The hub does not auto-commit translations" becomes:
  - "The hub commits translations only when the project's setup has 'commit after review' turned on (default off), only after review has nothing waiting, and only the translation files it wrote, by explicit path. Otherwise a person commits from Finish."
  - Proposed wording only; CLAUDE.md is not edited in this task.

### 9.2 Idle translation (owner approved: make it work)

- Setup > Settings > "Background and idle runs" gets a working switch, "Translate when the PC is idle: Off / On". Each project is turned on, and the projects are put in priority order, on Setup > Projects (4.3b); projects start off.
- When on, the extension:
  - starts the background helper (existing `daemon serve`, `services/helper.ts`) at VS Code start;
  - queues a translate job for each opted-in project's missing texts in the helper's job queue.
- The helper already waits for 300 seconds of idle time and checks power and the graphics card before it starts a job (`daemon/admission.py`).
- Progress shows in the one activity line (5.6) and the status bar. Pause, Resume and Stop already exist.
- New: the switch's effect (catalog row A20 loses `read_only`), the job creation from the extension, and the helper autostart.
- The owner go-ahead for these runs is the opt-in switch. That is the "job the owner schedules" case the project CLAUDE.md already allows.

### 9.5 Default languages for new projects (B2, made to work)

- B2 (`shared.languages`) gets one job: when a project has no language list yet, Setup > Languages starts it from B2, shown as "From your default languages" and editable there.
- Today nothing reads B2 when translating (section 0), so this is new behavior in the project-config setup path.

### 9.6 After translation finishes: the project's own steps (new)

- **Per project, on Setup > Languages > "After translation finishes".** A list of steps, each with:
  - a name;
  - a command line, run in the project folder;
  - "Run automatically after a run: Off / On" (default **Off**);
  - "Run Now".
- **When a step runs** (automatically or by click):
  - its output streams into its card, with done/failed, the exit result in plain words, the time, and "Open Log";
  - the log goes in the project's `reports\` folder.
- **When it runs automatically:** after the Git step, when one is on. A failed step stops the steps after it.
- It never runs without that project's opt-in or a click on "Run Now".
#### Saropa Contacts after-translation upload

Source: `D:\src\contacts\scripts\l10n\README.md` and the scripts it names.

- **Working folder:** `D:\src\contacts`. No batch file.
- **Commands, in order (UI strings):**

  ```powershell
  & D:\Tools\Python\Python314\python.exe D:\src\contacts\scripts\l10n\regen_l10n.py
  & D:\Tools\Python\Python314\python.exe D:\src\contacts\scripts\l10n\setup_arb_translate.py --run-mode publish
  ```

  - `regen_l10n.py` comes first: publish reads `assets/l10n/` and does not copy from `lib/l10n/`. It merges the two folders and regenerates the Dart localization files.
  - Chosen languages only: add `--locales de,es` to the publish command. `--dry-run` blocks every upload.
  - Static content (`assets/data/static_source/`), followed by the UI strings: `--run-mode static-publish` in place of `publish`.
- **Environment variables:** none required. `SAROPA_L10N_OWNER_RUN` is not needed for `publish` or `static-publish`. The step never sets `SAROPA_L10N_ALLOW_BAD_VALUES`, which overrides the bad-value guard.
- **Required secret names** (lines in files, values never copied into this tool):
  - `assetZipPasswordV2` in `.secrets/.env`;
  - `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` in `.secrets/.env.local`, then `.secrets/.env`, needed only when the AWS profile `r2` does not exist.
- **Tools:** the `aws` CLI (from `PATH`, otherwise installed under `.dev/.cache/`); Dart and Flutter for `regen_l10n.py`.
- **What is uploaded** (to the Cloudflare R2 bucket `saropa-contacts-l10n`):
  - `publish`: one AES-256 zip per translated ARB in `assets/l10n/` plus `manifest.json`, into `assets/l10n_v2/`. `app_en.arb` is not uploaded; keys that fail the value guard are left out. A full publish uses `aws s3 sync --delete`, so a language removed locally is removed from the server. With `--locales`, only those files and their manifest entries change, nothing is deleted, and a live manifest must already exist.
  - `static-publish`: first the static content zips and manifest into `assets/static_v2/` and the Japanese name pack into `assets/pronunciation/`, then the UI strings as above.
- **Behavior the step card must state:**
  - Without a terminal, publish uploads without asking. The step's opt-in or "Run Now" is the only consent.
  - `publish` then checks the live files and commits `assets/l10n/`, `lib/l10n/` and `assets/data/static_source/` locally, even after a failed upload. It does not push.
  - The cleanup before that commit can change values after the upload; publish again when it does.
  - Two publishes never run at once: the publish modes take no lock.
  - Exit codes: 0 OK, 1 failed, 2 lock held, 3 setup error or refusal, 4 validation error, 130 interrupted.
- **Unverified:**
  - neither command has been run from this tool;
  - whether `.secrets`, the `r2` profile and the `aws` CLI are in place on this PC (`.secrets` was not opened);
  - whether a run by this tool leaves Contacts' newest values in `lib/l10n/`, `assets/l10n/` or both, and so how the `regen_l10n.py` merge treats them;
  - how publish's own local commit combines with the Git step (9.1);
  - the behavior of `static-publish` and `--dry-run` beyond what the README and session code state.

### 9.6b Project scripts: checks and optional scripts with a chosen Python (new, owner request)

Owner request: running checks and optional scripts, with the Python location and version chosen, the way Saropa Workspace manages its scripts. Not its CDN upload.

- **What Saropa Workspace does** (read only, `D:\src\saropa_workspace\extension\src\`):
  - `exec/interpreters.ts:42-64`: a catalog of interpreter names per file type (`py`, `python`, `python3` for `.py`).
  - `exec/interpreterDetect.ts:35-72, 107-164`: finds them on PATH (with PATHEXT), then scans the Windows install folders that installers leave off PATH (`%LOCALAPPDATA%\Programs\Python`, `Program Files\Python`, pyenv-win, `C:\`, `C:\Python`, `D:\Tools\Python`, `D:\Python`) for version-named folders. Labels by folder name only (`interpreterDetect.ts:169-172`); it never asks an install its version and has no version requirement.
  - `commands/runWith.ts:47-121`: a quick pick of the detected installs (path shown), then Default, Run Directly and Browse (`runWith.ts:125`); the choice is stored per shortcut.
  - `exec/scriptRunner.ts:23-27, 87-97`: a script's manifest `requires` (tools on PATH) checked before it runs, with a named error instead of a failure mid-run. Args and working folder come from the manifest (`model/scriptLibrary.ts:16-21`).
- **What the hub does (built on 18, same consent):**
  - A step may be a **project script**: `script` (a `.py` file inside the project), `args`, `cwd` (any step), `requires_python` (`>=3.10`, `3.12`, `>=3.10,<3.14`), `when` (`after` default, `before`, `check`, `manual`). Contract: `docs/contracts/after-run.v1.md`, "Project scripts".
  - The Python is chosen **on this PC**, never in the settings file (an install folder differs per PC). Default: the Python running the tool, its standard build. Detection follows Workspace's folders, and asks each install its version (`-I -c`), naming the free-threaded build.
  - The version is checked before the script starts; an unmet one is "did not start" with the fix ("Choose another Python in the script's Python list").
  - Safety unchanged from 18: off by default; enabling, running and choosing a Python need the owner's click; a change to script, args, cwd or when needs enabling again; irreversible steps confirm inline; agent sessions refused.
  - `before` steps run before a translation run the extension starts (`run-auto --when before`); a failure stops the run. `check` steps run after the after steps and read as Passed or Found problems; a failed check stops nothing. `manual` steps only run on Run Now.
  - Checks ported from Contacts are a separate item (the hub's own checks); project scripts do not repeat them.
- **UI (on item 18's card, Setup > Languages > "After translation finishes"; native look):**
  - Each step card adds a line saying when it runs by itself and its working folder. A script card adds a native Python list: "Default: the tool's Python", each install found ("Python 3.12.4 · C:\Python312\python.exe", free-threaded named), a browsed path, and "Browse…" (VS Code's file picker). Default applies at once; a path asks inline in the card ("Use This Python"), since the Python is what runs.
  - An unmet version, or a Python that is gone, shows one warning on the card with its fix beside it: the Python list.
  - A step that runs only when clicked has no automatic switch; a before step's switch reads "Run automatically before a run".
  - The Add a Step form (and Edit, a pencil on each card that fills it) takes: name, kind (command line or Python script), the command, or the script file (Choose File…, inside the project only), its values one per line and the Python version it needs; the working folder; when it runs; "uploads or cannot be undone". Saving the same name replaces the step in place; a rename removes the old name.
  - Before a translation run, the Translate tab runs the before steps that are on; a failure shows as the run's failed result with its log and the fix (Setup > Languages), and nothing is translated.
  - Output, result, time and Open Log as item 18.
- **Defaults taken without the owner (unattended):** `when` single-valued, `after` by default (keeps 18's meaning); Python choice stored per PC, not in settings; a failed check does not stop other checks; `requires_python` does not join the enabling digest (it can only stop a run); choosing a path asks inline, Default does not.
- **Leftovers fixed (2026-12-04):** before steps run before every translation run started in VS Code (Translate, a regional write, the regional versions card, a Review redo); idle runs run without VS Code, so no step runs before or after them, and the step card says so. Before and after steps are skipped only when the list read in this window shows none on; a cached or unread list asks `run-auto`, which answers at once without the lock when nothing is on. A step's output streams into the bar in its card while it runs. Allow Step, Turn On, Run Now and Use This Python work in a VS Code started from an agent's terminal (the click drops the inherited markers, as Allow Changes does; `run-auto` keeps them). A lock left by a crashed run is taken over at once (its process is gone). The Contacts preset steps are project scripts, so their Python comes from the card's Python list. Unverified in a real VS Code window.

### 9.7 Controls for the 15 settings that have none (new)

Glossary list editor, overnight time and day pickers, the pause threshold presets (fix the word-to-number match, `settings.ts:714-716`), and translation-memory "Change…". These replace "Not changed on this screen yet."

### 9.8 Shared Undo for reversible actions (new)

- Every action in the first table of 6b keeps its backup and shows "Undo" in its card until the next change to the same files.
- The pieces exist (run backups; Review "Restore From Backup"; Problems "Undo"). One shared Undo across tabs is new.
- Shared mechanism (work item 19): `extension/src/screens/undo.ts` (offerUndo, undoLine, runUndo) and `kit.undoLine` draw Undo in the action's card; Undo runs `restore <project> --run ID --apply --json`, which also undoes whole-file runs (`hub.write.file_undo`) and refuses when a file changed since. First applied to Update Flutter Text List (one click, backup, Undo in the list card). Review: Save Text (`set --json` names `backup_run`, set.v1) and Import Corrections (import.v1 `run_id`) offer Undo in the card of the write (`--include-protected`, since the person's own text is protected by that write); Import Corrections lost its confirm. Review keeps its confirm on Use English (its backup is under the tool folder's `backups`, not where restore reads, and `levels` names no run), Restore Old (the redo journal would still say "restored" after an Undo), Restore From Backup (itself the undo of a run, often several restore calls), and every-project changes (several projects, one Undo cannot name them). Issues: a file fix (Apply Fix) writes after its preview on the same click and offers Undo in the issue's card (`issues fix` records a whole-file Undo, `backup_run` in issues-fix.v1). Issues keeps its confirm on Fix All (it also writes the tool's own copy of the settings, which the project backup does not cover), Mark Fixed and Ignore Issue (no backup: they change the tool's issue record, and Stop Ignoring is the way back), Add to Settings (the tool's settings copy, no backup) and Close Fixed Reports (owner decision: it stays confirming. Reason: `findings qa-close` closes and reopens the tool's own bug reports from audit evidence in the QA ledger, `bugs/qa_queue/qa_status.json`, appending a history record per change; there is no backup run and no Undo command, and taking a close back by hand would contradict the evidence the tool decided on, so the dry run's list and the confirm click are the safeguard). Reports: Update README Progress Table writes on its click and offers Undo in its card (`coverage_report --readme` keeps a whole-file backup, `backup_run` in coverage-readme.v1); the commit check moved to Finish (work item 14), so Reports has no other confirm. Problems (its own Undo line, R-P13): Write Text (`set --json`) and Import Corrections run on their click with Undo; Undo of a person's write passes `--include-protected`. Remove Translation (Undo restores every row's `set --remove` run, newest first), Dismiss All short labels, Remember Known Problems and Fix Plural Texts (whole-file runs), and Remove Bad Translations (the purge journal, `bad_translations --undo`) run on their click with Undo. Remove Unused Texts runs on its one-click token, which the tool takes as its typed "yes" (O1; agent sessions are still refused, and a project that may not be written still gets a change set only): `keyscan remove --json` records its run backup as a whole-file run (`backup_run`), so Undo puts every language file back byte for byte, and refuses while a later save owns one (a value restore would re-insert the key at the end of its object). Problems keeps its confirm on the model runs only. Overview: Write Safe Fixes (rules only) runs on its click and its result line offers Undo (restore of the repair run its backup folder names); Overview (and Setup > Languages, which shares its save bar): Save to Project runs on its click and its result line offers Undo (`projconf save` keeps a whole-file backup of the settings file, the tool's copy it removes, which `hub.write.file_undo` now keeps as a file outside the project, and the level history when the save marks texts outdated; `backup_run` in project-config-save.v1; no backup, no write). Remove Language (Overview row menu and Setup > Languages) runs on its click and the row offers Undo: `projconf change --op remove-locale` backs up the tool's copy as a file outside the project (`backup_run` in project-config-change.v1), and its Undo needs no write approval, since it writes no project file. Overview keeps its confirm on Fix and Retranslate and Retranslate (model runs), Add All (one change run per file, so no single run for Undo) and Remove Bad Translations (the tool's cache, no run backup). Translate: Create Regional English or Varieties and Remake / Replace With Rules run on their one-click token and the regional card offers Undo: `variants --json` names its run (variants-run.v1 `backup_run`), every file it creates is recorded as absent in that run's backup, and `restore --run --apply` removes a created file once it holds no value (a file with later values is kept and named). Languages has no confirm. Engine: Ignore and Use on the unused-files card run on their click and the card offers Undo (`engines blobs --unignore PATH` shows the folder again; `--undo-use USED PREVIOUS` puts back the model folder recorded before Use, or none, and refuses when a later choice replaced it). Engine keeps its other confirms and Settings keeps theirs: those writes are model files (no backup restore can read), and the confirm-marked settings are consent to widen access, not reversibility questions.

### 9.9 Maker of a text (made to work)

- Review fills the maker from the language's history file when the review record lacks it.
- Rows with no maker anywhere show nothing (no "Maker not recorded").
- Unverified that the history file carries the maker for those rows.

### 9.4 One project-wide tone with per-language exceptions (new)

- Today the project file keeps only a per-language `register` map (`projectSettings.ts:20, 474-476`). There is no project-level tone key.
- The plan:
  - a project-wide "Tone: Formal / Informal / Not set" on Setup > Languages;
  - each language row shows "Same as project" or its own exception.
- This needs a new project-config field and its use in the run's prompt.

### 9.10 Problems: export for an AI, Fix explained, Undo, reading flagged fixes (new)

From `plans/history/2026.12/2026.12.13/infra_problems_tab_no_ai_export_and_unclear_fix.md`; design in 4.7a, work items 22 to 28.

- New (4.7b): step assignment and progress kept across checks; the walk-through; group text counts; the screen reading the uncut snapshot with paging; selection across pages.
- New: the `problems_export` command and its file; the AI origin in Import Corrections; skip reasons and the `needs_review` split on rows; Undo of a Fix run; the reading step for flagged fixes; the old-window check.
- Existing and reused: the repair engine and its skip reasons, `restore --run`, Import Corrections (`import_overrides`) with its preview and backup, the health rows.
- Safety: the export changes no project translation file and runs no model. Fix stays model-free; nothing on the tab is renamed to imply a new translation.

### 9.3 Cheaper project check

A 7-minute check is the root of the endless spinners even after item 1. Making `health` faster on 23 × 26,520 texts is tool work, not layout. Its "Looking for unused text" step (source scan) could run less often than the translation-file counts.

**Measured (2026-12-04, contacts, `health <folder> --json --incremental --doctor` as the extension runs it, first check with an empty tool data folder, on a PC shared with other work):**
- Before: 866 s without the profiler; 1,346 s under cProfile. Three steps share the time almost equally (cProfile cumulative seconds):
  - unused-text scan 459 s: the Dart key scan ran once per resource (contacts has two ARB resources, so twice) and lexed each of the 8,043 Dart files twice per scan (the 1,024-entry token cache is smaller than the file count), 32,172 lexer runs, 277 s;
  - reading and judging the translation files 446 s: validators 381 s, of which the span parser 265 s; it tried every pattern at every character (259 million regex `match` calls; `_match_at` 168 s);
  - settings check (`--doctor`) 390 s: the Chinese-locale rule 161 s, `code_files` 121 s because about twenty rules each redid the test-path, generated-file and relative-path checks over the same tree (`is_generated` 68 s, `rel` 40 s).
- Changes (same output): one key scan per equal set of scan options (`hub/health/unused.py`); the span parser searches ahead for each pattern's next match instead of matching every pattern at every position (`hub/spans/parser.py`); the settings check builds each `code_files` list once per session and runs the line pattern before the comment test (`hub/configcheck/files.py`, `rules_locales.py`).
- After: 479 s without the profiler (45% less); 956 s under cProfile: settings check 329 s, unused-text scan 305 s (one scan, still two lexer passes per file), translation files 251 s (span parser 95 s).
- Same result: the before and after JSON documents of back-to-back runs were byte-equal apart from `generated_at` and `audit_file` (a profiled pair differed only where another session edited contacts files between the runs). Tests: `scripts/.shared/hub/tests/test_health_speed.py`.
- Second round (same command, back to back, 2026-12-04): 553 s before, 466 s after (16% less; one run each on a shared PC). Before and after JSON documents were byte-equal apart from `generated_at` and `audit_file`, and the audit files apart from their time stamps.
  - The Dart scan lexes each file once: reads through a derived accessor are noted as integers per file and decided after the last file (`keyscan/dart.py` `DerivedReads`). Scan alone: 161.9 s to 101.0 s, peak memory 0.96 GB to 0.93 GB, output byte-equal (69,449,347 bytes).
  - Walks: the sources are globbed once for the source list and the generated files; the settings walk reads each entry's kind from the listing (`os.scandir`, same 25,940 paths in the same order); one session detects the catalog sets once.
- Third round (same command, back to back, 2026-12-04, one run each on a shared PC): 434.5 s before, 277.5 s after (36% less). The documents were byte-equal apart from `generated_at` and `audit_file`, and the audit files (54,724,731 bytes) apart from their time stamps; contacts was unchanged.
  - Phases, before to after: reading and judging the translation files 192.4 s to 163.1 s; settings check 153.8 s to 53.2 s; unused-text scan 75.2 s to 47.8 s; audit file 5.1 s to 5.4 s; filling the document 2.3 s to 2.5 s.
  - Settings rules, before to after: Chinese-locale 40.5 s to 19.3 s; hard-coded Ollama address 34.9 s to 4.2 s; lists disagree 27.4 s to 5.6 s; ungated serve or pull 13.5 s to 5.4 s; bare pt 11.3 s to 2.7 s; git add all 9.0 s to 1.5 s; discovered from disk 8.6 s to 9.3 s.
  - Profile before (cProfile): of 194 s in the settings check, 94.5 s was 50.6 million regex searches, mostly line by line; judging three languages took 42 s, of which validators 34.9 s, the span parser 9.7 s and the script lookup per character 4.5 s.
  - Changes: a rule rules a file out by a word its pattern needs, list assignments are tried only at words that can hold one, relative paths and generated-file answers are kept for the session (`configcheck/`); the lexer takes whitespace, identifiers and string text a run at a time (`keyscan/_lex.py`; alone on the 8,075 contacts Dart files: 51.5 s to 23.1 s, 14,820,019 tokens equal); script names are kept per character, ASCII text is answered without a per-character look, and the span parser asks its rarer tests only where they can succeed (`validate/`, `spans/parser.py`).
- Left: judging the translation files is now the largest part (163 s of 278 s); the settings check and the unused scan still list `lib/` separately; running the unused scan less often than the counts is still open.

---

## 10. Decisions for the owner

Settled by the owner during this work, so not asked again:
- one language page (Setup > Languages);
- Allow/Disallow only in setup, inline "Allow Changes" only where blocked;
- Benchmark in Setup before the first translation;
- screen titles equal sidebar names;
- the safe fix button of a warning is blue;
- (i) icons quiet.

Setup > Languages is a project page. That supersedes the memory ruling "setup is tooling only, no Project page", which should be updated to match.

Also settled:
- D8: broken rows whose no-fix reason is `plural_needs_words` get a gray "Translate Again" button, with an inline confirmation that names the language and model;
- the app-wide language list is made to work (9.5);
- Audit run buttons are split by type (4.6);
- idle translation is made to work (9.2);
- Git is a setup choice plus a Finish page (9.1);
- after-run steps are configured per project (9.6);
- reversible actions use backup and Undo (6b);
- no translation task detours to Check (4.4c);
- all work items in section 8 are approved, in order;
- the style guide changes in work item 4: icon buttons lose the blue fill (5.2), one marker per status replaces "border and icon and word" (5.4), "Disallow" becomes a switch;
- Saropa Contacts' after-translation upload is the one described in `D:\src\contacts\scripts\l10n\README.md` (commands in 9.6);
- "Try on This Project's Texts" (the small batch) is preview only: it shows translations and writes nothing to the project until the user accepts (4.8);
- the tool's own history files are listed separately and unticked by default in the commit step (9.1).

Still open:
- **D7. Branch for commits.** Recommended: the current branch. Alternative: a "Commit to a New Branch" option on Finish.
